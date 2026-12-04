import { fireEvent, render, screen, within } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { beforeEach, expect, it, vi } from "vitest";
import type { AnalyticsSummary, MetricValue } from "../../lib/api/generated";
import {
    defaultFilters,
    percent,
    query,
    rate,
    trendPoints,
} from "./operations";

const calls = vi.hoisted(() => ({
    paths: [] as string[],
    data: {} as Record<string, unknown>,
}));
vi.mock("../../lib/api/queries", () => ({
    useApiQuery: (path: string) => {
        calls.paths.push(path);
        const key = path.split("?")[0] ?? path;
        return { data: calls.data[key], isError: false, refetch: vi.fn() };
    },
}));

import { OperationsPage } from "./OperationsPage";

function metric(
    id: string,
    source: MetricValue["source"],
    kind: MetricValue["kind"],
    extra: Partial<MetricValue> = {},
): MetricValue {
    return {
        id,
        label: id,
        kind,
        source,
        numerator_definition: `${id} numerator`,
        denominator_definition: "analysed calls",
        n: 7,
        ...extra,
    };
}

const row = (key: string, label: string) => ({
    key,
    label,
    calls: 4,
    analysed: 3,
    ai_qa_scored: 3,
    reviewed: 2,
    ai_resolution_known: 3,
    ai_resolved: 1,
    verified_known: 2,
    verified_resolved: 1,
    ai_qa_mean: 3,
    model_versions: 1,
});

function summary(role: AnalyticsSummary["role"]): AnalyticsSummary {
    const operator = role !== "agent";
    return {
        scope: operator ? "tenant" : "owned_calls",
        role,
        filters: { date_from: "2026-10-05", date_to: "2026-10-09" },
        bucket: "day",
        timezone: "UTC",
        metrics: [
            metric("human_review_coverage", "human_verified", "ratio", {
                numerator: 4,
                denominator: 7,
                value: 0.5714,
            }),
            metric("ai_qa_coverage", "ai_estimate", "ratio", {
                numerator: 6,
                denominator: 7,
                value: 0.8571,
            }),
            metric("verified_resolution_rate", "human_verified", "ratio", {
                numerator: 0,
                denominator: 0,
                value: null,
            }),
            metric("ai_resolution_rate", "ai_estimate", "ratio", {
                numerator: 3,
                denominator: 6,
                value: 0.5,
            }),
            metric("reviewed_audio_minutes", "human_verified", "minutes", {
                value: 4.25,
            }),
            metric("review_turnaround", "records", "hours", {
                n: 4,
                p50: 2,
                p95: 26,
            }),
        ],
        trend: [
            {
                bucket: "2026-10-05",
                calls: 2,
                analysed: 2,
                ai_qa_scored: 2,
                reviewed: 2,
                ai_resolution_known: 2,
                ai_resolved: 1,
                verified_known: 2,
                verified_resolved: 1,
                model_versions: 1,
                comparable: true,
            },
            {
                bucket: "2026-10-06",
                calls: 0,
                analysed: 0,
                ai_qa_scored: 0,
                reviewed: 0,
                ai_resolution_known: 0,
                ai_resolved: 0,
                verified_known: 0,
                verified_resolved: 0,
                model_versions: 0,
                comparable: true,
            },
            {
                bucket: "2026-10-07",
                calls: 2,
                analysed: 1,
                ai_qa_scored: 0,
                reviewed: 1,
                ai_resolution_known: 1,
                ai_resolved: 1,
                verified_known: 1,
                verified_resolved: 0,
                model_versions: 2,
                comparable: false,
            },
        ],
        by_agent: operator ? [row("a1", "Agent One")] : [],
        by_team: operator ? [row("North", "North")] : [],
        by_language: [row("fr", "fr")],
        by_model_version: [row("unknown", "unknown")],
        reconciliation: {
            calls_total: 8,
            by_status: { completed: 6, flagged_for_review: 1, failed: 1 },
            status_sum_matches: true,
            trend_sum_matches: true,
        },
        mixed_model_versions: true,
        generated_at: "2026-12-04T10:00:00Z",
    };
}

beforeEach(() => {
    calls.paths = [];
    calls.data = {};
});

it("helpers keep empty denominators empty and drop blank filters", () => {
    expect(rate(0, 0)).toBeNull();
    expect(rate(1, 3)).toBe(33.3);
    expect(percent(null)).toBe("No data");
    expect(percent(0)).toBe("0.0%");
    const filters = {
        ...defaultFilters(new Date("2026-12-04T15:00:00Z")),
        team: "North",
    };
    expect(filters.date_from).toBe("2026-11-05");
    expect(query(filters, { segment: "reviewed" })).toBe(
        "date_from=2026-11-05&date_to=2026-12-04&team=North&segment=reviewed",
    );
    const points = trendPoints(summary("admin").trend);
    expect(points[1]?.review_coverage).toBeNull(); // empty bucket is a gap, not 0%
    expect(points[2]).toMatchObject({ ai_qa_coverage: 0, comparable: false });
});

it("shows fractions, sources, reconciliation and the mixed-version warning", () => {
    calls.data["/api/v1/analytics/summary"] = summary("supervisor");
    render(
        <MemoryRouter>
            <OperationsPage />
        </MemoryRouter>,
    );
    const review = screen.getByRole("region", {
        name: "human_review_coverage",
    });
    expect(review.textContent).toContain("57.1%");
    expect(review.textContent).toContain("4 of 7");
    expect(review.textContent).toContain("Human-verified");
    const verified = screen.getByRole("region", {
        name: "verified_resolution_rate",
    });
    expect(verified.textContent).toContain("No data");
    expect(screen.getByTestId("reconciliation").textContent).toContain(
        "totals reconcile",
    );
    expect(screen.getByRole("note").textContent).toContain("model versions");
    expect(
        screen.getByRole("list", { name: "Chart legend" }).textContent,
    ).toContain("Verified resolution");
    expect(screen.getByLabelText("Team")).toBeTruthy();
    expect(
        screen
            .getByRole("button", { name: "Team" })
            .getAttribute("aria-pressed"),
    ).toBe("true");
});

it("drill-down requests the metric's own segment with the current filters", () => {
    calls.data["/api/v1/analytics/summary"] = summary("admin");
    calls.data["/api/v1/analytics/calls"] = {
        segment: "reviewed",
        total: 4,
        limit: 100,
        offset: 0,
        items: [],
    };
    render(
        <MemoryRouter>
            <OperationsPage />
        </MemoryRouter>,
    );
    const card = screen.getByRole("region", { name: "human_review_coverage" });
    fireEvent.click(within(card).getByRole("button", { name: "View calls" }));
    expect(calls.paths.at(-1)).toContain("/api/v1/analytics/calls?");
    expect(calls.paths.at(-1)).toContain("segment=reviewed");
    expect(screen.getByTestId("drill-total").textContent).toContain(
        "4 call(s)",
    );
    fireEvent.click(screen.getByRole("button", { name: "North" }));
    expect(calls.paths.at(-1)).toContain("team=North");
});

it("agents get no team or agent comparisons", () => {
    calls.data["/api/v1/analytics/summary"] = summary("agent");
    render(
        <MemoryRouter>
            <OperationsPage />
        </MemoryRouter>,
    );
    expect(screen.queryByLabelText("Team")).toBeNull();
    expect(screen.queryByRole("button", { name: "Agent" })).toBeNull();
    expect(
        screen.getByText(/supervisors and administrators only/),
    ).toBeTruthy();
});
