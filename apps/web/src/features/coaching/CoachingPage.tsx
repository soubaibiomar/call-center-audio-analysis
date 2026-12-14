import { useState } from "react";
import { Link } from "react-router-dom";
import { useQueryClient } from "@tanstack/react-query";
import { useSession } from "../../app/auth";
import type {
    AnalyticsSummary,
    CoachingPlanPage,
    CoachingPlanView,
    PlanHistory,
} from "../../lib/api/generated";
import { ApiError, sendResource } from "../../lib/api/client";
import { useApiQuery } from "../../lib/api/queries";
import { Empty, Heading, Pending, QueryProblem } from "../workspace/shared";
import { defaultFilters } from "../analytics/operations";
import {
    citedEvidence,
    DIMENSION_LABEL,
    STATE_LABEL,
    supportLabel,
    TASK_LABEL,
    windowLabel,
    type Theme,
} from "./coaching";
import "./coaching.css";

function errorText(error: unknown): string {
    if (error instanceof ApiError) {
        if (error.status === 409)
            return "The plan changed since you opened it, or a theme still has an unresolved unsupported-claim flag. Reload and try again.";
        if (error.status === 422)
            return "This change was refused. Text cannot rely on emotion inference, and only plans with grounded themes can be approved.";
        if (error.status === 403)
            return "Only supervisors and admins can do this.";
        if (error.status === 404) return "No eligible agent or team was found.";
    }
    return "The request could not be completed.";
}

function GenerateForm({ onCreated }: { onCreated: (id: string) => void }) {
    const { accessToken } = useSession();
    const [scope, setScope] = useState<"agent" | "team">("agent");
    const [target, setTarget] = useState("");
    // Lazy initialisers: the clock is read once, not on every render.
    const [from, setFrom] = useState(() => defaultFilters().date_from);
    const [to, setTo] = useState(() => defaultFilters().date_to);
    const [busy, setBusy] = useState(false);
    const [error, setError] = useState("");
    const people = useApiQuery<AnalyticsSummary>(
        `/api/v1/analytics/summary?date_from=${from}&date_to=${to}`,
        "AnalyticsSummary",
    );
    const options =
        scope === "agent" ? people.data?.by_agent : people.data?.by_team;
    return (
        <form
            className="panel coaching-form"
            aria-label="Generate a coaching plan"
            onSubmit={(e) => {
                e.preventDefault();
                if (!target) return;
                setBusy(true);
                setError("");
                sendResource("/api/v1/coaching/plans", accessToken, "POST", {
                    ...(scope === "agent"
                        ? { agent_id: target }
                        : { team: target }),
                    date_from: from,
                    date_to: to,
                })
                    .then((plan) => onCreated((plan as CoachingPlanView).id))
                    .catch((e) => setError(errorText(e)))
                    .finally(() => setBusy(false));
            }}
        >
            <h2>Draft a plan from reviewed calls</h2>
            <p className="field-hint">
                Only independently approved reviews count as evidence. A theme
                needs at least three reviewed calls and half of the period's
                reviewed calls. Emotion predictions are never used.
            </p>
            <div className="coaching-fields">
                <fieldset className="segmented">
                    <legend className="sr-only">Plan scope</legend>
                    {(["agent", "team"] as const).map((value) => (
                        <button
                            key={value}
                            type="button"
                            aria-pressed={scope === value}
                            onClick={() => {
                                setScope(value);
                                setTarget("");
                            }}
                        >
                            {value === "agent" ? "Agent" : "Team"}
                        </button>
                    ))}
                </fieldset>
                <label>
                    {scope === "agent" ? "Agent" : "Team"}
                    <select
                        value={target}
                        onChange={(e) => setTarget(e.target.value)}
                    >
                        <option value="">Choose…</option>
                        {(options ?? [])
                            .filter(
                                (row) =>
                                    scope === "agent" ||
                                    row.key !== "Unassigned",
                            )
                            .map((row) => (
                                <option key={row.key} value={row.key}>
                                    {row.label} · {row.calls} calls
                                </option>
                            ))}
                    </select>
                </label>
                <label>
                    From (UTC)
                    <input
                        type="date"
                        value={from}
                        max={to}
                        onChange={(e) => setFrom(e.target.value)}
                    />
                </label>
                <label>
                    To (UTC)
                    <input
                        type="date"
                        value={to}
                        min={from}
                        onChange={(e) => setTo(e.target.value)}
                    />
                </label>
                <button
                    className="button"
                    type="submit"
                    disabled={!target || busy}
                >
                    {busy ? "Drafting…" : "Draft coaching plan"}
                </button>
            </div>
            {error && (
                <p role="alert" className="error-message">
                    {error}
                </p>
            )}
        </form>
    );
}

