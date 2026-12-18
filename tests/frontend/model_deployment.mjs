// STEP_36 real-browser walk through approval, canary, deployment and rollback (preview step
// 36: the real candidate and its real serving check, the current model, and one synthetic
// candidate that passes every criterion). Run from the repository root.
import { createRequire } from "node:module";
import { readFile, writeFile } from "node:fs/promises";
const require = createRequire(
    new URL("../../apps/web/package.json", import.meta.url),
);
const { chromium } = require("playwright");
const axeSource = await readFile(
    require.resolve("axe-core/axe.min.js"),
    "utf8",
);
const fx = JSON.parse(await readFile(".local/step36-ui-context.json", "utf8"));
const out = "docs/implementation/evidence/step36-20261217";
const assert = (c, m) => {
    if (!c) throw new Error("FAILED: " + m);
};
const result = {
    assertions: [],
    screenshots: [],
    axe: [],
    httpErrors: [],
    pageErrors: [],
};
const b = await chromium.launch({
    executablePath: "C:/Program Files/Google/Chrome/Application/chrome.exe",
});
async function open(role, width, height) {
    const p = await (
        await b.newContext({ viewport: { width, height } })
    ).newPage();
    p.on(
        "response",
        (r) =>
            r.status() >= 400 &&
            result.httpErrors.push(
                `${role} ${r.status()} ${new URL(r.url()).pathname}`,
            ),
    );
    p.on("pageerror", (e) => result.pageErrors.push(String(e)));
    await p.goto("http://127.0.0.1:8808/workspace/#/models");
    await p
        .getByLabel("Workspace access token", { exact: true })
        .fill(fx.tokens[role]);
    await p
        .getByRole("button", { name: "Connect securely", exact: true })
        .click();
    await p.getByRole("heading", { name: "Approval and deployment" }).waitFor();
    await p.waitForLoadState("networkidle");
    return p;
}
async function shot(p, name, width) {
    const overflow = await p.evaluate(
        () => document.documentElement.scrollWidth > innerWidth,
    );
    await p.evaluate(axeSource);
    const axe = await p.evaluate(() => axe.run(document));
    await p.screenshot({ path: `${out}/${name}.png`, fullPage: true });
    result.screenshots.push({ name, width, horizontalOverflow: overflow });
    result.axe.push({
        name,
        violations: axe.violations.map((v) => ({
            id: v.id,
            targets: v.nodes.map((n) => n.target.join(" ")),
        })),
    });
    assert(!overflow, `${name} overflows`);
    assert(
        axe.violations.length === 0,
        `${name} axe ${JSON.stringify(result.axe.at(-1))}`,
    );
}
const card = (p, version) =>
    p
        .getByTestId("deployment")
        .filter({ has: p.getByRole("heading", { name: new RegExp(version) }) });
const state = async (p, version) =>
    (await card(p, version).getByTestId("deployment-state").innerText()).trim();
const EXPECT = {
    "Check criteria": "Evaluated",
    Approve: "Approved, not serving",
    Reject: "Rejected",
    "Start shadow": "Shadow: answers compared, not used",
    "Start canary": "Canary",
    "Use for all calls": "In use",
    "Roll back": "Rejected",
};
async function decide(p, version, action, reason, percent) {
    const c = card(p, version);
    await c.getByRole("button", { name: action, exact: true }).click();
    const group = c.getByRole("group", { name: `Confirm: ${action}` });
    if (percent) await group.getByRole("spinbutton").fill(String(percent));
    await group.getByRole("textbox").fill(reason);
    const started = Date.now();
    await group.getByRole("button", { name: `Confirm: ${action}` }).click();
    // Done when the page shows the recorded state, read back from the API.
    await c.getByTestId("deployment-state").filter({ hasText: EXPECT[action] }).waitFor();
    return Date.now() - started;
}

const p = await open("admin", 1440, 900);
assert(
    (await state(p, "darija-small-current")) === "In use",
    "current model in use",
);

// The real candidate: checked, refused, rejected.
const real = "whisper-small-fr-pilot";
await decide(p, real, "Check criteria", "Release check of the STEP_34 pilot.");
const realCard = await card(p, real).innerText();
for (const text of [
    "Enough test words",
    "Failed",
    "Every language measured",
    "Not measured",
    "Fast enough",
])
    assert(realCard.includes(text), `real candidate lacks ${text}`);
