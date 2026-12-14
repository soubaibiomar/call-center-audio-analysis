import { fireEvent, render, screen, within } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { beforeEach, expect, it, vi } from "vitest";
import type { CoachingPlanView } from "../../lib/api/generated";
import { citedEvidence, supportLabel } from "./coaching";

const state = vi.hoisted(() => ({
    role: "supervisor",
    data: {} as Record<string, unknown>,
    sent: [] as unknown[][],
}));
vi.mock("../../app/auth", () => ({
    useSession: () => ({
        accessToken: "token",
        generation: 0,
        identity: { data: { role: state.role, user_id: "u1" } },
    }),
}));
vi.mock("@tanstack/react-query", () => ({
    useQueryClient: () => ({ invalidateQueries: vi.fn() }),
}));
vi.mock("../../lib/api/queries", () => ({
    useApiQuery: (path: string) => ({
        data: state.data[path.split("?")[0] ?? path],
        isError: false,
        refetch: vi.fn(),
    }),
}));
vi.mock("../../lib/api/client", () => ({
    ApiError: class extends Error {},
    sendResource: (...args: unknown[]) => {
        state.sent.push(args);
        return Promise.resolve({});
    },
}));

import { CoachingPage } from "./CoachingPage";

const ids = [
    "11111111-1111-4111-8111-111111111111",
    "22222222-2222-4222-8222-222222222222",
    "33333333-3333-4333-8333-333333333333",
    "44444444-4444-4444-8444-444444444444",
];

function plan(overrides: Partial<CoachingPlanView> = {}): CoachingPlanView {
    return {
        id: "99999999-9999-4999-8999-999999999999",
        scope_type: "agent",
        agent_id: "55555555-5555-4555-8555-555555555555",
        agent_name: "Synthetic agent",
        team: null,
        window_start: "2026-11-05",
        window_end: "2026-12-04",
        state: "draft",
        revision: 1,
        generator: "template",
        model_id: null,
        prompt_revision: "abc",
        abstain_reason: null,
        themes: [
            {
                theme_id: "i1",
                kind: "improvement",
                dimension: "communication_clarity",
                title: "Develop: Communication clarity",
                summary:
                    "Communication clarity scored 2 or lower on 3 of 4 independently reviewed calls.",
                cited_call_ids: ids.slice(0, 3),
                suggested_exercise: "Summarise agreed next steps.",
                confidence: "low",
                support: 3,
                reviewed_calls: 4,
                task_status: "not_started",
            },
        ],
        evidence: ids.map((id, i) => ({
            call_id: id,
            agent_id: "55555555-5555-4555-8555-555555555555",
            processed_at: `2026-11-1${i}T09:00:00Z`,
            scores: { communication_clarity: i < 3 ? 2 : 4 },
            justifications: { communication_clarity: `Reviewed note ${i}` },
            human_qa: null,
            verified_outcome: null,
            still_approved: true,
        })),
        evidence_digest: "d",
        evidence_current: true,
        grounding: { proposed: 1, accepted: 1, rejected: [] },
        created_by: "66666666-6666-4666-8666-666666666666",
        created_at: "2026-12-04T09:00:00Z",
        decided_by: null,
        decided_at: null,
        decision_rationale: null,
        ...overrides,
    };
}

function setup(current: CoachingPlanView) {
    state.data["/api/v1/coaching/plans"] = {
        items: [
            {
                id: current.id,
                scope_type: current.scope_type,
                agent_id: current.agent_id,
                agent_name: current.agent_name,
                team: current.team,
                window_start: current.window_start,
                window_end: current.window_end,
                state: current.state,
                themes: current.themes.length,
                abstained: !!current.abstain_reason,
                created_at: current.created_at,
            },
        ],
    };
    state.data[`/api/v1/coaching/plans/${current.id}`] = current;
    state.data[`/api/v1/coaching/plans/${current.id}/history`] = {
        items: [
            {
                revision: 1,
                action: "generated",
                actor_id: current.created_by,
                created_at: current.created_at,
                rationale: null,
                changes: [],
            },
        ],
    };
    state.data["/api/v1/analytics/summary"] = { by_agent: [], by_team: [] };
    render(
        <MemoryRouter>
            <CoachingPage />
        </MemoryRouter>,
    );
}

beforeEach(() => {
    state.role = "supervisor";
    state.data = {};
    state.sent = [];
});

