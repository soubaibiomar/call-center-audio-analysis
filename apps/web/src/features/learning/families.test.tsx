import { render, screen, within } from "@testing-library/react";
import { beforeEach, expect, it, vi } from "vitest";
import type { FamilyPage } from "../../lib/api/generated";

const state = vi.hoisted(() => ({
    role: "supervisor",
    requested: 0,
    data: undefined as unknown,
}));
vi.mock("../../app/auth", () => ({
    useSession: () => ({
        accessToken: "token",
        identity: { data: { role: state.role } },
    }),
}));
vi.mock("../../lib/api/queries", () => ({
    useApiQuery: (_path: string, _schema: string, enabled = true) => {
        if (enabled) state.requested += 1;
        return {
            data: enabled ? state.data : undefined,
            isError: false,
            refetch: vi.fn(),
        };
    },
}));

import { ModelFamilies } from "./ModelFamilies";

const contract = (family: string, name: string, trainer: string | null) => ({
    family,
    name,
    task: `${name} task`,
    label_source: "source",
    label_unit: "labels",
    metric: `${name} metric`,
    lower_is_better: true,
    evaluation: "ml.evaluation.x",
    trainer,
    min_train_labels: 10,
    min_eval_labels: 5,
    fixed_blockers: [],
});
const page = {
    families: [
        {
            contract: contract(
                "asr",
                "Speech recognition",
                "ml.training.train_asr",
            ),
            labels: { train: 0, evaluation: 0, unusable: 1 },
            completed_runs: 1,
            in_use_version: "current",
            status: "trained",
            validation: "not_validated",
            blockers: ["0 of 5 labels kept for evaluation."],
        },
        {
            contract: contract("emotion", "Emotion", null),
            labels: { train: 0, evaluation: 0, unusable: 0 },
            completed_runs: 0,
            in_use_version: null,
            status: "no_trainer",
            validation: "not_validated",
            blockers: ["No trainer."],
        },
    ],
} as unknown as FamilyPage;

beforeEach(() => {
    state.role = "supervisor";
    state.requested = 0;
    state.data = page;
});

it("labels each family separately and never calls an untrained family trained", () => {
    render(<ModelFamilies />);
    const asr = screen.getByTestId("family-asr");
    expect(within(asr).getByTestId("family-status")).toHaveTextContent(
        "Trained: 1 real run",
    );
    expect(asr).toHaveTextContent("Not validated");
    expect(asr).toHaveTextContent("current");
    const emotion = screen.getByTestId("family-emotion");
    expect(within(emotion).getByTestId("family-status")).toHaveTextContent(
        "Not trained: no trainer",
    );
    expect(emotion).toHaveTextContent("None recorded");
    expect(emotion).toHaveTextContent("No trainer.");
});

it("shows nothing to agents and does not ask the API", () => {
    state.role = "agent";
    const { container } = render(<ModelFamilies />);
    expect(container).toBeEmptyDOMElement();
    expect(state.requested).toBe(0);
});
