import {
    CartesianGrid,
    Line,
    LineChart,
    ResponsiveContainer,
    Tooltip,
    XAxis,
    YAxis,
} from "recharts";
import { useSession } from "../../app/auth";
import type {
    SliceScore,
    TrainingRunPage,
    TrainingRunView,
    TrainingSummary,
} from "../../lib/api/generated";
import { useApiQuery } from "../../lib/api/queries";
import { Empty, Pending, QueryProblem } from "../workspace/shared";
import "./learning.css";

const VERDICT = {
    better_on_test: "Fewer word errors than the baseline on the test set",
    no_difference: "Same number of word errors as the baseline on the test set",
    worse_on_test: "More word errors than the baseline on the test set",
} as const;
const LANGUAGE: Record<string, string> = { fr: "French", en: "English" };

export function sliceName(score: SliceScore, testSlice: string): string {
    const language = LANGUAGE[score.language] ?? score.language;
    return score.slice === testSlice
        ? `${language}, frozen test`
        : `${language}, synthetic voice`;
}

export function lossPoints(summary: TrainingSummary) {
    return [
        {
            epoch: 0,
            training: summary.training_loss_before,
            validation: summary.validation_loss_before,
        },
        ...summary.losses.map((l) => ({
            epoch: l.epoch,
            training: l.training_loss,
            validation: l.validation_loss,
        })),
    ];
}

const percent = (value: number) => `${(100 * value).toFixed(1)}%`;

function change(score: SliceScore): string {
    const delta = score.candidate_word_errors - score.baseline_word_errors;
    if (!delta) return "No change";
    return delta < 0 ? `${-delta} fewer errors` : `${delta} more errors`;
}

/** One row per run, so several experiments can be compared on the same test. */
function Experiments({ page }: { page: TrainingRunPage }) {
    const { recorded, required, percent: share } = page.provenance;
    return (
        <section
            className="panel learning-table experiments"
            data-testid="experiments"
        >
            <h3>Experiments</h3>
            <p className="muted">
                Provenance{" "}
                {share == null ? "not measured" : `${share.toFixed(0)}%`}:{" "}
                {recorded} of {required} required facts recorded (dataset,
                settings, training code, commit and verified weights).
            </p>
            <table>
                <caption className="sr-only">
                    Training experiments with their frozen test result and
                    registry entry
                </caption>
                <thead>
                    <tr>
                        <th scope="col">Run</th>
                        <th scope="col">Dataset</th>
                        <th scope="col">Code</th>
                        <th scope="col">Baseline WER</th>
                        <th scope="col">Candidate WER</th>
                        <th scope="col">Registry</th>
                    </tr>
                </thead>
                <tbody>
                    {page.items.map(({ id, summary: s, registry }) => {
                        const test = s.slices.find(
                            (x) => x.slice === s.test_slice,
                        );
                        return (
                            <tr key={id}>
                                <th scope="row" data-label="Run">
                                    {s.name}
                                </th>
                                <td data-label="Dataset">
                                    {s.dataset_name}{" "}
                                    {s.dataset_sha256.slice(0, 12)}
                                </td>
                                <td data-label="Code">
                                    {registry
                                        ? registry.code_commit.slice(0, 8)
                                        : "Not recorded"}
                                </td>
                                <td data-label="Baseline WER">
                                    {test ? percent(test.baseline_wer) : "-"}
                                </td>
                                <td data-label="Candidate WER">
                                    {test ? percent(test.candidate_wer) : "-"}
                                </td>
                                <td data-label="Registry">
                                    {registry
                                        ? `Version ${registry.registered_version}, ${registry.alias}`
                                        : "Not registered"}
                                </td>
                            </tr>
                        );
                    })}
                </tbody>
            </table>
        </section>
    );
}

function Registry({ entry }: { entry: TrainingRunView["registry"] }) {
    if (!entry)
        return (
            <p className="muted">
                Not in the model registry. Its stored weights have not been
                verified.
            </p>
        );
    const facts: [string, string][] = [
        [
            "Registered model",
            `${entry.registered_model}, version ${entry.registered_version}`,
        ],
        ["Role", "Candidate: registered, not deployed"],
        [
            "Stored weights",
            `${entry.model_sha256.slice(0, 12)} \u00b7 ${(entry.artifact_bytes / 1e6).toFixed(0)} MB`,
        ],
        [
            "Integrity",
            `Downloaded again and matched on ${new Date(entry.artifact_verified_at).toLocaleDateString()}`,
        ],
        ["Tracking run", entry.run_id.slice(0, 12)],
        [
            "Code",
            `${entry.code_commit.slice(0, 8)} \u00b7 training source ${entry.source_sha256.slice(0, 12)}`,
        ],
    ];
    return (
        <dl className="training-facts" data-testid="registry-entry">
            {facts.map(([label, value]) => (
                <div key={label}>
                    <dt>{label}</dt>
                    <dd>{value}</dd>
                </div>
            ))}
        </dl>
    );
}

