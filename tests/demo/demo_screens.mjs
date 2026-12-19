// STEP_44: screenshots of the demo workspace after scenarios A and B, with axe and a
// computed-colour check, across dashboard, call detail, coaching, knowledge, datasets and model lab.
//   node tests/demo/demo_screens.mjs   (preview step 44 on 127.0.0.1:8814)
import { createRequire } from "node:module";
import { readFile, writeFile } from "node:fs/promises";
import { fileURLToPath } from "node:url";
const require = createRequire(new URL("../../apps/web/package.json", import.meta.url));
const { chromium } = require("playwright");
const AxeBuilder = require("@axe-core/playwright").default;
const root = fileURLToPath(new URL("../../", import.meta.url));
const out = root + "docs/demo/evidence/";
const fx = JSON.parse(await readFile(root + ".local/step44-ui-context.json", "utf8"));
const b = JSON.parse(await readFile(out + "scenario-b.json", "utf8"));
const base = "http://127.0.0.1:8814/workspace/";
const browser = await chromium.launch({ executablePath: "C:/Program Files/Google/Chrome/Application/chrome.exe" });
const result = { screens: [], failures: [] };
const shots = [
    ["admin", "#/overview", "demo-overview-1440", 1440],
    ["supervisor", `#/calls/${b.reviews[0].call_id}`, "demo-call-detail-1440", 1440],
    ["supervisor", "#/coaching", "demo-coaching-1440", 1440],
    ["agent", "#/knowledge", "demo-knowledge-1440", 1440],
    ["admin", "#/models", "demo-model-lab-1440", 1440],
    ["admin", "#/models", "demo-model-lab-390", 390],
];
for (const [role, hash, name, width] of shots) {
    const page = await (await browser.newContext({ viewport: { width, height: width === 390 ? 844 : 1000 } })).newPage();
    await page.goto(base + "#/overview");
    await page.getByLabel("Workspace access token", { exact: true }).fill(fx.tokens[role]);
    await page.getByRole("button", { name: "Connect securely", exact: true }).click();
    await page.getByRole("heading", { level: 1 }).first().waitFor();
    await page.evaluate((h) => (location.hash = h), hash);
    await page.waitForLoadState("networkidle");
    await page.waitForTimeout(900);
    await page.screenshot({ path: out + name + ".png", fullPage: true });
    const audit = await new AxeBuilder({ page }).withTags(["wcag2a", "wcag2aa", "wcag21aa"]).analyze();
    const text = await page.locator("main").innerText();
    const blueOrPink = await page.evaluate(() => {
        let n = 0;
        for (const el of document.querySelectorAll("body *")) {
            for (const v of [getComputedStyle(el).color, getComputedStyle(el).backgroundColor]) {
                const m = v.match(/rgba?\(([\d.]+), ([\d.]+), ([\d.]+)(?:, ([\d.]+))?/);
                if (!m || (m[4] !== undefined && Number(m[4]) < 0.15)) continue;
                const [r, g, bl] = [m[1], m[2], m[3]].map(Number);
                const max = Math.max(r, g, bl), min = Math.min(r, g, bl);
                if (max - min < 60) continue;
                const h = max === r ? ((g - bl) / (max - min)) * 60 : max === g ? (2 + (bl - r) / (max - min)) * 60 : (4 + (r - g) / (max - min)) * 60;
                const hue = (h + 360) % 360;
                if ((hue >= 190 && hue <= 255) || (hue >= 300 && hue <= 345)) n++;
            }
        }
        return n;
    });
    const overflow = await page.evaluate(() => document.documentElement.scrollWidth > innerWidth);
    const entry = { name, role, hash, width, axe: audit.violations.map((v) => v.id), blueOrPink, overflow, rejectedShown: /rejected/i.test(text), h1: await page.getByRole("heading", { level: 1 }).first().innerText() };
    result.screens.push(entry);
    if (entry.axe.length || blueOrPink || overflow) result.failures.push(name);
    await page.context().close();
}
const lab = result.screens.find((s) => s.name === "demo-model-lab-1440");
if (!lab.rejectedShown) result.failures.push("model lab does not show the rejected candidate");
await browser.close();
await writeFile(out + "demo-screens.json", JSON.stringify(result, null, 2) + "\n");
console.log(JSON.stringify(result, null, 1));
process.exit(result.failures.length ? 1 : 0);
