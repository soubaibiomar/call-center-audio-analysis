import { beforeEach, expect, it, vi } from "vitest";
import {
    act,
    createEvent,
    fireEvent,
    render,
    screen,
    waitFor,
} from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { MemoryRouter } from "react-router-dom";
import { App } from "../../app/App";
import { AuthProvider } from "../../app/auth";

const JOB = "10000000-0000-4000-8000-000000000001";
const CALL = "20000000-0000-4000-8000-000000000002";
const identity = {
    tenant_id: "00000000-0000-4000-8000-000000000001",
    user_id: "00000000-0000-4000-8000-000000000002",
    role: "agent",
};
const context = {
    data_kind: "stored_records",
    live_transport: "not_available",
    training_controls: "not_available",
};
const job = (status: string, call: string | null = null) => ({
    id: JOB,
    call_id: call,
    status,
    attempts: 0,
});

/** Stands in for the network: no test here can reach a real API. */
class FakeRequest {
    static sent: FakeRequest[] = [];
    method = "";
    url = "";
    headers: Record<string, string> = {};
    body = new FormData();
    status = 0;
    responseText = "";
    timeout = 0;
    upload: { onprogress?: (event: unknown) => void } = {};
    onload?: () => void;
    onerror?: () => void;
    onabort?: () => void;
    onloadend?: () => void;
    open(method: string, url: string) {
        this.method = method;
        this.url = url;
    }
    setRequestHeader(name: string, value: string) {
        this.headers[name] = value;
    }
    send(body: FormData) {
        this.body = body;
        FakeRequest.sent.push(this);
    }
    abort() {
        this.onabort?.();
        this.onloadend?.();
    }
    respond(status: number, body: string) {
        this.status = status;
        this.responseText = body;
        this.onload?.();
        this.onloadend?.();
    }
    fail() {
        this.onerror?.();
        this.onloadend?.();
    }
}
let jobStatus = job("queued");
let listRequests = 0;

beforeEach(() => {
    FakeRequest.sent = [];
    jobStatus = job("queued");
    listRequests = 0;
    vi.stubGlobal("XMLHttpRequest", FakeRequest);
    vi.stubGlobal(
        "fetch",
        vi.fn((url: string) => {
            if (url.startsWith("/api/v1/calls")) listRequests += 1;
            const body =
                url === "/api/v1/me"
                    ? identity
                    : url === "/api/v1/workspace-context"
                      ? context
                      : url.startsWith("/api/v1/jobs/")
                        ? jobStatus
                        : { items: [], total: 0, limit: 20, offset: 0 };
            return Promise.resolve(new Response(JSON.stringify(body)));
        }),
    );
});

async function openDialog() {
    render(
        <QueryClientProvider
            client={
                new QueryClient({
                    defaultOptions: { queries: { retry: false } },
                })
            }
        >
            <AuthProvider>
                <MemoryRouter initialEntries={["/calls"]}>
                    <App />
                </MemoryRouter>
            </AuthProvider>
        </QueryClientProvider>,
    );
    // applyAccept off: a person can still pick any file through "All files" or a drop.
    const user = userEvent.setup({ applyAccept: false });
    await user.type(
        await screen.findByLabelText("Workspace access token"),
        "synthetic-token",
    );
    await user.click(screen.getByRole("button", { name: "Connect securely" }));
    const opener = await screen.findByRole(
        "button",
        { name: "Upload recording" },
        { timeout: 5000 },
    );
    await user.click(opener);
    return { user, opener };
}
const recording = (name = "Jane Doe.wav", content = "RIFF") =>
    new File([content], name, { type: "audio/wav" });
const picker = () => screen.getByLabelText(/Recording file/);
const send = () => screen.getByRole("button", { name: "Upload and analyze" });
const latest = () => FakeRequest.sent.at(-1)!;

it("opens a named dialog; Close returns focus to the button", async () => {
    const { user, opener } = await openDialog();
    expect(
        screen.getByRole("dialog", { name: "Upload a recording" }),
    ).toBeVisible();
    expect(picker()).toHaveFocus();
    await user.click(screen.getByRole("button", { name: "Close" }));
    expect(screen.queryByRole("dialog")).not.toBeInTheDocument();
    expect(opener).toHaveFocus();
});

it("lets Escape close an idle dialog but not a running transfer", async () => {
    const { user } = await openDialog();
    const dialog = screen.getByRole("dialog");
    // Browsers turn Escape into a cancel event and close unless it is prevented.
    const idle = createEvent("cancel", dialog, { cancelable: true });
    fireEvent(dialog, idle);
    expect(idle.defaultPrevented).toBe(false);
    await user.upload(picker(), recording());
    await user.click(send());
    const running = createEvent("cancel", dialog, { cancelable: true });
    fireEvent(dialog, running);
    expect(running.defaultPrevented).toBe(true);
    expect(fireEvent.keyDown(dialog, { key: "Escape" })).toBe(false);
});