function Run({ run }: { run: TrainingRunView }) {
    const s = run.summary;
    const points = lossPoints(s);
    const facts: [string, string][] = [
        ["Dataset", `${s.dataset_name} ${s.dataset_sha256.slice(0, 12)}`],
        [
            "Samples",
            `${s.train_samples} train \u00b7 ${s.validation_samples} validation`,
        ],
        ["Base model", `${s.base_model} @ ${s.base_revision.slice(0, 8)}`],
        [
            "Trained weights",
            `${(s.trainable_parameters / 1e6).toFixed(1)} M of ${(s.total_parameters / 1e6).toFixed(1)} M`,
        ],
        [
            "Training",
            `${s.optimizer_steps} optimizer steps \u00b7 ${s.epochs} epochs \u00b7 ${s.train_seconds.toFixed(0)} s`,
        ],
        [
            "Hardware",
            `${s.device} \u00b7 ${s.peak_vram_mib == null ? "GPU memory not measured" : `peak ${s.peak_vram_mib} MiB`}`,
        ],
    ];
    return (
        <article
            className="panel learning-table training-run"
            data-testid="training-run"
            aria-label={`Training run ${run.version}`}
        >
            <h3>{run.version}</h3>
            <p className="training-status">
                <span className="pill">Completed</span>
                <span
                    className={`pill ${s.recommendation === "eligible_for_review" ? "" : "uncertain"}`}
                >
                    {s.recommendation === "eligible_for_review"
                        ? "Eligible for review"
                        : "Do not promote"}
                </span>
            </p>
            <p>
                {VERDICT[s.verdict]}.{" "}
                {!s.sufficient_evidence &&
                    "The test set is too small to support a quality claim in either direction."}
            </p>
            <dl className="training-facts">
                {facts.map(([label, value]) => (
                    <div key={label}>
                        <dt>{label}</dt>
                        <dd>{value}</dd>
                    </div>
                ))}
            </dl>
            <table>
                <caption>
                    Word and character error rate (lower is better)
                </caption>
                <thead>
                    <tr>
                        <th scope="col">Evaluation</th>
                        <th scope="col">Size</th>
                        <th scope="col">Baseline WER / CER</th>
                        <th scope="col">Candidate WER / CER</th>
                        <th scope="col">Change</th>
                    </tr>
                </thead>
                <tbody>
                    {s.slices.map((score) => (
                        <tr key={score.slice}>
                            <th scope="row" data-label="Evaluation">
                                {sliceName(score, s.test_slice)}
                            </th>
                            <td data-label="Size">
                                {score.clips} clips {"\u00b7"}{" "}
                                {score.reference_words} words
                            </td>
                            <td data-label="Baseline WER / CER">
                                {percent(score.baseline_wer)} /{" "}
                                {percent(score.baseline_cer)}
                            </td>
                            <td data-label="Candidate WER / CER">
                                {percent(score.candidate_wer)} /{" "}
                                {percent(score.candidate_cer)}
                            </td>
                            <td data-label="Change">{change(score)}</td>
                        </tr>
                    ))}
                </tbody>
            </table>
            <h4>Model registry</h4>
            <Registry entry={run.registry} />
            <h4>Validation loss by epoch</h4>
            <figure
                className="chart-frame training-loss"
                aria-label="Validation loss by epoch; epoch 0 is the model before training. Exact values are in the table below."
            >
                <ResponsiveContainer width="100%" height="100%">
                    <LineChart data={points} accessibilityLayer>
                        <CartesianGrid
                            vertical={false}
                            stroke="var(--chart-grid)"
                        />
                        <XAxis
                            dataKey="epoch"
                            type="number"
                            domain={[0, "dataMax"]}
                            allowDecimals={false}
                            stroke="var(--chart-axis)"
                            tick={{ fontSize: 12, fill: "var(--chart-tick)" }}
                        />
                        <YAxis
                            domain={[0, "auto"]}
                            width={42}
                            stroke="var(--chart-axis)"
                            tick={{ fontSize: 12, fill: "var(--chart-tick)" }}
                        />
                        <Tooltip
                            contentStyle={{
                                backgroundColor: "var(--surface-elevated)",
                                borderColor: "var(--border-control)",
                                color: "var(--text-primary)",
                            }}
                            formatter={(value) => Number(value).toFixed(3)}
                            labelFormatter={(epoch) => `Epoch ${epoch}`}
                        />
                        <Line
                            dataKey="validation"
                            name="Validation loss"
                            stroke="#2dd4bf"
                            strokeWidth={2}
                            dot={{ r: 4 }}
                            isAnimationActive={false}
                        />
                    </LineChart>
                </ResponsiveContainer>
            </figure>
            <details>
                <summary>View loss values</summary>
                <table>
                    <caption className="sr-only">
                        Training and validation loss by epoch
                    </caption>
                    <thead>
                        <tr>
                            <th scope="col">Epoch</th>
                            <th scope="col">Training loss</th>
                            <th scope="col">Validation loss</th>
                        </tr>
                    </thead>
                    <tbody>
                        {points.map((p) => (
                            <tr key={p.epoch}>
                                <th scope="row" data-label="Epoch">
                                    {p.epoch === 0
                                        ? "0 (before training)"
                                        : p.epoch}
                                </th>
                                <td data-label="Training loss">
                                    {p.training.toFixed(3)}
                                </td>
                                <td data-label="Validation loss">
                                    {p.validation.toFixed(3)}
                                </td>
                            </tr>
                        ))}
                    </tbody>
                </table>
            </details>
        </article>
    );
}

export function TrainingRuns() {
    const { identity } = useSession();
    const role = identity.data?.role;
    const operator = role === "supervisor" || role === "admin";
    const runs = useApiQuery<TrainingRunPage>(
        "/api/v1/training-runs?limit=20&offset=0",
        "TrainingRunPage",
        operator,
    );
    if (!operator) return null;
    if (runs.isError)
        return <QueryProblem error={runs.error} retry={runs.refetch} />;
    if (!runs.data) return <Pending />;
    if (!runs.data.items.length)
        return (
            <Empty title="No training runs">
                No model has been trained from this workspace.
            </Empty>
        );
    return (
        <section aria-labelledby="training-title">
            <h2 id="training-title">Training runs</h2>
            <p className="muted">
                Recorded results of finished runs. A run never changes the model
                in use.
            </p>
            <Experiments page={runs.data} />
            {runs.data.items.map((run) => (
                <Run key={run.id} run={run} />
            ))}
        </section>
    );
}