it("resolves cited calls against the frozen evidence", () => {
    const current = plan();
    const theme = current.themes[0]!;
    expect(citedEvidence(current, theme).map((e) => e.call_id)).toEqual([
        ids[2],
        ids[1],
        ids[0],
    ]);
    expect(supportLabel(theme)).toBe("3 of 4 reviewed calls");
});

it("supervisor sees evidence links, neutral status and a rationale-gated decision", () => {
    setup(plan());
    const card = screen.getByTestId("theme-card");
    expect(within(card).getAllByRole("link")).toHaveLength(3);
    expect(card.textContent).toContain("Evidence: 3 of 4 reviewed calls");
    expect(screen.getByTestId("plan-state").className).toContain("neutral");
    const approve = screen.getByRole("button", { name: "Approve plan" });
    expect(approve).toHaveProperty("disabled", true);
    fireEvent.change(screen.getByLabelText(/Decision rationale/), {
        target: { value: "Checked every cited call" },
    });
    fireEvent.click(approve);
    expect(state.sent.at(-1)).toEqual([
        "/api/v1/coaching/plans/99999999-9999-4999-8999-999999999999/decisions",
        "token",
        "POST",
        {
            expected_revision: 1,
            action: "approve",
            rationale: "Checked every cited call",
        },
    ]);
    expect(
        screen.getByRole("form", { name: "Generate a coaching plan" }),
    ).toBeTruthy();
    expect(screen.getByText("Audit trail")).toBeTruthy();
});

it("edits keep the citations and carry a rationale", () => {
    setup(plan());
    fireEvent.click(screen.getByRole("button", { name: "Edit wording" }));
    fireEvent.change(screen.getByLabelText("Summary"), {
        target: { value: "Close each call by summarising next steps." },
    });
    fireEvent.change(screen.getByLabelText(/Reason for the change/), {
        target: { value: "Clearer wording for the agent" },
    });
    fireEvent.click(screen.getByRole("button", { name: "Save edit" }));
    const body = state.sent.at(-1)?.[3] as {
        themes: Record<string, unknown>[];
        rationale: string;
    };
    expect(body.rationale).toBe("Clearer wording for the agent");
    expect(body.themes[0]).not.toHaveProperty("cited_call_ids");
});

it("abstained and stale plans are explicit; approval stays disabled", () => {
    setup(
        plan({
            themes: [],
            abstain_reason:
                "Fewer than 3 independently reviewed calls in this period",
            evidence_current: false,
        }),
    );
    expect(screen.getByTestId("abstain-reason").textContent).toContain(
        "Fewer than 3",
    );
    expect(screen.getByRole("note").textContent).toContain(
        "no longer approved",
    );
    fireEvent.change(screen.getByLabelText(/Decision rationale/), {
        target: { value: "Nothing grounded here" },
    });
    expect(screen.getByRole("button", { name: "Approve plan" })).toHaveProperty(
        "disabled",
        true,
    );
    expect(screen.getByRole("button", { name: "Reject plan" })).toHaveProperty(
        "disabled",
        false,
    );
});

it("agents read their approved plan without generation, edit or audit controls", () => {
    state.role = "agent";
    setup(
        plan({
            state: "approved",
            revision: 2,
            decided_at: "2026-12-04T10:00:00Z",
            decided_by: "66666666-6666-4666-8666-666666666666",
            decision_rationale: "Checked every cited call",
        }),
    );
    expect(
        screen.queryByRole("form", { name: "Generate a coaching plan" }),
    ).toBeNull();
    expect(screen.queryByRole("button", { name: "Edit wording" })).toBeNull();
    expect(screen.queryByText("Audit trail")).toBeNull();
    expect(screen.queryByLabelText("Update task")).toBeNull();
    expect(screen.getByTestId("plan-state").className).toContain("positive");
    expect(screen.getByText("Your approved plans")).toBeTruthy();
});

it("draft themes read as hypotheses and a reviewer flag blocks approval", () => {
    setup(plan({ flagged_themes: ["i1"] }));
    expect(screen.getByTestId("hypothesis").textContent).toContain(
        "Hypothesis",
    );
    expect(screen.getByTestId("theme-flag").textContent).toContain(
        "does not confirm",
    );
    fireEvent.change(screen.getByLabelText(/Decision rationale/), {
        target: { value: "Checked every cited call" },
    });
    expect(screen.getByRole("button", { name: "Approve plan" })).toHaveProperty(
        "disabled",
        true,
    );
    expect(
        screen.getByRole("link", { name: "Coaching quality review" }),
    ).toBeTruthy();
});
