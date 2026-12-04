// STEP_30 real-browser check of evidence-grounded coaching (preview step 30 in the Linux
// runner; synthetic approved reviews only). Supervisor drafts, edits, approves; agents read.
import { createRequire } from "node:module";
import { readFile, mkdir, writeFile } from "node:fs/promises";
import { fileURLToPath } from "node:url";
import assert from "node:assert/strict";
const require = createRequire(new URL("../../apps/web/package.json", import.meta.url));
const { chromium } = require("playwright");
const AxeBuilder = require("@axe-core/playwright").default;
const root = fileURLToPath(new URL("../../", import.meta.url));
const out = root + "docs/implementation/evidence/step30-20261204/";
const fixture = JSON.parse(await readFile(root + ".local/step30-ui-context.json", "utf8"));
const origin = "http://127.0.0.1:8798";
await mkdir(out, { recursive: true });
const result = { fixture: "Synthetic preview tenant: agent with 6 approved reviews (4 low clarity, 5 strong professionalism), second agent with 2 approved reviews", assertions: [], screenshots: [], axe: [], pageErrors: [] };
const browser = await chromium.launch({ executablePath: "C:/Program Files/Google/Chrome/Application/chrome.exe", headless: true });
async function open(role) {
    const context = await browser.newContext({ viewport: { width: 1440, height: 1100 }, reducedMotion: "reduce", timezoneId: "Africa/Casablanca" });
    const page = await context.newPage();
    page.on("pageerror", (e) => result.pageErrors.push(`${role}: ${e.message}`));
    await page.goto(origin + "/workspace/#/coaching");
    await page.getByLabel("Workspace access token", { exact: true }).fill(fixture.tokens[role]);
    await page.getByRole("button", { name: "Connect securely", exact: true }).click();
    await page.getByRole("heading", { name: "Coaching", exact: true }).waitFor();
    return page;
}
async function api(path, role) {
    const response = await fetch(origin + "/api/v1" + path, { headers: { Authorization: `Bearer ${fixture.tokens[role]}` } });
    return { status: response.status, body: response.status === 200 ? await response.json() : null };
}
async function check(name, work) { await work(); result.assertions.push(name); }
async function capture(page, name, width = 1440) {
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
let page;
try {
    const agent = (await api("/me", "agent")).body;
    const empty = (await api("/me", "empty")).body;
    await check("supervisor drafts a plan whose every theme cites three or more reviewed calls", async () => {
        page = await open("supervisor");
        await page.getByRole("combobox", { name: /^Agent/ }).selectOption(agent.user_id);
        await page.getByRole("button", { name: "Draft coaching plan" }).click();
        await page.getByTestId("theme-card").first().waitFor({ timeout: 20000 });
        const cards = page.getByTestId("theme-card");
        assert.equal(await cards.count(), 2);
        for (let i = 0; i < 2; i++) {
            const card = cards.nth(i);
            assert.match(await card.innerText(), /Evidence: \d+ of 6 reviewed calls/);
            await card.getByText(/^Evidence:/).click();
            assert.ok((await card.getByRole("link").count()) >= 3);
        }
        assert.match(await page.getByTestId("plan-state").innerText(), /Draft/);
        assert.doesNotMatch(await page.locator("main").innerText(), /angry|frustrat|emotion detected/i);
        for (const width of [1440, 1024, 390]) await capture(page, `coaching-draft-${width}`, width);
    });
    await check("supervisor edits wording with an audited reason and approves", async () => {
        const card = page.getByTestId("theme-card").first();
        await card.getByRole("button", { name: "Edit wording" }).click();
        await card.getByLabel("Summary").fill("Close each call by summarising the agreed next steps.");
        await card.getByLabel(/Reason for the change/).fill("Clearer wording for the agent");
        await card.getByRole("button", { name: "Save edit" }).click();
        await page.getByText("Close each call by summarising the agreed next steps.").waitFor();
        await page.getByLabel(/Decision rationale/).fill("Checked every cited call and its review");
        await page.getByRole("button", { name: "Approve plan" }).click();
        await page.getByTestId("plan-state").filter({ hasText: "Approved" }).waitFor();
        await page.getByLabel("Update task").selectOption("in_progress");
        await page.getByTestId("task-status").filter({ hasText: "In progress" }).waitFor();
        await page.getByText("Audit trail").click();
        const trail = await page.locator(".history-panel").innerText();
        assert.match(trail, /generated/); assert.match(trail, /edited/); assert.match(trail, /approve/);
        await capture(page, "coaching-approved-audit");
    });
    await check("too little reviewed evidence produces an explicit abstention", async () => {
        await page.getByRole("combobox", { name: /^Agent/ }).selectOption(empty.user_id);
        await page.getByRole("button", { name: "Draft coaching plan" }).click();
        await page.getByTestId("abstain-reason").waitFor({ timeout: 20000 });
        assert.match(await page.getByTestId("abstain-reason").innerText(), /Fewer than 3/);
        await page.getByLabel(/Decision rationale/).fill("Nothing grounded to approve here");
        assert.equal(await page.getByRole("button", { name: "Approve plan" }).isDisabled(), true);
        await capture(page, "coaching-abstained");
    });
    await check("the agent reads only their own approved plan, without edit controls", async () => {
        const agentPage = await open("agent");
        await agentPage.getByText("Your approved plans").waitFor();
        assert.equal(await agentPage.getByRole("form", { name: "Generate a coaching plan" }).count(), 0);
        assert.equal(await agentPage.getByRole("button", { name: "Edit wording" }).count(), 0);
        assert.equal(await agentPage.getByText("Audit trail").count(), 0);
        assert.equal(await agentPage.getByTestId("theme-card").count(), 2);
        await capture(agentPage, "coaching-agent-1440");
        await capture(agentPage, "coaching-agent-390", 390);
        page = agentPage;
    });
    await check("another agent sees neither plan (no cross-agent leakage)", async () => {
        const other = await open("empty");
        await other.getByText("No approved coaching plan has been shared with you yet.").waitFor();
        const plans = (await api("/coaching/plans", "supervisor")).body.items;
        for (const plan of plans) assert.equal((await api(`/coaching/plans/${plan.id}`, "empty")).status, 404);
        assert.equal((await api("/coaching/plans", "empty")).body.items.length, 0);
    });
    assert.deepEqual(result.pageErrors, []);
    result.outcome = "passed";
} catch (error) {
    result.outcome = "failed";
    result.error = String(error?.stack ?? error);
    await page?.screenshot({ path: out + "failure-coaching.png", fullPage: true }).catch(() => {});
    process.exitCode = 1;
} finally {
    await writeFile(out + "browser-results.json", JSON.stringify(result, null, 2) + "\n");
    await browser.close();
    console.log(JSON.stringify({ outcome: result.outcome, assertions: result.assertions.length, screenshots: result.screenshots.length, error: result.error }, null, 2));
}
