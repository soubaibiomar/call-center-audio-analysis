import { useState } from "react";
import { Link } from "react-router-dom";
import { useSession } from "../../app/auth";
import type {
    ActiveLearningQueue,
    PriorityItem,
} from "../../lib/api/generated";
import { useApiQuery } from "../../lib/api/queries";
import { Empty, Heading, Pending, QueryProblem } from "../workspace/shared";
import {
    MAX_BUDGET,
    MIN_BUDGET,
    RESTRICTION_LABEL,
    SIGNALS,
    SIGNAL_LABEL,
    duration,
    excludedTotal,
    hours,
    queuePath,
    signalValue,
    type SignalKey,
} from "./learning";
import "./learning.css";

function Summary({ queue }: { queue: ActiveLearningQueue }) {
    const restricted = excludedTotal(queue.excluded);
    return (
        <section className="learning-summary" aria-label="Queue summary">
            <dl>
                <div className="panel learning-kpi">
                    <dt>Calls in queue</dt>
                    <dd>{queue.items.length}</dd>
                    <dd className="field-hint kpi-note">
                        of {queue.eligible} permitted, {queue.pool} unlabelled
                    </dd>
                </div>
                <div className="panel learning-kpi">
                    <dt>Estimated review time</dt>
                    <dd>{hours(queue.used_minutes)}</dd>
                    <dd className="field-hint kpi-note">
                        Budget {hours(queue.budget_minutes)} · assumption:{" "}
                        {queue.settings.review_minutes_per_audio_minute} min per
                        audio minute
                    </dd>
                </div>
                <div className="panel learning-kpi">
                    <dt>Restricted, not shown</dt>
                    <dd>{restricted}</dd>
                    <dd className="field-hint kpi-note">
                        {Object.entries(queue.excluded)
                            .filter(([, n]) => n > 0)
                            .map(
                                ([key, n]) =>
                                    `${RESTRICTION_LABEL[key] ?? key} ${n}`,
                            )
                            .join(" · ") || "None"}
                    </dd>
                </div>
                <div className="panel learning-kpi">
                    <dt>Duplicates skipped</dt>
                    <dd>
                        {queue.duplicates_skipped +
                            queue.near_duplicates_skipped}
                    </dd>
                    <dd className="field-hint kpi-note">
                        {queue.duplicates_skipped} same recording or
                        conversation · {queue.near_duplicates_skipped}{" "}
                        near-identical transcript
                    </dd>
                </div>
            </dl>
        </section>
    );
}

function Chips({ item }: { item: PriorityItem }) {
    return (
        <ul className="signal-chips" aria-label="Priority signals">
            {item.uncertain && (
                <li className="pill uncertain" data-testid="uncertain">
                    Uncertain
                </li>
            )}
            {item.chips.map((chip) => (
                <li key={chip} className={`pill signal-${chip}`}>
                    {SIGNAL_LABEL[chip as SignalKey]}
                </li>
            ))}
        </ul>
    );
}

function QueueTable({ queue }: { queue: ActiveLearningQueue }) {
    return (
        <section className="panel learning-table" aria-labelledby="queue-title">
            <h2 id="queue-title">Ranked calls for transcript review</h2>
            <p className="field-hint queue-order">
                Each pick re-scores the remaining calls, so a later call can
                show a higher priority than one above it: language coverage and
                novelty fall as similar calls are queued, and no agent or
                language may dominate the queue.
                {queue.caps_relaxed && (
                    <strong data-testid="caps-relaxed">
                        {" "}
                        Caps relaxed: the permitted calls come from too few
                        agents or languages to stay within them.
                    </strong>
                )}
            </p>
            <table>
                <caption className="sr-only">
                    Permitted, unlabelled calls ranked by priority; caller,
                    agent and transcript text are not shown
                </caption>
                <thead>
                    <tr>
                        <th scope="col">Rank</th>
                        <th scope="col">Call</th>
                        <th scope="col">Language</th>
                        <th scope="col">Audio · review</th>
                        <th scope="col">Priority</th>
                        <th scope="col">Signals</th>
                        <th scope="col">Why it is ranked here</th>
                    </tr>
                </thead>
                <tbody>
                    {queue.items.map((item) => (
                        <tr key={item.call_id} data-testid="queue-row">
                            <td data-label="Rank">{item.rank}</td>
                            <th scope="row" data-label="Call">
                                <Link
                                    to={`/reviews/${item.call_id}`}
                                    aria-label={`Review call ${item.call_id.slice(0, 8)} with local, checksum-verified playback`}
                                >
                                    {item.call_id.slice(0, 8)}
                                </Link>
                                <span className="field-hint row-date">
                                    {new Date(
                                        item.processed_at,
                                    ).toLocaleDateString()}
                                </span>
                            </th>
                            <td data-label="Language">
                                {item.language ?? "Unknown"}
                            </td>
                            <td data-label="Audio · review">
                                {duration(item.duration_seconds)} ·{" "}
                                {hours(item.review_minutes)}
                            </td>
                            <td data-label="Priority">
                                <span className="score">
                                    {item.score.toFixed(2)}
                                </span>
                                <span className="signal-values">
                                    {SIGNALS.map(
                                        (s) =>
                                            `${SIGNAL_LABEL[s]} ${signalValue(item.signals[s])}`,
                                    ).join(" · ")}
                                </span>
                            </td>
                            <td data-label="Signals">
                                <Chips item={item} />
                            </td>
                            <td data-label="Why it is ranked here">
                                <ul className="reasons">
                                    {item.reasons.map((reason) => (
                                        <li key={reason}>{reason}</li>
                                    ))}
                                </ul>
                            </td>
                        </tr>
                    ))}
                </tbody>
            </table>
            <p className="field-hint">
                Opening a call goes to its human review. Audio plays only from
                your local copy, which is checked against the recorded checksum;
                this page never streams audio.
            </p>
        </section>
    );
}

