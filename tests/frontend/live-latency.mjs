// STEP_28 real-browser latency check: two Chrome participants, consented WebRTC call,
// real cached Whisper (preview step 28), developer latency panel for a supervisor only.
// Audio: scripts/generate_speech_fixtures.ps1 (local SAPI), fed as the fake microphone.
import { createRequire } from "node:module";
import { readFile, mkdir, writeFile } from "node:fs/promises";
import { fileURLToPath } from "node:url";
import assert from "node:assert/strict";
const require = createRequire(new URL("../../apps/web/package.json", import.meta.url));
const { chromium } = require("playwright");
const AxeBuilder = require("@axe-core/playwright").default;
const root = fileURLToPath(new URL("../../", import.meta.url));
const out = root + "docs/implementation/evidence/step28-20261118/";
const fixture = JSON.parse(await readFile(root + ".local/step28-ui-context.json", "utf8"));
const origin = "http://127.0.0.1:8794";
const api = origin + "/api/v1";
await mkdir(out, { recursive: true });
const result = { fixture: "Two signed synthetic identities; Chrome WebRTC; SAPI English speech as fake microphone; real cached Whisper Small via preview step 28", assertions: [], screenshots: [], axe: [], pageErrors: [], frames: [], uploads: [] };
const browser = await chromium.launch({
    executablePath: "C:/Program Files/Google/Chrome/Application/chrome.exe", headless: true,
    args: ["--use-fake-ui-for-media-stream", "--use-fake-device-for-media-stream", `--use-file-for-fake-audio-capture=${root}.local/step28-speech-en.wav`, "--autoplay-policy=no-user-gesture-required"],
});
const contexts = await Promise.all([0, 1].map(() => browser.newContext({ viewport: { width: 1440, height: 1100 }, reducedMotion: "reduce", timezoneId: "Africa/Casablanca", permissions: ["microphone"] })));
const a = await contexts[0].newPage(), b = await contexts[1].newPage();
for (const [index, page] of [a, b].entries()) {
    page.on("pageerror", (e) => result.pageErrors.push({ participant: index, message: e.message }));
    page.on("websocket", (socket) => socket.on("framereceived", (frame) => {
        try {
            const value = JSON.parse(String(frame.payload));
            if ((value.type === "transcript" || value.type === "assist") && value.emitted_at_unix_ms)
                result.frames.push({ participant: index, type: value.type, state: value.transcript?.state ?? value.assist?.state, deliveryMs: Date.now() - value.emitted_at_unix_ms });
        } catch { /* not JSON */ }
    }));
    page.on("requestfinished", async (request) => {
        if (request.url().endsWith("/audio")) {
            const timing = request.timing();
            result.uploads.push({ participant: index, ms: timing.responseEnd });
        }
    });
}
async function request(path, method = "GET", body, role = "agent") {
    const response = await fetch(api + path, { method, headers: { Authorization: `Bearer ${fixture.tokens[role]}`, Origin: origin, "Content-Type": "application/json" }, body: body === undefined ? undefined : JSON.stringify(body) });
    if (response.status === 204) return null;
    assert.ok(response.ok, `${method} ${path}: ${response.status}`);
    return response.json();
}
async function connect(page, role) {
    await page.goto(origin + "/workspace/#/live");
    await page.getByLabel("Workspace access token", { exact: true }).fill(fixture.tokens[role]);
    await page.getByRole("button", { name: "Connect securely", exact: true }).click();
    await page.getByRole("heading", { name: "A conversation with consent.", exact: true }).waitFor();
}
async function check(name, work) { await work(); result.assertions.push(name); }
async function capture(page, name, width = 1440, locator) {
    await page.setViewportSize({ width, height: width === 390 ? 844 : 1100 });
    await page.waitForTimeout(200);
    if (locator) await page.locator(locator).screenshot({ path: out + name + ".png" });
    else await page.screenshot({ path: out + name + ".png", fullPage: true });
    assert.equal(await page.evaluate(() => document.documentElement.scrollWidth > innerWidth), false, name + " overflows");
    result.screenshots.push({ name, width, horizontalOverflow: false });
    const audit = await new AxeBuilder({ page }).withTags(["wcag2a", "wcag2aa", "wcag21aa"]).analyze();
    result.axe.push({ name, violations: audit.violations.map((v) => ({ id: v.id, targets: v.nodes.map((n) => n.target) })) });
    assert.equal(audit.violations.length, 0, JSON.stringify(result.axe.at(-1)));
    await page.setViewportSize({ width: 1440, height: 1100 });
}
const nearest = (values, p) => { const o = [...values].sort((x, y) => x - y); return o.length ? o[Math.max(1, Math.ceil(p * o.length / 100)) - 1] : null; };
try {
    for (const role of ["supervisor", "agent"]) for (const room of (await request("/live/sessions", "GET", undefined, role)).items) await request(`/live/sessions/${room.id}`, "DELETE", undefined, role);
    const agent = await request("/me", "GET", undefined, "agent");
    await check("the latency panel is hidden from agents and collapsed for supervisors", async () => {
        await connect(a, "supervisor"); await connect(b, "agent");
        assert.equal(await b.getByTestId("latency-panel").count(), 0);
        const panel = a.getByTestId("latency-panel");
        assert.equal(await panel.evaluate((node) => node.open), false);
    });
    await check("a consented call with real Whisper produces final transcript rows", async () => {
        await a.getByLabel("Call participant", { exact: true }).selectOption(agent.user_id);
        await a.getByRole("button", { name: "Create call invitation", exact: true }).click();
        await a.getByText("Session ", { exact: false }).first().waitFor();
        await b.getByRole("button", { name: "Refresh call invitations", exact: true }).click();
        for (const page of [a, b]) {
            await page.getByLabel("I consent to use my microphone for this two-party call.", { exact: true }).check();
            await page.getByRole("button", { name: "Join with microphone", exact: true }).click();
        }
        for (const page of [a, b]) {
            await page.getByTestId("call-connection").filter({ hasText: /^connected$/ }).waitFor({ timeout: 25000 });
            await page.getByTestId("dtls-state").filter({ hasText: /^connected$/ }).waitFor({ timeout: 25000 });
        }
        await a.waitForTimeout(1500);
        for (const page of [a, b]) {
            const consent = page.waitForResponse((r) => r.url().endsWith("/consent") && r.request().method() === "PATCH");
            await page.getByLabel("I allow my microphone audio to be analyzed locally for this call.", { exact: true }).click();
            assert.equal((await consent).status(), 200);
            await page.waitForTimeout(1200);
        }
        await a.getByTestId("analysis-state").filter({ hasText: "Analysis permitted by both participants" }).waitFor({ timeout: 15000 });
        await a.locator('.incremental-row[data-state="final"]').nth(3).waitFor({ timeout: 90000 });
    });
    await check("the supervisor opens real p50/p95/p99, GPU and browser timings", async () => {
        await a.getByTestId("latency-panel").locator("summary").click();
        await a.getByRole("table").filter({ hasText: "Decoder time, final" }).waitFor({ timeout: 10000 });
        await a.getByTestId("client-timings").filter({ hasText: /n=\d+/ }).waitFor({ timeout: 10000 });
        const report = await request("/live/latency", "GET", undefined, "supervisor");
        result.serverReport = report;
        const stages = Object.fromEntries(report.stages.map((s) => [s.stage, s]));
        assert.ok(stages.stable_asr.n > 0 && stages.final_ready_to_event.n > 0 && stages.audio_ingress.n > 0);
        assert.equal(report.degradation.mode, "full");
        result.panelText = await a.getByTestId("latency-panel").innerText();
        result.jitter = await a.getByTestId("client-timings").innerText();
        for (const width of [1440, 1024, 390]) await capture(a, `latency-panel-${width}`, width);
        await capture(a, "latency-panel-detail", 1440, '[data-testid="latency-panel"]');
    });
    await check("ending the call releases the session", async () => {
        await a.getByRole("button", { name: "End call", exact: true }).click();
        await a.getByTestId("call-connection").filter({ hasText: /^ended$/ }).waitFor({ timeout: 15000 });
    });
    const delivery = result.frames.map((f) => f.deliveryMs);
    const uploads = result.uploads.map((u) => u.ms).filter((v) => v > 0);
    result.summary = {
        uiDelivery: { n: delivery.length, p50: nearest(delivery, 50), p95: nearest(delivery, 95), p99: nearest(delivery, 99) },
        uploadRoundTrip: { n: uploads.length, p50: nearest(uploads, 50), p95: nearest(uploads, 95), p99: nearest(uploads, 99) },
    };
    assert.deepEqual(result.pageErrors, []);
    result.outcome = "passed";
} catch (error) {
    result.outcome = "failed";
    result.error = String(error?.stack ?? error);
    await a.screenshot({ path: out + "failure-supervisor.png", fullPage: true }).catch(() => {});
    process.exitCode = 1;
} finally {
    await writeFile(out + "browser-results.json", JSON.stringify(result, null, 2) + "\n");
    await browser.close();
    console.log(JSON.stringify({ outcome: result.outcome, assertions: result.assertions.length, screenshots: result.screenshots.length, summary: result.summary, error: result.error }, null, 2));
}
