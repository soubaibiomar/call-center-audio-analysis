import { useState } from "react";
import { useSession } from "../../app/auth";
import type { LatencyReport, LatencyStage } from "../../lib/api/generated";
import { sendResource } from "../../lib/api/client";
import { useApiQuery } from "../../lib/api/queries";
import { QueryProblem } from "../workspace/shared";
import type { ClientTimings } from "./transport";

/** Nearest-rank percentile, matching the server's definition. */
export function percentile(values: number[], p: number): number | null {
    if (!values.length) return null;
    const ordered = [...values].sort((a, b) => a - b);
    return (
        ordered[Math.max(1, Math.ceil((p * ordered.length) / 100)) - 1] ?? null
    );
}

const LABELS: Record<string, string> = {
    audio_ingress: "Audio upload handling",
    vad: "Speech detection (per frame)",
    queue_wait: "Queue wait before decoding",
    partial_asr: "Decoder time, provisional",
    stable_asr: "Decoder time, final",
    asr_ready_to_event: "Window ready → transcript event",
    final_ready_to_event: "Stable transcript lag (final)",
    retrieval: "Policy retrieval",
    generation: "Suggestion drafting",
    suggestion_total: "Final row → suggestion",
    event_delivery: "Event → WebSocket send",
};

const MODES: Record<string, string> = {
    full: "Full: all live features on configured devices",
    assist_extractive: "Suggestions quote policies; local LLM phrasing off",
    assist_paused: "Suggestions paused to protect transcription",
    asr_cpu: "GPU constrained: transcription on CPU, suggestions paused",
    analysis_paused: "Analysis paused; the call continues",
};

function ms(value: number | null | undefined): string {
    if (value == null) return "—";
    return value >= 1000
        ? `${(value / 1000).toFixed(2)} s`
        : `${Math.round(value)} ms`;
}

function Row({ stage }: { stage: LatencyStage }) {
    return (
        <tr>
            <th scope="row">{LABELS[stage.stage] ?? stage.stage}</th>
            <td>{stage.n}</td>
            <td>{ms(stage.p50_ms)}</td>
            <td>{ms(stage.p95_ms)}</td>
            <td>{ms(stage.p99_ms)}</td>
            <td>{ms(stage.max_ms)}</td>
        </tr>
    );
}

