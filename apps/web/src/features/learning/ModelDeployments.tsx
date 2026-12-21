import { useState } from "react";
import { useQueryClient } from "@tanstack/react-query";
import { useSession } from "../../app/auth";
import type {
    DeploymentPage,
    DeploymentView,
    Gate,
} from "../../lib/api/generated";
import { ApiError, sendResource } from "../../lib/api/client";
import { useApiQuery } from "../../lib/api/queries";
import { settle } from "../../lib/motion";
import { Empty, Pending, QueryProblem } from "../workspace/shared";
import "./learning.css";

type Action = DeploymentView["allowed"][number];

export const STATE_LABEL: Record<DeploymentView["state"], string> = {
    candidate: "Candidate",
    evaluated: "Evaluated",
    approved: "Approved, not serving",
    shadow: "Shadow: answers compared, not used",
    canary: "Canary",
    deployed: "In use",
    retired: "Retired",
    rejected: "Rejected",
};

export const ACTION: Record<Action, { label: string; effect: string }> = {
    evaluate: {
        label: "Check criteria",
        effect: "Score this version against the fixed criteria. Nothing changes for calls.",
    },
    approve: {
        label: "Approve",
        effect: "Allow this version to be tried on calls. Nothing changes for calls yet.",
    },
    reject: {
        label: "Reject",
        effect: "This version can never be used. This cannot be undone.",
    },
    shadow: {
        label: "Start shadow",
        effect: "This version also transcribes calls, but agents keep seeing the current model's text.",
    },
    canary: {
        label: "Start canary",
        effect: "This version will transcribe the chosen share of calls. If it fails, the call goes to the current model.",
    },
    deploy: {
        label: "Use for all calls",
        effect: "This version replaces the current model for every call. The current model can be restored.",
    },
    rollback: {
        label: "Roll back",
        effect: "Restore the previous model for every call and reject this version.",
    },
};

const GATE_LABEL: Record<Gate["name"], string> = {
    artifact_integrity: "Stored weights match",
    test_improvement: "Better on the locked test",
    no_slice_regression: "No language got worse",
    language_coverage: "Every language measured",
    sufficient_evidence: "Enough test words",
    serving_health: "Runs without errors",
    latency: "Fast enough",
    gpu_memory: "Fits in GPU memory",
};
const GATE_STATUS: Record<Gate["status"], string> = {
    passed: "Passed",
    failed: "Failed",
    not_measured: "Not measured",
};

function errorText(error: unknown): string {
    if (error instanceof ApiError && error.status === 409)
        return "This model changed since you opened the page, or the action is no longer possible. Reload and check again.";
    if (error instanceof ApiError && error.status === 422)
        return "Write a reason of at least 10 characters. A canary takes between 1 and 50 percent of calls.";
    return error instanceof Error
        ? error.message
        : "The decision was not saved.";
}

function Decision({
    model,
    action,
    onDone,
}: {
    model: DeploymentView;
    action: Action;
    onDone: () => void;
}) {
    const { accessToken } = useSession();
    const client = useQueryClient();
    const [reason, setReason] = useState("");
    const [percent, setPercent] = useState(5);
    const [error, setError] = useState("");
    const [busy, setBusy] = useState(false);
    const submit = () => {
        setBusy(true);
        setError("");
        sendResource(
            `/api/v1/model-versions/${model.id}/decisions`,
            accessToken,
            "POST",
            {
                action,
                expected_sha256: model.checksum_sha256,
                reason,
                ...(action === "canary" ? { percent } : {}),
            },
        )
            .then(() => {
                void client.invalidateQueries({ queryKey: ["workspace"] });
                onDone();
            })
            .catch((e) => setError(errorText(e)))
            .finally(() => setBusy(false));
    };
    return (
        <fieldset ref={settle} className="decision-confirm">
            <legend>Confirm: {ACTION[action].label}</legend>
            <p>
                <strong>{ACTION[action].label}</strong> {model.version} (weights{" "}
                {model.checksum_sha256.slice(0, 12)}). {ACTION[action].effect}
            </p>
            {action === "canary" && (
                <label>
                    Share of calls (1 to 50%)
                    <input
                        type="number"
                        min={1}
                        max={50}
                        value={percent}
                        onChange={(e) => setPercent(Number(e.target.value))}
                    />
                </label>
            )}
            <label>
                Reason (kept in the audit trail; no customer details)
                <textarea
                    value={reason}
                    maxLength={500}
                    onChange={(e) => setReason(e.target.value)}
                />
            </label>
            <div className="theme-actions">
                <button
                    className="button"
                    disabled={busy || reason.trim().length < 10}
                    onClick={submit}
                >
                    Confirm: {ACTION[action].label}
                </button>
                <button className="secondary-button" onClick={onDone}>
                    Cancel
                </button>
            </div>
            {error && (
                <p role="alert" className="error-message">
                    {error}
                </p>
            )}
        </fieldset>
    );
}

