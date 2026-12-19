# ruff: noqa: E501 - Markdown table rows are kept on one line each
"""Write docs/reports/E2E_RESULTS.md from the pytest JUnit file and the UI suite JSON (STEP_42).

    python -m scripts.e2e_report --junit docs/reports/e2e/pytest.xml \
        --ui docs/reports/e2e/ui-results.json --output docs/reports/E2E_RESULTS.md

Every critical flow from tests/e2e/flows.json gets pass/skip/fail with durations. A skipped
test counts as not demonstrated, never as a pass.
"""

from __future__ import annotations

import argparse
import json
import platform
import subprocess
import xml.etree.ElementTree as ET
from datetime import UTC, datetime
from pathlib import Path

UNCOVERED = [
    (
        "Live call between two real browsers over WebRTC",
        "Transport, consent and suggestions are tested with the socket test client; a two-browser call is STEP_44",
    ),
    (
        "Full analysis with a real language model",
        "No language model runs on this computer; summary/QA use fixtures or fail bounded (RUNBOOK F5)",
    ),
    (
        "GPU worker image under the live profile",
        "Image not built (STEP_41); the CPU worker path and the GPU lease are tested",
    ),
    (
        "Redis/MinIO restart and republish",
        "Tested only where those services run; the Compose drill covers queue persistence across restart",
    ),
    (
        "External identity provider (JWKS)",
        "Local RS256 keys only; JWKS validation is unit-tested, no real provider",
    ),
    (
        "Coaching approval clicked in the browser",
        "Approval is tested through the API; the preview has no pending plan to click",
    ),
]

FOUND = [
    (
        "Skip link left the page: `#main` replaced the router hash and showed Page not found",
        "Fixed in `App.tsx` (focus main, keep the route)",
        "`git stash` the fix, `node tests/e2e/ui_release.mjs`: check `skip link keeps the page`",
    ),
    (
        "Transcript time buttons: visible text not in the accessible name (WCAG 2.5.3)",
        "Fixed in `CallDetailPage.tsx`",
        "axe `label-content-name-mismatch` on a call detail page",
    ),
    (
        "Dataset from fewer than three conversations is refused",
        "Expected rule, the slice now uploads three calls",
        "`build()` on one call: `at least three independent components are required`",
    ),
    (
        "Visual comparison unstable: late table rows and scores rewritten as times",
        "Fixed in the suite (`stabilise`)",
        "two runs now differ by 0 pixels",
    ),
]


