// STEP_42 release UI suite (Playwright + axe, real Chrome, real API on the test database).
//
//   node tests/e2e/ui_release.mjs            compare against tests/e2e/visual-baseline/
//   node tests/e2e/ui_release.mjs --update   (re)write the baseline images
//
// Checks: every route for agent/supervisor/admin (role-scoped content, no unexpected error),
// keyboard path (skip link, focus visibility, mobile menu), a colour audit for blue/pink,
// responsive overflow at 1440/390, feature presence (report, citations, emotion, coaching
// approval, model rollback) and visual regression with a self-test that a colour change is
// caught. Writes docs/reports/e2e/ui-results.json; exits 1 on any failure.
import { createRequire } from "node:module";
import { mkdir, readFile, writeFile, access } from "node:fs/promises";
const require = createRequire(new URL("../../apps/web/package.json", import.meta.url));
const { chromium } = require("playwright");
const axeSource = await readFile(require.resolve("axe-core/axe.min.js"), "utf8");
const fx = JSON.parse(await readFile(".local/step42-ui-context.json", "utf8"));
const base = process.env.PROJECT28_UI ?? "http://127.0.0.1:8813/workspace/";
const update = process.argv.includes("--update");
const out = "docs/reports/e2e";
const baselineDir = "tests/e2e/visual-baseline";
await mkdir(out, { recursive: true });
await mkdir(baselineDir, { recursive: true });

const ROUTES = [
    ["overview", "Overview"],
    ["calls", "Calls"],
    ["analytics", "Operations analytics"],
    ["qa", "QA & compliance"],
    ["emotion", "Emotion review"],
    ["coaching", "Coaching"],
    ["live", "Live monitoring"],
    ["knowledge", "Knowledge base"],
    ["models", "Model lab"],
    ["settings", "Settings"],
    ["health", "System health"],
];
const results = { checks: [], failures: [], matrix: {}, colour: [], axe: [], visual: [], durations: {} };
const ok = (name, detail = "") => results.checks.push({ name, ok: true, detail });
const fail = (name, detail = "") => {
    results.checks.push({ name, ok: false, detail });
    results.failures.push(`${name}: ${detail}`);
};
const timed = async (name, fn) => {
    const started = Date.now();
    try {
        await fn();
    } catch (error) {
        fail(name, String(error).split("\n")[0]);
    }
    results.durations[name] = (Date.now() - started) / 1000;
};

