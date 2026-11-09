import { afterEach, expect, it, vi } from "vitest";
import { BrowserCall, liveError } from "./transport";
import { ApiError } from "../../lib/api/client";
import { validateResource } from "../../lib/api/queries";
import type { LiveSessionView } from "../../lib/api/generated";

const room: LiveSessionView = {
    id: "11111111-1111-4111-8111-111111111111",
    initiator_user_id: "22222222-2222-4222-8222-222222222222",
    participants: [],
    consent_revision: 0,
    capture_allowed: false,
    remaining_seconds: 600,
};
afterEach(() => vi.unstubAllGlobals());

it("reports permission denial and clears the invitation without starting RTC", async () => {
    vi.stubGlobal("isSecureContext", true);
    vi.stubGlobal("navigator", {
        mediaDevices: {
            getUserMedia: vi
                .fn()
                .mockRejectedValue(
                    new DOMException("denied", "NotAllowedError"),
                ),
        },
    });
    vi.stubGlobal(
        "fetch",
        vi.fn(async () => new Response(null, { status: 204 })),
    );
    const remote = document.createElement("audio");
    remote.pause = vi.fn();
    const update = vi.fn();
    const call = new BrowserCall(
        "private-test-token",
        room.initiator_user_id,
        remote,
        update,
    );
    await expect(call.connect(room, false)).rejects.toThrow(
        "Microphone permission was denied",
    );
    expect(remote.pause).toHaveBeenCalled();
    expect(update).toHaveBeenLastCalledWith(
        expect.objectContaining({ connection: "ended", session: null }),
    );
});
it("releases microphone tracks if permission resolves after the user has ended", async () => {
    vi.stubGlobal("isSecureContext", true);
    let grant: (value: MediaStream) => void = () => {};
    const permission = new Promise<MediaStream>((resolve) => {
        grant = resolve;
    });
    vi.stubGlobal("navigator", {
        mediaDevices: { getUserMedia: vi.fn(() => permission) },
    });
    vi.stubGlobal(
        "fetch",
        vi.fn(async () => new Response(null, { status: 204 })),
    );
    const track = { stop: vi.fn() };
    const remote = document.createElement("audio");
    remote.pause = vi.fn();
    const call = new BrowserCall(
        "private-test-token",
        room.initiator_user_id,
        remote,
        vi.fn(),
    );
    const connecting = call.connect(room, false);
    await call.stop();
    grant({ getTracks: () => [track] } as unknown as MediaStream);
    await connecting;
    expect(track.stop).toHaveBeenCalledOnce();
    expect(remote.srcObject).toBeNull();
});
it("validates typed live events and rejects binary-shaped or forged event kinds", () => {
    expect(
        validateResource("LiveEvent", { type: "session", session: room }),
    ).toEqual({ type: "session", session: room });
    expect(() =>
        validateResource("LiveEvent", { type: "audio", bytes: "untrusted" }),
    ).toThrow();
    expect(() =>
        validateResource("LiveEvent", {
            type: "transcript",
            segments: [
                { start_seconds: -1, end_seconds: 1, text: "bad timing" },
            ],
        }),
    ).toThrow();
});
it("provides live-specific conflict and admission errors", () => {
    expect(liveError(new ApiError(409))).toContain(
        "Refresh the call invitations",
    );
    expect(liveError(new ApiError(403))).toContain("not authorized");
    expect(liveError(new ApiError(429))).toContain("Analysis has stopped");
});

it.each([false, true])(
    "finalizes after the current capture frame, revoked=%s",
    async (revoke) => {
        const port = { onmessage: (_event: { data: ArrayBuffer }) => {} };
        const node = { connect: vi.fn(), disconnect: vi.fn() };
        node.connect.mockReturnValue(node);
        vi.stubGlobal(
            "AudioContext",
            class {
                sampleRate = 16000;
                audioWorklet = { addModule: vi.fn() };
                createMediaStreamSource = () => node;
                createGain = () => ({ ...node, gain: { value: 1 } });
                resume = vi.fn();
                close = vi.fn(async () => {});
            },
        );
        vi.stubGlobal(
            "AudioWorkletNode",
            class {
                port = port;
                connect = node.connect;
                disconnect = node.disconnect;
            },
        );

        let finishUpload: (response: Response) => void = () => {};
        const receipt = (sequence: number) =>
            Response.json({
                sequence,
                accepted_samples: (sequence + 1) * 16000,
                buffered_samples: 16000,
                consent_revision: 0,
            });
        let finishFinalize: (response: Response) => void = () => {};
        const flush = new Promise<Response>((resolve) => {
            finishFinalize = resolve;
        });
        let audioRequests = 0;
        const fetch = vi.fn((path: string) => {
            if (path.endsWith("/audio")) {
                if (audioRequests++ < 2)
                    return new Promise<Response>((resolve) => {
                        finishUpload = resolve;
                    });
                return Promise.resolve(receipt(2));
            }
            if (path.endsWith("/finalize")) return flush;
            return Promise.resolve(new Response(null, { status: 204 }));
        });
        vi.stubGlobal("fetch", fetch);

        const update = vi.fn();
        const call = new BrowserCall(
            "test-token",
            room.initiator_user_id,
            document.createElement("audio"),
            update,
        );
        call["session"] = { ...room, capture_allowed: true };
        call["stream"] = {} as MediaStream;
        await call["startCapture"](room.consent_revision);
        port.onmessage({ data: new ArrayBuffer(32000) });
        await vi.waitFor(() => expect(fetch).toHaveBeenCalledTimes(1));

        const finalizing = call.finalize();
        expect(
            fetch.mock.calls.map(([path]) => path.split("/").at(-1)),
        ).toEqual(["audio"]);
        if (revoke) {
            const cancelled = expect(finalizing).rejects.toMatchObject({
                status: 403,
            });
            await call.setAnalysis(false);
            finishUpload(receipt(0));
            await cancelled;
            expect(
                fetch.mock.calls.some(([path]) => path.endsWith("/finalize")),
            ).toBe(false);
        } else {
            finishUpload(receipt(0));
            await vi.waitFor(() =>
                expect(update).toHaveBeenLastCalledWith({
                    receivedSamples: 16000,
                }),
            );
            expect(fetch).toHaveBeenCalledTimes(1);
            port.onmessage({ data: new ArrayBuffer(32000) });
            await vi.waitFor(() => expect(fetch).toHaveBeenCalledTimes(2));
            expect(fetch.mock.calls[1]?.[0]).toMatch(/\/audio$/);
            finishUpload(receipt(1));
            await vi.waitFor(() => expect(fetch).toHaveBeenCalledTimes(3));
            port.onmessage({ data: new ArrayBuffer(32000) });
            await Promise.resolve();
            expect(fetch).toHaveBeenCalledTimes(3);
            finishFinalize(Response.json({ scheduled_windows: 1 }));
            await finalizing;
            await vi.waitFor(() =>
                expect(update).toHaveBeenLastCalledWith({
                    receivedSamples: 48000,
                }),
            );
            expect(
                fetch.mock.calls.map(([path]) => path.split("/").at(-1)),
            ).toEqual(["audio", "audio", "finalize", "audio"]);
        }
    },
);
