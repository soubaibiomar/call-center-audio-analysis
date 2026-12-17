// STEP_35 real-browser check of the experiments and registry entry (preview step 35 in the Linux
// runner, showing the recorded real run). Run from the repository root.
import { createRequire } from "node:module";
import { readFile, writeFile } from "node:fs/promises";
const require = createRequire(
    new URL("../../apps/web/package.json", import.meta.url),
);
const { chromium } = require("playwright");
const axeSource = await readFile(
    require.resolve("axe-core/axe.min.js"),
    "utf8",
);
const fx = JSON.parse(await readFile(".local/step35-ui-context.json", "utf8"));
const out = "docs/implementation/evidence/step35-20261217";
const summary = JSON.parse(
    await readFile("docs/implementation/evidence/step34-20261216/training-summary.json", "utf8"),
);
const entry = JSON.parse(await readFile(`${out}/registry-entry.json`, "utf8"));
const assert = (c, m) => {
    if (!c) throw new Error("FAILED: " + m);
};
const result = {
    fixture: "The recorded real training run, in a synthetic preview tenant",
    assertions: [],
    screenshots: [],
    axe: [],
    httpErrors: [],
    pageErrors: [],
};
const b = await chromium.launch({
    executablePath: "C:/Program Files/Google/Chrome/Application/chrome.exe",
});
async function open(role, width, height) {
    const p = await (
        await b.newContext({ viewport: { width, height } })
    ).newPage();
    p.calls = [];
    p.on(
        "response",
        (r) =>
            r.status() >= 400 &&
            result.httpErrors.push(
                `${role} ${r.status()} ${new URL(r.url()).pathname}`,
            ),
    );
    p.on("pageerror", (e) => result.pageErrors.push(String(e)));
    p.on("request", (r) => p.calls.push(r.url()));
    await p.goto("http://127.0.0.1:8807/workspace/#/models");
    await p
        .getByLabel("Workspace access token", { exact: true })
        .fill(fx.tokens[role]);
    await p
        .getByRole("button", { name: "Connect securely", exact: true })
        .click();
    await p.getByRole("heading", { name: "Model lab" }).waitFor();
    await p.waitForLoadState("networkidle");
    return p;
}
async function shot(p, name, width) {
    const overflow = await p.evaluate(
        () => document.documentElement.scrollWidth > innerWidth,
    );
    await p.evaluate(axeSource);
    const axe = await p.evaluate(() => axe.run(document));
    await p.screenshot({ path: `${out}/${name}.png`, fullPage: true });
    result.screenshots.push({ name, width, horizontalOverflow: overflow });
    result.axe.push({
        name,
        violations: axe.violations.map((v) => ({
            id: v.id,
            targets: v.nodes.map((n) => n.target.join(" ")),
        })),
    });
    assert(!overflow, `${name} overflows`);
    assert(
        axe.violations.length === 0,
        `${name} axe ${JSON.stringify(result.axe.at(-1))}`,
    );
}
for (const [w, h] of [
    [1440, 900],
    [1024, 768],
    [390, 844],
]) {
    const p = await open(w === 1440 ? "admin" : "supervisor", w, h);
    const run = p.getByTestId("training-run");
    await run.waitFor();
    await run.locator(".recharts-line-dot").first().waitFor();
    if (w === 1440) {
        const text = await run.innerText();
        for (const s of summary.slices)
            for (const v of [s.baseline_wer, s.candidate_wer])
                assert(
                    text.includes(`${(100 * v).toFixed(1)}%`),
                    `missing score ${v}`,
                );
        assert(
            text.includes(summary.dataset_sha256.slice(0, 12)),
            "dataset hash",
        );
        assert(
            summary.recommendation !== "do_not_promote" ||
                text.includes("Do not promote"),
            "recommendation",
        );
        assert(
            (await run.locator(".recharts-line-dot").count()) ===
                summary.losses.length + 1,
            "one point per epoch plus the start",
        );
        result.assertions.push(
            "every displayed score equals the recorded measurement, with dataset hash and recommendation",
        );
        await run.locator(".recharts-surface").first().hover();
        await p
            .locator(".recharts-tooltip-wrapper")
            .getByText(/Epoch/)
            .waitFor();
        result.assertions.push(
            "the loss chart answers to hover; exact values are also in a table",
        );
        assert((await p.locator("audio,video").count()) === 0, "no media");
        assert(
            !/cv22-fr-(dev|train|test)/.test(
                await p.locator("main").innerText(),
            ),
            "no sample names",
        );
        result.assertions.push("no audio player and no sample name");
        const registry = await run.getByTestId("registry-entry").innerText();
        for (const part of [
            entry.registered_model,
            entry.model_sha256.slice(0, 12),
            entry.run_id.slice(0, 12),
            entry.code_commit.slice(0, 8),
            "not deployed",
        ])
            assert(registry.includes(part), `registry card lacks ${part}`);
        const table = await p.getByTestId("experiments").innerText();
        assert(
            table.includes("Provenance 100%") && table.includes("15.6%"),
            "experiment table",
        );
        assert(
            !/models:\/|http:\/\/mlflow|15500/.test(
                await p.locator("main").innerText(),
            ),
            "no artifact location",
        );
        result.assertions.push(
            "registry card equals the verified MLflow entry; no artifact location or server address is shown",
        );
        await p.mouse.move(0, 0);
    }
    await run.locator("summary").click();
    await shot(p, `experiments-${w}`, w);
}
const a = await open("agent", 390, 844);
assert((await a.getByTestId("training-run").count()) === 0, "agent sees none");
assert(
    !a.calls.some((u) => u.includes("training-runs")),
    "agent UI never asks",
);
const status = await a.evaluate(
    (t) =>
        fetch("/api/v1/training-runs", {
            headers: { Authorization: `Bearer ${t}` },
        }).then((r) => r.status),
    fx.tokens.agent,
);
assert(status === 403, `agent API ${status}`);
result.assertions.push("agents see no training run and the API answers 403");
assert(result.pageErrors.length === 0, "page errors");
assert(
    result.httpErrors.every((e) => e === "agent 403 /api/v1/training-runs"),
    `unexpected HTTP errors: ${result.httpErrors}`,
);
await b.close();
await writeFile(
    `${out}/browser-results.json`,
    JSON.stringify(result, null, 2) + "\n",
);
console.log(JSON.stringify(result.assertions), JSON.stringify(result.axe));
