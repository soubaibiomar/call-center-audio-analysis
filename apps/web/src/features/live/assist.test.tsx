import { fireEvent, render, screen } from "@testing-library/react";
import { expect, it, vi } from "vitest";
import type { AssistSuggestion, LiveEvent } from "../../lib/api/generated";
import { applyAssist, dismissCard, emptyAssist, forEpoch } from "./assist";
import { AssistPanel } from "./AssistPanel";

const sid = "33333333-3333-4333-8333-333333333333";
const trigger = "44444444-4444-4444-8444-444444444444";

function assist(
    state: AssistSuggestion["state"],
    extra: Partial<AssistSuggestion> = {},
    revision = 3,
): LiveEvent {
    return {
        type: "assist",
        consent_revision: revision,
        segments: [],
        assist: {
            suggestion_id: sid,
            state,
            trigger_utterance_id: trigger,
            risk: "standard",
            prompt_chars: 0,
            prompt_token_estimate: 0,
            context_chars: 0,
            delivery: "agent_only",
            human_control: "agent_decides",
            auto_send: false,
            ...extra,
        },
    };
}

const ready = assist("ready", {
    text: "Late parcels are investigated after five business days.",
    generator: "extractive",
    total_ms: 41.2,
    citation: {
        source_id: "doc:v1:0:abc",
        passage: "Late parcels are investigated after five business days.",
        section: "Delivery delays",
        source: "synthetic-delivery-policy.md",
        effective_date: "2026-11-16T10:00:00+00:00",
    },
});

it("tracks pending, ready, rate limit and failures within one consent epoch", () => {
    let view = applyAssist(emptyAssist, assist("pending"), 3);
    expect(view.pending?.suggestion_id).toBe(sid);
    view = applyAssist(
        view,
        assist("rate_limited", {
            reason: "Suggestions are rate-limited",
            retry_after_seconds: 4.2,
            suggestion_id: trigger,
        }),
        3,
    );
    expect(view.notice).toContain("about 5 s");
    expect(view.pending).not.toBeNull();
    view = applyAssist(view, ready, 3);
    expect(view.pending).toBeNull();
    expect(view.cards).toHaveLength(1);
    expect(applyAssist(view, ready, 3).cards).toHaveLength(1);
    expect(applyAssist(view, assist("ready", {}, 2), 3)).toBe(view);
    expect(applyAssist(view, assist("pending"), null)).toBe(view);
    const failed = applyAssist(
        applyAssist(view, assist("pending", { suggestion_id: trigger }), 3),
        assist("failed", {
            reason: "Suggestion timed out",
            suggestion_id: trigger,
        }),
        3,
    );
    expect(failed.pending).toBeNull();
    expect(failed.notice).toContain("Suggestion timed out");
    expect(forEpoch(view, 4).cards).toHaveLength(0);
    expect(forEpoch(view, null)).toBe(emptyAssist);
    expect(dismissCard(view, sid).cards).toHaveLength(0);
});

it("keeps at most five cards, newest first", () => {
    let view = emptyAssist;
    for (let i = 0; i < 7; i++)
        view = applyAssist(
            view,
            assist("ready", {
                suggestion_id: `55555555-5555-4555-8555-55555555555${i}`,
                text: `s${i}`,
            }),
            3,
        );
    expect(view.cards.map((c) => c.text)).toEqual([
        "s6",
        "s5",
        "s4",
        "s3",
        "s2",
    ]);
});

function panel(overrides: Partial<Parameters<typeof AssistPanel>[0]> = {}) {
    const props = {
        available: true,
        callActive: true,
        analysisAllowed: true,
        enabled: true,
        busy: false,
        view: applyAssist(emptyAssist, ready, 3),
        draft: "",
        onDraft: vi.fn(),
        onToggle: vi.fn(),
        onCancel: vi.fn(),
        onFeedback: vi.fn(),
        ...overrides,
    };
    render(<AssistPanel {...props} />);
    return props;
}

it("labels suggestions as unsent, shows the citation and keeps the human in control", () => {
    const props = panel();
    const card = screen.getByRole("article", {
        name: "Suggested reply, not sent",
    });
    expect(card.textContent).toContain("Suggestion · not sent");
    expect(card.textContent).toContain("Cited policy:");
    expect(card.textContent).toContain("Delivery delays");
    expect(card.textContent).toContain("effective 2026-11-16");
    expect(screen.queryByRole("button", { name: /send/i })).toBeNull();
    fireEvent.click(screen.getByRole("button", { name: "Use in my draft" }));
    expect(props.onDraft).toHaveBeenCalledWith(
        "Late parcels are investigated after five business days.",
    );
    expect(props.onFeedback).toHaveBeenCalledWith(
        expect.objectContaining({ suggestion_id: sid }),
        "used",
    );
    fireEvent.click(screen.getByRole("button", { name: "Yes" }));
    expect(props.onFeedback).toHaveBeenLastCalledWith(
        expect.anything(),
        "rated",
        true,
    );
    expect(screen.getByRole("button", { name: "No" })).toHaveProperty(
        "disabled",
        true,
    );
    expect(
        screen.getByLabelText("My private reply draft (never sent)"),
    ).toBeTruthy();
});

it("shows approval, abstention, cancel and unavailable states", () => {
    const approval = applyAssist(
        emptyAssist,
        assist("ready", { ...ready.assist, risk: "approval_required" }),
        3,
    );
    const pending = applyAssist(
        approval,
        assist("pending", { suggestion_id: trigger }),
        3,
    );
    const props = panel({ view: pending });
    expect(
        screen.getByText("Supervisor approval required before offering"),
    ).toBeTruthy();
    fireEvent.click(screen.getByRole("button", { name: "Cancel suggestion" }));
    expect(props.onCancel).toHaveBeenCalled();
    render(
        <AssistPanel
            {...props}
            view={applyAssist(
                emptyAssist,
                assist("abstained", { reason: "No approved policy matched" }),
                3,
            )}
        />,
    );
    expect(
        screen.getByRole("article", { name: "No grounded suggestion" })
            .textContent,
    ).toContain("escalate to a supervisor");
});

it("disables opt-in until both participants allow analysis", () => {
    panel({ analysisAllowed: false, enabled: false, view: emptyAssist });
    expect(
        screen.getByRole("checkbox", { name: /private suggestions/ }),
    ).toHaveProperty("disabled", true);
});
