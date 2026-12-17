import { render, screen, within } from "@testing-library/react";
import { beforeEach, expect, it, vi } from "vitest";
import type { TrainingRunPage } from "../../lib/api/generated";

const state = vi.hoisted(() => ({
    role: "supervisor",
    requested: 0,
    data: undefined as unknown,
}));
vi.mock("../../app/auth", () => ({
    useSession: () => ({ identity: { data: { role: state.role } } }),
}));
vi.mock("../../lib/api/queries", () => ({
    useApiQuery: (_path: string, _schema: string, enabled = true) => {
        if (enabled) state.requested += 1;
        return {
            data: enabled ? state.data : undefined,
            isError: false,
            refetch: vi.fn(),
        };
    },
}));

import { lossPoints, TrainingRuns } from "./TrainingRuns";

const slice = (
    name: string,
    language: string,
    before: number,
    after: number,
) => ({
    slice: name,
    language,
    clips: 3,
    reference_words: 20,
    baseline_word_errors: before,
    candidate_word_errors: after,
    baseline_wer: before / 20,
    candidate_wer: after / 20,
    baseline_cer: 0.1,
    candidate_cer: 0.1,
});
const page = {
    limit: 20,
    offset: 0,
    items: [
        {
            id: "11111111-1111-4111-8111-111111111111",
            family: "asr",
            version: "pilot-abc",
            status: "completed",
            recorded_at: "2026-12-16T10:00:00Z",
            summary: {
                schema_version: "training-summary-v1",
                name: "pilot",
                base_model: "example/base",
                base_revision: "a".repeat(40),
                model_sha256: "b".repeat(64),
                dataset_name: "demo",
                dataset_sha256: "c".repeat(64),
                train_samples: 4,
                validation_samples: 2,
                trainable_parameters: 38_000_000,
                total_parameters: 241_000_000,
                optimizer_steps: 12,
                epochs: 2,
                train_seconds: 30.4,
                device: "Test GPU",
                peak_vram_mib: null,
                training_loss_before: 2.5,
                validation_loss_before: 2,
                losses: [
                    { epoch: 1, training_loss: 1.5, validation_loss: 1.4 },
                    { epoch: 2, training_loss: 1.1, validation_loss: 1.2 },
                ],
                test_slice: "source:test",
                slices: [
                    slice("source:test", "fr", 10, 8),
                    slice("synthetic-call-phrases:en", "en", 2, 5),
                ],
                verdict: "better_on_test",
                recommendation: "do_not_promote",
                sufficient_evidence: false,
            },
        },
    ],
} as TrainingRunPage;

beforeEach(() => {
    state.role = "supervisor";
    state.requested = 0;
    state.data = page;
});

it("shows measured scores, regressions and the limits of the evidence", () => {
    render(<TrainingRuns />);
    const run = within(screen.getByTestId("training-run"));
    expect(run.getByText("Do not promote")).toBeVisible();
    expect(run.getByText(/too small to support a quality claim/)).toBeVisible();
    expect(run.getByText("50.0% / 10.0%")).toBeVisible();
    expect(run.getByText("2 fewer errors")).toBeVisible();
    expect(run.getByText("3 more errors")).toBeVisible();
    expect(run.getByText(/GPU memory not measured/)).toBeVisible();
    expect(run.getByText("French, frozen test")).toBeVisible();
    expect(run.getByText("English, synthetic voice")).toBeVisible();
    expect(document.body.textContent).not.toContain("\\u00b7");
});

it("starts the loss curve at the untrained model", () => {
    expect(lossPoints(page.items[0]!.summary).map((p) => p.validation)).toEqual(
        [2, 1.4, 1.2],
    );
});

it("has an honest empty state and stays hidden from agents", () => {
    state.data = { ...page, items: [] };
    const { unmount } = render(<TrainingRuns />);
    expect(screen.getByText("No training runs")).toBeVisible();
    unmount();
    state.role = "agent";
    state.requested = 0;
    const { container } = render(<TrainingRuns />);
    expect(container).toBeEmptyDOMElement();
    expect(state.requested).toBe(0);
});