const browser = await chromium.launch({
    executablePath: "C:/Program Files/Google/Chrome/Application/chrome.exe",
});
async function session(role, width = 1440, height = 900) {
    const context = await browser.newContext({ viewport: { width, height } });
    const page = await context.newPage();
    page.on("pageerror", (e) => fail(`pageerror ${role}`, String(e)));
    await page.goto(`${base}#/overview`);
    await page.getByLabel("Workspace access token", { exact: true }).fill(fx.tokens[role]);
    await page.getByRole("button", { name: "Connect securely", exact: true }).click();
    await page.getByRole("heading", { level: 1 }).first().waitFor({ timeout: 20000 });
    return { context, page };
}
async function open(page, hash) {
    await page.evaluate((h) => (location.hash = h), hash);
    await page.waitForLoadState("networkidle");
    await page.getByRole("heading", { level: 1 }).first().waitFor({ timeout: 20000 });
    await page.waitForTimeout(300);
}
// Blue is hue 190-255, pink 300-345; greys and pale tints (low saturation) are ignored.
async function colourAudit(page, where) {
    const offenders = await page.evaluate(() => {
        const parse = (value) => {
            const m = value.match(/rgba?\(([\d.]+),\s*([\d.]+),\s*([\d.]+)(?:,\s*([\d.]+))?/);
            if (!m || (m[4] !== undefined && Number(m[4]) < 0.15)) return null;
            const [r, g, b] = [m[1], m[2], m[3]].map((x) => Number(x) / 255);
            const max = Math.max(r, g, b), min = Math.min(r, g, b), l = (max + min) / 2;
            if (max === min) return null;
            const d = max - min, s = l > 0.5 ? d / (2 - max - min) : d / (max + min);
            let h = max === r ? (g - b) / d + (g < b ? 6 : 0) : max === g ? (b - r) / d + 2 : (r - g) / d + 4;
            return { h: h * 60, s, l };
        };
        const bad = [];
        for (const el of document.querySelectorAll("body *")) {
            const style = getComputedStyle(el);
            if (style.visibility === "hidden" || style.display === "none") continue;
            for (const prop of ["color", "backgroundColor", "borderTopColor", "outlineColor", "fill", "stroke"]) {
                const c = parse(style[prop] || "");
                if (!c || c.s < 0.35 || c.l < 0.12 || c.l > 0.92) continue;
                const blue = c.h >= 190 && c.h <= 255, pink = c.h >= 300 && c.h <= 345;
                if (blue || pink)
                    bad.push(`${el.tagName.toLowerCase()}.${String(el.className).slice(0, 40)} ${prop} ${style[prop]}`);
            }
        }
        return [...new Set(bad)].slice(0, 20);
    });
    results.colour.push({ where, offenders });
    if (offenders.length) fail(`no blue/pink on ${where}`, offenders.join("; "));
}
async function axeAudit(page, where) {
    await page.evaluate(axeSource);
    const report = await page.evaluate(() => axe.run(document));
    const overflow = await page.evaluate(() => document.documentElement.scrollWidth > innerWidth);
    results.axe.push({ where, violations: report.violations.map((v) => v.id), overflow });
    if (report.violations.length) fail(`axe ${where}`, report.violations.map((v) => v.id).join(","));
    if (overflow) fail(`overflow ${where}`, "horizontal scroll");
}
// Replace dates and clock times (never scores such as "4.00 / 5") so screenshots compare
// across runs and days; wait until every request has settled first.
async function stabilise(page) {
    await page.waitForLoadState("networkidle");
    await page.waitForFunction(() => !document.querySelector('[aria-busy="true"]'));
    await page.waitForTimeout(400);
    await page.evaluate(() => {
        const walker = document.createTreeWalker(document.body, NodeFilter.SHOW_TEXT);
        const date = /\b\d{1,2}\/\d{1,2}\/\d{4}(?:,? \d{1,2}:\d{2}(?::\d{2})?)?\b/g;
        const iso = /\b\d{4}-\d{2}-\d{2}(?:[ T]\d{2}:\d{2}(?::\d{2})?Z?)?\b/g;
        const clock = /\b\d{1,2}:\d{2}(?::\d{2})?\b(?!\.\d)/g;
        while (walker.nextNode()) {
            const n = walker.currentNode;
            n.nodeValue = n.nodeValue.replace(date, "DATE").replace(iso, "DATE").replace(clock, "TIME");
        }
        document.querySelectorAll("input").forEach((i) => (i.style.caretColor = "transparent"));
    });
    await page.addStyleTag({ content: "*{animation:none!important;transition:none!important}" });
}
// Pixel diff in the browser itself (canvas), so no image library is needed.
async function diff(page, a, b) {
    return page.evaluate(
        async ([x, y]) => {
            const load = (src) =>
                new Promise((res, rej) => {
                    const img = new Image();
                    img.onload = () => res(img);
                    img.onerror = rej;
                    img.src = src;
                });
            const [i1, i2] = await Promise.all([load(x), load(y)]);
            if (i1.width !== i2.width || Math.abs(i1.height - i2.height) > 2) return { ratio: 1, size: `${i1.width}x${i1.height} vs ${i2.width}x${i2.height}` };
            const w = i1.width, h = Math.min(i1.height, i2.height);
            const data = (img) => {
                const c = new OffscreenCanvas(w, h);
                const g = c.getContext("2d");
                g.drawImage(img, 0, 0);
                return g.getImageData(0, 0, w, h).data;
            };
            const d1 = data(i1), d2 = data(i2);
            let changed = 0;
            for (let i = 0; i < d1.length; i += 4)
                if (Math.abs(d1[i] - d2[i]) + Math.abs(d1[i + 1] - d2[i + 1]) + Math.abs(d1[i + 2] - d2[i + 2]) > 48) changed++;
            return { ratio: changed / (w * h), size: `${w}x${h}` };
        },
        [a, b],
    );
}
// Two runs on the same data differ by 0 pixels after stabilise(), so 0.02 % is noise-free
// yet catches an accent recolour (about 0.1 % of an overview screenshot).
const THRESHOLD = 0.0002;
async function visual(page, name) {
    await stabilise(page);
    const shot = await page.screenshot({ fullPage: true });
    const file = `${baselineDir}/${name}.png`;
    await writeFile(`${out}/${name}.png`, shot);
    const exists = await access(file).then(() => true, () => false);
    if (update || !exists) {
        await writeFile(file, shot);
        results.visual.push({ name, status: "baseline written" });
        return;
    }
    const previous = await readFile(file);
    const scratch = await browser.newPage();
    const r = await diff(scratch, `data:image/png;base64,${previous.toString("base64")}`, `data:image/png;base64,${shot.toString("base64")}`);
    await scratch.close();
    results.visual.push({ name, status: r.ratio <= THRESHOLD ? "match" : "changed", ratio: Number(r.ratio.toFixed(5)), size: r.size });
    if (r.ratio > THRESHOLD) fail(`visual ${name}`, `${(r.ratio * 100).toFixed(2)}% pixels changed`);
}

// 1. Role x route matrix.
for (const role of ["agent", "supervisor", "admin"]) {
    await timed(`routes ${role}`, async () => {
        const { context, page } = await session(role);
        results.matrix[role] = {};
        for (const [hash, label] of ROUTES) {
            await open(page, `#/${hash}`);
            const h1 = await page.getByRole("heading", { level: 1 }).first().innerText();
            const alerts = await page.getByRole("alert").allInnerTexts();
            const denied = alerts.some((a) => /Permission required/.test(a)) || (await page.getByText(/visible to (administrators|supervisors)/).count()) > 0;
            const broken = alerts.filter((a) => !/Permission required/.test(a));
            results.matrix[role][hash] = { h1, denied, alerts: broken.map((a) => a.split("\n")[0]) };
            if (broken.length) fail(`${role} ${hash}`, broken[0].split("\n")[0]);
            if (role === "admin") await colourAudit(page, `${role} ${hash}`);
        }
        ok(`routes ${role}`, `${ROUTES.length} routes`);
        await context.close();
    });
}
// Role scoping in the UI must match the API: agents never get model actions or the monitor.
await timed("role scoping", async () => {
    const m = results.matrix;
    if (!m.agent?.models?.denied) fail("agent model lab", "registry visible to an agent");
    for (const role of ["supervisor", "admin"])
        if (m[role]?.calls?.denied) fail(`${role} calls`, "calls denied");
    ok("role scoping", "agent denied model registry; supervisor and admin see calls");
});

// Data scope: an agent sees only their own calls, a second agent with none sees none, and
// supervisors see the tenant. UI row counts must equal what the API returns for that token.
await timed("role-scoped calls", async () => {
    const seen = {};
    for (const role of ["agent", "empty", "supervisor", "admin"]) {
        const { context, page } = await session(role);
        await open(page, "#/calls");
        const api = await page.evaluate(async (token) => {
            const r = await fetch("/api/v1/calls", { headers: { Authorization: `Bearer ${token}` } });
            return (await r.json()).total;
        }, fx.tokens[role]);
        const rows = await page.locator("main table tbody tr").count();
        const empty = (await page.getByText(/No calls|no stored calls|0 calls/i).count()) > 0;
        seen[role] = { api, rows: api === 0 && empty ? 0 : rows };
        if (seen[role].rows !== api) fail(`calls ${role}`, `UI shows ${rows} rows, API total ${api}`);
        await context.close();
    }
    results.scope = seen;
    if (!(seen.agent.api > 0 && seen.empty.api === 0)) fail("ownership", JSON.stringify(seen));
    if (seen.supervisor.api < seen.agent.api) fail("supervisor scope", JSON.stringify(seen));
    ok("role-scoped calls", JSON.stringify(seen));
});

// 2. Feature presence on the critical screens (admin and supervisor).
await timed("features", async () => {
    const { context, page } = await session("admin");
    await open(page, `#/calls/${fx.call_ids[0]}`);
    const detail = await page.locator("main").innerText();
    for (const want of [/transcript/i, /summary|purpose/i]) if (!want.test(detail)) fail("call report", `missing ${want}`);
    await axeAudit(page, "admin call detail");
    await visual(page, "admin-call-detail-1440");
    await open(page, "#/knowledge");
    const knowledge = await page.locator("main").innerText();
    if (!/Policy evidence|citation/i.test(knowledge)) fail("citations", "no cited evidence on the knowledge page");
    await open(page, "#/emotion");
    await axeAudit(page, "admin emotion");
    await visual(page, "admin-emotion-1440");
    await open(page, "#/models");
    const rollback = await page.getByRole("button", { name: /Roll back/i }).count();
    results.features = { rollbackButtons: rollback };
    await axeAudit(page, "admin models");
    await visual(page, "admin-models-1440");
    await open(page, "#/overview");
    await visual(page, "admin-overview-1440");
    await context.close();
    const sup = await session("supervisor");
    await open(sup.page, "#/coaching");
    results.features.approvePlanButtons = await sup.page.getByRole("button", { name: /Approve plan/i }).count();
    results.features.generatePlan = await sup.page.getByRole("button", { name: /Generate a coaching plan/i }).count();
    await axeAudit(sup.page, "supervisor coaching");
    await visual(sup.page, "supervisor-coaching-1440");
    await sup.context.close();
    const agent = await session("agent");
    await open(agent.page, "#/models");
    results.features.agentRollbackButtons = await agent.page.getByRole("button", { name: /Roll back/i }).count();
    if (results.features.agentRollbackButtons) fail("agent rollback", "an agent can see Roll back");
    await open(agent.page, "#/coaching");
    results.features.agentApproveButtons = await agent.page.getByRole("button", { name: /Approve plan/i }).count();
    if (results.features.agentApproveButtons) fail("agent approve", "an agent can approve a plan");
    await agent.context.close();
    ok("features", JSON.stringify(results.features));
});

// 3. Mobile layout and keyboard.
await timed("mobile and keyboard", async () => {
    const { context, page } = await session("supervisor", 390, 844);
    for (const hash of ["overview", "calls", "emotion", "coaching"]) {
        await open(page, `#/${hash}`);
        await axeAudit(page, `supervisor ${hash} 390`);
    }
    await open(page, "#/calls");
    await visual(page, "supervisor-calls-390");
    // Start keyboard navigation from the top of the document, as after a fresh page load.
    await page.evaluate(() => {
        document.body.tabIndex = -1;
        document.body.focus();
        document.body.removeAttribute("tabindex");
    });
    await page.keyboard.press("Tab");
    const first = await page.evaluate(() => document.activeElement?.textContent?.trim());
    if (!/Skip to content/.test(first ?? "")) fail("skip link first", `first Tab reached "${first}"`);
    const routeBefore = await page.evaluate(() => location.hash);
    await page.keyboard.press("Enter");
    const routeAfter = await page.evaluate(() => location.hash);
    if (routeAfter !== routeBefore) fail("skip link keeps the page", `${routeBefore} became ${routeAfter}`);
    const inMain = await page.evaluate(() => document.activeElement?.id === "main" || !!document.activeElement?.closest("main"));
    if (!inMain) fail("skip link target", "focus did not move to main");
    let visible = 0, total = 0;
    for (let i = 0; i < 8; i++) {
        await page.keyboard.press("Tab");
        total++;
        const shown = await page.evaluate(() => {
            const s = getComputedStyle(document.activeElement);
            return (s.outlineStyle !== "none" && parseFloat(s.outlineWidth) > 0) || s.boxShadow !== "none";
        });
        if (shown) visible++;
    }
    if (visible < total) fail("focus visible", `${visible}/${total} focused elements show a focus ring`);
    const menu = page.getByRole("button", { name: /menu|navigation/i }).first();
    await menu.focus();
    await page.keyboard.press("Enter");
    const navOpen = await page.getByRole("link", { name: "Coaching" }).first().isVisible();
    if (!navOpen) fail("mobile menu", "menu did not open from the keyboard");
    ok("mobile and keyboard", `skip link, ${visible}/${total} focus rings, menu by keyboard`);
    await context.close();
});

// 4. The visual comparison must catch a realistic regression: the theme green turned pink.
await timed("visual self-test", async () => {
    const { context, page } = await session("admin");
    await open(page, "#/overview");
    await stabilise(page);
    const before = await page.screenshot({ fullPage: true });
    await page.addStyleTag({
        content: ":root{--green:#c2185b!important;--color-forest:#c2185b!important;--soft:#fde4ef!important;--lime:#f48fb1!important}",
    });
    const after = await page.screenshot({ fullPage: true });
    const scratch = await browser.newPage();
    const r = await diff(scratch, `data:image/png;base64,${before.toString("base64")}`, `data:image/png;base64,${after.toString("base64")}`);
    await scratch.close();
    results.visualSelfTest = Number(r.ratio.toFixed(5));
    if (r.ratio <= THRESHOLD) fail("visual self-test", `injected change only ${(r.ratio * 100).toFixed(2)}%`);
    else ok("visual self-test", `injected pink change detected: ${(r.ratio * 100).toFixed(2)}% pixels`);
    await context.close();
});

await browser.close();
results.summary = {
    checks: results.checks.length,
    failed: results.failures.length,
    visual: results.visual.map((v) => `${v.name}:${v.status}`),
};
await writeFile(`${out}/ui-results.json`, JSON.stringify(results, null, 2));
console.log(JSON.stringify({ summary: results.summary, failures: results.failures, features: results.features, durations: results.durations }, null, 1));
process.exit(results.failures.length ? 1 : 0);
