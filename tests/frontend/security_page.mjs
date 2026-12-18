// STEP_38 real-browser check of the Access and privacy page and protected-call behaviour.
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
const fx = JSON.parse(await readFile(".local/step38-ui-context.json", "utf8"));
const out = "docs/implementation/evidence/step38-20261218";
const assert = (c, m) => {
    if (!c) throw new Error("FAILED: " + m);
};
const result = { checks: [], screenshots: [], axe: [], pageErrors: [] };
const b = await chromium.launch({
    executablePath: "C:/Program Files/Google/Chrome/Application/chrome.exe",
});
async function open(role, width, height, hash = "#/settings") {
    const p = await (
        await b.newContext({ viewport: { width, height } })
    ).newPage();
    p.on("pageerror", (e) => result.pageErrors.push(String(e)));
    await p.goto(`http://127.0.0.1:8810/workspace/${hash}`);
    await p
        .getByLabel("Workspace access token", { exact: true })
        .fill(fx.tokens[role]);
    await p
        .getByRole("button", { name: "Connect securely", exact: true })
        .click();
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
    result.axe.push({ name, violations: axe.violations.map((v) => v.id) });
    assert(!overflow, `${name} overflows`);
    assert(
        axe.violations.length === 0,
        `${name} axe ${axe.violations.map((v) => v.id)}`,
    );
}
for (const [role, label, width, height] of [
    ["admin", "Administrator", 1440, 900],
    ["supervisor", "Supervisor", 1024, 768],
    ["agent", "Agent", 390, 844],
]) {
    const p = await open(role, width, height);
    await p.getByRole("heading", { name: "Access and privacy" }).waitFor();
    await p.waitForLoadState("networkidle");
    assert(
        (await p.getByTestId("my-role").innerText()).trim() === label,
        `${role} role`,
    );
    if (width > 760)
        assert(
            await p
                .getByRole("columnheader", { name: `${label} (you)` })
                .isVisible(),
            `${role} column`,
        );
    assert(
        (await p.getByTestId("backup-key").innerText()).includes(
            "No key configured",
        ),
        "backup key",
    );
    await shot(p, `security-${role}-${width}`, width);
    if (role === "agent") {
        // Secure default: disconnecting forgets the token, and the next page asks again.
        await p.getByRole("button", { name: "Disconnect now" }).click();
        await p.getByLabel("Workspace access token", { exact: true }).waitFor();
        await p.goto("http://127.0.0.1:8810/workspace/#/settings");
        await p.getByLabel("Workspace access token", { exact: true }).waitFor();
        result.checks.push(
            "disconnect forgets the token; protected pages ask to connect again",
        );
    }
}
// Protected call: an agent cannot open a call that is not theirs.
const p = await open(
    "agent",
    1440,
    900,
    "#/calls/11111111-2222-4333-8444-555555555555",
);
await p
    .getByRole("alert")
    .filter({ hasText: /unavailable/i })
    .waitFor({ timeout: 30000 });
await shot(p, "protected-call-agent-1440", 1440);
result.checks.push(
    "an agent opening a call that is not theirs sees 'unavailable', not the call",
);
// The token never appears in the address bar or in storage.
const leaks = await p.evaluate(
    (t) => [
        location.href.includes(t),
        JSON.stringify(localStorage).includes(t),
        JSON.stringify(sessionStorage).includes(t),
    ],
    fx.tokens.agent,
);
assert(
    leaks.every((x) => !x),
    `token stored ${leaks}`,
);
result.checks.push(
    "token absent from the URL, localStorage and sessionStorage",
);
assert(result.pageErrors.length === 0, `page errors ${result.pageErrors}`);
await b.close();
await writeFile(
    `${out}/browser-results.json`,
    JSON.stringify(result, null, 2) + "\n",
);
console.log(JSON.stringify(result.checks), JSON.stringify(result.axe));
