import { useState } from "react";
import { Link } from "react-router-dom";
import { useQueryClient } from "@tanstack/react-query";
import { useSession } from "../../app/auth";
import type {
    AgreementView,
    ArmView,
    EvalReport,
    QueueItem,
    QueuePage,
    RubricView,
    SampleResult,
} from "../../lib/api/generated";
import { ApiError, sendResource } from "../../lib/api/client";
import { useApiQuery } from "../../lib/api/queries";
import { Empty, Heading, Pending, QueryProblem } from "../workspace/shared";
import { defaultFilters } from "../analytics/operations";
import { DIMENSION_LABEL } from "./coaching";
import {
    ARM_LABEL,
    CRITERIA,
    CRITERION_LABEL,
    EMPTY_FORM,
    fixed,
    kappaBand,
    percent,
    reviewProblem,
    toSubmit,
    type Reason,
    type ReviewForm,
} from "./evaluation";
import "./coaching.css";

function failure(error: unknown): string {
    if (error instanceof ApiError) {
        if (error.status === 409)
            return "This item already has your review or its two independent reviews.";
        if (error.status === 422)
            return "The review was refused: check that it follows the rubric rules.";
        if (error.status === 403)
            return "Only supervisors and admins review coaching quality.";
    }
    return "The request could not be completed.";
}

function SampleForm({ onDone }: { onDone: () => void }) {
    const { accessToken } = useSession();
    const [from, setFrom] = useState(() => defaultFilters().date_from);
    const [to, setTo] = useState(() => defaultFilters().date_to);
    const [perArm, setPerArm] = useState(10);
    const [result, setResult] = useState("");
    const [busy, setBusy] = useState(false);
    return (
        <form
            className="panel coaching-form"
            aria-label="Sample items for review"
            onSubmit={(e) => {
                e.preventDefault();
                setBusy(true);
                setResult("");
                sendResource(
                    "/api/v1/coaching/evaluations/samples",
                    accessToken,
                    "POST",
                    { date_from: from, date_to: to, per_arm: perArm },
                )
                    .then((r) => {
                        const s = r as SampleResult;
                        setResult(
                            `Added ${s.created.grounded ?? 0} plan theme(s) and ${s.created.baseline ?? 0} single-call follow-up(s); ${s.items_total} item(s) in the review set.`,
                        );
                        onDone();
                    })
                    .catch((err) => setResult(failure(err)))
                    .finally(() => setBusy(false));
            }}
        >
            <h2>Build the review set</h2>
            <p className="field-hint">
                Freezes coaching plan themes and, for comparison, the original
                single-call QA follow-up of reviewed calls in this period.
                Reviewers are not told which is which.
            </p>
            <div className="coaching-fields">
                <label>
                    From
                    <input
                        type="date"
                        value={from}
                        onChange={(e) => setFrom(e.target.value)}
                    />
                </label>
                <label>
                    To
                    <input
                        type="date"
                        value={to}
                        onChange={(e) => setTo(e.target.value)}
                    />
                </label>
                <label>
                    Items per source
                    <input
                        type="number"
                        min={1}
                        max={50}
                        value={perArm}
                        onChange={(e) => setPerArm(Number(e.target.value))}
                    />
                </label>
                <button className="button" disabled={busy}>
                    Sample items
                </button>
            </div>
            {result && (
                <output className="field-hint sample-result">{result}</output>
            )}
        </form>
    );
}

