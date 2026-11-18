import { fireEvent, render, screen } from "@testing-library/react";
import { beforeEach, expect, it, vi } from "vitest";
import type { LatencyReport } from "../../lib/api/generated";

const query = vi.hoisted(() => ({
    enabled: [] as boolean[],
    data: undefined as unknown,
}));
const send = vi.hoisted(() => vi.fn(() => Promise.resolve(null)));
vi.mock("../../app/auth", () => ({
    useSession: () => ({ accessToken: "token", generation: 0 }),
}));
vi.mock("../../lib/api/queries", () => ({
    useApiQuery: (_path: string, _schema: string, enabled: boolean) => {
        query.enabled.push(enabled);
        return {
            data: enabled ? query.data : undefined,
            isError: false,
            refetch: vi.fn(),
        };
    },
}));
vi.mock("../../lib/api/client", () => ({ sendResource: send }));

import { LatencyPanel, percentile } from "./LatencyPanel";

function report(mode: LatencyReport["degradation"]["mode"]): LatencyReport {
    return {
        stages: [
            {
                stage: "stable_asr",
                n: 6,
                p50_ms: 410,
                p95_ms: 1230,
                p99_ms: 1230,
                max_ms: 1230,
            },
            {
                stage: "final_ready_to_event",
                n: 6,
                p50_ms: 520,
                p95_ms: 1640,
                p99_ms: 1700,
                max_ms: 1700,
            },
            {
                stage: "retrieval",
                n: 0,
                p50_ms: null,
                p95_ms: null,
                p99_ms: null,
                max_ms: null,
            },
        ],
        gpu: {
            name: "NVIDIA GeForce RTX 3050 Laptop GPU",
            used_mb: 1180,
            total_mb: 4096,
            utilization_percent: 37,
        },
        process_rss_mb: 812.4,
        degradation: {
            mode,
            reason: null,
            since_unix: 1,
            gpu_oom_events: mode === "full" ? 0 : 1,
            asr_device: mode === "asr_cpu" ? "cpu" : "cuda",
        },
        active_rooms: 1,
        pending_windows: 0,
    };
}

beforeEach(() => {
    query.enabled = [];
    send.mockClear();
});

it("uses the server's nearest-rank percentile definition", () => {
    const values = Array.from({ length: 100 }, (_, i) => i + 1);
    expect([
        percentile(values, 50),
        percentile(values, 95),
        percentile(values, 99),
    ]).toEqual([50, 95, 99]);
    expect(percentile([], 95)).toBeNull();
    expect(percentile([7], 99)).toBe(7);
});

it("stays collapsed and does not poll until a developer opens it", () => {
    query.data = report("full");
    const { container } = render(<LatencyPanel jitterMs={null} />);
    expect(query.enabled.every((value) => value === false)).toBe(true);
    expect(screen.queryByRole("table")).toBeNull();
    const details = container.querySelector("details")!;
    details.open = true;
    fireEvent(details, new Event("toggle"));
    expect(query.enabled.at(-1)).toBe(true);
    expect(screen.getByRole("table").textContent).toContain(
        "Decoder time, final",
    );
    // Model-lag p95 appears in the headline card and in the stage table.
    expect(screen.getAllByText("1.64 s")).toHaveLength(2);
    expect(screen.getByText("1180 / 4096 MB")).toBeTruthy();
    expect(screen.getByRole("table").textContent).toContain("—");
    expect(
        screen.queryByRole("button", { name: "Restore configured devices" }),
    ).toBeNull();
});

it("shows client delivery/upload/jitter and an explicit restore after degradation", () => {
    query.data = report("asr_cpu");
    const { container } = render(
        <LatencyPanel
            jitterMs={4}
            timings={{ deliveryMs: [3, 5, 40], uploadMs: [12, 18] }}
        />,
    );
    const details = container.querySelector("details")!;
    details.open = true;
    fireEvent(details, new Event("toggle"));
    expect(screen.getByTestId("degradation-mode").textContent).toContain(
        "transcription on CPU",
    );
    const client = screen.getByTestId("client-timings").textContent ?? "";
    expect(client).toContain("p95 40 ms · n=3");
    expect(client).toContain("p50 12 ms");
    expect(client).toContain("4 ms");
    fireEvent.click(
        screen.getByRole("button", { name: "Restore configured devices" }),
    );
    expect(send).toHaveBeenCalledWith(
        "/api/v1/live/degradation/restore",
        "token",
        "POST",
    );
});
