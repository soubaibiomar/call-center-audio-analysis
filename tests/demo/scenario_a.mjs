// STEP_44 scenario A: two consenting Chrome participants, a French call, real Whisper small on
// the GPU (preview step 44, language pinned to French), and a private suggestion that cites the
// company policy. Audio: synthetic SAPI French speech (scripts/generate_speech_fixtures.ps1)
// fed as both fake microphones. Policies are the synthetic STEP_27 fixtures.
//   sh .local/preview_gpu.sh 44 8814 step36 && node tests/demo/scenario_a.mjs
import { createRequire } from "node:module";
import { readFile, mkdir, writeFile } from "node:fs/promises";
import { createHash } from "node:crypto";
import { fileURLToPath } from "node:url";
import assert from "node:assert/strict";
const require = createRequire(new URL("../../apps/web/package.json", import.meta.url));
const { chromium } = require("playwright");
const AxeBuilder = require("@axe-core/playwright").default;
const root = fileURLToPath(new URL("../../", import.meta.url));
const out = root + "docs/demo/evidence/";
// Default: the paced recording (5 s pauses). The STEP_28 file (1.4 s pauses) shows the
// rate-limit finding: PROJECT28_DEMO_AUDIO=.local/step28-speech-fr.wav
const audioFile = process.env.PROJECT28_DEMO_AUDIO ?? ".local/step44-speech-fr-paced.wav";
const audioSha256 = createHash("sha256").update(await readFile(root + audioFile)).digest("hex");
const fixture = JSON.parse(await readFile(root + ".local/step44-ui-context.json", "utf8"));
const origin = "http://127.0.0.1:8814";
const api = origin + "/api/v1";
await mkdir(out, { recursive: true });
const started = Date.now();
const result = {
    scenario: "A",
    fixture: "Two signed synthetic identities (agent, customer); Chrome WebRTC; SAPI fr-FR speech as fake microphone; real faster-whisper small on CUDA, language fr; synthetic policies with lexical retrieval",
    model: { asr: "Systran/faster-whisper-small 536b0662742c02347bc0e980a01041f333bce120 (local copy)", device: "cuda", language: "fr" },
    audio: { file: audioFile, sha256: audioSha256 },
    assertions: [], screenshots: [], axe: [], pageErrors: [], frames: [], assist: [],
};
const browser = await chromium.launch({
    executablePath: "C:/Program Files/Google/Chrome/Application/chrome.exe", headless: true,
    args: ["--use-fake-ui-for-media-stream", "--use-fake-device-for-media-stream", `--use-file-for-fake-audio-capture=${root}${audioFile}`, "--autoplay-policy=no-user-gesture-required"],
});
const contexts = await Promise.all([0, 1].map(() => browser.newContext({ viewport: { width: 1440, height: 1100 }, reducedMotion: "reduce", timezoneId: "Africa/Casablanca", permissions: ["microphone"] })));
const a = await contexts[0].newPage(), b = await contexts[1].newPage();
for (const [index, page] of [a, b].entries()) {
    page.on("pageerror", (e) => result.pageErrors.push({ participant: index, message: e.message }));
    page.on("websocket", (socket) => socket.on("framereceived", (frame) => {
        try {
            const value = JSON.parse(String(frame.payload));
            if (value.type === "transcript" && value.emitted_at_unix_ms)
                result.frames.push({ participant: index, state: value.transcript?.state, deliveryMs: Date.now() - value.emitted_at_unix_ms });
            if (value.type === "assist")
                result.assist.push({ participant: index, state: value.assist.state, total_ms: value.assist.total_ms ?? null, auto_send: value.assist.auto_send });
        } catch { /* binary frame */ }
    }));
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
async function check(name, work) { const t = Date.now(); await work(); result.assertions.push({ name, seconds: (Date.now() - t) / 1000 }); }
async function capture(page, name, width = 1440) {
    await page.setViewportSize({ width, height: width === 390 ? 844 : 1100 });
    await page.waitForTimeout(200);
    await page.screenshot({ path: out + name + ".png", fullPage: true });
    const overflow = await page.evaluate(() => document.documentElement.scrollWidth > innerWidth);
    const audit = await new AxeBuilder({ page }).withTags(["wcag2a", "wcag2aa", "wcag21aa"]).analyze();
    result.screenshots.push({ name, width, overflow });
    result.axe.push({ name, violations: audit.violations.map((v) => v.id) });
    assert.equal(overflow, false, name + " overflows");
    assert.equal(audit.violations.length, 0, JSON.stringify(result.axe.at(-1)));
    await page.setViewportSize({ width: 1440, height: 1100 });
}
const nearest = (values, p) => { const o = [...values].sort((x, y) => x - y); return o.length ? o[Math.max(1, Math.ceil((p * o.length) / 100)) - 1] : null; };
try {
    for (const role of ["agent", "empty"]) for (const room of (await request("/live/sessions", "GET", undefined, role)).items) await request(`/live/sessions/${room.id}`, "DELETE", undefined, role);
    const customer = await request("/me", "GET", undefined, "empty");
    await check("both participants join only after their own consent", async () => {
        await connect(a, "agent"); await connect(b, "empty");
        await a.getByLabel("Call participant", { exact: true }).selectOption(customer.user_id);
        await a.getByRole("button", { name: "Create call invitation", exact: true }).click();
        await a.getByText("Session ", { exact: false }).first().waitFor();
        await b.getByRole("button", { name: "Refresh call invitations", exact: true }).click();
        for (const page of [a, b]) {
            await page.getByLabel("I consent to use my microphone for this two-party call.", { exact: true }).check();
            await page.getByRole("button", { name: "Join with microphone", exact: true }).click();
        }
        for (const page of [a, b]) {
            await page.getByTestId("call-connection").filter({ hasText: /^connected$/ }).waitFor({ timeout: 30000 });
            await page.getByTestId("dtls-state").filter({ hasText: /^connected$/ }).waitFor({ timeout: 30000 });
        }
    });
    await check("analysis starts only when both allow it, and the agent opts in to suggestions", async () => {
        await a.waitForTimeout(1500);
        for (const page of [a, b]) {
            const consent = page.waitForResponse((r) => r.url().endsWith("/consent") && r.request().method() === "PATCH");
            await page.getByLabel("I allow my microphone audio to be analyzed locally for this call.", { exact: true }).click();
            assert.equal((await consent).status(), 200);
            await page.waitForTimeout(1200);
        }
        await a.getByTestId("analysis-state").filter({ hasText: "Analysis permitted by both participants" }).waitFor({ timeout: 15000 });
        const toggled = a.waitForResponse((r) => r.url().endsWith("/assist") && r.request().method() === "PUT");
        await a.getByRole("checkbox", { name: "Show me private suggestions during this call" }).check();
        assert.equal((await toggled).status(), 200);
    });
    await check("real Whisper writes French final rows", async () => {
        // Analysis begins mid-file (only after both consents); the fake microphone loops, so
        // the next pass of the recording brings the sentences spoken before consent.
        const words = ["facture", "double", "montant", "doublon"];
        let rows = [];
        for (let waited = 0; waited < 120; waited += 2) {
            rows = await a.locator('.incremental-row[data-state="final"]').allInnerTexts();
            if (words.filter((w) => rows.join(" ").toLowerCase().includes(w)).length >= 3) break;
            await a.waitForTimeout(2000);
        }
        result.finalRows = rows.length;
        result.recognised = rows.map((r) => r.replace(/\s+/g, " ").slice(0, 160));
        result.frenchWordsSeen = words.filter((w) => rows.join(" ").toLowerCase().includes(w));
        assert.ok(result.frenchWordsSeen.length >= 3, `French words recognised: ${result.frenchWordsSeen}`);
    });
    await check("the customer's sentence yields a cited, unsent suggestion for the agent only", async () => {
        const card = a.locator('[data-testid="assist-card"][data-state="ready"]').first();
        await card.waitFor({ timeout: 90000 });
        const text = await card.innerText();
        result.assistCard = { citesPolicy: /Cited policy:\s*Facture en double/.test(text), source: (text.match(/synthetic-[a-z]+-policy\.md/) ?? [null])[0], notSent: /not sent/.test(text) };
        assert.ok(result.assistCard.citesPolicy, "cites the duplicate-invoice policy");
        assert.equal(result.assistCard.source, "synthetic-facturation-policy.md");
        assert.equal(await b.locator('[data-testid="assist-card"]').count(), 0);
        assert.ok(result.assist.every((f) => f.participant === 0 && f.auto_send === false));
        await card.getByText("Show cited passage").click();
        const passage = await card.innerText();
        assert.match(passage, /service facturation corrige les doublons/);
        for (const width of [1440, 1024, 390]) await capture(a, `scenario-a-agent-suggestion-${width}`, width);
        await capture(b, "scenario-a-customer-sees-no-suggestion");
    });
    await check("measured latency is available to a supervisor", async () => {
        const report = await request("/live/latency", "GET", undefined, "supervisor");
        result.serverLatency = Object.fromEntries(report.stages.map((s) => [s.stage, { n: s.n, p50: s.p50_ms, p95: s.p95_ms, p99: s.p99_ms }]));
        result.degradation = report.degradation;
        assert.equal(report.degradation.mode, "full");
    });
    await check("ending the call releases the session", async () => {
        await a.getByRole("button", { name: "End call", exact: true }).click();
        await a.getByTestId("call-connection").filter({ hasText: /^ended$/ }).waitFor({ timeout: 15000 });
    });
    const delivery = result.frames.filter((f) => f.state === "final").map((f) => f.deliveryMs);
    const assistMs = result.assist.filter((f) => f.total_ms !== null).map((f) => f.total_ms);
    result.summary = {
        finalDeliveryToBrowser: { n: delivery.length, p50: nearest(delivery, 50), p95: nearest(delivery, 95), p99: nearest(delivery, 99) },
        assistTotal: { n: assistMs.length, p50: nearest(assistMs, 50), p95: nearest(assistMs, 95) },
    };
    assert.deepEqual(result.pageErrors, []);
    result.outcome = "passed";
} catch (error) {
    result.outcome = "failed";
    result.error = String(error?.stack ?? error).slice(0, 2000);
    await a.screenshot({ path: out + "scenario-a-failure-agent.png", fullPage: true }).catch(() => {});
    process.exitCode = 1;
} finally {
    result.durationSeconds = (Date.now() - started) / 1000;
    await writeFile(out + "scenario-a.json", JSON.stringify(result, null, 2) + "\n");
    await browser.close();
    console.log(JSON.stringify({ outcome: result.outcome, assertions: result.assertions, finalRows: result.finalRows, frenchWordsSeen: result.frenchWordsSeen, assistCard: result.assistCard, summary: result.summary, serverLatency: result.serverLatency, durationSeconds: result.durationSeconds, error: result.error }, null, 1));
}
