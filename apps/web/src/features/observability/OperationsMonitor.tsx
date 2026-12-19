import type { ObservabilitySummary } from "../../lib/api/generated";
import { useApiQuery } from "../../lib/api/queries";
import { Pending, QueryProblem } from "../workspace/shared";
import "./observability.css";

type Alarm = ObservabilitySummary["alarms"][number];
type Indicator = ObservabilitySummary["indicators"][number];
type Trace = ObservabilitySummary["traces"][number];

const STAGE_LABEL: Record<string, string> = {
    request: "API request",
    queue: "Queue",
    audio: "Audio",
    asr: "Transcription",
    graph: "Analysis graph",
    rag: "Policy retrieval",
    training: "Training",
    live: "Live calls",
};
const ALARM_LABEL: Record<string, string> = {
    job_p95_seconds: "Job duration (p95)",
    job_error_rate: "Failed jobs",
    request_error_rate: "API server errors",
    gpu_memory_ratio: "GPU memory",
    measured_wer: "Measured word error rate",
};
const INDICATOR_LABEL: Record<Indicator["name"], string> = {
    confidence_drop: "Transcription confidence drop",
    language_psi: "Language mix change (PSI)",
    review_share_increase: "More calls sent to review",
};

function percent(value: number | null | undefined): string {
    return value === null || value === undefined
        ? "Not measured"
        : `${(value * 100).toFixed(1)} %`;
}

function retention(seconds: number): string {
    return seconds >= 172800
        ? `${Math.round(seconds / 86400)} days`
        : `${Math.round(seconds / 60)} minutes`;
}

function ms(value: number | null | undefined): string {
    if (value === null || value === undefined) return "—";
    return value >= 1000
        ? `${(value / 1000).toFixed(2)} s`
        : `${value.toFixed(0)} ms`;
}

function StateBadge({ state }: { state: Alarm["state"] | Indicator["state"] }) {
    const text = {
        firing: "Firing",
        flagged: "Flagged",
        normal: "Normal",
        insufficient_data: "Not enough data",
    }[state];
    const tone =
        state === "firing" || state === "flagged"
            ? "failed"
            : state === "normal"
              ? "positive"
              : "neutral";
    return <span className={`pill ${tone}`}>{text}</span>;
}

function Tile({
    label,
    value,
    detail,
}: {
    label: string;
    value: string;
    detail: string;
}) {
    return (
        <div className="obs-tile">
            <p className="obs-tile-label">{label}</p>
            <p className="obs-tile-value">{value}</p>
            <p className="obs-tile-detail">{detail}</p>
        </div>
    );
}

function Waterfall({ trace }: { trace: Trace }) {
    const total = Math.max(trace.total_ms, 1);
    return (
        <li className="obs-trace">
            <div className="obs-trace-head">
                <code title={trace.correlation_id}>
                    {trace.correlation_id.replaceAll("-", "").slice(0, 8)}
                </code>
                <span>{new Date(trace.started_at).toLocaleTimeString()}</span>
                <span>{ms(trace.total_ms)}</span>
                <span
                    className={`pill ${trace.status === "ok" ? "positive" : "failed"}`}
                >
                    {trace.status === "ok"
                        ? "OK"
                        : trace.outcome === "failed"
                          ? "Failed"
                          : "Error"}
                </span>
            </div>
            <ol className="obs-spans" aria-label="Stages in this trace">
                {trace.spans.slice(0, 16).map((item, index) => (
                    <li key={index} className="obs-span">
                        <span className="obs-span-label">
                            {STAGE_LABEL[item.stage] ?? item.stage}
                            <small>{item.name}</small>
                        </span>
                        <span className="obs-span-track" aria-hidden="true">
                            <span
                                className={`obs-span-bar ${item.status}`}
                                style={{
                                    left: `${(item.offset_ms / total) * 100}%`,
                                    width: `max(2px, ${(item.duration_ms / total) * 100}%)`,
                                }}
                            />
                        </span>
                        <span className="obs-span-time">
                            {ms(item.duration_ms)}
                        </span>
                    </li>
                ))}
            </ol>
        </li>
    );
}

