import { fireEvent, render, screen, within } from "@testing-library/react";
import { beforeEach, expect, it, vi } from "vitest";
import type { DeploymentPage } from "../../lib/api/generated";

const state = vi.hoisted(() => ({
    role: "admin",
    requested: 0,
    data: undefined as unknown,
    sent: [] as unknown[][],
}));
vi.mock("../../app/auth", () => ({
    useSession: () => ({
        accessToken: "token",
        identity: { data: { role: state.role } },
    }),
}));
vi.mock("@tanstack/react-query", () => ({
    useQueryClient: () => ({ invalidateQueries: vi.fn() }),
}));
vi.mock("../../lib/api/client", () => ({
    ApiError: class extends Error {},
    sendResource: (...args: unknown[]) => {
        state.sent.push(args);
        return Promise.resolve({});
    },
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

import { ModelDeployments } from "./ModelDeployments";

const gate = (name: string, status: string) => ({
    name,
    status,
    measured: `${name} measured`,
    required: `${name} required`,
});
const page = {
    items: [
        {
            id: "11111111-1111-4111-8111-111111111111",
            family: "asr",
            version: "pilot-29eed65baeae",
            checksum_sha256: "2".repeat(64),
            state: "evaluated",
            percent: null,
            gates: {
                schema_version: "gate-report-v1",
                model_sha256: "2".repeat(64),
                gates: [
                    gate("artifact_integrity", "passed"),
                    gate("sufficient_evidence", "failed"),
                    gate("language_coverage", "not_measured"),
                ],
            },
            allowed: ["evaluate", "reject"],
            blocked: [
                {
                    action: "approve",
                    reason: "Some criteria failed or were not measured.",
                },
            ],
            history: [
                {
                    action: "evaluate",
                    from_state: "candidate",
                    to_state: "evaluated",
                    reason: "First check of the pilot.",
                    percent: null,
                    actor_user_id: "33333333-3333-4333-8333-333333333333",
                    checksum_sha256: "2".repeat(64),
                    created_at: "2026-12-18T10:00:00Z",
                },
            ],
        },
    ],
} as unknown as DeploymentPage;

beforeEach(() => {
    state.role = "admin";
    state.requested = 0;
    state.data = page;
    state.sent = [];
});

it("shows every criterion and why approval is not possible", () => {
    render(<ModelDeployments />);
    const card = screen.getByTestId("deployment");
    expect(within(card).getByTestId("deployment-state")).toHaveTextContent(
        "Evaluated",
    );
    expect(card).toHaveTextContent("Enough test words");
    expect(card).toHaveTextContent("Failed");
    expect(card).toHaveTextContent("Not measured");
    expect(within(card).getByTestId("blocked")).toHaveTextContent(
        "Approve: Some criteria failed or were not measured.",
    );
    expect(within(card).queryByRole("button", { name: "Approve" })).toBeNull();
});

it("asks for a reason and sends the hash the person saw", () => {
    render(<ModelDeployments />);
    fireEvent.click(screen.getByRole("button", { name: "Reject" }));
    const group = screen.getByRole("group", { name: "Confirm: Reject" });
    expect(group).toHaveTextContent("cannot be undone");
    const confirm = within(group).getByRole("button", {
        name: "Confirm: Reject",
    });
    expect(confirm).toBeDisabled();
    fireEvent.change(within(group).getByRole("textbox"), {
        target: { value: "Too little evidence to use it." },
    });
    fireEvent.click(confirm);
    expect(state.sent).toEqual([
        [
            "/api/v1/model-versions/11111111-1111-4111-8111-111111111111/decisions",
            "token",
            "POST",
            {
                action: "reject",
                expected_sha256: "2".repeat(64),
                reason: "Too little evidence to use it.",
            },
        ],
    ]);
});

it("lets supervisors read without deciding, and hides everything from agents", () => {
    state.role = "supervisor";
    state.data = {
        items: [{ ...page.items[0], allowed: [] }],
    };
    render(<ModelDeployments />);
    expect(screen.queryByTestId("deployment-actions")).toBeNull();
    expect(screen.getByText(/Only administrators can decide/)).toBeVisible();
    state.role = "agent";
    state.requested = 0;
    const { container } = render(<ModelDeployments />);
    expect(container).toBeEmptyDOMElement();
    expect(state.requested).toBe(0);
});