function Settings({ queue }: { queue: ActiveLearningQueue }) {
    const s = queue.settings;
    return (
        <details className="panel learning-settings">
            <summary>How priorities are computed</summary>
            <ul>
                {SIGNALS.map((signal) => (
                    <li key={signal}>
                        {SIGNAL_LABEL[signal]}: weight{" "}
                        {(s.weights[signal] ?? 0).toFixed(2)}
                    </li>
                ))}
                <li>
                    Uncertainty method: {s.method.replace("_", " ")}; low
                    confidence below {s.low_confidence.toFixed(2)}
                </li>
                <li>
                    At most {Math.round(s.max_owner_share * 100)}% of the queue
                    from one agent and {Math.round(s.max_language_share * 100)}%
                    from one language
                    {queue.caps_relaxed
                        ? " (relaxed: the permitted pool lacks diversity)"
                        : ""}
                </li>
                <li>
                    Near-identical transcripts (similarity ≥{" "}
                    {s.near_duplicate.toFixed(2)}) are skipped; a language
                    reaches half its coverage priority at{" "}
                    {s.language_target_minutes} labelled or queued minutes
                </li>
                <li>
                    Labelled audio so far:{" "}
                    {Object.entries(queue.labelled_minutes_by_language)
                        .map(([lang, min]) => `${lang} ${min} min`)
                        .join(", ") || "none"}
                </li>
                <li>
                    Configuration <code>{s.config_digest}</code>
                </li>
            </ul>
        </details>
    );
}

export function ActiveLearningPage() {
    const { identity } = useSession();
    const operator =
        identity.data?.role === "supervisor" || identity.data?.role === "admin";
    const [draft, setDraft] = useState("8");
    const [budget, setBudget] = useState(8);
    const path = queuePath(budget);
    const queue = useApiQuery<ActiveLearningQueue>(
        path ?? "/api/v1/active-learning/queue",
        "ActiveLearningQueue",
        operator && path !== null,
    );
    const invalid = queuePath(Number(draft)) === null;
    return (
        <>
            <Heading title="Annotation priorities">
                Choose which permitted calls to transcribe-review next, within
                the reviewer hours you have. Priorities guide review; they are
                not labels.
            </Heading>
            <p className="scope-label">
                <Link to="/models">Back to model lab</Link>
            </p>
            {!operator ? (
                <Empty title="Supervisors only">
                    Only supervisors and admins see annotation priorities.
                </Empty>
            ) : (
                <>
                    <form
                        className="panel learning-form"
                        aria-label="Reviewer budget"
                        onSubmit={(e) => {
                            e.preventDefault();
                            if (!invalid) setBudget(Number(draft));
                        }}
                    >
                        <label>
                            Reviewer hours available
                            <input
                                type="number"
                                min={MIN_BUDGET}
                                max={MAX_BUDGET}
                                step={0.5}
                                value={draft}
                                aria-describedby="budget-hint"
                                onChange={(e) => setDraft(e.target.value)}
                            />
                        </label>
                        <button className="button" disabled={invalid}>
                            Rank calls
                        </button>
                        <p className="field-hint" id="budget-hint">
                            {invalid
                                ? `Enter between ${MIN_BUDGET} and ${MAX_BUDGET} hours.`
                                : "Only calls with a current training permission are ranked."}
                        </p>
                    </form>
                    {queue.isError ? (
                        <QueryProblem
                            error={queue.error}
                            retry={queue.refetch}
                        />
                    ) : !queue.data ? (
                        <Pending />
                    ) : (
                        <>
                            <Summary queue={queue.data} />
                            <div className="learning-caveats" role="note">
                                <ul>
                                    {(queue.data.caveats ?? []).map((c) => (
                                        <li key={c}>{c}</li>
                                    ))}
                                </ul>
                            </div>
                            {queue.data.items.length ? (
                                <QueueTable queue={queue.data} />
                            ) : (
                                <Empty title="No calls to prioritise">
                                    No unlabelled call has a current training
                                    permission, or none fits the budget.
                                    Restricted calls are counted above.
                                </Empty>
                            )}
                            <Settings queue={queue.data} />
                        </>
                    )}
                </>
            )}
        </>
    );
}