export function OperationsMonitor() {
    const query = useApiQuery<ObservabilitySummary>(
        "/api/v1/observability/summary",
        "ObservabilitySummary",
    );
    if (query.isError)
        return <QueryProblem error={query.error} retry={query.refetch} />;
    if (!query.data) return <Pending />;
    const data = query.data;
    const maxP95 = Math.max(1, ...data.stages.map((s) => s.p95_ms ?? 0));
    const gpu = data.resources;
    return (
        <section className="panel obs-panel" aria-labelledby="obs-title">
            <div className="section-title">
                <div>
                    <p className="eyebrow">OPERATIONS MONITORING</p>
                    <h2 id="obs-title">What this service measured</h2>
                    <p className="obs-note">
                        Timings and outcomes from this API process, kept for{" "}
                        {retention(data.policy.retention_seconds)}. No audio,
                        transcript or customer field is recorded.
                    </p>
                </div>
                <button
                    className="secondary-button"
                    disabled={query.isFetching}
                    onClick={() => void query.refetch()}
                >
                    Refresh
                </button>
            </div>
            <div className="obs-tiles" data-testid="obs-tiles">
                <Tile
                    label="Job duration (p95)"
                    value={
                        data.jobs.p95_seconds === null
                            ? "Not measured"
                            : `${data.jobs.p95_seconds.toFixed(1)} s`
                    }
                    detail={`${data.jobs.finished} finished jobs; window of ${data.jobs.sample}`}
                />
                <Tile
                    label="Failed jobs"
                    value={percent(data.jobs.error_rate)}
                    detail={`${data.jobs.failed} failed · ${data.jobs.queued} queued · ${data.jobs.running} running`}
                />
                <Tile
                    label="API server errors"
                    value={percent(data.request_error_rate)}
                    detail={`${data.requests} requests traced`}
                />
                <Tile
                    label="GPU"
                    value={
                        gpu.gpu_utilization_percent === null
                            ? "Not available"
                            : `${gpu.gpu_utilization_percent} % busy`
                    }
                    detail={
                        gpu.gpu_memory_used_mb === null
                            ? "No NVIDIA device visible to this process"
                            : `${gpu.gpu_memory_used_mb} / ${gpu.gpu_memory_total_mb} MB in use`
                    }
                />
            </div>
            <div className="obs-grid">
                <div>
                    <h3>Time per stage</h3>
                    <div className="table-scroll">
                        <table className="obs-stages">
                            <caption className="sr-only">
                                Duration per traced stage, 50th and 95th
                                percentile
                            </caption>
                            <thead>
                                <tr>
                                    <th scope="col">Stage</th>
                                    <th scope="col">Spans</th>
                                    <th scope="col">Errors</th>
                                    <th scope="col">p50</th>
                                    <th scope="col">p95</th>
                                </tr>
                            </thead>
                            <tbody>
                                {data.stages.map((stage) => (
                                    <tr key={stage.stage}>
                                        <th scope="row">
                                            {STAGE_LABEL[stage.stage] ??
                                                stage.stage}
                                        </th>
                                        <td>{stage.count}</td>
                                        <td>{stage.errors}</td>
                                        <td>{ms(stage.p50_ms)}</td>
                                        <td>
                                            <span className="obs-p95">
                                                <span
                                                    className="obs-p95-bar"
                                                    aria-hidden="true"
                                                    style={{
                                                        width: `${((stage.p95_ms ?? 0) / maxP95) * 100}%`,
                                                    }}
                                                />
                                                {ms(stage.p95_ms)}
                                            </span>
                                        </td>
                                    </tr>
                                ))}
                            </tbody>
                        </table>
                    </div>
                </div>
                <div>
                    <h3>Alarms</h3>
                    <ul className="obs-alarms" data-testid="obs-alarms">
                        {data.alarms.map((alarm) => (
                            <li key={alarm.name}>
                                <span>
                                    {ALARM_LABEL[alarm.name] ?? alarm.name}
                                    <small>
                                        {alarm.value === null
                                            ? "no value"
                                            : alarm.value}{" "}
                                        · limit {alarm.threshold} ·{" "}
                                        {alarm.samples} samples
                                    </small>
                                </span>
                                <StateBadge state={alarm.state} />
                            </li>
                        ))}
                    </ul>
                </div>
            </div>
            <h3>Recent traces</h3>
            {data.traces.length === 0 ? (
                <p className="obs-note">No trace in the retention window.</p>
            ) : (
                <ul className="obs-traces" data-testid="obs-traces">
                    {data.traces.slice(0, 5).map((trace) => (
                        <Waterfall key={trace.correlation_id} trace={trace} />
                    ))}
                </ul>
            )}
            <div className="obs-grid">
                <div>
                    <h3>Measured error (verified labels)</h3>
                    {data.measured_wer.length === 0 ? (
                        <p className="obs-note">
                            No approved transcript correction yet, so word error
                            rate is not measured.
                        </p>
                    ) : (
                        <table className="obs-stages">
                            <thead>
                                <tr>
                                    <th scope="col">Model version</th>
                                    <th scope="col">Reviewed calls</th>
                                    <th scope="col">Words</th>
                                    <th scope="col">WER</th>
                                </tr>
                            </thead>
                            <tbody>
                                {data.measured_wer.map((row) => (
                                    <tr key={row.model_version_id ?? "none"}>
                                        <th scope="row">
                                            {row.model_version_id?.slice(
                                                0,
                                                8,
                                            ) ?? "Unregistered"}
                                        </th>
                                        <td>{row.reviewed_calls}</td>
                                        <td>{row.reference_words}</td>
                                        <td>{percent(row.wer)}</td>
                                    </tr>
                                ))}
                            </tbody>
                        </table>
                    )}
                </div>
                <div>
                    <h3>Drift indicators (not proof of error)</h3>
                    <ul className="obs-alarms" data-testid="obs-indicators">
                        {data.indicators.map((item) => (
                            <li key={item.name}>
                                <span>
                                    {INDICATOR_LABEL[item.name]}
                                    <small>
                                        {item.value ?? "no value"} · limit{" "}
                                        {item.threshold} · {item.recent_calls}{" "}
                                        vs {item.reference_calls} calls
                                    </small>
                                </span>
                                <StateBadge state={item.state} />
                            </li>
                        ))}
                    </ul>
                </div>
            </div>
        </section>
    );
}
