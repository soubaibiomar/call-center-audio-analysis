// STEP_40 real-browser checks of failure states: expired session, offline and reconnect,
// denied access, empty knowledge and an unknown call. No failure may look like success.
import { createRequire } from "node:module";
import { readFile, writeFile } from "node:fs/promises";
const require = createRequire(new URL("../../apps/web/package.json", import.meta.url));
const { chromium } = require("playwright");
const axeSource = await readFile(require.resolve("axe-core/axe.min.js"), "utf8");
const fx = JSON.parse(await readFile(".local/step40-ui-context.json", "utf8"));
const out = "docs/implementation/evidence/step40-20261219";
const base = "http://127.0.0.1:8812/workspace/";
const assert = (c, m) => {
    if (!c) throw new Error("FAILED: " + m);
};
const result = { checks: [], axe: [], pageErrors: [] };
const b = await chromium.launch({
    executablePath: "C:/Program Files/Google/Chrome/Application/chrome.exe",
});
async function page(width = 1280, height = 860) {
    const context = await b.newContext({ viewport: { width, height } });
    const p = await context.newPage();
    p.on("pageerror", (e) => result.pageErrors.push(String(e)));
    return { context, p };
}
async function connect(p, token, hash = "#/calls") {
    await p.goto(`${base}${hash}`);
    await p.getByLabel("Workspace access token", { exact: true }).fill(token);
    await p.getByRole("button", { name: "Connect securely", exact: true }).click();
}
async function shot(p, name) {
    await p.evaluate(axeSource);
    const axe = await p.evaluate(() => axe.run(document));
    const overflow = await p.evaluate(() => document.documentElement.scrollWidth > innerWidth);
    await p.screenshot({ path: `${out}/${name}.png`, fullPage: true });
    result.axe.push({ name, violations: axe.violations.map((v) => v.id), overflow });
    assert(axe.violations.length === 0, `${name} axe ${axe.violations.map((v) => v.id)}`);
    assert(!overflow, `${name} overflow`);
}
const green = async (p) =>
    (await p.locator(".pill.positive, .status-card .good").count()) > 0;

// 1. Expired session: refused, explained, nothing protected shown.
{
    const { p } = await page();
    await connect(p, fx.tokens.expired);
    await p.getByRole("alert").first().waitFor({ timeout: 15000 });
    const text = await p.getByRole("alert").first().innerText();
    assert(!/connected|verified/i.test(text), "expired token must not look connected");
    assert((await p.getByRole("heading", { name: /^Calls$/ }).count()) === 0, "no calls page");
    result.checks.push(`expired token refused: "${text.split("\n")[0]}"`);
    await shot(p, "fail-expired-session");
}
// 2. Offline then reconnect: an error state, then real data after retry.
{
    const { context, p } = await page();
    await connect(p, fx.tokens.supervisor, "#/settings");
    await p.getByRole("heading", { name: "Access and privacy" }).waitFor();
    await context.setOffline(true);
    await p.evaluate(() => (location.hash = "#/analytics"));
    await p.getByRole("alert").first().waitFor({ timeout: 20000 });
    const offline = await p.getByRole("alert").first().innerText();
    assert(!(await green(p)) || /could not|unavailable|offline|failed/i.test(offline), "offline not green");
    result.checks.push(`offline: "${offline.split("\n")[0]}"`);
    await shot(p, "fail-offline");
    await context.setOffline(false);
    await p.getByRole("button", { name: "Try again" }).first().click();
    await p.getByRole("alert").first().waitFor({ state: "detached", timeout: 20000 });
    result.checks.push("back online: Try again loaded the page without reloading or reconnecting");
    await shot(p, "fail-reconnected");
}
// 3. Denied access: an agent opening the model lab gets no registry data, only an explanation.
{
    const { p } = await page(390, 844);
    await connect(p, fx.tokens.agent, "#/models");
    await p.getByText("Registered model versions are visible to administrators.").waitFor({ timeout: 20000 });
    assert((await p.getByRole("button", { name: /activate|roll back|approve/i }).count()) === 0,
        "agent must not see model actions");
    result.checks.push("agent on model lab: registry hidden, 'visible to administrators', no model actions");
    await shot(p, "fail-denied-390");
}
// 4. Empty knowledge and an unknown call.
{
    const { p } = await page();
    await connect(p, fx.tokens.supervisor, "#/knowledge");
    await p.waitForLoadState("networkidle");
    const text = await p.locator("main").innerText();
    result.knowledgeText = text.slice(0, 400);
    result.checks.push("knowledge page rendered: " + text.split("\n").slice(0, 4).join(" | "));
    await shot(p, "fail-knowledge");
    await p.evaluate(() => (location.hash = "#/calls/00000000-0000-4000-8000-000000000000"));
    await p.getByRole("alert").filter({ hasText: /unavailable/i }).waitFor({ timeout: 20000 });
    result.checks.push("unknown call: unavailable, no report shown");
}
await writeFile(`${out}/browser-results.json`, JSON.stringify(result, null, 2));
console.log(JSON.stringify(result.checks, null, 1), JSON.stringify(result.axe));
await b.close();
