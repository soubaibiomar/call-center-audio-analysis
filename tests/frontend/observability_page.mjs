// STEP_39 real-browser check of the operations monitoring panel on System health.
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
const fx = JSON.parse(await readFile(".local/step39-ui-context.json", "utf8"));
const out = "docs/implementation/evidence/step39-20261218";
const base = "http://127.0.0.1:8811/workspace/";
const assert = (c, m) => {
    if (!c) throw new Error("FAILED: " + m);
};
const result = { checks: [], screenshots: [], axe: [], pageErrors: [] };
const b = await chromium.launch({
    executablePath: "C:/Program Files/Google/Chrome/Application/chrome.exe",
});
async function open(role, width, height) {
    const p = await (
        await b.newContext({ viewport: { width, height } })
    ).newPage();
    p.on("pageerror", (e) => result.pageErrors.push(String(e)));
    await p.goto(`${base}#/settings`);
    await p
        .getByLabel("Workspace access token", { exact: true })
        .fill(fx.tokens[role]);
    await p
        .getByRole("button", { name: "Connect securely", exact: true })
        .click();
    await p.getByRole("heading", { name: "Access and privacy" }).waitFor();
    await p.evaluate(() => (location.hash = "#/health"));
    await p.getByRole("heading", { name: "A clear view of your workspace." }).waitFor();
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
for (const [role, width, height] of [
    ["admin", 1440, 900],
    ["supervisor", 1024, 768],
]) {
    const p = await open(role, width, height);
    await p.getByRole("heading", { name: "What this service measured" }).waitFor();
    await p.waitForLoadState("networkidle");
    const traces = await p.getByTestId("obs-traces").locator(":scope > li").count();
    assert(traces >= 5, `${role} traces ${traces}`);
    const text = await p.locator(".obs-panel").innerText();
    assert(text.includes("Transcription") && text.includes("Analysis graph"), "stages");
    assert(text.includes("Drift indicators (not proof of error)"), "indicator label");
    result.checks.push(`${role}: ${traces} traces shown, stage table and alarms present`);
    if (role === "admin") result.panelText = text;
    await shot(p, `monitor-${role}-${width}`, width);
}
const agent = await open("agent", 390, 844);
await agent.waitForLoadState("networkidle");
assert(
    (await agent.getByRole("heading", { name: "What this service measured" }).count()) === 0,
    "agent must not see monitoring",
);
await shot(agent, "health-agent-390", 390);
result.checks.push("agent: no monitoring panel (supervisor and admin only)");
await writeFile(`${out}/browser-results.json`, JSON.stringify(result, null, 2));
console.log(JSON.stringify(result.checks), JSON.stringify(result.axe));
await b.close();