function Model({ model }: { model: DeploymentView }) {
    const [action, setAction] = useState<Action | null>(null);
    const state = model.state;
    const tone =
        state === "deployed"
            ? "positive"
            : state === "rejected" || state === "retired"
              ? "neutral"
              : "uncertain";
    return (
        <article
            className="panel learning-table deployment"
            data-testid="deployment"
            aria-label={`Model ${model.version}`}
        >
            <h3>{model.version}</h3>
            <p className="training-status">
                <span className="pill">{model.family.toUpperCase()}</span>
                <span className={`pill ${tone}`} data-testid="deployment-state">
                    {STATE_LABEL[state]}
                    {state === "canary" && model.percent
                        ? `, ${model.percent}% of calls`
                        : ""}
                </span>
                <span className="muted">
                    Weights {model.checksum_sha256.slice(0, 12)}
                </span>
            </p>
            {model.gates ? (
                <table>
                    <caption>Release criteria</caption>
                    <thead>
                        <tr>
                            <th scope="col">Criterion</th>
                            <th scope="col">Result</th>
                            <th scope="col">Measured</th>
                            <th scope="col">Required</th>
                        </tr>
                    </thead>
                    <tbody>
                        {model.gates.gates.map((gate) => (
                            <tr key={gate.name}>
                                <th scope="row" data-label="Criterion">
                                    {GATE_LABEL[gate.name]}
                                </th>
                                <td data-label="Result">
                                    <span
                                        className={`pill ${gate.status === "passed" ? "positive" : gate.status === "failed" ? "failed" : "uncertain"}`}
                                    >
                                        {GATE_STATUS[gate.status]}
                                    </span>
                                </td>
                                <td data-label="Measured">{gate.measured}</td>
                                <td data-label="Required">{gate.required}</td>
                            </tr>
                        ))}
                    </tbody>
                </table>
            ) : (
                <p className="muted">
                    {state === "candidate"
                        ? "Criteria not checked yet."
                        : "No criteria were recorded for this version."}
                </p>
            )}
            {model.allowed.length > 0 && !action && (
                <div className="theme-actions" data-testid="deployment-actions">
                    {model.allowed.map((a) => (
                        <button
                            key={a}
                            className={
                                a === "approve" || a === "evaluate"
                                    ? "button"
                                    : "secondary-button"
                            }
                            onClick={() => setAction(a)}
                        >
                            {ACTION[a].label}
                        </button>
                    ))}
                </div>
            )}
            {action && (
                <Decision
                    model={model}
                    action={action}
                    onDone={() => setAction(null)}
                />
            )}
            {model.blocked.length > 0 && (
                <ul className="blocked-actions" data-testid="blocked">
                    {model.blocked.map((b) => (
                        <li key={b.action}>
                            <strong>{ACTION[b.action].label}:</strong>{" "}
                            {b.reason}
                        </li>
                    ))}
                </ul>
            )}
            <details>
                <summary>Audit trail ({model.history.length})</summary>
                {model.history.length ? (
                    <ol className="audit-trail">
                        {model.history.map((h, i) => (
                            <li key={i}>
                                <strong>
                                    {STATE_LABEL[h.from_state]} to{" "}
                                    {STATE_LABEL[h.to_state]}
                                </strong>{" "}
                                ({h.action}) on{" "}
                                {new Date(h.created_at).toLocaleString()} by
                                user {h.actor_user_id.slice(0, 8)}: {h.reason}
                            </li>
                        ))}
                    </ol>
                ) : (
                    <p className="muted">No decision yet.</p>
                )}
            </details>
        </article>
    );
}

export function ModelDeployments() {
    const { identity } = useSession();
    const role = identity.data?.role;
    const operator = role === "supervisor" || role === "admin";
    const page = useApiQuery<DeploymentPage>(
        "/api/v1/model-deployments",
        "DeploymentPage",
        operator,
    );
    if (!operator) return null;
    if (page.isError)
        return <QueryProblem error={page.error} retry={page.refetch} />;
    if (!page.data) return <Pending />;
    return (
        <section aria-labelledby="deploy-title">
            <h2 id="deploy-title">Approval and deployment</h2>
            <p className="muted">
                A version is used for calls only after passing every criterion,
                approval by an administrator who did not request its training,
                and a shadow or canary trial. Every step is recorded.
                {role !== "admin" && " Only administrators can decide."}
            </p>
            {page.data.items.length ? (
                page.data.items.map((m) => <Model key={m.id} model={m} />)
            ) : (
                <Empty title="No versions to decide on">
                    Versions appear here once their weights have a recorded
                    hash.
                </Empty>
            )}
        </section>
    );
}
