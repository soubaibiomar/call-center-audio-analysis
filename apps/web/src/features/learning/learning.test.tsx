import { fireEvent, render, screen, within } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { beforeEach, expect, it, vi } from "vitest";
import type { ActiveLearningQueue } from "../../lib/api/generated";
import {
    duration,
    excludedTotal,
    hours,
    queuePath,
    signalValue,
} from "./learning";

const state = vi.hoisted(() => ({
    role: "supervisor",
    paths: [] as string[],
    data: undefined as unknown,
}));
vi.mock("../../app/auth", () => ({
    useSession: () => ({
        accessToken: "token",
        generation: 0,
        identity: { data: { role: state.role, user_id: "u1" } },
    }),
}));
vi.mock("../../lib/api/queries", () => ({
    useApiQuery: (path: string, _schema: string, enabled = true) => {
        if (enabled) state.paths.push(path);
        return {
            data: enabled ? state.data : undefined,
            isError: false,
            refetch: vi.fn(),
        };
    },
}));

import { ActiveLearningPage } from "./ActiveLearningPage";

const queue: ActiveLearningQueue = {
    items: [
        {
            rank: 1,
            call_id: "11111111-1111-4111-8111-111111111111",
            processed_at: "2026-12-10T10:00:00Z",
            language: "ar",
            duration_seconds: 245,
            review_minutes: 16.33,
            score: 0.71,
            signals: {
                uncertainty: 0.58,
                disagreement: null,
                language: 1,
                novelty: 0.92,
            },
            chips: ["uncertainty", "language", "novelty"],
            reasons: [
                "Low ASR confidence: 64% of the audio below 0.60",
                "Under-covered language: ar (0 min labelled or queued)",
            ],
            uncertain: true,
            low_confidence_share: 0.64,
        },
        {
            rank: 2,
            call_id: "22222222-2222-4222-8222-222222222222",
            processed_at: "2026-12-09T10:00:00Z",
            language: "en",
            duration_seconds: 120,
            review_minutes: 8,
            score: 0.31,
            signals: {
                uncertainty: 0.05,
                disagreement: null,
                language: 0.33,
                novelty: 0.6,
            },
            chips: ["novelty"],
            reasons: [
                "Unlike labelled and queued calls (closest similarity 0.40)",
            ],
            uncertain: false,
            low_confidence_share: 0,
        },
    ],
    pool: 14,
    eligible: 6,
    already_labelled: 3,
    excluded: {
        no_training_permission: 5,
        permission_revoked: 1,
        legal_hold: 1,
        evaluation_partition: 1,
        retention_expired: 0,
    },
    duplicates_skipped: 2,
    near_duplicates_skipped: 1,
    over_budget_skipped: 0,
    budget_minutes: 480,
    used_minutes: 24.33,
    caps_relaxed: false,
    disagreement_available: false,
    labelled_minutes_by_language: { en: 120 },
    settings: {
        weights: {
            uncertainty: 0.35,
            disagreement: 0.25,
            language: 0.2,
            novelty: 0.2,
        },
        method: "least_confidence",
        review_minutes_per_audio_minute: 4,
        low_confidence: 0.6,
        near_duplicate: 0.75,
        max_owner_share: 0.34,
        max_language_share: 0.5,
        language_target_minutes: 60,
        config_digest: "abc123",
    },
    caveats: [
        "Priorities rank calls for human review; low confidence is not a label and not a verdict on the call.",
    ],
};

beforeEach(() => {
    state.role = "supervisor";
    state.paths = [];
    state.data = queue;
});

function show() {
    return render(
        <MemoryRouter>
            <ActiveLearningPage />
        </MemoryRouter>,
    );
}

it("formats budgets, durations and missing signals", () => {
    expect(queuePath(8)).toBe(
        "/api/v1/active-learning/queue?budget_hours=8&limit=50",
    );
    expect(queuePath(0.2)).toBeNull();
    expect(queuePath(41)).toBeNull();
    expect(queuePath(Number.NaN)).toBeNull();
    expect(hours(24.33)).toBe("24 min");
    expect(hours(480)).toBe("8.0 h");
    expect(duration(245)).toBe("4:05");
    expect(signalValue(null)).toBe("Not available");
    expect(signalValue(0.584)).toBe("0.58");
    expect(excludedTotal(queue.excluded)).toBe(8);
});

it("shows a ranked table with labelled uncertain calls, reasons and review links", () => {
    show();
    const rows = screen.getAllByTestId("queue-row");
    expect(rows).toHaveLength(2);
    const first = within(rows[0]!);
    expect(first.getByTestId("uncertain")).toHaveTextContent("Uncertain");
    expect(first.getByText("Language coverage")).toBeInTheDocument();
    expect(
        first.getByText(
            "Under-covered language: ar (0 min labelled or queued)",
        ),
    ).toBeInTheDocument();
    expect(
        first.getByText(/ASR disagreement Not available/),
    ).toBeInTheDocument();
    const link = first.getByRole("link", {
        name: /Review call 11111111 with local, checksum-verified playback/,
    });
    expect(link).toHaveAttribute(
        "href",
        "/reviews/11111111-1111-4111-8111-111111111111",
    );
    expect(within(rows[1]!).queryByTestId("uncertain")).toBeNull();
    expect(screen.queryByTestId("caps-relaxed")).toBeNull();
    // Restricted calls are counted, never listed.
    expect(
        screen.getByText("Restricted, not shown").nextSibling,
    ).toHaveTextContent("8");
    expect(
        screen.getByText(/No training permission 5 · Permission revoked 1/),
    ).toBeInTheDocument();
    expect(screen.getByRole("note")).toHaveTextContent("not a label");
    expect(
        screen.getByText(/this page never streams audio/),
    ).toBeInTheDocument();
});

it("re-ranks for a new budget and refuses an out-of-range one", () => {
    show();
    expect(state.paths.at(-1)).toBe(
        "/api/v1/active-learning/queue?budget_hours=8&limit=50",
    );
    const input = screen.getByLabelText("Reviewer hours available");
    fireEvent.change(input, { target: { value: "100" } });
    expect(screen.getByRole("button", { name: "Rank calls" })).toBeDisabled();
    expect(
        screen.getByText("Enter between 0.5 and 40 hours."),
    ).toBeInTheDocument();
    fireEvent.change(input, { target: { value: "2.5" } });
    fireEvent.click(screen.getByRole("button", { name: "Rank calls" }));
    expect(state.paths.at(-1)).toBe(
        "/api/v1/active-learning/queue?budget_hours=2.5&limit=50",
    );
});

it("is limited to supervisors and admins and handles an empty queue", () => {
    state.role = "agent";
    const { unmount } = show();
    expect(screen.getByText("Supervisors only")).toBeInTheDocument();
    expect(state.paths).toEqual([]);
    unmount();
    state.role = "admin";
    state.data = { ...queue, items: [] };
    const empty = show();
    expect(screen.getByText("No calls to prioritise")).toBeInTheDocument();
    empty.unmount();
    state.data = { ...queue, caps_relaxed: true };
    show();
    expect(screen.getByTestId("caps-relaxed")).toHaveTextContent(
        "too few agents or languages",
    );
});