function ThemeCard({
    plan,
    theme,
    operator,
    onEdit,
}: {
    plan: CoachingPlanView;
    theme: Theme;
    operator: boolean;
    onEdit: (change: Record<string, unknown>, rationale: string) => void;
}) {
    const [editing, setEditing] = useState(false);
    const [title, setTitle] = useState(theme.title);
    const [summary, setSummary] = useState(theme.summary);
    const [exercise, setExercise] = useState(theme.suggested_exercise ?? "");
    const [rationale, setRationale] = useState("");
    const draft = plan.state === "draft";
    const flagged = (plan.flagged_themes ?? []).includes(theme.theme_id);
    return (
        <article
            className={`panel theme-card ${theme.kind}`}
            aria-labelledby={`theme-${theme.theme_id}`}
            data-testid="theme-card"
        >
            <div className="theme-head">
                <span className="pill neutral">
                    {theme.kind === "strength"
                        ? "Strength"
                        : "Improvement theme"}
                </span>
                <span className="pill neutral">
                    {DIMENSION_LABEL[theme.dimension] ?? theme.dimension}
                </span>
                <span className="pill neutral">
                    Confidence: {theme.confidence}
                </span>
                {draft && (
                    <span className="pill hypothesis" data-testid="hypothesis">
                        Hypothesis · not yet approved
                    </span>
                )}
            </div>
            {operator && flagged && (
                <p
                    className="notice caution-note"
                    role="note"
                    data-testid="theme-flag"
                >
                    Reviewers found a claim that the cited evidence does not
                    confirm. Remove this theme, or revise it and have it
                    reviewed again before approving the plan.
                </p>
            )}
            {editing ? (
                <div className="theme-edit">
                    <label>
                        Title
                        <input
                            value={title}
                            maxLength={120}
                            onChange={(e) => setTitle(e.target.value)}
                        />
                    </label>
                    <label>
                        Summary
                        <textarea
                            value={summary}
                            rows={3}
                            maxLength={600}
                            onChange={(e) => setSummary(e.target.value)}
                        />
                    </label>
                    {theme.kind === "improvement" && (
                        <label>
                            Exercise
                            <textarea
                                value={exercise}
                                rows={2}
                                maxLength={600}
                                onChange={(e) => setExercise(e.target.value)}
                            />
                        </label>
                    )}
                    <label>
                        Reason for the change (kept in the audit trail)
                        <input
                            value={rationale}
                            onChange={(e) => setRationale(e.target.value)}
                        />
                    </label>
                    <div className="theme-actions">
                        <button
                            className="button compact"
                            disabled={rationale.trim().length < 10}
                            onClick={() => {
                                onEdit(
                                    {
                                        theme_id: theme.theme_id,
                                        title,
                                        summary,
                                        ...(theme.kind === "improvement" &&
                                        exercise
                                            ? { suggested_exercise: exercise }
                                            : {}),
                                    },
                                    rationale,
                                );
                                setEditing(false);
                            }}
                        >
                            Save edit
                        </button>
                        <button
                            className="secondary-button compact"
                            onClick={() => setEditing(false)}
                        >
                            Cancel
                        </button>
                    </div>
                </div>
            ) : (
                <>
                    <h3 id={`theme-${theme.theme_id}`}>{theme.title}</h3>
                    <p>{theme.summary}</p>
                    {theme.suggested_exercise && (
                        <p className="theme-exercise">
                            <strong>Exercise:</strong>{" "}
                            {theme.suggested_exercise}
                        </p>
                    )}
                </>
            )}
            <details className="theme-evidence">
                <summary>Evidence: {supportLabel(theme)}</summary>
                <ul>
                    {citedEvidence(plan, theme).map((call) => (
                        <li key={call.call_id}>
                            <Link
                                className="record-link"
                                to={`/calls/${call.call_id}`}
                            >
                                {call.call_id.slice(0, 8)}…
                            </Link>{" "}
                            · {call.processed_at.slice(0, 10)} ·{" "}
                            {DIMENSION_LABEL[theme.dimension]}{" "}
                            {call.scores[theme.dimension]}/5
                            {!call.still_approved && (
                                <span className="pill caution">
                                    Review no longer approved
                                </span>
                            )}
                            <p className="field-hint">
                                {call.justifications[theme.dimension]}
                            </p>
                        </li>
                    ))}
                </ul>
            </details>
            {theme.task_status && (
                <div className="task-row">
                    <span className="pill neutral" data-testid="task-status">
                        Task: {TASK_LABEL[theme.task_status]}
                    </span>
                    {operator && plan.state === "approved" && (
                        <label>
                            Update task
                            <select
                                value={theme.task_status}
                                onChange={(e) =>
                                    onEdit(
                                        {
                                            theme_id: theme.theme_id,
                                            task_status: e.target.value,
                                        },
                                        "Task progress updated by supervisor",
                                    )
                                }
                            >
                                {Object.entries(TASK_LABEL).map(
                                    ([value, label]) => (
                                        <option key={value} value={value}>
                                            {label}
                                        </option>
                                    ),
                                )}
                            </select>
                        </label>
                    )}
                </div>
            )}
            {operator && draft && !editing && (
                <div className="theme-actions">
                    <button
                        className="secondary-button compact"
                        onClick={() => setEditing(true)}
                    >
                        Edit wording
                    </button>
                    <button
                        className="secondary-button compact"
                        onClick={() =>
                            onEdit(
                                { theme_id: theme.theme_id, remove: true },
                                "Theme removed by supervisor during review",
                            )
                        }
                    >
                        Remove theme
                    </button>
                </div>
            )}
        </article>
    );
}

