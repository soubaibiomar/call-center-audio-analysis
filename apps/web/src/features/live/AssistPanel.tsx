import { useState } from "react";
import { settle } from "../../lib/motion";
import type { AssistCard, AssistView } from "./assist";

export type AssistAction = "copied" | "used" | "dismissed" | "rated";

type Props = {
    available: boolean;
    callActive: boolean;
    analysisAllowed: boolean;
    enabled: boolean;
    busy: boolean;
    view: AssistView;
    draft: string;
    onDraft: (value: string) => void;
    onToggle: (value: boolean) => void;
    onCancel: () => void;
    onFeedback: (
        card: AssistCard,
        action: AssistAction,
        helpful?: boolean,
    ) => void;
};

function effective(value: string | null | undefined): string {
    if (!value) return "date not recorded";
    const date = new Date(value);
    return Number.isNaN(date.getTime())
        ? value
        : date.toISOString().slice(0, 10);
}

function Suggestion({
    card,
    onFeedback,
    onUse,
}: {
    card: AssistCard;
    onFeedback: Props["onFeedback"];
    onUse: (card: AssistCard) => void;
}) {
    const [rating, setRating] = useState<boolean | null>(null);
    const [copy, setCopy] = useState("");
    if (card.state === "abstained")
        return (
            <article
                ref={settle}
                className="assist-card abstained"
                aria-label="No grounded suggestion"
                data-testid="assist-card"
                data-state="abstained"
            >
                <div className="assist-card-head">
                    <span className="pill caution">No approved policy</span>
                </div>
                <p>{card.reason ?? "No approved policy found."}</p>
                <p className="field-hint">
                    Do not improvise policy. Answer with what you know or
                    escalate to a supervisor.
                </p>
                <button
                    className="secondary-button"
                    onClick={() => onFeedback(card, "dismissed")}
                >
                    Dismiss
                </button>
            </article>
        );
    const citation = card.citation;
    return (
        <article
            ref={settle}
            className={`assist-card ${card.risk === "approval_required" ? "approval" : ""}`}
            aria-label="Suggested reply, not sent"
            data-testid="assist-card"
            data-state="ready"
            data-suggestion={card.suggestion_id}
        >
            <div className="assist-card-head">
                <span className="pill neutral">Suggestion · not sent</span>
                {card.risk === "approval_required" && (
                    <span className="pill caution">
                        Supervisor approval required before offering
                    </span>
                )}
            </div>
            <p className="assist-text" dir="auto">
                {card.text}
            </p>
            {citation && (
                <div className="assist-citation">
                    <p>
                        <strong>Cited policy:</strong>{" "}
                        {citation.section ?? "Policy"}
                        {citation.source ? ` · ${citation.source}` : ""} ·
                        effective {effective(citation.effective_date)}
                    </p>
                    <details>
                        <summary>Show cited passage</summary>
                        <blockquote dir="auto">{citation.passage}</blockquote>
                        <code className="assist-source-id">
                            {citation.source_id}
                        </code>
                    </details>
                </div>
            )}
            <div className="assist-actions">
                <button
                    className="secondary-button"
                    onClick={() => {
                        void navigator.clipboard
                            ?.writeText(card.text ?? "")
                            .then(() => {
                                setCopy("Copied to your clipboard.");
                                onFeedback(card, "copied");
                            })
                            .catch(() =>
                                setCopy(
                                    "Copy failed. Select the text manually.",
                                ),
                            );
                    }}
                >
                    Copy
                </button>
                <button
                    className="secondary-button"
                    onClick={() => {
                        onUse(card);
                        onFeedback(card, "used");
                    }}
                >
                    Use in my draft
                </button>
                <button
                    className="secondary-button"
                    onClick={() => onFeedback(card, "dismissed")}
                >
                    Dismiss
                </button>
            </div>
            <fieldset className="assist-rating">
                <legend className="field-hint">
                    Was this suggestion helpful?
                </legend>
                {[true, false].map((value) => (
                    <button
                        key={String(value)}
                        className="secondary-button compact"
                        aria-pressed={rating === value}
                        disabled={rating !== null}
                        onClick={() => {
                            setRating(value);
                            onFeedback(card, "rated", value);
                        }}
                    >
                        {value ? "Yes" : "No"}
                    </button>
                ))}
            </fieldset>
            <output className="field-hint" aria-live="polite">
                {copy}
            </output>
            <p className="field-hint assist-meta">
                {card.generator === "qwen"
                    ? "Phrased by local Qwen from the cited passage"
                    : card.generator === "extractive_fallback"
                      ? "Quoted from the cited passage (model draft rejected or unavailable)"
                      : "Quoted from the cited passage"}
                {card.total_ms != null
                    ? ` · prepared in ${Math.round(card.total_ms)} ms`
                    : ""}
            </p>
        </article>
    );
}

export function AssistPanel(props: Props) {
    const { view } = props;
    const canToggle =
        props.available &&
        props.callActive &&
        props.analysisAllowed &&
        !props.busy;
    return (
        <aside
            className="panel assist-panel"
            aria-labelledby="assist-title"
        >
            <p className="eyebrow">AGENT ASSIST · PRIVATE TO YOU</p>
            <div className="section-title">
                <h2 id="assist-title">Grounded suggestions</h2>
                <span className="pill neutral">You decide</span>
            </div>
            <p className="field-hint assist-intro">
                Optional replies built only from approved policies and final
                transcript rows of the other participant. Nothing is sent
                automatically and the other participant never sees them.
            </p>
            {!props.available ? (
                <p className="muted" data-testid="assist-unavailable">
                    Agent assistance is not configured for this workspace.
                </p>
            ) : (
                <label className="check-label">
                    <input
                        type="checkbox"
                        checked={props.enabled}
                        disabled={!canToggle}
                        onChange={(e) => props.onToggle(e.target.checked)}
                    />
                    Show me private suggestions during this call
                </label>
            )}
            {props.available && !props.analysisAllowed && (
                <p className="field-hint">
                    Suggestions need an active call where both participants
                    allow analysis.
                </p>
            )}
            <div className="assist-status">
                <output aria-live="polite" data-testid="assist-status">
                    {view.notice}
                </output>
                {view.pending && (
                    <button
                        className="secondary-button compact"
                        onClick={props.onCancel}
                    >
                        Cancel suggestion
                    </button>
                )}
            </div>
            {props.enabled && !view.cards.length && !view.pending && (
                <p className="muted">
                    Waiting for the other participant's next final sentence.
                </p>
            )}
            <div className="assist-cards">
                {view.cards.map((card) => (
                    <Suggestion
                        key={card.suggestion_id}
                        card={card}
                        onFeedback={props.onFeedback}
                        onUse={(c) =>
                            props.onDraft(
                                props.draft
                                    ? `${props.draft}\n${c.text ?? ""}`
                                    : (c.text ?? ""),
                            )
                        }
                    />
                ))}
            </div>
            <label className="assist-draft">
                My private reply draft (never sent)
                <textarea
                    value={props.draft}
                    rows={3}
                    maxLength={1000}
                    onChange={(e) => props.onDraft(e.target.value)}
                    placeholder="Edit before you say it. This text stays in your browser."
                />
            </label>
        </aside>
    );
}