function EvidenceList({ item }: { item: QueueItem }) {
    return (
        <div className="eval-evidence">
            <h3>Evidence ({item.evidence.length} reviewed call(s))</h3>
            {item.evidence.map((e) => (
                <details key={e.call_id}>
                    <summary>
                        Call {e.call_id.slice(0, 8)} ·{" "}
                        {new Date(e.processed_at).toLocaleDateString()}
                    </summary>

                    <table className="evidence-table">
                        <caption className="sr-only">
                            Reviewed rubric scores and notes
                        </caption>
                        <thead>
                            <tr>
                                <th scope="col">Dimension</th>
                                <th scope="col">Score</th>
                                <th scope="col">Reviewer-checked note</th>
                            </tr>
                        </thead>
                        <tbody>
                            {Object.entries(e.scores).map(([d, score]) => (
                                <tr key={d}>
                                    <th scope="row">
                                        {DIMENSION_LABEL[d] ?? d}
                                    </th>
                                    <td>{score}</td>
                                    <td>{e.justifications[d]}</td>
                                </tr>
                            ))}
                        </tbody>
                    </table>
                    <ul className="passages" aria-label="Transcript passages">
                        {e.passages.map((p, i) => (
                            <li key={i}>{p}</li>
                        ))}
                    </ul>
                </details>
            ))}
        </div>
    );
}

function ReviewPanel({
    item,
    rubric,
    onDone,
}: {
    item: QueueItem;
    rubric: RubricView;
    onDone: () => void;
}) {
    const { accessToken } = useSession();
    const [form, setForm] = useState<ReviewForm>(EMPTY_FORM);
    const [error, setError] = useState("");
    const problem = reviewProblem(form, rubric.failing_at_or_below);
    const toggle = (reason: Reason) =>
        setForm((f) => ({
            ...f,
            reasons: f.reasons.includes(reason)
                ? f.reasons.filter((r) => r !== reason)
                : [...f.reasons, reason],
        }));
    return (
        <div className="eval-grid">
            <article
                className="panel eval-item"
                aria-labelledby="eval-item-title"
                data-testid="eval-item"
            >
                <span className="pill hypothesis">
                    Coaching text under review
                </span>
                <h2 id="eval-item-title">{item.title}</h2>
                <p>{item.summary}</p>
                {item.suggested_exercise && (
                    <p>
                        <strong>Suggested step:</strong>{" "}
                        {item.suggested_exercise}
                    </p>
                )}
                <EvidenceList item={item} />
            </article>
            <form
                className="panel eval-form"
                aria-label="Rubric review"
                onSubmit={(e) => {
                    e.preventDefault();
                    if (problem) return;
                    setError("");
                    sendResource(
                        `/api/v1/coaching/evaluations/items/${item.id}/reviews`,
                        accessToken,
                        "POST",
                        toSubmit(form),
                    )
                        .then(() => {
                            setForm(EMPTY_FORM);
                            onDone();
                        })
                        .catch((err) => setError(failure(err)));
                }}
            >
                <h2>Your review</h2>
                {rubric.criteria.map((c) => (
                    <fieldset key={c.key} className="rubric-row">
                        <legend>
                            {CRITERION_LABEL[c.key]}{" "}
                            <span className="field-hint">{c.question}</span>
                        </legend>
                        <div className="score-scale">
                            {[1, 2, 3, 4, 5].map((n) => (
                                <label key={n}>
                                    <input
                                        type="radio"
                                        name={`score-${c.key}`}
                                        checked={form.scores[c.key] === n}
                                        onChange={() =>
                                            setForm((f) => ({
                                                ...f,
                                                scores: {
                                                    ...f.scores,
                                                    [c.key]: n,
                                                },
                                            }))
                                        }
                                    />
                                    {n}
                                </label>
                            ))}
                        </div>
                        <p className="field-hint anchors">
                            1: {c.anchors["1"]} · 5: {c.anchors["5"]}
                        </p>
                    </fieldset>
                ))}
                <div className="claim-counts">
                    <label>
                        Claims in the text
                        <input
                            type="number"
                            min={1}
                            max={20}
                            value={form.claimsTotal}
                            onChange={(e) =>
                                setForm((f) => ({
                                    ...f,
                                    claimsTotal: Number(e.target.value),
                                }))
                            }
                        />
                    </label>
                    <label>
                        Claims not confirmed by the evidence
                        <input
                            type="number"
                            min={0}
                            max={20}
                            value={form.claimsUnsupported}
                            onChange={(e) =>
                                setForm((f) => ({
                                    ...f,
                                    claimsUnsupported: Number(e.target.value),
                                }))
                            }
                        />
                    </label>
                </div>
                <fieldset className="segmented">
                    <legend>Verdict</legend>
                    {(["accept", "reject"] as const).map((v) => (
                        <button
                            key={v}
                            type="button"
                            aria-pressed={form.verdict === v}
                            onClick={() =>
                                setForm((f) => ({ ...f, verdict: v }))
                            }
                        >
                            {v === "accept" ? "Accept" : "Reject"}
                        </button>
                    ))}
                </fieldset>
                <fieldset className="reason-list">
                    <legend>Reasons</legend>
                    {rubric.reasons.map((r) => (
                        <label key={r.code}>
                            <input
                                type="checkbox"
                                checked={form.reasons.includes(r.code)}
                                onChange={() => toggle(r.code)}
                            />
                            {r.label}
                        </label>
                    ))}
                </fieldset>
                <label>
                    Comment (optional)
                    <textarea
                        rows={2}
                        maxLength={500}
                        value={form.comment}
                        onChange={(e) =>
                            setForm((f) => ({ ...f, comment: e.target.value }))
                        }
                    />
                </label>
                {problem && (
                    <p className="field-hint" data-testid="review-problem">
                        {problem}
                    </p>
                )}
                {error && (
                    <p className="error-message" role="alert">
                        {error}
                    </p>
                )}
                <button className="button" disabled={!!problem}>
                    Submit review
                </button>
            </form>
        </div>
    );
}