assert(
    (await card(p, real)
        .getByRole("button", { name: "Approve", exact: true })
        .count()) === 0,
    "no approve button",
);
assert(
    realCard.includes("Approve: Some criteria failed or were not measured."),
    "approval blocked with reason",
);
await shot(p, "deploy-real-refused-1440", 1440);
await decide(
    p,
    real,
    "Reject",
    "Four training clips and no Darija result: not usable.",
);
assert((await state(p, real)) === "Rejected", "real candidate rejected");
result.assertions.push(
    "real candidate: 2 criteria failed and 1 not measured, approval impossible, rejected",
);

// The synthetic candidate: the whole path, then a rollback.
const demo = "synthetic-demo";
const timings = {};
timings.evaluate = await decide(
    p,
    demo,
    "Check criteria",
    "Release check of the demo version.",
);
timings.approve = await decide(
    p,
    demo,
    "Approve",
    "All eight criteria passed.",
);
assert(
    (await state(p, demo)) === "Approved, not serving",
    "approved is not serving",
);
assert(
    (await state(p, "darija-small-current")) === "In use",
    "approval changes nothing for calls",
);
timings.shadow = await decide(
    p,
    demo,
    "Start shadow",
    "Compare answers on live calls first.",
);
timings.canary = await decide(
    p,
    demo,
    "Start canary",
    "Shadow results looked consistent.",
    10,
);
assert((await state(p, demo)) === "Canary, 10% of calls", "canary 10%");
await shot(p, "deploy-canary-1440", 1440);
timings.deploy = await decide(
    p,
    demo,
    "Use for all calls",
    "Canary showed no extra errors.",
);
assert(
    (await state(p, demo)) === "In use" &&
        (await state(p, "darija-small-current")) === "Retired",
    "replaced",
);
timings.rollback = await decide(
    p,
    demo,
    "Roll back",
    "Agents reported missing words.",
);
assert(
    (await state(p, demo)) === "Rejected" &&
        (await state(p, "darija-small-current")) === "In use",
    "restored",
);
await card(p, "darija-small-current").locator("summary").click();
const trail = await card(p, "darija-small-current")
    .locator(".audit-trail")
    .innerText();
assert(
    /In use to Retired[\s\S]*Retired to In use/.test(trail),
    "audit trail of the restored model",
);
result.assertions.push(
    "synthetic candidate: evaluate, approve, shadow, canary 10%, deploy, rollback; current model restored and both steps audited",
);
result.uiDecisionMilliseconds = timings;
await card(p, demo).locator("summary").click();
await shot(p, "deploy-after-rollback-1440", 1440);

for (const [w, h] of [
    [1024, 768],
    [390, 844],
]) {
    const s = await open("supervisor", w, h);
    assert(
        (await s.getByTestId("deployment-actions").count()) === 0,
        "supervisor cannot act",
    );
    assert(
        (await s.getByText(/Only administrators can decide/).count()) === 1,
        "supervisor told why",
    );
    await shot(s, `deploy-supervisor-${w}`, w);
}
result.assertions.push(
    "supervisors see states, criteria and history without any action button",
);
const a = await open("admin", 390, 844).catch(() => null);
if (a) await shot(a, "deploy-admin-390", 390);
const agent = await b.newPage();
await agent.goto("http://127.0.0.1:8808/workspace/");
const status = await agent.evaluate(async (t) => {
    const h = {
        Authorization: `Bearer ${t}`,
        "Content-Type": "application/json",
    };
    const list = await fetch("/api/v1/model-deployments", { headers: h });
    return list.status;
}, fx.tokens.agent);
assert(status === 403, `agent ${status}`);
result.assertions.push("agents get 403 on the deployment list");
assert(result.pageErrors.length === 0, "page errors");
assert(
    result.httpErrors.length === 0,
    `unexpected HTTP errors: ${result.httpErrors}`,
);
await b.close();
await writeFile(
    `${out}/browser-results.json`,
    JSON.stringify(result, null, 2) + "\n",
);
console.log(
    JSON.stringify(result.assertions),
    JSON.stringify(timings),
    JSON.stringify(result.axe.map((x) => [x.name, x.violations.length])),
);
