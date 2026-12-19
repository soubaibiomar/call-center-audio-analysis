import { render, screen, within } from "@testing-library/react";
import { beforeEach, expect, it, vi } from "vitest";

const state = vi.hoisted(() => ({ data: undefined as unknown }));
vi.mock("../../lib/api/queries", () => ({
    useApiQuery: () => ({
        data: state.data,
        isError: false,
        isFetching: false,
        refetch: vi.fn(),
    }),
}));

import { OperationsMonitor } from "./OperationsMonitor";

const stage = (name: string, count: number, p95: number | null) => ({
    stage: name,
    count,
    errors: 0,
    p50_ms: p95,
    p95_ms: p95,
});

const summary = {
    stages: [
        stage("request", 4, 120),
        stage("asr", 1, 2400),
        stage("training", 0, null),
    ],
    requests: 4,
    request_error_rate: 0.25,
    jobs: {
        queued: 0,
        running: 0,
        finished: 0,
        failed: 0,
        sample: 0,
        error_rate: null,
        p50_seconds: null,
        p95_seconds: null,
        queue_wait_p95_seconds: null,
    },
    resources: {
        gpu_name: null,
        gpu_utilization_percent: null,
        gpu_memory_used_mb: null,
        gpu_memory_total_mb: null,
        process_memory_mb: 180,
        measured_at: "2026-12-18T10:00:00Z",
    },
    traces: [
        {
            correlation_id: "0123456789abcdef0123456789abcdef",
            started_at: "2026-12-18T10:00:00Z",
            total_ms: 2600,
            status: "error",
            outcome: "failed",
            spans: [
                {
                    stage: "request",
                    name: "http",
                    offset_ms: 0,
                    duration_ms: 2600,
                    status: "ok",
                },
                {
                    stage: "asr",
                    name: "transcribe_step",
                    offset_ms: 100,
                    duration_ms: 2400,
                    status: "error",
                },
            ],
        },
    ],
    measured_wer: [],
    indicators: [
        {
            name: "language_psi",
            kind: "indicator",
            value: null,
            threshold: 0.25,
            recent_calls: 3,
            reference_calls: 0,
            flagged: false,
            state: "insufficient_data",
        },
    ],
    alarms: [
        {
            name: "request_error_rate",
            value: 0.25,
            threshold: 0.05,
            samples: 4,
            state: "insufficient_data",
        },
        {
            name: "job_p95_seconds",
            value: 400,
            threshold: 300,
            samples: 30,
            state: "firing",
        },
    ],
    policy: {
        retention_seconds: 3600,
        max_traces: 500,
        kept_spans: 6,
        dropped_attributes: 0,
        exporter: "none",
        content: "Stage names only",
    },
};

beforeEach(() => {
    state.data = summary;
});

it("shows measured values honestly, including what is not measured", () => {
    render(<OperationsMonitor />);
    const tiles = screen.getByTestId("obs-tiles");
    expect(within(tiles).getByText("25.0 %")).toBeInTheDocument();
    expect(within(tiles).getAllByText("Not measured")).toHaveLength(2);
    expect(within(tiles).getByText("Not available")).toBeInTheDocument();
    expect(screen.getByText(/kept for 60 minutes/)).toBeInTheDocument();
    expect(
        screen.getByText(/word error rate is not measured/),
    ).toBeInTheDocument();
});

it("separates firing alarms, unflagged indicators and failed trace stages", () => {
    render(<OperationsMonitor />);
    const alarms = screen.getByTestId("obs-alarms");
    expect(within(alarms).getByText("Firing")).toBeInTheDocument();
    expect(within(alarms).getByText("Not enough data")).toBeInTheDocument();
    expect(
        within(screen.getByTestId("obs-indicators")).getByText(
            "Not enough data",
        ),
    ).toBeInTheDocument();
    const trace = screen.getByTestId("obs-traces");
    expect(within(trace).getByText("Failed")).toBeInTheDocument();
    expect(within(trace).getByText("01234567")).toBeInTheDocument();
});
