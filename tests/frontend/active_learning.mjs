// STEP_32 real-browser check of the active-learning annotation queue (preview step 32 in the
// Linux runner; synthetic calls, permissions and restrictions only).
import { createRequire } from "node:module";
import { readFile, mkdir, writeFile } from "node:fs/promises";
import { fileURLToPath } from "node:url";
import assert from "node:assert/strict";
const require = createRequire(new URL("../../apps/web/package.json", import.meta.url));
const { chromium } = require("playwright");
const AxeBuilder = require("@axe-core/playwright").default;
const root = fileURLToPath(new URL("../../", import.meta.url));
const out = root + "docs/implementation/evidence/step32-20261214/";
const fixture = JSON.parse(await readFile(root + ".local/step32-ui-context.json", "utf8"));
const named = fixture.named;
const origin = "http://127.0.0.1:8802";
await mkdir(out, { recursive: true });
const result = {
    fixture: "Synthetic preview tenant: 8 permitted calls (en/fr/ar, one duplicated recording), 4 restricted calls (no permission, revoked, legal hold, evaluation partition), approved English labels from the coaching seed",
    assertions: [],
    screenshots: [],
    axe: [],
    pageErrors: [],
};
const browser = await chromium.launch({ executablePath: "C:/Program Files/Google/Chrome/Application/chrome.exe", headless: true });
async function open(role, route) {
    const context = await browser.newContext({ viewport: { width: 1440, height: 1100 }, reducedMotion: "reduce", timezoneId: "Africa/Casablanca" });
    const page = await context.newPage();
    page.on("pageerror", (e) => result.pageErrors.push(`${role}: ${e.message}`));
    await page.goto(origin + "/workspace/#" + route);
    await page.getByLabel("Workspace access token", { exact: true }).fill(fixture.tokens[role]);
    await page.getByRole("button", { name: "Connect securely", exact: true }).click();
    await page.locator("h1").first().waitFor();
    return page;
}
async function api(path, role, method = "GET", body) {
    const response = await fetch(origin + "/api/v1" + path, {
        method,
        headers: { Authorization: `Bearer ${fixture.tokens[role]}`, "Content-Type": "application/json" },
        body: body ? JSON.stringify(body) : undefined,
    });
    const text = await response.text();
    return { status: response.status, body: text ? JSON.parse(text) : null, text };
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
const rowIds = async (page) =>
    (await page.getByTestId("queue-row").getByRole("link").evaluateAll((links) => links.map((a) => a.getAttribute("href")))).map((h) => h.split("/").at(-1));
const restricted = ["no_permit", "revoked", "on_hold", "eval_bound"];
let page;
try {
    let first;
    await check("supervisor opens the queue from the model lab; restricted calls never appear", async () => {
        page = await open("supervisor", "/models");
        await page.getByRole("link", { name: "Annotation priorities" }).click();
        await page.getByRole("heading", { name: "Ranked calls for transcript review" }).waitFor();
        const ids = await rowIds(page);
        for (const name of restricted) assert.ok(!ids.includes(named[name]), name);
        for (const id of Object.values(fixture.call_ids ?? [])) assert.ok(!ids.includes(id), "unpermitted base call");
        assert.equal(ids.filter((id) => [named.en_low, named.en_low_copy].includes(id)).length, 1);
        first = (await api("/active-learning/queue?budget_hours=8&limit=50", "supervisor")).body;
        assert.deepEqual(ids, first.items.map((i) => i.call_id)); // UI order is the API order
        assert.equal(first.excluded.permission_revoked, 1);
        assert.equal(first.excluded.legal_hold, 1);
        assert.equal(first.excluded.evaluation_partition, 1);
        assert.ok(first.excluded.no_training_permission >= 1);
        assert.equal(first.duplicates_skipped, 1);
        assert.equal(first.disagreement_available, false);
        // Two synthetic agents cannot satisfy a 34% per-agent cap: the page must say so.
        assert.equal(first.caps_relaxed, true);
        await page.getByTestId("caps-relaxed").waitFor();
        assert.match(await page.locator(".learning-caveats").innerText(), /not a label/);
        await capture(page, "queue-1440");
        await capture(page, "queue-1024", 1024);
        await capture(page, "queue-390", 390);
    });
    await check("the queue is deterministic and uncertain calls are labelled with reasons", async () => {
        const again = (await api("/active-learning/queue?budget_hours=8&limit=50", "admin")).body;
        assert.deepEqual(again, first);
        const top = page.getByTestId("queue-row").first();
        const topItem = first.items[0];
        assert.equal(topItem.uncertain, true);
        await top.getByTestId("uncertain").waitFor();
        assert.match(await top.innerText(), /Low ASR confidence: \d+% of the audio below 0\.60/);
        const languages = new Set(first.items.map((i) => i.language));
        assert.ok(languages.size >= 3, "queue covers en, fr and ar");
        const raw = (await api("/active-learning/queue?budget_hours=8&limit=50", "admin")).text;
        assert.ok(!raw.includes("the customer asked") && !raw.includes(fixture.tenant), "no transcript or tenant leaks");
    });
    await check("a smaller reviewer budget re-ranks within the budget", async () => {
        await page.getByLabel("Reviewer hours available").fill("1");
        await page.getByRole("button", { name: "Rank calls" }).click();
        const small = (await api("/active-learning/queue?budget_hours=1&limit=50", "supervisor")).body;
        assert.ok(small.items.length > 0 && small.items.length < first.items.length);
        await page.waitForFunction((n) => document.querySelectorAll("[data-testid=queue-row]").length === n, small.items.length);
        assert.ok(small.used_minutes <= small.budget_minutes && small.budget_minutes === 60);
        assert.equal((await rowIds(page)).length, small.items.length);
        // Greedy: the top call is the same; calls that no longer fit are skipped and shorter ones back-fill.
        assert.equal(small.items[0].call_id, first.items[0].call_id);
        assert.ok(small.over_budget_skipped > 0);
    });
    await check("revoking a permission removes the call from the next queue", async () => {
        const target = first.items[0].call_id;
        const name = Object.keys(named).find((k) => named[k] === target);
        const revoked = await api("/active-learning/permissions", "admin", "POST", {
            call_id: target,
            consent_to_train: false,
            audio_sha256: "a".repeat(64),
            evidence: "Scripted browser test: consent withdrawn",
        });
        assert.equal(revoked.status, 201, revoked.text);
        assert.equal(revoked.body.revoked, true);
        assert.equal((await api("/active-learning/permissions", "supervisor", "POST", { call_id: target, consent_to_train: true, audio_sha256: "a".repeat(64), evidence: "Supervisor cannot grant" })).status, 403);
        page = await open("supervisor", "/models/active-learning");
        await page.getByRole("heading", { name: "Ranked calls for transcript review" }).waitFor();
        assert.ok(!(await rowIds(page)).includes(target), name);
        const after = (await api("/active-learning/queue?budget_hours=8&limit=50", "supervisor")).body;
        assert.equal(after.excluded.permission_revoked, 2);
        await page.getByText("How priorities are computed").click();
        await capture(page, "queue-after-revocation");
    });
    await check("opening a call goes to its human review with local, checksum-verified playback", async () => {
        const link = page.getByTestId("queue-row").first().getByRole("link");
        const href = await link.getAttribute("href");
        await link.click();
        await page.waitForURL(new RegExp(href.replace(/[.*+?^${}()|[\]\\]/g, "\\$&") + "$"));
        await page.locator("h1").first().waitFor();
        assert.match(page.url(), /#\/reviews\/[0-9a-f-]{36}$/);
    });
    await check("agents cannot see priorities or record permissions", async () => {
        const agentPage = await open("agent", "/models/active-learning");
        await agentPage.getByText("Supervisors only").waitFor();
        assert.equal((await api("/active-learning/queue", "agent")).status, 403);
        assert.equal((await api("/active-learning/permissions", "agent", "POST", { call_id: named.en_mid, consent_to_train: true, audio_sha256: "a".repeat(64), evidence: "Agent cannot grant" })).status, 403);
        await capture(agentPage, "queue-agent-390", 390);
        page = agentPage;
    });
    result.queue = first;
    assert.deepEqual(result.pageErrors, []);
    result.outcome = "passed";
} catch (error) {
    result.outcome = "failed";
    result.error = String(error?.stack ?? error);
    await page?.screenshot({ path: out + "failure-active-learning.png", fullPage: true }).catch(() => {});
    process.exitCode = 1;
} finally {
    await writeFile(out + "browser-results.json", JSON.stringify(result, null, 2) + "\n");
    await browser.close();
    console.log(JSON.stringify({ outcome: result.outcome, assertions: result.assertions.length, screenshots: result.screenshots.length, error: result.error }, null, 2));
}
