import { useState } from "react";
import { Link } from "react-router-dom";
import {
    CartesianGrid,
    Line,
    LineChart,
    ResponsiveContainer,
    XAxis,
    YAxis,
} from "recharts";
import type {
    AnalyticsCallPage,
    AnalyticsSummary,
    BreakdownRow,
    MetricValue,
} from "../../lib/api/generated";
import { useApiQuery } from "../../lib/api/queries";
import { reveal, revealChildren, settle } from "../../lib/motion";
import {
    Empty,
    Heading,
    Pending,
    QueryProblem,
    Status,
} from "../workspace/shared";
import {
    defaultFilters,
    metricMap,
    percent,
    query,
    SERIES,
    SOURCE_LABEL,
    trendPoints,
    type Filters,
} from "./operations";
import "./operations.css";

type Drill = { segment: string; title: string; extra: Record<string, string> };

const KPIS: { id: string; segment: string }[] = [
    { id: "human_review_coverage", segment: "reviewed" },
    { id: "ai_qa_coverage", segment: "ai_qa_scored" },
    { id: "verified_resolution_rate", segment: "verified_resolved" },
    { id: "ai_resolution_rate", segment: "ai_resolved" },
    { id: "reviewed_audio_minutes", segment: "reviewed" },
    { id: "review_turnaround", segment: "reviewed" },
];

function value(m: MetricValue): string {
    if (m.kind === "ratio") return percent(m.value);
    if (m.kind === "minutes") return `${m.value ?? 0} min`;
    if (m.kind === "hours")
        return m.n ? `${m.p50} h p50 · ${m.p95} h p95` : "No decided reviews";
    if (m.kind === "mean")
        return m.value == null ? "Withheld" : String(m.value);
    return String(m.value ?? 0);
}

function KpiCard({ m, onDrill }: { m: MetricValue; onDrill: () => void }) {
    return (
        <section className="panel kpi-card" aria-labelledby={`kpi-${m.id}`}>
            <div className="kpi-head">
                <h2 id={`kpi-${m.id}`}>{m.label}</h2>
                <span className={`pill source-${m.source}`}>
                    {SOURCE_LABEL[m.source]}
                </span>
            </div>
            <p className="kpi-value">{value(m)}</p>
            <p className="kpi-fraction">
                {m.kind === "ratio"
                    ? `${m.numerator ?? 0} of ${m.denominator ?? 0}`
                    : `n = ${m.n}`}
            </p>
            <details className="kpi-definition">
                <summary>Definition</summary>
                <p>
                    <strong>Counts:</strong> {m.numerator_definition}
                </p>
                {m.denominator_definition !== "—" && (
                    <p>
                        <strong>Out of:</strong> {m.denominator_definition}
                    </p>
                )}
                {m.note && <p className="muted">{m.note}</p>}
            </details>
            <button className="secondary-button compact" onClick={onDrill}>
                View calls
            </button>
        </section>
    );
}

function Breakdown({
    rows,
    dimension,
    onDrill,
}: {
    rows: BreakdownRow[];
    dimension: string;
    onDrill: (row: BreakdownRow) => void;
}) {
    if (!rows.length) return <p className="muted">No calls in this view.</p>;
    return (
        <div className="table-scroll">
            <table className="breakdown-table">
                <caption className="sr-only">
                    Counts and rates by {dimension}
                </caption>
                <thead>
                    <tr>
                        <th scope="col">{dimension}</th>
                        <th scope="col">Calls</th>
                        <th scope="col">Analysed</th>
                        <th scope="col">AI QA coverage</th>
                        <th scope="col">Review coverage</th>
                        <th scope="col">AI resolution</th>
                        <th scope="col">Verified resolution</th>
                        <th scope="col">Mean AI QA</th>
                    </tr>
                </thead>
                <tbody>
                    {rows.map((row) => (
                        <tr key={row.key}>
                            <th scope="row">
                                <button
                                    className="link-button"
                                    onClick={() => onDrill(row)}
                                >
                                    {row.label}
                                </button>
                            </th>
                            <td>{row.calls}</td>
                            <td>{row.analysed}</td>
                            <td>
                                {percent(
                                    row.analysed
                                        ? row.ai_qa_scored / row.analysed
                                        : null,
                                )}
                            </td>
                            <td>
                                {percent(
                                    row.analysed
                                        ? row.reviewed / row.analysed
                                        : null,
                                )}{" "}
                                <small>({row.reviewed})</small>
                            </td>
                            <td>
                                {percent(
                                    row.ai_resolution_known
                                        ? row.ai_resolved /
                                              row.ai_resolution_known
                                        : null,
                                )}
                            </td>
                            <td>
                                {percent(
                                    row.verified_known
                                        ? row.verified_resolved /
                                              row.verified_known
                                        : null,
                                )}{" "}
                                <small>(n={row.verified_known})</small>
                            </td>
                            <td>
                                {row.model_versions > 1
                                    ? "Mixed versions"
                                    : (row.ai_qa_mean ?? "—")}
                            </td>
                        </tr>
                    ))}
                </tbody>
            </table>
        </div>
    );
}