it.each([
    ["an OGG file", recording("call.ogg"), "not supported"],
    ["an empty file", recording("call.wav", ""), "empty"],
    [
        "a file over 50 MB",
        Object.defineProperty(recording(), "size", {
            value: 50 * 1024 * 1024 + 1,
        }),
        "larger than 50 MB",
    ],
])("rejects %s without sending it", async (_name, file, message) => {
    const { user } = await openDialog();
    await user.upload(picker(), file);
    expect(screen.getByRole("alert")).toHaveTextContent(message);
    await user.click(send());
    expect(screen.getByRole("alert")).toHaveTextContent("Choose a recording");
    expect(FakeRequest.sent).toHaveLength(0);
});

it("accepts a dropped file and sends the exact ingest contract", async () => {
    const { user } = await openDialog();
    fireEvent.drop(screen.getByRole("dialog"), {
        dataTransfer: { files: [recording()] },
    });
    expect(screen.getByText(/Jane Doe\.wav/)).toBeVisible();
    await user.type(screen.getByLabelText(/Caller reference/), " REF-7 ");
    await user.type(screen.getByLabelText(/Department/), "Billing");
    await user.click(send());
    const request = latest();
    expect([request.method, request.url]).toEqual(["POST", "/api/v1/jobs"]);
    expect(request.headers.Authorization).toBe("Bearer synthetic-token");
    expect(request.headers["Idempotency-Key"]).toMatch(
        /^[A-Za-z0-9_.:-]{1,128}$/,
    );
    expect([...request.body.keys()].sort()).toEqual([
        "audio",
        "caller_id",
        "department",
        "queue",
    ]);
    expect(request.body.get("caller_id")).toBe("REF-7");
    expect(request.body.get("department")).toBe("Billing");
    expect(request.body.get("queue")).toBe("cpu");
    // The original file name may identify a customer, so it stays in the browser.
    expect((request.body.get("audio") as File).name).toBe("recording.wav");
});

it("shows measured progress, then follows the job and refreshes the list", async () => {
    const { user, opener } = await openDialog();
    await user.upload(picker(), recording());
    await user.click(send());
    act(() =>
        latest().upload.onprogress?.({
            lengthComputable: true,
            loaded: 40,
            total: 100,
        }),
    );
    expect(
        screen.getByRole("progressbar", { name: "Upload progress" }),
    ).toHaveValue(40);
    expect(screen.getByRole("button", { name: "Uploading…" })).toBeDisabled();
    jobStatus = job("finished", CALL);
    const before = listRequests;
    latest().respond(202, JSON.stringify(job("queued")));
    expect(
        await screen.findByRole("link", { name: "Open the new call" }),
    ).toHaveAttribute("href", `/calls/${CALL}`);
    expect(screen.queryByRole("dialog")).not.toBeInTheDocument();
    expect(opener).toHaveFocus();
    await waitFor(() => expect(listRequests).toBeGreaterThan(before));
    expect(localStorage).toHaveLength(0);
    expect(sessionStorage).toHaveLength(0);
});

it("reports a failed analysis without claiming a new call", async () => {
    const { user } = await openDialog();
    await user.upload(picker(), recording());
    await user.click(send());
    jobStatus = job("failed");
    latest().respond(202, JSON.stringify(job("queued")));
    expect(await screen.findByText(/The analysis failed/)).toBeVisible();
    expect(
        screen.queryByRole("link", { name: "Open the new call" }),
    ).not.toBeInTheDocument();
});

it.each([
    [413, "larger than the server allows"],
    [415, "could not read this recording"],
    [429, "queue is full"],
    [503, "storage is not ready"],
    [200, "unexpected response"],
])(
    "explains HTTP %s without reflecting server text",
    async (status, message) => {
        const { user } = await openDialog();
        await user.upload(picker(), recording());
        await user.click(send());
        latest().respond(status, "private-server-detail");
        const alert = await screen.findByText(new RegExp(message));
        expect(alert).toBeVisible();
        expect(document.body).not.toHaveTextContent("private-server-detail");
        expect(send()).toBeEnabled();
    },
);

it("reuses the key when retrying, and replaces it when the details change", async () => {
    const { user } = await openDialog();
    await user.upload(picker(), recording());
    await user.click(send());
    latest().fail();
    expect(await screen.findByText(/did not complete/)).toBeVisible();
    await user.click(send());
    const [first, second] = FakeRequest.sent;
    expect(second!.headers["Idempotency-Key"]).toBe(
        first!.headers["Idempotency-Key"],
    );
    await user.click(screen.getByRole("button", { name: "Cancel upload" }));
    expect(await screen.findByText("Upload cancelled.")).toBeVisible();
    await user.type(screen.getByLabelText(/Department/), "Sales");
    await user.click(send());
    expect(latest().headers["Idempotency-Key"]).not.toBe(
        first!.headers["Idempotency-Key"],
    );
});
