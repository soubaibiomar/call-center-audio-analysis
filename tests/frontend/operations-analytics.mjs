// STEP_29 real-browser check of the operations analytics page against the preview API
// (scripts/preview_workspace.py step 29, run in the Linux test runner; synthetic data only).
import { createRequire } from "node:module";
import { readFile, mkdir, writeFile } from "node:fs/promises";
import { fileURLToPath } from "node:url";
import assert from "node:assert/strict";
const require = createRequire(new URL("../../apps/web/package.json", import.meta.url));
const { chromium } = require("playwright");
const AxeBuilder = require("@axe-core/playwright").default;
const root = fileURLToPath(new URL("../../", import.meta.url));
const out = root + "docs/implementation/evidence/step29-20261204/";
const fixture = JSON.parse(await readFile(root + ".local/step29-ui-context.json", "utf8"));
const origin = "http://127.0.0.1:8796";
await mkdir(out, { recursive: true });
const result = { fixture: "Synthetic preview tenant: 42 seeded calls over 21 days, teams North/South, two model versions, approved reviews with verified outcomes", assertions: [], screenshots: [], axe: [], pageErrors: [] };
const browser = await chromium.launch({ executablePath: "C:/Program Files/Google/Chrome/Application/chrome.exe", headless: true });
const context = await browser.newContext({ viewport: { width: 1440, height: 1100 }, reducedMotion: "reduce", timezoneId: "Africa/Casablanca" });
let page = await context.newPage();
page.on("pageerror", (e) => result.pageErrors.push(e.message));
async function api(path, role) {
    const response = await fetch(origin + "/api/v1" + path, { headers: { Authorization: `Bearer ${fixture.tokens[role]}` } });
    assert.equal(response.status, 200, path);
    return response.json();
}
async function connect(role) {
    await page.goto(origin + "/workspace/#/analytics");
    await page.getByLabel("Workspace access token", { exact: true }).fill(fixture.tokens[role]);
    await page.getByRole("button", { name: "Connect securely", exact: true }).click();
    await page.getByRole("heading", { name: "Operations analytics", exact: true }).waitFor();
    await page.getByTestId("reconciliation").waitFor();
}
async function check(name, work) { await work(); result.assertions.push(name); }
async function capture(name, width = 1440) {
    await page.setViewportSize({ width, height: width === 390 ? 844 : 1100 });
    await page.waitForTimeout(300);
    await page.screenshot({ path: out + name + ".png", fullPage: true });
    assert.equal(await page.evaluate(() => document.documentElement.scrollWidth > innerWidth), false, name + " overflows");
    result.screenshots.push({ name, width, horizontalOverflow: false });
    const audit = await new AxeBuilder({ page }).withTags(["wcag2a", "wcag2aa", "wcag21aa"]).analyze();
    result.axe.push({ name, violations: audit.violations.map((v) => ({ id: v.id, targets: v.nodes.map((n) => n.target) })) });
    assert.equal(audit.violations.length, 0, JSON.stringify(result.axe.at(-1)));
    await page.setViewportSize({ width: 1440, height: 1100 });
}
const card = (label) => page.getByRole("region", { name: label, exact: true });
try {
    const today = new Date();
    const end = today.toISOString().slice(0, 10);
    const start = new Date(today.getTime() - 29 * 86400000).toISOString().slice(0, 10);
    const summary = await api(`/analytics/summary?date_from=${start}&date_to=${end}`, "supervisor");
    const metric = Object.fromEntries(summary.metrics.map((m) => [m.id, m]));
    result.apiSummary = { calls: summary.reconciliation.calls_total, by_status: summary.reconciliation.by_status, review: metric.human_review_coverage, verified: metric.verified_resolution_rate };
    await check("supervisor KPIs show the API's exact numerators and denominators", async () => {
        await connect("supervisor");
        const review = metric.human_review_coverage;
        const text = await card("Human review coverage").innerText();
        assert.match(text, new RegExp(`${review.numerator} of ${review.denominator}`));
        assert.match(text, /Human-verified/);
        assert.match(await card("AI-estimated resolution").innerText(), /AI estimate/);
        assert.match(await page.getByTestId("reconciliation").innerText(), new RegExp(`${summary.reconciliation.calls_total} calls.*totals reconcile`));
        for (const width of [1440, 1024, 390]) await capture(`analytics-supervisor-${width}`, width);
    });
    await check("drill-down count equals the metric numerator", async () => {
        await card("Human review coverage").getByRole("button", { name: "View calls" }).click();
        await page.getByTestId("drill-total").filter({ hasText: new RegExp(`^${metric.human_review_coverage.numerator} call\\(s\\)`) }).waitFor();
        await capture("analytics-drilldown-reviewed");
    });
    await check("team breakdown drills into that team's calls", async () => {
        const north = summary.by_team.find((row) => row.key === "North");
        assert.ok(north && north.calls > 0);
        await page.getByRole("button", { name: "North", exact: true }).click();
        await page.getByTestId("drill-total").filter({ hasText: new RegExp(`^${north.calls} call\\(s\\)`) }).waitFor();
    });
    await check("a team filter recomputes every figure for that population", async () => {
        const north = summary.by_team.find((row) => row.key === "North");
        await page.getByRole("combobox", { name: /^Team/ }).selectOption("North");
        await page.getByRole("button", { name: "Apply filters" }).click();
        await page.getByTestId("reconciliation").filter({ hasText: new RegExp(`· ${north.calls} calls`) }).waitFor();
        await page.getByText("View trend data table").click();
        await capture("analytics-team-north-trend-table");
    });
    await check("agents see only their own calls and no team or agent comparison", async () => {
        const own = await api(`/analytics/summary?date_from=${start}&date_to=${end}`, "agent");
        const agentContext = await browser.newContext({ viewport: { width: 1440, height: 1100 }, reducedMotion: "reduce", timezoneId: "Africa/Casablanca" });
        page = await agentContext.newPage();
        page.on("pageerror", (e) => result.pageErrors.push(e.message));
        await connect("agent");
        assert.equal(await page.getByRole("combobox", { name: /^Team/ }).count(), 0);
        assert.equal(await page.getByRole("button", { name: "Agent", exact: true }).count(), 0);
        assert.match(await page.getByTestId("reconciliation").innerText(), new RegExp(`your own calls · ${own.reconciliation.calls_total} calls`));
        await capture("analytics-agent-1440");
        await capture("analytics-agent-390", 390);
    });
    assert.deepEqual(result.pageErrors, []);
    result.outcome = "passed";
} catch (error) {
    result.outcome = "failed";
    result.error = String(error?.stack ?? error);
    await page.screenshot({ path: out + "failure-analytics.png", fullPage: true }).catch(() => {});
    process.exitCode = 1;
} finally {
    await writeFile(out + "browser-results.json", JSON.stringify(result, null, 2) + "\n");
    await browser.close();
    console.log(JSON.stringify({ outcome: result.outcome, assertions: result.assertions.length, screenshots: result.screenshots.length, error: result.error }, null, 2));
}
