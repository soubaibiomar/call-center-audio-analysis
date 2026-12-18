// STEP_37 real-browser check of the learning status per model family (preview step 37).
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
const fx = JSON.parse(await readFile(".local/step37-ui-context.json", "utf8"));
const out = "docs/implementation/evidence/step37-20261218";
const assert = (c, m) => {
    if (!c) throw new Error("FAILED: " + m);
};
const result = {
    families: {},
    screenshots: [],
    axe: [],
    httpErrors: [],
    pageErrors: [],
};
const b = await chromium.launch({
    executablePath: "C:/Program Files/Google/Chrome/Application/chrome.exe",
});
for (const [width, height] of [
    [1440, 900],
    [1024, 768],
    [390, 844],
]) {
    const p = await (
        await b.newContext({ viewport: { width, height } })
    ).newPage();
    p.on(
        "response",
        (r) =>
            r.status() >= 400 &&
            result.httpErrors.push(
                `${r.status()} ${new URL(r.url()).pathname}`,
            ),
    );
    p.on("pageerror", (e) => result.pageErrors.push(String(e)));
    await p.goto("http://127.0.0.1:8809/workspace/#/models");
    await p
        .getByLabel("Workspace access token", { exact: true })
        .fill(fx.tokens.supervisor);
    await p
        .getByRole("button", { name: "Connect securely", exact: true })
        .click();
    await p
        .getByRole("heading", { name: "Learning status by model family" })
        .waitFor();
    await p.waitForLoadState("networkidle");
    for (const family of ["asr", "diarization", "emotion", "qa"]) {
        const row = p.getByTestId(`family-${family}`);
        result.families[family] = (
            await row.getByTestId("family-status").innerText()
        ).trim();
    }
    const section = p.locator("section", {
        has: p.getByRole("heading", {
            name: "Learning status by model family",
        }),
    });
    await section.scrollIntoViewIfNeeded();
    const overflow = await p.evaluate(
        () => document.documentElement.scrollWidth > innerWidth,
    );
    await p.evaluate(axeSource);
    const axe = await p.evaluate(() => axe.run(document));
    await section.screenshot({ path: `${out}/families-${width}.png` });
    result.screenshots.push({ width, horizontalOverflow: overflow });
    result.axe.push({ width, violations: axe.violations.map((v) => v.id) });
    assert(!overflow, `${width} overflows`);
    assert(
        axe.violations.length === 0,
        `${width} axe ${axe.violations.map((v) => v.id)}`,
    );
}
assert(
    result.families.asr.startsWith("Trained: 1 real run"),
    `asr ${result.families.asr}`,
);
for (const f of ["diarization", "emotion", "qa"])
    assert(
        result.families[f] === "Not trained: no trainer",
        `${f} ${result.families[f]}`,
    );
assert(
    result.pageErrors.length === 0 && result.httpErrors.length === 0,
    JSON.stringify(result),
);
await b.close();
await writeFile(
    `${out}/browser-results.json`,
    JSON.stringify(result, null, 2) + "\n",
);
console.log(JSON.stringify(result.families), JSON.stringify(result.axe));
