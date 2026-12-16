// STEP_33 real-browser check of the Model lab dataset table (preview step 33 in the Linux
// runner, synthetic cards only). Run from the repository root.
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
const fx = JSON.parse(await readFile(".local/step33-ui-context.json", "utf8"));
const out = "docs/implementation/evidence/step33-20261216";
const assert = (c, m) => {
    if (!c) throw new Error("FAILED: " + m);
};
const result = {
    fixture:
        "Synthetic preview tenant: the two committed synthetic DVC cards plus one synthetic card with expired rights",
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
    p.calls = [];
    p.on(
        "response",
        (r) =>
            r.status() >= 400 &&
            result.httpErrors.push(
                `${role} ${r.status()} ${new URL(r.url()).pathname}`,
            ),
    );
    p.on("pageerror", (e) => result.pageErrors.push(String(e)));
    p.on("request", (r) => p.calls.push(r.url()));
    await p.goto("http://127.0.0.1:8804/workspace/#/models");
    await p
        .getByLabel("Workspace access token", { exact: true })
        .fill(fx.tokens[role]);
    await p
        .getByRole("button", { name: "Connect securely", exact: true })
        .click();
    await p.getByRole("heading", { name: "Model lab" }).waitFor();
    await p.waitForLoadState("networkidle");
    return p;
}
async function shot(p, name, width) {
    const overflow = await p.evaluate(
        () => document.documentElement.scrollWidth > innerWidth,
    );
    await p.evaluate(axeSource);
    const axe = await p.evaluate(() => axe.run(document));
    result.screenshots.push({ name, width, horizontalOverflow: overflow });
    assert(!overflow, `${name} overflows horizontally`);
    assert(
        axe.violations.length === 0,
        `${name} axe: ${axe.violations.map((v) => v.id)}`,
    );
    result.axe.push({
        name,
        violations: axe.violations.map((v) => ({
            id: v.id,
            targets: v.nodes.map((n) => n.target.join(" ")).slice(0, 4),
        })),
    });
    await p.screenshot({ path: `${out}/${name}.png`, fullPage: true });
}
for (const [w, h] of [
    [1440, 900],
    [1024, 768],
    [390, 844],
]) {
    const p = await open("supervisor", w, h);
    const rows = p.getByTestId("dataset-row");
    await rows.first().waitFor();
    if (w === 1440) {
        assert((await rows.count()) === 3, "three versions");
        assert(
            (await p.getByTestId("dataset-status").allInnerTexts())
                .join("|")
                .toLowerCase() === "current|superseded|rights expired",
            "statuses",
        );
        const t = await rows.first().innerText();
        for (const s of [
            "3 consent revoked",
            "ar-MA",
            "train",
            "validation",
            "test",
            "Split leakage 0",
            "Basis",
        ])
            assert(t.includes(s), s);
        result.assertions.push(
            "supervisor sees version, permission, language, split, origin and exclusion reasons for three versions",
        );
        assert((await p.locator("audio,video").count()) === 0, "no media");
        assert(
            !/synthetic-0\d\d/.test(await p.locator("main").innerText()),
            "no sample ids",
        );
        assert(
            !p.calls.some((u) => /audio|training-records/.test(u)),
            "no audio or record request",
        );
        result.assertions.push(
            "no audio player, sample identifier, audio request or training-record request",
        );
    }
    await shot(p, `datasets-${w}`, w);
}
const a = await open("agent", 390, 844);
assert(
    (await a.getByText("Training dataset versions").count()) === 0,
    "agent sees none",
);
assert(
    !a.calls.some((u) => u.includes("dataset-versions")),
    "agent UI never asks",
);
const direct = await a.evaluate(
    async (t) =>
        Promise.all(
            ["dataset-versions", "training-records"].map((x) =>
                fetch(`/api/v1/${x}`, {
                    headers: { Authorization: `Bearer ${t}` },
                }).then((r) => r.status),
            ),
        ),
    fx.tokens.agent,
);
assert(direct.join() === "403,403", `agent API ${direct}`);
result.assertions.push("agents see no dataset table and the API answers 403");
await shot(a, "datasets-agent-390", 390);
assert(result.pageErrors.length === 0, "page errors");
assert(
    result.httpErrors.every((e) =>
        /^agent 403 .*(dataset-versions|training-records)$/.test(e),
    ),
    `unexpected HTTP errors: ${result.httpErrors}`,
);
await b.close();
await writeFile(
    `${out}/browser-results.json`,
    JSON.stringify(result, null, 2) + "\n",
);
console.log(JSON.stringify(result, null, 1));
