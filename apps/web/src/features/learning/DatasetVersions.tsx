import { useSession } from "../../app/auth";
import type {
    Card,
    DatasetVersionPage,
    DatasetVersionView,
} from "../../lib/api/generated";
import { useApiQuery } from "../../lib/api/queries";
import { Empty, Pending, QueryProblem } from "../workspace/shared";
import "./learning.css";

const SPLITS = ["train", "validation", "test"] as const;
const STATUS = {
    current: "Current",
    superseded: "Superseded",
    expired: "Rights expired",
} as const;
const EXCLUSION_LABEL: Record<string, string> = {
    rights_not_approved: "rights not approved",
    purpose_not_permitted: "training not permitted",
    retention_expired: "retention expired",
    revoked: "consent revoked",
    label_not_verified: "transcript not verified",
    held_out_group: "belongs to a held-out speaker or call",
    removed_at_source: "removed at source",
};

export function splitTotals(card: Card) {
    return SPLITS.map((split) => ({
        split,
        samples: card.counts
            .filter((c) => c.split === split)
            .reduce((sum, c) => sum + c.samples, 0),
    }));
}

export function languageTotals(card: Card): [string, number][] {
    const totals = new Map<string, number>();
    for (const c of card.counts)
        totals.set(c.language, (totals.get(c.language) ?? 0) + c.samples);
    return [...totals].sort(([a], [b]) => a.localeCompare(b));
}

export function exclusions(card: Card): string[] {
    return Object.entries(card.excluded)
        .filter(([, n]) => n > 0)
        .map(([key, n]) => `${n} ${EXCLUSION_LABEL[key] ?? key}`);
}

const total = (parts: Record<string, number>) =>
    Object.entries(parts)
        .map(([key, n]) => `${key} ${n}`)
        .join(" \u00b7 ");

function Row({ version }: { version: DatasetVersionView }) {
    const { card } = version;
    return (
        <tr data-testid="dataset-row">
            <th scope="row" data-label="Version">
                {card.name}
                <code className="dataset-hash">
                    {card.dataset_sha256.slice(0, 12)}
                </code>
                <span className="field-hint row-date">
                    {card.parent_sha256
                        ? `From ${card.parent_sha256.slice(0, 12)}`
                        : "First version"}{" "}
                    · frozen {card.as_of}
                </span>
            </th>
            <td data-label="Permission">
                <span
                    className={`pill dataset-${version.status}`}
                    data-testid="dataset-status"
                >
                    {STATUS[version.status]}
                </span>
                <span className="signal-values">
                    {version.permitted_percent.toFixed(1)}% of {card.candidates}{" "}
                    candidates permitted · rights valid until {card.valid_until}
                </span>
            </td>
            <td data-label="Languages">
                <ul className="signal-chips">
                    {languageTotals(card).map(([language, n]) => (
                        <li key={language} className="pill">
                            {language} {n}
                        </li>
                    ))}
                </ul>
            </td>
            <td data-label="Splits">
                {splitTotals(card).map(({ split, samples }) => (
                    <span key={split} className="dataset-split">
                        {split} {samples}
                    </span>
                ))}
                <span className="signal-values">
                    Split leakage {card.leakage_count}
                </span>
            </td>
            <td data-label="Origin">
                {total(card.origins)}
                <span className="signal-values">
                    Basis: {total(card.rights_bases)}
                </span>
            </td>
            <td data-label="Excluded">
                {exclusions(card).map((reason) => (
                    <span key={reason} className="dataset-split">
                        {reason}
                    </span>
                ))}
                {exclusions(card).length === 0 && "None"}
            </td>
        </tr>
    );
}

export function DatasetVersions() {
    const { identity } = useSession();
    const role = identity.data?.role;
    const operator = role === "supervisor" || role === "admin";
    const versions = useApiQuery<DatasetVersionPage>(
        "/api/v1/dataset-versions?limit=50&offset=0",
        "DatasetVersionPage",
        operator,
    );
    if (!operator) return null;
    if (versions.isError)
        return <QueryProblem error={versions.error} retry={versions.refetch} />;
    if (!versions.data) return <Pending />;
    if (!versions.data.items.length)
        return (
            <Empty title="No dataset versions">
                No permission-checked training dataset has been registered, so
                no model can have been trained from this workspace.
            </Empty>
        );
    return (
        <section
            className="panel learning-table dataset-table"
            aria-labelledby="dataset-title"
        >
            <h2 id="dataset-title">Training dataset versions</h2>
            <p className="field-hint queue-order">
                Counts and hashes only. Recordings, transcripts and sample names
                are never shown here. Rights are checked again on the day of
                training.
            </p>
            <table>
                <caption className="sr-only">
                    Dataset versions with permission, language, split and origin
                    counts
                </caption>
                <thead>
                    <tr>
                        <th scope="col">Version</th>
                        <th scope="col">Permission</th>
                        <th scope="col">Languages</th>
                        <th scope="col">Splits</th>
                        <th scope="col">Origin</th>
                        <th scope="col">Excluded</th>
                    </tr>
                </thead>
                <tbody>
                    {versions.data.items.map((v) => (
                        <Row key={v.id} version={v} />
                    ))}
                </tbody>
            </table>
        </section>
    );
}
