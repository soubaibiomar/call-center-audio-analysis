// STEP_27 real-browser check: two Chrome participants, consented WebRTC call, private
// grounded suggestions for one agent only. Recognition is a scripted preview double
// (scripts/preview_workspace.py ScriptedASR), not Whisper; policies are synthetic.
import { createRequire } from "node:module";
import { readFile, mkdir, writeFile } from "node:fs/promises";
import { fileURLToPath } from "node:url";
import assert from "node:assert/strict";
const require = createRequire(new URL("../../apps/web/package.json", import.meta.url));
const { chromium } = require("playwright");
const AxeBuilder = require("@axe-core/playwright").default;
const root = fileURLToPath(new URL("../../", import.meta.url));
const out = root + "docs/implementation/evidence/step27-20261117/";
const fixture = JSON.parse(await readFile(root + ".local/step27-ui-context.json", "utf8"));
const origin = "http://127.0.0.1:8792";
const base = origin + "/workspace/";
const api = origin + "/api/v1";
await mkdir(out, { recursive: true });
const result = {
    fixture: "Two isolated signed identities; real Chrome WebRTC with generated tone audio; scripted preview ASR (not Whisper); synthetic policies with lexical test-double retrieval",
    assertions: [], screenshots: [], axe: [], pageErrors: [], assistFrames: [], latencies: [],
};
const browser = await chromium.launch({
    executablePath: "C:/Program Files/Google/Chrome/Application/chrome.exe", headless: true,
    args: ["--use-fake-ui-for-media-stream", "--use-fake-device-for-media-stream", `--use-file-for-fake-audio-capture=${root}.local/step27-mic.wav`, "--autoplay-policy=no-user-gesture-required"],
});
const contexts = await Promise.all([0, 1].map(() => browser.newContext({ viewport: { width: 1440, height: 1100 }, reducedMotion: "reduce", timezoneId: "Africa/Casablanca", permissions: ["microphone", "clipboard-read", "clipboard-write"] })));
const a = await contexts[0].newPage(), b = await contexts[1].newPage();
for (const [index, page] of [a, b].entries()) {
    page.on("pageerror", (e) => result.pageErrors.push({ participant: index, message: e.message }));
    page.on("websocket", (socket) => socket.on("framereceived", (frame) => {
        try {
            const value = JSON.parse(String(frame.payload));
            if (value.type === "assist") result.assistFrames.push({ participant: index, state: value.assist.state, total_ms: value.assist.total_ms ?? null, generator: value.assist.generator ?? null, auto_send: value.assist.auto_send });
        } catch { /* binary or partial frame */ }
    }));
}
async function request(path, method = "GET", body, role = "agent") {
    const response = await fetch(api + path, { method, headers: { Authorization: `Bearer ${fixture.tokens[role]}`, Origin: origin, "Content-Type": "application/json" }, body: body === undefined ? undefined : JSON.stringify(body) });
    if (response.status === 204) return null;
    assert.ok(response.ok, `${method} ${path}: ${response.status}`);
    return response.json();
}
async function connect(page, role) {
    await page.goto(base + "#/live");
    await page.getByLabel("Workspace access token", { exact: true }).fill(fixture.tokens[role]);
    await page.getByRole("button", { name: "Connect securely", exact: true }).click();
    await page.getByRole("heading", { name: "A conversation with consent.", exact: true }).waitFor();
}
async function check(name, work) { await work(); result.assertions.push(name); }
async function capture(page, name, width = 1440) {
    await page.setViewportSize({ width, height: width === 390 ? 844 : 1100 });
    await page.waitForTimeout(150);
    await page.screenshot({ path: out + name + ".png", fullPage: true });
    assert.equal(await page.evaluate(() => document.documentElement.scrollWidth > innerWidth), false, name + " overflows");
    result.screenshots.push({ name, width, horizontalOverflow: false });
    const audit = await new AxeBuilder({ page }).withTags(["wcag2a", "wcag2aa", "wcag21aa"]).analyze();
    result.axe.push({ name, violations: audit.violations.map((v) => ({ id: v.id, targets: v.nodes.map((n) => n.target) })) });
    assert.equal(audit.violations.length, 0, JSON.stringify(result.axe.at(-1)));
    await page.setViewportSize({ width: 1440, height: 1100 });
}
const consentLabel = "I consent to use my microphone for this two-party call.";
const analysisLabel = "I allow my microphone audio to be analyzed locally for this call.";
const assistLabel = "Show me private suggestions during this call";
try {
    for (const role of ["agent", "empty"]) for (const room of (await request("/live/sessions", "GET", undefined, role)).items) await request(`/live/sessions/${room.id}`, "DELETE", undefined, role);
    const customer = await request("/me", "GET", undefined, "empty");
    await check("assistance is visible but disabled before a consented call", async () => {
        await connect(a, "agent"); await connect(b, "empty");
        await a.getByLabel("Call participant", { exact: true }).selectOption(customer.user_id);
        await a.getByRole("button", { name: "Create call invitation", exact: true }).click();
        await a.getByText("Session ", { exact: false }).first().waitFor();
        assert.equal(await a.getByRole("checkbox", { name: assistLabel }).isDisabled(), true);
        for (const width of [1440, 1280, 1024, 390]) await capture(a, `assist-setup-${width}`, width);
        await b.getByRole("button", { name: "Refresh call invitations", exact: true }).click();
    });
    await check("two-party analysis consent enables private opt-in", async () => {
        for (const page of [a, b]) {
            await page.getByLabel(consentLabel, { exact: true }).check();
            await page.getByRole("button", { name: "Join with microphone", exact: true }).click();
        }
        for (const page of [a, b]) {
            await page.getByTestId("call-connection").filter({ hasText: /^connected$/ }).waitFor({ timeout: 25000 });
            await page.getByTestId("dtls-state").filter({ hasText: /^connected$/ }).waitFor({ timeout: 25000 });
        }
        await a.waitForTimeout(1500);
        for (const page of [a, b]) {
            const consent = page.waitForResponse((r) => r.url().endsWith("/consent") && r.request().method() === "PATCH");
            await page.getByLabel(analysisLabel, { exact: true }).click();
            assert.equal((await consent).status(), 200);
            await page.waitForTimeout(1200);
        }
        await a.getByTestId("analysis-state").filter({ hasText: "Analysis permitted by both participants" }).waitFor({ timeout: 15000 });
        const toggled = a.waitForResponse((r) => r.url().endsWith("/assist") && r.request().method() === "PUT");
        await a.getByRole("checkbox", { name: assistLabel }).check();
        assert.equal((await toggled).status(), 200);
    });
    await check("a final customer sentence yields a cited, unsent suggestion for the agent only", async () => {
        const card = a.locator('[data-testid="assist-card"][data-state="ready"]').first();
        await card.waitFor({ timeout: 45000 });
        const text = await card.innerText();
        assert.match(text, /Suggestion · not sent/);
        assert.match(text, /Cited policy:\s*Delivery delays/);
        assert.match(text, /synthetic-delivery-policy\.md/);
        assert.equal(await a.getByRole("button", { name: /send/i }).count(), 0);
        assert.equal(await b.locator('[data-testid="assist-card"]').count(), 0);
        assert.ok(result.assistFrames.every((f) => f.participant === 0 && f.auto_send === false));
        await card.getByText("Show cited passage").click();
        for (const width of [1440, 1280, 1024, 390]) await capture(a, `assist-suggestion-${width}`, width);
        await capture(b, "assist-other-participant-sees-nothing");
    });
    await check("copy/use/rate controls only change the agent's own draft and feedback", async () => {
        const card = a.locator('[data-testid="assist-card"][data-state="ready"]').first();
        const used = a.waitForResponse((r) => r.url().endsWith("/assist/feedback"));
        await card.getByRole("button", { name: "Use in my draft", exact: true }).click();
        assert.equal((await used).status(), 200);
        const draft = await a.getByLabel("My private reply draft (never sent)").inputValue();
        assert.match(draft, /late parcels are investigated after five business days/i);
        const rated = a.waitForResponse((r) => r.url().endsWith("/assist/feedback"));
        await card.getByRole("button", { name: "Yes", exact: true }).click();
        assert.equal((await rated).status(), 200);
        await capture(a, "assist-used-and-rated");
        const metrics = await request("/live/assist/metrics", "GET", undefined, "supervisor");
        assert.ok(metrics.ready >= 1 && metrics.used >= 1 && metrics.helpful >= 1);
        result.metrics = metrics;
    });
    await check("rate limit is surfaced while the call continues", async () => {
        await a.getByTestId("assist-status").filter({ hasText: /rate-limited|already being prepared/ }).waitFor({ timeout: 30000 });
        await capture(a, "assist-rate-limited");
    });
    await check("revoking analysis clears suggestions and disables opt-in", async () => {
        await b.getByLabel(analysisLabel, { exact: true }).uncheck();
        await a.getByTestId("analysis-state").filter({ hasText: /Analysis is off/ }).waitFor({ timeout: 15000 });
        assert.equal(await a.locator('[data-testid="assist-card"]').count(), 0);
        assert.equal(await a.getByRole("checkbox", { name: assistLabel }).isDisabled(), true);
        await capture(a, "assist-cleared-after-revocation");
    });
    await check("ending the call clears the private draft", async () => {
        await a.getByRole("button", { name: "End call", exact: true }).click();
        await a.getByTestId("call-connection").filter({ hasText: /^ended$/ }).waitFor({ timeout: 15000 });
        assert.equal(await a.getByLabel("My private reply draft (never sent)").inputValue(), "");
    });
    result.latencies = result.assistFrames.filter((f) => f.total_ms != null).map((f) => f.total_ms);
    assert.deepEqual(result.pageErrors, []);
    result.outcome = "passed";
} catch (error) {
    result.outcome = "failed";
    result.error = String(error?.stack ?? error);
    await a.screenshot({ path: out + "failure-agent.png", fullPage: true }).catch(() => {});
    await b.screenshot({ path: out + "failure-customer.png", fullPage: true }).catch(() => {});
    process.exitCode = 1;
} finally {
    await writeFile(out + "browser-results.json", JSON.stringify(result, null, 2) + "\n");
    await browser.close();
    console.log(JSON.stringify({ outcome: result.outcome, assertions: result.assertions.length, screenshots: result.screenshots.length, axe: result.axe.length, assistFrames: result.assistFrames.length, error: result.error }, null, 2));
}
