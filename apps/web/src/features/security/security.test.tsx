import { fireEvent, render, screen, within } from "@testing-library/react";
import { beforeEach, expect, it, vi } from "vitest";

const state = vi.hoisted(() => ({
    data: undefined as unknown,
    cleared: 0,
    went: "",
}));
vi.mock("../../app/auth", () => ({
    useSession: () => ({ clear: () => (state.cleared += 1) }),
}));
vi.mock("react-router-dom", () => ({
    useNavigate: () => (to: string) => (state.went = to),
}));
vi.mock("../../lib/api/queries", () => ({
    useApiQuery: () => ({ data: state.data, isError: false, refetch: vi.fn() }),
}));

import { SecurityPage } from "./SecurityPage";

const summary = {
    role: "supervisor",
    user_id: "11111111-2222-4333-8444-555555555555",
    tenant_id: "99999999-8888-4777-8666-555555555555",
    sign_in: {
        method: "Single sign-on token",
        issuer_host: "identity.example.test",
        max_token_minutes: 60,
        passwords_stored_here: false,
    },
    protection: {
        retention_days: 90,
        upload_limit_mb: 50,
        reads_per_minute: 600,
        writes_per_minute: 120,
        failed_sign_ins_per_minute: 30,
        logs_redacted: true,
        training_needs_separate_permission: true,
        backup_encryption: "AES-256-GCM, key kept outside the backup",
        backup_key_configured: false,
    },
    permissions: [
        {
            capability: "Approve, deploy or roll back a model",
            roles: ["admin"],
            example: "POST /x",
        },
    ],
};

beforeEach(() => {
    state.data = summary;
    state.cleared = 0;
    state.went = "";
});

it("shows the person's role, the real limits and an unconfigured backup key", () => {
    render(<SecurityPage />);
    expect(screen.getByTestId("my-role")).toHaveTextContent("Supervisor");
    const protection = screen.getByTestId("protection");
    expect(protection).toHaveTextContent("90 days");
    expect(protection).toHaveTextContent("600 reads and 120 changes");
    expect(screen.getByTestId("backup-key")).toHaveTextContent(
        "No key configured on this server",
    );
    const row = screen.getByRole("row", { name: /Approve, deploy/ });
    expect(within(row).getAllByText("Not allowed")).toHaveLength(2);
    expect(
        screen.getByRole("columnheader", { name: "Supervisor (you)" }),
    ).toBeVisible();
});

it("disconnects immediately", () => {
    render(<SecurityPage />);
    fireEvent.click(screen.getByRole("button", { name: "Disconnect now" }));
    expect(state.cleared).toBe(1);
    expect(state.went).toBe("/connect");
});
