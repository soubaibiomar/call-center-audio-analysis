import { Link } from "react-router-dom";
import { useSession } from "../../app/auth";
import type { ModelVersionPage } from "../../lib/api/generated";
import { useApiQuery } from "../../lib/api/queries";
import { DatasetVersions } from "../learning/DatasetVersions";
import { ModelDeployments } from "../learning/ModelDeployments";
import { ModelFamilies } from "../learning/ModelFamilies";
import { TrainingRuns } from "../learning/TrainingRuns";
import { ReportWorkspace } from "../workspace/ReportWorkspace";
import {
    Empty,
    Heading,
    Pending,
    QueryProblem,
    Status,
} from "../workspace/shared";

export function ModelsPage() {
    const { identity } = useSession();
    // The registry API is administrator-only, so nobody else asks for it.
    const admin = identity.data?.role === "admin";
    const models = useApiQuery<ModelVersionPage>(
        "/api/v1/model-versions?limit=100&offset=0",
        "ModelVersionPage",
        admin,
    );
    return (
        <>
            <Heading title="Model lab">
                Inspect registered versions and recorded inference receipts.
            </Heading>
            <p className="scope-label">
                <Link to="/models/active-learning">Annotation priorities</Link>
            </p>
            <div className="data-notice">
                <strong>Training cannot be started here</strong>
                <span>
                    A model changes only through the recorded approval steps
                    below. Nothing here claims that a candidate improved.
                </span>
            </div>
            {!admin ? (
                <Empty title="Model registry">
                    Registered model versions are visible to administrators.
                </Empty>
            ) : models.isError ? (
                <QueryProblem error={models.error} retry={models.refetch} />
            ) : !models.data ? (
                <Pending />
            ) : models.data.items.length ? (
                <section className="panel calls-panel">
                    <h2>Registered model versions (latest 100)</h2>
                    <section
                        className="table-scroll"
                        aria-label="Registered model versions"
                        // Keyboard users must be able to scroll this region (axe: scrollable-region-focusable).
                        // oxlint-disable-next-line jsx-a11y/no-noninteractive-tabindex
                        tabIndex={0}
                    >
                        <table>
                            <caption className="sr-only">
                                Tenant model registry; artifact locations are
                                not exposed
                            </caption>
                            <thead>
                                <tr>
                                    <th>Family</th>
                                    <th>Version</th>
                                    <th>Status</th>
                                    <th>Registered</th>
                                </tr>
                            </thead>
                            <tbody>
                                {models.data.items.map((model) => (
                                    <tr key={model.id}>
                                        <th scope="row">{model.family}</th>
                                        <td>{model.version}</td>
                                        <td>
                                            <Status value={model.status} />
                                        </td>
                                        <td>
                                            {new Date(
                                                model.created_at,
                                            ).toLocaleString()}
                                        </td>
                                    </tr>
                                ))}
                            </tbody>
                        </table>
                    </section>
                </section>
            ) : (
                <Empty title="No registered model versions">
                    Report receipts may still exist. No registry status is
                    inferred from cached model files.
                </Empty>
            )}
            <DatasetVersions />
            <TrainingRuns />
            <ModelDeployments />
            <ModelFamilies />
            <ReportWorkspace kind="receipts" />
        </>
    );
}