export function LatencyPanel({
    timings,
    jitterMs,
}: {
    timings?: ClientTimings;
    jitterMs: number | null;
}) {
    const [open, setOpen] = useState(false);
    const { accessToken } = useSession();
    const [restoreError, setRestoreError] = useState("");
    const report = useApiQuery<LatencyReport>(
        "/api/v1/live/latency",
        "LatencyReport",
        open,
        3000,
    );
    const data = report.data;
    const delivery = timings?.deliveryMs ?? [];
    const upload = timings?.uploadMs ?? [];
    const lag = data?.stages.find((s) => s.stage === "final_ready_to_event");
    const decode = data?.stages.find((s) => s.stage === "stable_asr");
    return (
        <details
            className="panel latency-panel"
            data-testid="latency-panel"
            onToggle={(e) => setOpen(e.currentTarget.open)}
        >
            <summary>
                <span>
                    <span className="eyebrow">DEVELOPER DIAGNOSTICS</span>
                    <strong>Live latency and GPU</strong>
                </span>
                <span className="pill neutral">Supervisors and admins</span>
            </summary>
            {!open ? null : report.isError ? (
                <QueryProblem error={report.error} retry={report.refetch} />
            ) : !data ? (
                <p className="muted">Loading measurements…</p>
            ) : (
                <div className="latency-body">
                    <p className="field-hint">
                        Measured on this API process (newest 2,048 samples per
                        stage). Percentiles use the nearest-rank method; “—”
                        means no sample yet. Values exclude microphone framing
                        unless stated. Nothing here contains transcript text.
                    </p>
                    <div className="latency-cards">
                        <section>
                            <h3>Genuine model lag</h3>
                            <p className="latency-figure">
                                {ms(lag?.p95_ms)}
                                <small> p95 · n={lag?.n ?? 0}</small>
                            </p>
                            <p className="field-hint">
                                Final window ready → stable transcript event,
                                including queueing. Final decoder p95{" "}
                                {ms(decode?.p95_ms)}.
                            </p>
                        </section>
                        <section>
                            <h3>GPU memory</h3>
                            <p className="latency-figure">
                                {data.gpu
                                    ? `${data.gpu.used_mb} / ${data.gpu.total_mb} MB`
                                    : "No NVIDIA GPU"}
                            </p>
                            <p className="field-hint">
                                {data.gpu
                                    ? `${data.gpu.name} · ${data.gpu.utilization_percent}% busy · device-wide`
                                    : "nvidia-smi unavailable on this host."}{" "}
                                API process RAM{" "}
                                {data.process_rss_mb == null
                                    ? "not measured"
                                    : `${Math.round(data.process_rss_mb)} MB`}
                                .
                            </p>
                        </section>
                        <section>
                            <h3>Degradation</h3>
                            <span
                                className={`pill ${data.degradation.mode === "full" ? "positive" : "caution"}`}
                                data-testid="degradation-mode"
                            >
                                {MODES[data.degradation.mode]}
                            </span>
                            <p className="field-hint">
                                ASR device{" "}
                                {data.degradation.asr_device ?? "none"} · GPU
                                out-of-memory events{" "}
                                {data.degradation.gpu_oom_events} ·{" "}
                                {data.active_rooms} room(s) ·{" "}
                                {data.pending_windows} pending window(s)
                            </p>
                            {data.degradation.mode !== "full" && (
                                <button
                                    className="secondary-button compact"
                                    onClick={() => {
                                        setRestoreError("");
                                        void sendResource(
                                            "/api/v1/live/degradation/restore",
                                            accessToken,
                                            "POST",
                                        )
                                            .then(() => report.refetch())
                                            .catch(() =>
                                                setRestoreError(
                                                    "Restore was refused.",
                                                ),
                                            );
                                    }}
                                >
                                    Restore configured devices
                                </button>
                            )}
                            {restoreError && (
                                <p role="alert" className="error-message">
                                    {restoreError}
                                </p>
                            )}
                        </section>
                    </div>
                    <div className="table-scroll latency-table">
                        <table>
                            <caption className="field-hint">
                                Server pipeline stages
                            </caption>
                            <thead>
                                <tr>
                                    <th scope="col">Stage</th>
                                    <th scope="col">n</th>
                                    <th scope="col">p50</th>
                                    <th scope="col">p95</th>
                                    <th scope="col">p99</th>
                                    <th scope="col">max</th>
                                </tr>
                            </thead>
                            <tbody>
                                {data.stages.map((stage) => (
                                    <Row key={stage.stage} stage={stage} />
                                ))}
                            </tbody>
                        </table>
                    </div>
                    <dl className="live-stats" data-testid="client-timings">
                        <dt>Server → this browser (transcript/suggestion)</dt>
                        <dd>
                            {delivery.length
                                ? `p50 ${ms(percentile(delivery, 50))} · p95 ${ms(percentile(delivery, 95))} · n=${delivery.length}`
                                : "Not measured yet"}
                        </dd>
                        <dt>Audio upload round trip</dt>
                        <dd>
                            {upload.length
                                ? `p50 ${ms(percentile(upload, 50))} · p95 ${ms(percentile(upload, 95))} · n=${upload.length}`
                                : "Not measured yet"}
                        </dd>
                        <dt>WebRTC receive jitter</dt>
                        <dd>
                            {jitterMs == null
                                ? "Not measured"
                                : `${jitterMs} ms`}
                        </dd>
                    </dl>
                </div>
            )}
        </details>
    );
}