function PlanDetail({ id, operator }: { id: string; operator: boolean }) {
    const { accessToken } = useSession();
    const client = useQueryClient();
    const plan = useApiQuery<CoachingPlanView>(
        `/api/v1/coaching/plans/${id}`,
        "CoachingPlanView",
    );
    const history = useApiQuery<PlanHistory>(
        `/api/v1/coaching/plans/${id}/history`,
        "PlanHistory",
    );
    const [rationale, setRationale] = useState("");
    const [error, setError] = useState("");
    if (plan.isError)
        return <QueryProblem error={plan.error} retry={plan.refetch} />;
    if (!plan.data) return <Pending />;
    const data = plan.data;
    const refresh = () => {
        void client.invalidateQueries({ queryKey: ["workspace"] });
    };
    const edit = (change: Record<string, unknown>, reason: string) => {
        setError("");
        sendResource(`/api/v1/coaching/plans/${id}`, accessToken, "PATCH", {
            expected_revision: data.revision,
            rationale: reason,
            themes: [change],
        })
            .then(refresh)
            .catch((e) => setError(errorText(e)));
    };
    const decide = (action: "approve" | "reject") => {
        setError("");
        sendResource(
            `/api/v1/coaching/plans/${id}/decisions`,
            accessToken,
            "POST",
            { expected_revision: data.revision, action, rationale },
        )
            .then(() => {
                setRationale("");
                refresh();
            })
            .catch((e) => setError(errorText(e)));
    };
    const strengths = data.themes.filter((t) => t.kind === "strength");
    const improvements = data.themes.filter((t) => t.kind === "improvement");
    return (
        <section className="plan-detail" aria-labelledby="plan-title">
            <div className="panel plan-meta">
                <div className="section-title">
                    <h2 id="plan-title">
                        {data.scope_type === "agent"
                            ? (data.agent_name ?? "Agent")
                            : `Team ${data.team}`}
                    </h2>
                    <span
                        className={`pill ${data.state === "approved" ? "positive" : "neutral"}`}
                        data-testid="plan-state"
                    >
                        {STATE_LABEL[data.state]}
                    </span>
                </div>
                <p className="field-hint">
                    {windowLabel(data)} · {data.evidence.length} independently
                    reviewed call(s) · drafted by {data.generator}
                    {data.model_id ? ` (${data.model_id})` : ""} · revision{" "}
                    {data.revision}
                </p>
                <p className="field-hint">
                    Advisory only. Themes come from rubric scores on reviewed
                    calls, not from emotion predictions, and are not a
                    performance rating.
                </p>
                {!data.evidence_current && (
                    <p className="notice caution-note" role="note">
                        At least one cited review is no longer approved. Check
                        the evidence before acting on this plan.
                    </p>
                )}
                {data.abstain_reason && (
                    <p className="notice" data-testid="abstain-reason">
                        <strong>No coaching themes:</strong>{" "}
                        {data.abstain_reason}
                    </p>
                )}
                {data.grounding.rejected.length > 0 && (
                    <details>
                        <summary>
                            {data.grounding.rejected.length} drafted theme(s)
                            dropped by evidence checks
                        </summary>
                        <ul>
                            {data.grounding.rejected.map((r, i) => (
                                <li key={i}>
                                    {r.title}: {r.reason}
                                </li>
                            ))}
                        </ul>
                    </details>
                )}
            </div>
            {improvements.length > 0 && <h3>Improvement themes</h3>}
            {improvements.map((theme) => (
                <ThemeCard
                    key={theme.theme_id}
                    plan={data}
                    theme={theme}
                    operator={operator}
                    onEdit={edit}
                />
            ))}
            {strengths.length > 0 && <h3>Strengths</h3>}
            {strengths.map((theme) => (
                <ThemeCard
                    key={theme.theme_id}
                    plan={data}
                    theme={theme}
                    operator={operator}
                    onEdit={edit}
                />
            ))}
            {operator && data.state === "draft" && (
                <div className="panel decision-panel">
                    <h3>Supervisor decision</h3>
                    <label>
                        Decision rationale (required, kept in the audit trail)
                        <textarea
                            value={rationale}
                            rows={2}
                            onChange={(e) => setRationale(e.target.value)}
                        />
                    </label>
                    <div className="theme-actions">
                        <button
                            className="button"
                            disabled={
                                rationale.trim().length < 10 ||
                                !data.themes.length ||
                                (data.flagged_themes ?? []).length > 0
                            }
                            onClick={() => decide("approve")}
                        >
                            Approve plan
                        </button>
                        <button
                            className="secondary-button"
                            disabled={rationale.trim().length < 10}
                            onClick={() => decide("reject")}
                        >
                            Reject plan
                        </button>
                    </div>
                </div>
            )}
            {data.decided_at && (
                <p className="field-hint" data-testid="decision">
                    {data.state === "approved" ? "Approved" : "Rejected"} on{" "}
                    {data.decided_at.slice(0, 16).replace("T", " ")} UTC ·{" "}
                    {data.decision_rationale}
                </p>
            )}
            {error && (
                <p role="alert" className="error-message">
                    {error}
                </p>
            )}
            {operator && (
                <details className="panel history-panel">
                    <summary>Audit trail</summary>
                    <ol>
                        {(history.data?.items ?? []).map((event) => (
                            <li key={event.revision}>
                                <strong>
                                    r{event.revision} · {event.action}
                                </strong>{" "}
                                ·{" "}
                                {event.created_at
                                    .slice(0, 16)
                                    .replace("T", " ")}{" "}
                                UTC
                                {event.rationale && ` · ${event.rationale}`}
                                {event.changes.length > 0 &&
                                    ` · ${event.changes
                                        .map((c) => `${c.theme_id} ${c.field}`)
                                        .join(", ")}`}
                            </li>
                        ))}
                    </ol>
                </details>
            )}
        </section>
    );
}