def outcomes(junit: Path) -> dict[str, tuple[str, float, str]]:
    result = {}
    for case in ET.parse(junit).getroot().iter("testcase"):
        file = case.get("classname", "").replace(".", "/") + ".py"
        node = f"{file}::{case.get('name')}"
        state, detail = "passed", ""
        for tag in ("failure", "error", "skipped"):
            found = case.find(tag)
            if found is not None:
                state = {"failure": "failed", "error": "failed", "skipped": "skipped"}[tag]
                detail = (found.get("message") or "")[:160]
        # Parametrized cases fold into their test: it passes only if every case passed.
        node = node.split("[", 1)[0]
        took = float(case.get("time", 0))
        if node in result:
            rank = {"failed": 2, "skipped": 1, "passed": 0}
            before = result[node]
            state = state if rank[state] >= rank[before[0]] else before[0]
            detail = detail or before[2]
            took += before[1]
        result[node] = (state, took, detail)
    return result


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--junit", type=Path, required=True)
    parser.add_argument("--ui", type=Path, required=True)
    parser.add_argument("--flows", type=Path, default=Path("tests/e2e/flows.json"))
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args(argv)
    flows = json.loads(args.flows.read_text(encoding="utf-8"))
    ran = outcomes(args.junit)
    ui = json.loads(args.ui.read_text(encoding="utf-8"))
    head = subprocess.run(
        ["git", "rev-parse", "--short", "HEAD"], capture_output=True, text=True
    ).stdout.strip()
    lines = [
        "# End-to-end results",
        "",
        f"Generated {datetime.now(UTC):%Y-%m-%d %H:%M} UTC from HEAD `{head}` plus the working tree, by "
        "`scripts/e2e_report.py`. A skipped test is **not** evidence of success.",
        "",
        "## Critical flows (pytest, real API on PostgreSQL)",
        "",
        "| Flow | Passed | Skipped | Failed | Seconds | Demonstrated |",
        "|---|---|---|---|---|---|",
    ]
    detail_rows = []
    totals = {"passed": 0, "skipped": 0, "failed": 0, "missing": 0}
    durations = []
    for flow, nodes in flows.items():
        count = {"passed": 0, "skipped": 0, "failed": 0, "missing": 0}
        seconds = 0.0
        for node in nodes:
            state, took, detail = ran.get(node, ("missing", 0.0, "not collected"))
            count[state] += 1
            seconds += took
            durations.append(took)
            detail_rows.append(f"| {flow} | `{node}` | {state} | {took:.2f} | {detail} |")
        for key in totals:
            totals[key] += count[key]
        shown = count["passed"] == len(nodes)
        lines.append(
            f"| {flow} | {count['passed']} | {count['skipped']} | {count['failed'] + count['missing']} | {seconds:.1f} | {'Yes' if shown else '**No**'} |"
        )
    all_cases = list(ran.values())
    lines += [
        "",
        f"Flow tests: {totals['passed']} passed, {totals['skipped']} skipped, {totals['failed']} failed, {totals['missing']} not collected "
        f"(a test serving two flows is counted in each). Average duration {sum(durations) / max(1, len(durations)):.2f} s per flow test.",
        f"Whole run: {sum(1 for s in all_cases if s[0] == 'passed')} passed, {sum(1 for s in all_cases if s[0] == 'skipped')} skipped, "
        f"{sum(1 for s in all_cases if s[0] == 'failed')} failed, {sum(s[1] for s in all_cases):.1f} s.",
        "",
        "## Browser suite (Playwright, Chrome, axe)",
        "",
        f"{ui['summary']['checks']} checks, {ui['summary']['failed']} failed. Visual: {', '.join(ui['summary']['visual'])}. "
        f"Self-test: an injected pink recolour changed {ui.get('visualSelfTest', 0) * 100:.1f} % of pixels and was caught.",
        "",
        "| Check | Result | Detail | Seconds |",
        "|---|---|---|---|",
    ]
    for check in ui["checks"]:
        lines.append(
            f"| {check['name']} | {'pass' if check['ok'] else '**fail**'} | {str(check['detail'])[:140]} | {ui['durations'].get(check['name'], '')} |"
        )
    lines += [
        "",
        "### Role × route matrix",
        "",
        "| Route | agent | supervisor | admin |",
        "|---|---|---|---|",
    ]
    matrix = ui.get("matrix", {})
    for route in matrix.get("admin") or {}:
        cells = []
        for role in ("agent", "supervisor", "admin"):
            cell = matrix.get(role, {}).get(route, {})
            cells.append(
                ("restricted" if cell.get("denied") else "shown")
                + (" ⚠ " + cell["alerts"][0] if cell.get("alerts") else "")
            )
        lines.append(f"| {route} | " + " | ".join(cells) + " |")
    lines += [
        "",
        "## Failures found by this suite",
        "",
        "| Failure | Outcome | Reproduce |",
        "|---|---|---|",
    ]
    lines += [f"| {a} | {b} | {c} |" for a, b, c in FOUND]
    lines += ["", "## Uncovered paths", "", "| Path | Why |", "|---|---|"]
    lines += [f"| {a} | {b} |" for a, b in UNCOVERED]
    lines += [
        "",
        f"Uncovered path count: **{len(UNCOVERED)}**.",
        "",
        "## Every flow test",
        "",
        "| Flow | Test | Result | Seconds | Message |",
        "|---|---|---|---|---|",
        *detail_rows,
        "",
        "## Environment and commands",
        "",
        f"- Host: {platform.system()} {platform.release()}; tests in Docker `project28-test-runner:py311` (Python 3.11) "
        "against the isolated PostgreSQL test database; browser: Chrome via Playwright.",
        "- `sh .local/ds.sh -m pytest <flow tests> --junitxml docs/reports/e2e/pytest.xml` (test database URL files via `DS_ARGS`)",
        "- `node tests/e2e/ui_release.mjs` against `sh .local/preview.sh 42 8813 step36`",
        "- `python -m scripts.e2e_report --junit … --ui … --output docs/reports/E2E_RESULTS.md`",
    ]
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_bytes(("\n".join(lines) + "\n").encode("utf-8"))
    print(f"{totals} -> {args.output}")


if __name__ == "__main__":
    main()