function AgreementPanel({ a, title }: { a: AgreementView; title: string }) {
    return (
        <section className="panel agreement-panel" aria-label={title}>
            <h3>{title}</h3>
            <p className="field-hint">
                {a.pairs} double-reviewed item(s). Verdict agreement{" "}
                {percent(a.verdict_percent_agreement)}; Cohen&apos;s kappa{" "}
                {fixed(a.verdict_kappa)} ({kappaBand(a.verdict_kappa)})
                {a.verdict_kappa_ci95
                    ? `, 95% interval ${fixed(a.verdict_kappa_ci95[0])} to ${fixed(a.verdict_kappa_ci95[1])}`
                    : ", no interval below 5 pairs"}
                .
            </p>

            <table className="evidence-table agreement-table">
                <caption className="sr-only">
                    Agreement per rubric criterion
                </caption>
                <thead>
                    <tr>
                        <th scope="col">Criterion</th>
                        <th scope="col">Weighted kappa</th>
                        <th scope="col">Pairs 2+ points apart</th>
                    </tr>
                </thead>
                <tbody>
                    {CRITERIA.map((c) => (
                        <tr key={c}>
                            <th scope="row">{CRITERION_LABEL[c]}</th>
                            <td>{fixed(a.criterion_weighted_kappa[c])}</td>
                            <td>{a.score_gaps_ge_2[c] ?? 0}</td>
                        </tr>
                    ))}
                </tbody>
            </table>
            <h4>Why reviewers disagreed on the verdict</h4>
            {a.disagreement_reasons.length ? (
                <ul className="reason-counts">
                    {a.disagreement_reasons.map((r) => (
                        <li key={r.reason}>
                            {r.label}: <strong>{r.count}</strong>
                        </li>
                    ))}
                </ul>
            ) : (
                <p className="field-hint">No verdict disagreements yet.</p>
            )}
        </section>
    );
}

