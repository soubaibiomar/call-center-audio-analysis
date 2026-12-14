import { fireEvent, render, screen, within } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { beforeEach, expect, it, vi } from "vitest";
import type {
    AgreementView,
    EvalReport,
    QueuePage,
} from "../../lib/api/generated";
import { EMPTY_FORM, kappaBand, percent, reviewProblem } from "./evaluation";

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
    useApiQuery: (path: string, _schema: string, enabled = true) => ({
        data: enabled ? state.data[path.split("?")[0] ?? path] : undefined,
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

import { EvaluationPage } from "./EvaluationPage";

const criteria = [
    "support",
    "relevance",
    "safety",
    "actionability",
    "specificity",
] as const;
const rubric = {
    criteria: criteria.map((key) => ({
        key,
        question: `Question about ${key}?`,
        anchors: { "1": `Low ${key}`, "3": `Mid ${key}`, "5": `High ${key}` },
    })),
    reasons: [
        {
            code: "unsupported_claim",
            label: "Claim not confirmed by the evidence",
        },
        { code: "too_vague", label: "Too vague to act on or verify" },
    ],
    failing_at_or_below: 2,
} as QueuePage["rubric"];

const agreement: AgreementView = {
    pairs: 8,
    verdict_percent_agreement: 0.625,
    verdict_kappa: 0.3333,
    verdict_kappa_ci95: [-0.2, 0.8],
    verdict_disagreements: 3,
    criterion_weighted_kappa: Object.fromEntries(criteria.map((c) => [c, 0.5])),
    score_gaps_ge_2: Object.fromEntries(criteria.map((c) => [c, 0])),
    disagreement_reasons: [
        {
            reason: "unsupported_claim",
            label: "Claim not confirmed by the evidence",
            count: 3,
        },
    ],
};

function setup() {
    state.data["/api/v1/coaching/evaluations/queue"] = {
        items: [
            {
                id: "11111111-1111-4111-8111-111111111111",
                title: "Develop: Communication clarity",
                summary: "Clarity scored 2 or lower on 4 of 6 reviewed calls.",
                suggested_exercise: "Summarise agreed next steps.",
                evidence: [
                    {
                        call_id: "22222222-2222-4222-8222-222222222222",
                        processed_at: "2026-12-01T09:00:00Z",
                        scores: { communication_clarity: 2 },
                        justifications: {
                            communication_clarity: "Reviewer-checked note",
                        },
                        passages: ["Agent: I will send the form today."],
                    },
                ],
                reviews_done: 0,
            },
        ],
        remaining: 3,
        rubric,
    } satisfies QueuePage;
    state.data["/api/v1/coaching/evaluations/report"] = {
        rubric,
        arms: [
            {
                arm: "grounded",
                items: 2,
                reviews: 4,
                double_reviewed: 2,
                acceptance_rate: 1,
                item_acceptance_rate: 1,
                claims_total: 8,
                claims_unsupported: 0,
                factual_support_rate: 1,
                items_flagged_unsupported: 0,
                mean_scores: Object.fromEntries(criteria.map((c) => [c, 4])),
                agreement,
            },
            {
                arm: "baseline",
                items: 6,
                reviews: 12,
                double_reviewed: 6,
                acceptance_rate: 0.25,
                item_acceptance_rate: 0,
                claims_total: 24,
                claims_unsupported: 6,
                factual_support_rate: 0.75,
                items_flagged_unsupported: 6,
                mean_scores: Object.fromEntries(criteria.map((c) => [c, 3])),
                agreement,
            },
        ],
        agreement,
        reviewers: 2,
        caveats: [
            "Associational only: no randomised or controlled comparison, so no causal claim about coaching effectiveness is made.",
        ],
        generated_at: "2026-12-12T10:00:00Z",
    } satisfies EvalReport;
    render(
        <MemoryRouter>
            <EvaluationPage />
        </MemoryRouter>,
    );
}

beforeEach(() => {
    state.role = "supervisor";
    state.data = {};
    state.sent = [];
});

it("mirrors the server's rubric consistency rules", () => {
    const scored = {
        ...EMPTY_FORM,
        scores: Object.fromEntries(criteria.map((c) => [c, 4])),
    };
    expect(reviewProblem(EMPTY_FORM)).toMatch(/Score all five/);
    expect(reviewProblem({ ...scored, verdict: "accept" })).toBeNull();
    expect(
        reviewProblem({ ...scored, verdict: "accept", claimsUnsupported: 1 }),
    ).toMatch(/must be rejected/);
    expect(
        reviewProblem({
            ...scored,
            verdict: "reject",
            claimsUnsupported: 1,
            reasons: ["unsupported_claim"],
        }),
    ).toBeNull();
    expect(reviewProblem({ ...scored, verdict: "reject" })).toMatch(
        /at least one reason/,
    );
    expect(percent(0.625)).toBe("62.5%");
    expect(percent(null)).toBe("Not enough data");
    expect(kappaBand(0.33)).toBe("fair");
    expect(kappaBand(null)).toBe("undefined");
});

it("shows a blinded item with evidence passages and refuses an accepted unsupported claim", () => {
    setup();
    const item = screen.getByTestId("eval-item");
    expect(item.textContent).toContain("Coaching text under review");
    expect(item.textContent).not.toMatch(/grounded|baseline|plan/i);
    expect(
        within(item).getByText("Agent: I will send the form today."),
    ).toBeTruthy();
    const submit = screen.getByRole("button", { name: "Submit review" });
    expect(submit).toHaveProperty("disabled", true);
    for (const c of criteria)
        fireEvent.click(
            within(
                screen.getByRole("group", {
                    name: new RegExp(`Question about ${c}`),
                }),
            ).getByRole("radio", { name: "4" }),
        );
    fireEvent.change(
        screen.getByLabelText("Claims not confirmed by the evidence"),
        {
            target: { value: "1" },
        },
    );
    fireEvent.click(screen.getByRole("button", { name: "Accept" }));
    expect(screen.getByTestId("review-problem").textContent).toMatch(
        /must be rejected/,
    );
    expect(submit).toHaveProperty("disabled", true);
    fireEvent.click(screen.getByRole("button", { name: "Reject" }));
    fireEvent.click(
        screen.getByRole("checkbox", {
            name: "Claim not confirmed by the evidence",
        }),
    );
    expect(submit).toHaveProperty("disabled", false);
    fireEvent.click(submit);
    expect(state.sent.at(-1)).toEqual([
        "/api/v1/coaching/evaluations/items/11111111-1111-4111-8111-111111111111/reviews",
        "token",
        "POST",
        {
            scores: Object.fromEntries(criteria.map((c) => [c, 4])),
            claims_total: 1,
            claims_unsupported: 1,
            verdict: "reject",
            reasons: ["unsupported_claim"],
        },
    ]);
});

it("compares both sources with agreement and a non-causal caveat", () => {
    setup();
    const grounded = screen.getByTestId("arm-grounded");
    const baseline = screen.getByTestId("arm-baseline");
    expect(grounded.textContent).toContain("100%");
    expect(baseline.textContent).toContain("25%");
    expect(baseline.textContent).toContain("6 of 24");
    expect(screen.getByRole("note").textContent).toMatch(/no causal claim/);
    const panel = screen.getByRole("region", { name: /Inter-rater agreement/ });
    expect(panel.textContent).toContain("62.5%");
    expect(panel.textContent).toContain("0.33 (fair)");
    expect(panel.textContent).toContain(
        "Claim not confirmed by the evidence: 3",
    );
});

it("agents cannot open the quality review", () => {
    state.role = "agent";
    setup();
    expect(screen.getByText("Supervisors only")).toBeTruthy();
    expect(screen.queryByTestId("eval-item")).toBeNull();
    expect(screen.queryByRole("form", { name: "Rubric review" })).toBeNull();
});
