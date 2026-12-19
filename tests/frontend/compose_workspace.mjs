// STEP_41: the workspace served by the Compose stack itself (not a dev server). Checks that
// every request stays on the stack's own origin (no CDN), that no asset fails, and records
// screenshots and axe results. The token comes from PROJECT28_TOKEN (local_identity token).
import { createRequire } from "node:module";
import { readFile, writeFile } from "node:fs/promises";
const require = createRequire(new URL("../../apps/web/package.json", import.meta.url));
const { chromium } = require("playwright");
const axeSource = await readFile(require.resolve("axe-core/axe.min.js"), "utf8");
const origin = process.env.PROJECT28_ORIGIN ?? "http://127.0.0.1:18000";
const out = "docs/implementation/evidence/step41-20261219";
const result = { requests: 0, foreign: [], failed: [], axe: [], pages: [] };
const b = await chromium.launch({
    executablePath: "C:/Program Files/Google/Chrome/Application/chrome.exe",
});
for (const [width, height, name] of [
    [1280, 860, "compose-workspace-1280"],
    [390, 844, "compose-workspace-390"],
]) {
    const p = await (await b.newContext({ viewport: { width, height } })).newPage();
    p.on("request", (r) => {
        result.requests++;
        if (!r.url().startsWith(origin) && !r.url().startsWith("data:"))
            result.foreign.push(r.url());
    });
    p.on("response", (r) => {
        if (r.status() >= 400) result.failed.push(`${r.status()} ${r.url()}`);
    });
    await p.goto(`${origin}/workspace/#/calls`);
    await p.getByLabel("Workspace access token", { exact: true }).fill(process.env.PROJECT28_TOKEN);
    await p.getByRole("button", { name: "Connect securely", exact: true }).click();
    await p.getByRole("heading", { level: 1 }).first().waitFor({ timeout: 20000 });
    await p.waitForLoadState("networkidle");
    await p.evaluate(axeSource);
    const axe = await p.evaluate(() => axe.run(document));
    const overflow = await p.evaluate(() => document.documentElement.scrollWidth > innerWidth);
    result.axe.push({ name, violations: axe.violations.map((v) => v.id), overflow });
    result.pages.push({ name, h1: await p.getByRole("heading", { level: 1 }).first().innerText() });
    await p.screenshot({ path: `${out}/${name}.png`, fullPage: true });
}
await writeFile(`${out}/compose-browser.json`, JSON.stringify(result, null, 2));
console.log(JSON.stringify(result, null, 1));
await b.close();
if (result.foreign.length || result.failed.length || result.axe.some((a) => a.violations.length))
    process.exit(1);