export function CoachingPage() {
    const { identity } = useSession();
    const operator =
        identity.data?.role === "supervisor" || identity.data?.role === "admin";
    const [selected, setSelected] = useState("");
    const client = useQueryClient();
    const plans = useApiQuery<CoachingPlanPage>(
        "/api/v1/coaching/plans",
        "CoachingPlanPage",
    );
    const id = selected || plans.data?.items[0]?.id || "";
    return (
        <>
            <Heading title="Coaching">
                Advisory plans built from repeated patterns in independently
                reviewed calls. A supervisor decides; every theme links to its
                evidence.
            </Heading>
            <p className="scope-label">
                <Link to="/coaching/calls">
                    Call-specific follow-up for a single call
                </Link>
                {operator && (
                    <>
                        {" · "}
                        <Link to="/coaching/evaluation">
                            Coaching quality review
                        </Link>
                    </>
                )}
            </p>
            {operator && (
                <GenerateForm
                    onCreated={(newId) => {
                        setSelected(newId);
                        void client.invalidateQueries({
                            queryKey: ["workspace"],
                        });
                    }}
                />
            )}
            {plans.isError ? (
                <QueryProblem error={plans.error} retry={plans.refetch} />
            ) : !plans.data ? (
                <Pending />
            ) : !plans.data.items.length ? (
                <Empty title="No coaching plans">
                    {operator
                        ? "Draft a plan above once agents have independently reviewed calls."
                        : "No approved coaching plan has been shared with you yet."}
                </Empty>
            ) : (
                <div className="coaching-layout">
                    <section className="panel plan-list" aria-label="Plans">
                        <h2>{operator ? "Plans" : "Your approved plans"}</h2>
                        <ul>
                            {plans.data.items.map((plan) => (
                                <li key={plan.id}>
                                    <button
                                        className="plan-link"
                                        aria-current={plan.id === id}
                                        onClick={() => setSelected(plan.id)}
                                    >
                                        <strong>
                                            {plan.scope_type === "agent"
                                                ? plan.agent_name
                                                : `Team ${plan.team}`}
                                        </strong>
                                        <span>{windowLabel(plan)}</span>
                                        <span className="pill neutral">
                                            {STATE_LABEL[plan.state]}
                                        </span>
                                        <span className="field-hint">
                                            {plan.abstained
                                                ? "No themes (abstained)"
                                                : `${plan.themes} theme(s)`}
                                        </span>
                                    </button>
                                </li>
                            ))}
                        </ul>
                    </section>
                    {id && <PlanDetail key={id} id={id} operator={operator} />}
                </div>
            )}
        </>
    );
}
