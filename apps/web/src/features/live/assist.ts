import type { AssistSuggestion, LiveEvent } from "../../lib/api/generated";

export type AssistCard = AssistSuggestion & { consent_revision: number };

export type AssistView = {
    cards: AssistCard[];
    pending: AssistCard | null;
    notice: string;
};

export const emptyAssist: AssistView = { cards: [], pending: null, notice: "" };
const KEEP = 5;

/**
 * Private suggestion state for the current consent epoch. Ready/abstained results become
 * cards (newest first, bounded); pending, rate-limit, cancel and failure states only change
 * the status line. Events from an older epoch are ignored.
 */
export function applyAssist(
    view: AssistView,
    event: LiveEvent,
    epoch: number | null,
): AssistView {
    if (
        event.type !== "assist" ||
        !event.assist ||
        epoch === null ||
        event.consent_revision !== epoch
    )
        return view;
    const item: AssistCard = { ...event.assist, consent_revision: epoch };
    const cards = view.cards.filter((card) => card.consent_revision === epoch);
    const pending =
        view.pending?.consent_revision === epoch ? view.pending : null;
    switch (item.state) {
        case "pending":
            return {
                cards,
                pending: item,
                notice: "Preparing a grounded suggestion from approved policies…",
            };
        case "ready":
        case "abstained":
            if (cards.some((card) => card.suggestion_id === item.suggestion_id))
                return { ...view, cards };
            return {
                cards: [item, ...cards].slice(0, KEEP),
                pending:
                    pending?.suggestion_id === item.suggestion_id
                        ? null
                        : pending,
                notice: "",
            };
        case "failed":
            return {
                cards,
                pending: null,
                notice: `${item.reason ?? "Suggestion unavailable"}. Continue with your own judgement.`,
            };
        case "cancelled":
            return { cards, pending: null, notice: "Suggestion cancelled." };
        case "rate_limited":
            return {
                cards,
                pending,
                notice:
                    item.retry_after_seconds != null
                        ? `${item.reason ?? "Rate-limited"}. Next suggestion in about ${Math.ceil(item.retry_after_seconds)} s.`
                        : `${item.reason ?? "Rate-limited"}.`,
            };
        default:
            return view;
    }
}

export function forEpoch(view: AssistView, epoch: number | null): AssistView {
    if (epoch === null) return emptyAssist;
    return {
        cards: view.cards.filter((card) => card.consent_revision === epoch),
        pending: view.pending?.consent_revision === epoch ? view.pending : null,
        notice: view.pending?.consent_revision === epoch ? view.notice : "",
    };
}

export function dismissCard(view: AssistView, id: string): AssistView {
    return {
        ...view,
        cards: view.cards.filter((card) => card.suggestion_id !== id),
    };
}
