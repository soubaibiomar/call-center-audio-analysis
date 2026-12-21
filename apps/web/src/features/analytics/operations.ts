import type {
    AnalyticsSummary,
    MetricValue,
    TrendBucket,
} from "../../lib/api/generated";

export type Filters = {
    date_from: string;
    date_to: string;
    language: string;
    team: string;
    agent_id: string;
    model_version_id: string;
};

export function defaultFilters(today = new Date()): Filters {
    const end = new Date(
        Date.UTC(
            today.getUTCFullYear(),
            today.getUTCMonth(),
            today.getUTCDate(),
        ),
    );
    const start = new Date(end.getTime() - 29 * 86400000);
    return {
        date_from: start.toISOString().slice(0, 10),
        date_to: end.toISOString().slice(0, 10),
        language: "",
        team: "",
        agent_id: "",
        model_version_id: "",
    };
}

/** Only non-empty filters are sent, so "all" never becomes an empty-string filter. */
export function query(filters: Filters, extra: Record<string, string> = {}) {
    const params = new URLSearchParams();
    for (const [key, value] of Object.entries({ ...filters, ...extra }))
        if (value) params.set(key, value);
    return params.toString();
}

export function percent(value: number | null | undefined): string {
    return value == null ? "No data" : `${(value * 100).toFixed(1)}%`;
}

/** Rate per bucket; null (a gap) when the denominator is zero, never 0%. */
export function rate(numerator: number, denominator: number): number | null {
    return denominator
        ? Math.round((numerator / denominator) * 1000) / 10
        : null;
}

export type TrendPoint = {
    bucket: string;
    ai_qa_coverage: number | null;
    review_coverage: number | null;
    ai_resolution: number | null;
    verified_resolution: number | null;
    comparable: boolean;
    calls: number;
};

export function trendPoints(trend: TrendBucket[]): TrendPoint[] {
    return trend.map((b) => ({
        bucket: b.bucket,
        ai_qa_coverage: rate(b.ai_qa_scored, b.analysed),
        review_coverage: rate(b.reviewed, b.analysed),
        ai_resolution: rate(b.ai_resolved, b.ai_resolution_known),
        verified_resolution: rate(b.verified_resolved, b.verified_known),
        comparable: b.comparable,
        calls: b.calls,
    }));
}

export function metricMap(summary: AnalyticsSummary) {
    return Object.fromEntries(summary.metrics.map((m) => [m.id, m])) as Record<
        string,
        MetricValue
    >;
}

export const SOURCE_LABEL: Record<MetricValue["source"], string> = {
    records: "Stored records",
    ai_estimate: "AI estimate",
    human_verified: "Human-verified",
};

/** Luminous studio teal / sky / slate / amber, contrast-checked on dark Tier 1 (≥ 3:1 for lines). */
export const SERIES = [
    {
        key: "review_coverage",
        label: "Human review coverage",
        color: "#2dd4bf",
        dash: "",
    },
    {
        key: "ai_qa_coverage",
        label: "AI QA coverage",
        color: "#38bdf8",
        dash: "6 4",
    },
    {
        key: "ai_resolution",
        label: "AI-estimated resolution",
        color: "#cbd5e1",
        dash: "2 3",
    },
    {
        key: "verified_resolution",
        label: "Verified resolution",
        color: "#fbbf24",
        dash: "",
    },
] as const;
