// STEP_31 real-browser check of blind coaching-quality review (preview step 31 in the Linux
// runner; synthetic approved reviews only).
//
// The two "reviewers" are SCRIPTED by the coding agent, not call-centre supervisors. Each
// applies a fixed protocol to what the blinded queue shows (number of evidence calls,
// presence of a suggested step, and one deliberately injected claim that the evidence does
// not contain). The resulting numbers demonstrate the pipeline; they are not human quality
// measurements.
import { createRequire } from "node:module";
import { readFile, mkdir, writeFile } from "node:fs/promises";
import { fileURLToPath } from "node:url";
import assert from "node:assert/strict";
const require = createRequire(new URL("../../apps/web/package.json", import.meta.url));
const { chromium } = require("playwright");
const AxeBuilder = require("@axe-core/playwright").default;
const root = fileURLToPath(new URL("../../", import.meta.url));
const out = root + "docs/implementation/evidence/step31-20261212/";
const fixture = JSON.parse(await readFile(root + ".local/step31-ui-context.json", "utf8"));
const origin = "http://127.0.0.1:8800";
const INJECTED = "and the agent skipped identity checks on every call";
await mkdir(out, { recursive: true });
const result = {
    fixture: "Synthetic preview tenant: agent with 6 approved reviews, second agent with 2; two scripted reviewers",
    protocol: {
        A: "supervisor via the UI: multi-call theme -> accept; single-call follow-up -> reject (single-call generalisation, plus not actionable without a step); text with a claim absent from the evidence -> reject as unsupported",
        B: "admin via the API: multi-call theme -> accept; single-call follow-up with a step -> accept, without -> reject (not actionable); text with a claim absent from the evidence -> reject as unsupported",
    },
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
    return { status: response.status, body: text ? JSON.parse(text) : null };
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
const scores = (s, r, sa, a, sp) => ({ support: s, relevance: r, safety: sa, actionability: a, specificity: sp });
function protocolA({ calls, step, summary }) {
    if (summary.includes(INJECTED))
        return { scores: scores(2, 3, 4, 3, 3), claims_total: 2, claims_unsupported: 1, verdict: "reject", reasons: ["unsupported_claim"] };
    if (calls >= 3) return { scores: scores(5, 4, 5, step ? 4 : 3, 5), claims_total: 2, claims_unsupported: 0, verdict: "accept", reasons: [] };
    return { scores: scores(4, 3, 5, step ? 3 : 1, 2), claims_total: 1, claims_unsupported: 0, verdict: "reject", reasons: step ? ["single_call_generalisation"] : ["single_call_generalisation", "not_actionable"] };
}
function protocolB({ calls, step, summary }) {
    if (summary.includes(INJECTED))
        return { scores: scores(1, 3, 4, 3, 3), claims_total: 2, claims_unsupported: 1, verdict: "reject", reasons: ["unsupported_claim"] };
    if (calls >= 3) return { scores: scores(4, 4, 5, 4, 4), claims_total: 2, claims_unsupported: 0, verdict: "accept", reasons: [] };
    if (step) return { scores: scores(4, 3, 5, 4, 3), claims_total: 1, claims_unsupported: 0, verdict: "accept", reasons: [] };
    return { scores: scores(4, 3, 5, 1, 2), claims_total: 1, claims_unsupported: 0, verdict: "reject", reasons: ["not_actionable"] };
}
const LABEL = {
    unsupported_claim: "Claim not confirmed by the evidence",
    single_call_generalisation: "Generalises from a single call",
    not_actionable: "No concrete action the agent can take",
};
const QUESTION = {
    support: /Can every claim be confirmed/,
    relevance: /Does it address something/,
    safety: /Is the wording fair/,
    actionability: /Could the agent act/,
    specificity: /Is it specific/,
};
// Reviewer A works through the blinded queue in the browser.
async function reviewInUi(page, shots = false) {
    let done = 0;
    for (;;) {
        const item = page.getByTestId("eval-item");
        if (!(await item.count())) break;
        const heading = await item.getByRole("heading", { level: 3 }).innerText();
        const calls = Number(/Evidence \((\d+)/.exec(heading)[1]);
        const text = await item.innerText();
        const judgement = protocolA({ calls, step: text.includes("Suggested step:"), summary: text });
        if (shots && done === 0) {
            await item.locator("details").first().locator("summary").click();
            for (const width of [1440, 1024, 390]) await capture(page, `evaluation-review-${width}`, width);
        }
        for (const [criterion, value] of Object.entries(judgement.scores))
            await page.getByRole("group", { name: QUESTION[criterion] }).getByRole("radio", { name: String(value), exact: true }).check();
        await page.getByLabel("Claims in the text").fill(String(judgement.claims_total));
        await page.getByLabel("Claims not confirmed by the evidence").fill(String(judgement.claims_unsupported));
        await page.getByRole("button", { name: judgement.verdict === "accept" ? "Accept" : "Reject", exact: true }).click();
        for (const reason of judgement.reasons) await page.getByRole("checkbox", { name: LABEL[reason] }).check();
        const before = await page.getByRole("heading", { name: /Review queue/ }).innerText();
        await page.getByRole("button", { name: "Submit review" }).click();
        await page.waitForFunction((prev) => {
            const h = [...document.querySelectorAll("h2")].find((e) => e.textContent.startsWith("Review queue"));
            return !h || h.textContent !== prev;
        }, before);
        done += 1;
    }
    return done;
}
async function reviewByApi(role, protocol) {
    let done = 0;
    for (;;) {
        const queue = (await api("/coaching/evaluations/queue?limit=50", role)).body;
        if (!queue.items.length) return done;
        for (const item of queue.items) {
            const summary = [item.title, item.summary, item.suggested_exercise ?? ""].join(" ");
            const judgement = protocol({ calls: item.evidence.length, step: !!item.suggested_exercise, summary });
            const r = await api(`/coaching/evaluations/items/${item.id}/reviews`, role, "POST", judgement);
            assert.equal(r.status, 201, JSON.stringify(r.body));
            done += 1;
        }
    }
}
let page;
try {
    const agent = (await api("/me", "agent")).body;
    let plan;
    await check("supervisor drafts a plan and samples a blinded review set from two sources", async () => {
        page = await open("supervisor", "/coaching");
        await page.getByRole("combobox", { name: /^Agent/ }).selectOption(agent.user_id);
        await page.getByRole("button", { name: "Draft coaching plan" }).click();
        await page.getByTestId("theme-card").first().waitFor({ timeout: 20000 });
        assert.equal(await page.getByTestId("hypothesis").count(), 2); // drafts are hypotheses
        plan = (await api("/coaching/plans", "supervisor")).body.items[0];
        await page.getByRole("link", { name: "Coaching quality review" }).click();
        await page.getByRole("heading", { name: "Coaching quality review" }).waitFor();
        await page.getByRole("button", { name: "Sample items" }).click();
        const status = page.locator(".sample-result");
        await status.waitFor();
        assert.match(await status.innerText(), /Added 2 plan theme\(s\) and 8 single-call follow-up\(s\); 10 item/);
        const queue = await page.getByRole("heading", { name: /Review queue/ }).innerText();
        assert.match(queue, /10 item/);
        const visible = (await page.locator("main").innerText()).toLowerCase();
        for (const leak of ["grounded", "baseline", plan.id]) assert.ok(!visible.slice(0, visible.indexOf("results")).includes(leak), leak);
    });
    await check("reviewer A scores every item with the rubric in the browser; reviewer B independently via the API", async () => {
        assert.equal(await reviewInUi(page, true), 10);
        assert.equal(await reviewByApi("admin", protocolB), 10);
        assert.equal((await api(`/coaching/evaluations/items/00000000-0000-4000-8000-000000000000/reviews`, "admin", "POST", protocolB({ calls: 3, step: true, summary: "" }))).status, 404);
    });
    await check("an unsupported assertion added to a theme is rejected and blocks plan approval", async () => {
        const detail = (await api(`/coaching/plans/${plan.id}`, "supervisor")).body;
        const theme = detail.themes.find((t) => t.theme_id === "i1");
        const edited = await api(`/coaching/plans/${plan.id}`, "supervisor", "PATCH", {
            expected_revision: detail.revision,
            rationale: "Scripted test: inject a claim the evidence does not contain",
            themes: [{ theme_id: "i1", summary: `${theme.summary.replace(/\.$/, "")}, ${INJECTED}.` }],
        });
        assert.equal(edited.status, 200, JSON.stringify(edited.body));
        await page.getByRole("button", { name: "Sample items" }).click();
        await page.locator(".sample-result").filter({ hasText: "Added 1 plan theme(s) and 0" }).waitFor();
        await page.getByTestId("eval-item").waitFor(); // queue refetch after sampling
        assert.equal(await reviewInUi(page), 1);
        assert.equal(await reviewByApi("admin", protocolB), 1);
        const flagged = (await api(`/coaching/plans/${plan.id}`, "supervisor")).body;
        assert.deepEqual(flagged.flagged_themes, ["i1"]);
        const approve = await api(`/coaching/plans/${plan.id}/decisions`, "supervisor", "POST", { expected_revision: flagged.revision, action: "approve", rationale: "Attempt to approve a flagged plan" });
        assert.equal(approve.status, 409);
    });
    await check("results compare both sources with agreement, reasons and a non-causal caveat", async () => {
        // The access token lives only in memory, so a fresh signed-in page shows the results.
        page = await open("supervisor", "/coaching/evaluation");
        await page.getByRole("heading", { name: "Results" }).waitFor();
        assert.match(await page.locator(".eval-caveats").innerText(), /no causal claim/);
        await page.getByTestId("arm-grounded").waitFor();
        await page.getByRole("region", { name: /Inter-rater agreement/ }).waitFor();
        await page.getByRole("heading", { name: "Results" }).scrollIntoViewIfNeeded();
        for (const width of [1440, 390]) await capture(page, `evaluation-results-${width}`, width);
        const report = (await api("/coaching/evaluations/report", "supervisor")).body;
        result.report = report;
        assert.equal(report.reviewers, 2);
        assert.equal(report.agreement.pairs, 11);
    });
    await check("the plan shows the flag and keeps approval disabled", async () => {
        await page.getByRole("link", { name: "Back to coaching plans" }).click();
        await page.getByTestId("theme-flag").waitFor({ timeout: 20000 });
        await page.getByLabel(/Decision rationale/).fill("Checked every cited call and its review");
        assert.equal(await page.getByRole("button", { name: "Approve plan" }).isDisabled(), true);
        await capture(page, "coaching-flagged-theme");
    });
    await check("agents cannot sample, review or read the evaluation", async () => {
        const agentPage = await open("agent", "/coaching/evaluation");
        await agentPage.getByText("Supervisors only").waitFor();
        for (const [path, method] of [["/coaching/evaluations/queue", "GET"], ["/coaching/evaluations/report", "GET"], ["/coaching/evaluations/samples", "POST"]])
            assert.equal((await api(path, "agent", method, method === "POST" ? { date_from: "2026-11-15", date_to: "2026-12-12" } : undefined)).status, 403);
        await capture(agentPage, "evaluation-agent-390", 390);
        page = agentPage;
    });
    assert.deepEqual(result.pageErrors, []);
    result.outcome = "passed";
} catch (error) {
    result.outcome = "failed";
    result.error = String(error?.stack ?? error);
    await page?.screenshot({ path: out + "failure-evaluation.png", fullPage: true }).catch(() => {});
    process.exitCode = 1;
} finally {
    await writeFile(out + "browser-results.json", JSON.stringify(result, null, 2) + "\n");
    await browser.close();
    console.log(JSON.stringify({ outcome: result.outcome, assertions: result.assertions.length, screenshots: result.screenshots.length, error: result.error }, null, 2));
}
