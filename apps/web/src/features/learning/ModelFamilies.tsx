import { useSession } from "../../app/auth";
import type { FamilyPage } from "../../lib/api/generated";
import { useApiQuery } from "../../lib/api/queries";
import { Pending, QueryProblem } from "../workspace/shared";
import "./learning.css";

type Family = FamilyPage["families"][number];

export function statusLabel(family: Family): string {
    const runs = family.completed_runs;
    switch (family.status) {
        case "trained":
            return `Trained: ${runs} real run${runs === 1 ? "" : "s"}`;
        case "ready_to_train":
            return "Not trained: enough labels to start";
        case "collecting_labels":
            return "Not trained: collecting labels";
        case "no_trainer":
            return "Not trained: no trainer";
    }
}

function Row({ family }: { family: Family }) {
    const c = family.contract;
    return (
        <tr data-testid={`family-${c.family}`}>
            <th scope="row" data-label="Model family">
                {c.name}
                <span className="muted family-task">{c.task}</span>
            </th>
            <td data-label="Learning">
                <span
                    className={`pill ${family.status === "trained" ? "positive" : "uncertain"}`}
                    data-testid="family-status"
                >
                    {statusLabel(family)}
                </span>
            </td>
            <td data-label="Evaluation">
                <span
                    className={`pill ${family.validation === "validated" ? "positive" : "uncertain"}`}
                >
                    {family.validation === "validated"
                        ? "Validated"
                        : "Not validated"}
                </span>
            </td>
            <td data-label="Verified labels">
                {family.labels.train} for training · {family.labels.evaluation}{" "}
                for evaluation
                <span className="muted family-task">
                    {c.label_unit}; {family.labels.unusable} kept but not usable
                </span>
            </td>
            <td data-label="Metric">
                {c.metric} ({c.lower_is_better ? "lower" : "higher"} is better)
            </td>
            <td data-label="In use">
                {family.in_use_version ?? "None recorded"}
            </td>
            <td data-label="Blockers">
                {family.blockers.length ? (
                    <ul className="reasons">
                        {family.blockers.map((b) => (
                            <li key={b}>{b}</li>
                        ))}
                    </ul>
                ) : (
                    "None"
                )}
            </td>
        </tr>
    );
}

export function ModelFamilies() {
    const { identity } = useSession();
    const role = identity.data?.role;
    const operator = role === "supervisor" || role === "admin";
    const page = useApiQuery<FamilyPage>(
        "/api/v1/model-families",
        "FamilyPage",
        operator,
    );
    if (!operator) return null;
    if (page.isError)
        return <QueryProblem error={page.error} retry={page.refetch} />;
    if (!page.data) return <Pending />;
    return (
        <section aria-labelledby="families-title">
            <h2 id="families-title">Learning status by model family</h2>
            <p className="muted">
                Each family learns from its own verified labels and is scored on
                its own metric. A family counts as trained only after a recorded
                training run that updated its weights; reviews and feedback
                alone do not train anything.
            </p>
            <div className="panel learning-table families-table">
                <table>
                    <caption className="sr-only">
                        Learning status of each model family
                    </caption>
                    <thead>
                        <tr>
                            <th scope="col">Model family</th>
                            <th scope="col">Learning</th>
                            <th scope="col">Evaluation</th>
                            <th scope="col">Verified labels</th>
                            <th scope="col">Metric</th>
                            <th scope="col">In use</th>
                            <th scope="col">Blockers</th>
                        </tr>
                    </thead>
                    <tbody>
                        {page.data.families.map((f) => (
                            <Row key={f.contract.family} family={f} />
                        ))}
                    </tbody>
                </table>
            </div>
        </section>
    );
}