function ArmCard({ arm }: { arm: ArmView }) {
    return (
        <section
            className="panel kpi-card eval-arm"
            aria-labelledby={`arm-${arm.arm}`}
            data-testid={`arm-${arm.arm}`}
        >
            <h3 id={`arm-${arm.arm}`}>{ARM_LABEL[arm.arm]}</h3>
            <dl className="arm-stats">
                <div>
                    <dt>Reviews accepting</dt>
                    <dd>{percent(arm.acceptance_rate)}</dd>
                </div>
                <div>
                    <dt>Claims confirmed by evidence</dt>
                    <dd>{percent(arm.factual_support_rate)}</dd>
                </div>
                <div>
                    <dt>Unsupported claims</dt>
                    <dd>
                        {arm.claims_unsupported} of {arm.claims_total}
                    </dd>
                </div>
            </dl>
            <p className="field-hint">
                {arm.items} item(s), {arm.reviews} review(s),{" "}
                {arm.double_reviewed} double-reviewed;{" "}
                {arm.items_flagged_unsupported} item(s) flagged unsupported.
            </p>
            <p className="field-hint">
                Mean scores:{" "}
                {CRITERIA.map(
                    (c) =>
                        `${CRITERION_LABEL[c]} ${fixed(arm.mean_scores[c], 1)}`,
                ).join(" · ")}
            </p>
        </section>
    );
}

function Results({ report }: { report: EvalReport }) {
    return (
        <section className="eval-results" aria-labelledby="eval-results-title">
            <h2 id="eval-results-title">Results</h2>
            <div className="notice caution-note eval-caveats" role="note">
                <ul>
                    {report.caveats.map((c) => (
                        <li key={c}>{c}</li>
                    ))}
                </ul>
            </div>
            <div className="eval-arms">
                {report.arms.map((arm) => (
                    <ArmCard key={arm.arm} arm={arm} />
                ))}
            </div>
            <AgreementPanel
                a={report.agreement}
                title={`Inter-rater agreement (${report.reviewers} reviewer(s), both sources)`}
            />
        </section>
    );
}

export function EvaluationPage() {
    const { identity } = useSession();
    const client = useQueryClient();
    const operator =
        identity.data?.role === "supervisor" || identity.data?.role === "admin";
    const queue = useApiQuery<QueuePage>(
        "/api/v1/coaching/evaluations/queue?limit=1",
        "QueuePage",
        operator,
    );
    const report = useApiQuery<EvalReport>(
        "/api/v1/coaching/evaluations/report",
        "EvalReport",
        operator,
    );
    const refresh = () =>
        void client.invalidateQueries({ queryKey: ["workspace"] });
    return (
        <>
            <Heading title="Coaching quality review">
                Two supervisors independently score coaching text against the
                reviewed evidence. Recommendations stay hypotheses until a
                supervisor approves them.
            </Heading>
            <p className="scope-label">
                <Link to="/coaching">Back to coaching plans</Link>
            </p>
            {!operator ? (
                <Empty title="Supervisors only">
                    Only supervisors and admins review coaching quality.
                </Empty>
            ) : (
                <>
                    <SampleForm onDone={refresh} />
                    {queue.isError ? (
                        <QueryProblem
                            error={queue.error}
                            retry={queue.refetch}
                        />
                    ) : !queue.data ? (
                        <Pending />
                    ) : queue.data.items[0] ? (
                        <section aria-labelledby="queue-title">
                            <h2 id="queue-title" className="queue-title">
                                Review queue · {queue.data.remaining} item(s)
                                waiting for you
                            </h2>
                            <ReviewPanel
                                key={queue.data.items[0].id}
                                item={queue.data.items[0]}
                                rubric={queue.data.rubric}
                                onDone={refresh}
                            />
                        </section>
                    ) : (
                        <Empty title="Nothing to review">
                            You have reviewed every item in the set, or it is
                            empty. Sample items above to add more.
                        </Empty>
                    )}
                    {report.isError ? (
                        <QueryProblem
                            error={report.error}
                            retry={report.refetch}
                        />
                    ) : report.data ? (
                        <Results report={report.data} />
                    ) : (
                        <Pending />
                    )}
                </>
            )}
        </>
    );
}