function DrillDown({
    drill,
    filters,
    close,
}: {
    drill: Drill;
    filters: Filters;
    close: () => void;
}) {
    const page = useApiQuery<AnalyticsCallPage>(
        `/api/v1/analytics/calls?${query(filters, { segment: drill.segment, limit: "100", ...drill.extra })}`,
        "AnalyticsCallPage",
    );
    return (
        <section
            ref={settle}
            className="panel drill-panel"
            aria-labelledby="drill-title"
        >
            <div className="section-title">
                <h2 id="drill-title">{drill.title}</h2>
                <button className="secondary-button compact" onClick={close}>
                    Close
                </button>
            </div>
            {page.isError ? (
                <QueryProblem error={page.error} retry={page.refetch} />
            ) : !page.data ? (
                <Pending />
            ) : (
                <>
                    <p className="field-hint" data-testid="drill-total">
                        {page.data.total} call(s) · showing{" "}
                        {page.data.items.length}
                    </p>
                    <div className="table-scroll">
                        <table>
                            <caption className="sr-only">
                                Calls behind the selected metric
                            </caption>
                            <thead>
                                <tr>
                                    <th scope="col">Call</th>
                                    <th scope="col">Processed (UTC)</th>
                                    <th scope="col">Agent</th>
                                    <th scope="col">Language</th>
                                    <th scope="col">Status</th>
                                    <th scope="col">AI resolution</th>
                                    <th scope="col">Verified</th>
                                </tr>
                            </thead>
                            <tbody>
                                {page.data.items.map((call) => (
                                    <tr key={call.call_id}>
                                        <th scope="row">
                                            <Link
                                                className="record-link"
                                                to={`/calls/${call.call_id}`}
                                            >
                                                {call.call_id.slice(0, 8)}…
                                            </Link>
                                        </th>
                                        <td>
                                            {call.processed_at
                                                .slice(0, 16)
                                                .replace("T", " ")}
                                        </td>
                                        <td>{call.agent_name}</td>
                                        <td>{call.language}</td>
                                        <td>
                                            <Status value={call.status} />
                                        </td>
                                        <td>{call.ai_resolution ?? "—"}</td>
                                        <td>
                                            {call.verified_resolution ??
                                                (call.review_state
                                                    ? `Review ${call.review_state}`
                                                    : "Not reviewed")}
                                        </td>
                                    </tr>
                                ))}
                            </tbody>
                        </table>
                    </div>
                </>
            )}
        </section>
    );
}

export function OperationsPage() {
    const [draft, setDraft] = useState<Filters>(() => defaultFilters());
    const [filters, setFilters] = useState<Filters>(draft);
    const [tab, setTab] = useState("team");
    const [drill, setDrill] = useState<Drill | null>(null);
    const summary = useApiQuery<AnalyticsSummary>(
        `/api/v1/analytics/summary?${query(filters)}`,
        "AnalyticsSummary",
    );
    const data = summary.data;
    const operator = data?.role === "supervisor" || data?.role === "admin";
    const tabs = (
        operator
            ? [
                  ["team", "Team", data?.by_team],
                  ["agent", "Agent", data?.by_agent],
                  ["language", "Language", data?.by_language],
                  ["model_version", "Model version", data?.by_model_version],
              ]
            : [
                  ["language", "Language", data?.by_language],
                  ["model_version", "Model version", data?.by_model_version],
              ]
    ) as [string, string, BreakdownRow[] | undefined][];
    const active = tabs.find(([key]) => key === tab) ??
        tabs[0] ?? ["language", "Language", []];
    const m = data ? metricMap(data) : {};
    const points = data ? trendPoints(data.trend) : [];
    const options = (rows?: BreakdownRow[]) =>
        (rows ?? []).map((row) => (
            <option key={row.key} value={row.key}>
                {row.label}
            </option>
        ));
    return (
        <>
            <Heading title="Operations analytics">
                Coverage, review and outcome measures with their exact
                denominators. AI estimates and human-verified outcomes are kept
                apart.
            </Heading>
            <form
                className="panel filter-bar"
                aria-label="Analytics filters"
                onSubmit={(e) => {
                    e.preventDefault();
                    setFilters(draft);
                    setDrill(null);
                }}
            >
                <label>
                    From (UTC)
                    <input
                        type="date"
                        value={draft.date_from}
                        max={draft.date_to}
                        onChange={(e) =>
                            setDraft({ ...draft, date_from: e.target.value })
                        }
                    />
                </label>
                <label>
                    To (UTC)
                    <input
                        type="date"
                        value={draft.date_to}
                        min={draft.date_from}
                        onChange={(e) =>
                            setDraft({ ...draft, date_to: e.target.value })
                        }
                    />
                </label>
                <label>
                    Language
                    <select
                        value={draft.language}
                        onChange={(e) =>
                            setDraft({ ...draft, language: e.target.value })
                        }
                    >
                        <option value="">All languages</option>
                        {options(data?.by_language)}
                    </select>
                </label>
                {operator && (
                    <>
                        <label>
                            Team
                            <select
                                value={draft.team}
                                onChange={(e) =>
                                    setDraft({ ...draft, team: e.target.value })
                                }
                            >
                                <option value="">All teams</option>
                                {options(data?.by_team)}
                            </select>
                        </label>
                        <label>
                            Agent
                            <select
                                value={draft.agent_id}
                                onChange={(e) =>
                                    setDraft({
                                        ...draft,
                                        agent_id: e.target.value,
                                    })
                                }
                            >
                                <option value="">All agents</option>
                                {options(data?.by_agent)}
                            </select>
                        </label>
                    </>
                )}
                <label>
                    Model version
                    <select
                        value={draft.model_version_id}
                        onChange={(e) =>
                            setDraft({
                                ...draft,
                                model_version_id: e.target.value,
                            })
                        }
                    >
                        <option value="">All versions</option>
                        {options(data?.by_model_version)}
                    </select>
                </label>
                <div className="filter-actions">
                    <button className="button" type="submit">
                        Apply filters
                    </button>
                    <button
                        className="secondary-button"
                        type="button"
                        onClick={() => {
                            const reset = defaultFilters();
                            setDraft(reset);
                            setFilters(reset);
                            setDrill(null);
                        }}
                    >
                        Reset
                    </button>
                </div>
            </form>
            {summary.isError ? (
                <QueryProblem error={summary.error} retry={summary.refetch} />
            ) : !data ? (
                <Pending />
            ) : (
                <>
                    <p className="scope-label" data-testid="reconciliation">
                        Scope:{" "}
                        {data.scope === "tenant"
                            ? "your tenant"
                            : "your own calls"}{" "}
                        · {data.reconciliation.calls_total} calls (
                        {Object.entries(data.reconciliation.by_status)
                            .map(([status, count]) => `${count} ${status}`)
                            .join(", ") || "none"}
                        ) ·{" "}
                        {data.reconciliation.status_sum_matches &&
                        data.reconciliation.trend_sum_matches
                            ? "totals reconcile"
                            : "totals do not reconcile"}{" "}
                        · {data.filters.date_from} to {data.filters.date_to} UTC
                        · computed{" "}
                        {data.generated_at.slice(0, 16).replace("T", " ")}
                    </p>
                    {data.reconciliation.calls_total === 0 ? (
                        <Empty title="No calls in this window">
                            Widen the dates or clear filters. Rates stay empty
                            instead of showing 0%.
                        </Empty>
                    ) : null}
                    <div ref={revealChildren} className="kpi-grid">
                        {KPIS.flatMap(({ id, segment }) => {
                            const kpi = m[id];
                            return kpi
                                ? [
                                      <KpiCard
                                          key={id}
                                          m={kpi}
                                          onDrill={() =>
                                              setDrill({
                                                  segment,
                                                  title: `Calls behind “${kpi.label}”`,
                                                  extra: {},
                                              })
                                          }
                                      />,
                                  ]
                                : [];
                        })}
                    </div>
                    <section
                        ref={reveal}
                        className="panel chart-panel trend-panel"
                    >
                        <p className="eyebrow">
                            {data.bucket === "day" ? "DAILY" : "WEEKLY"} · UTC ·
                            PERCENT OF EACH DENOMINATOR
                        </p>
                        <h2>Coverage and outcome trends</h2>
                        {data.mixed_model_versions && (
                            <p className="notice caution-note" role="note">
                                Several analysis model versions are in this
                                range. Buckets marked “mixed” are not directly
                                comparable for AI estimates; the blended AI QA
                                mean is withheld.
                            </p>
                        )}
                        <ul className="chart-legend" aria-label="Chart legend">
                            {SERIES.map((s) => (
                                <li key={s.key}>
                                    <svg
                                        width="28"
                                        height="10"
                                        aria-hidden="true"
                                    >
                                        <line
                                            x1="0"
                                            y1="5"
                                            x2="28"
                                            y2="5"
                                            stroke={s.color}
                                            strokeWidth="3"
                                            strokeDasharray={s.dash}
                                        />
                                    </svg>
                                    {s.label}
                                </li>
                            ))}
                        </ul>
                        <figure
                            className="chart-frame"
                            aria-label="Rates per bucket; gaps mean no denominator. Exact values are in the table below."
                        >
                            <ResponsiveContainer width="100%" height="100%">
                                <LineChart data={points} accessibilityLayer>
                                    <CartesianGrid
                                        vertical={false}
                                        stroke="var(--chart-grid)"
                                    />
                                    <XAxis
                                        dataKey="bucket"
                                        tickFormatter={(d) =>
                                            String(d).slice(5)
                                        }
                                        stroke="var(--chart-axis)"
                                        tick={{ fontSize: 12, fill: "var(--chart-tick)" }}
                                        minTickGap={24}
                                    />
                                    <YAxis
                                        domain={[0, 100]}
                                        unit="%"
                                        width={42}
                                        stroke="var(--chart-axis)"
                                        tick={{ fontSize: 12, fill: "var(--chart-tick)" }}
                                    />
                                    {SERIES.map((s) => (
                                        <Line
                                            key={s.key}
                                            dataKey={s.key}
                                            name={s.label}
                                            stroke={s.color}
                                            strokeWidth={2.5}
                                            strokeDasharray={s.dash}
                                            dot={{ r: 3 }}
                                            connectNulls={false}
                                            isAnimationActive={false}
                                        />
                                    ))}
                                </LineChart>
                            </ResponsiveContainer>
                        </figure>
                        <details>
                            <summary>View trend data table</summary>
                            <div className="table-scroll">
                                <table>
                                    <caption className="sr-only">
                                        Trend values per bucket
                                    </caption>
                                    <thead>
                                        <tr>
                                            <th scope="col">Bucket</th>
                                            <th scope="col">Calls</th>
                                            {SERIES.map((s) => (
                                                <th scope="col" key={s.key}>
                                                    {s.label}
                                                </th>
                                            ))}
                                            <th scope="col">Comparable</th>
                                        </tr>
                                    </thead>
                                    <tbody>
                                        {points.map((p) => (
                                            <tr key={p.bucket}>
                                                <th scope="row">{p.bucket}</th>
                                                <td>{p.calls}</td>
                                                {SERIES.map((s) => (
                                                    <td key={s.key}>
                                                        {p[s.key] == null
                                                            ? "—"
                                                            : `${p[s.key]}%`}
                                                    </td>
                                                ))}
                                                <td>
                                                    {p.comparable ? (
                                                        "Yes"
                                                    ) : (
                                                        <span className="pill caution">
                                                            Mixed
                                                        </span>
                                                    )}
                                                </td>
                                            </tr>
                                        ))}
                                    </tbody>
                                </table>
                            </div>
                        </details>
                    </section>
                    <section className="panel breakdown-panel">
                        <div className="section-title">
                            <h2>Breakdown</h2>
                            <fieldset className="segmented">
                                <legend className="sr-only">
                                    Breakdown dimension
                                </legend>
                                {tabs.map(([key, label]) => (
                                    <button
                                        key={key}
                                        type="button"
                                        aria-pressed={active[0] === key}
                                        onClick={() => setTab(key)}
                                    >
                                        {label}
                                    </button>
                                ))}
                            </fieldset>
                        </div>
                        <Breakdown
                            rows={active[2] ?? []}
                            dimension={active[1]}
                            onDrill={(row) =>
                                setDrill({
                                    segment: "all",
                                    title: `${active[1]}: ${row.label}`,
                                    extra:
                                        active[0] === "team"
                                            ? { team: row.key }
                                            : active[0] === "agent"
                                              ? { agent_id: row.key }
                                              : active[0] === "language"
                                                ? { language: row.key }
                                                : { model_version_id: row.key },
                                })
                            }
                        />
                        {!operator && (
                            <p className="field-hint">
                                Agent and team comparisons are available to
                                supervisors and administrators only.
                            </p>
                        )}
                    </section>
                    {drill && (
                        <DrillDown
                            drill={drill}
                            filters={filters}
                            close={() => setDrill(null)}
                        />
                    )}
                </>
            )}
        </>
    );
}
