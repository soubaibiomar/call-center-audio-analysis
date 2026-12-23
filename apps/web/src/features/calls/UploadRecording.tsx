import {
    useEffect,
    useId,
    useLayoutEffect,
    useRef,
    useState,
    type FormEvent,
} from "react";
import { Link } from "react-router-dom";
import { UploadSimple } from "@phosphor-icons/react";
import { useSession } from "../../app/auth";
import { ApiError, uploadRecording } from "../../lib/api/client";
import { useApiQuery, validateResource } from "../../lib/api/queries";
import type { JobStatus } from "../../lib/api/generated";
import { Status } from "../workspace/shared";

// The formats and size the API accepts (src/utils/audio.py); it checks the content again.
const FORMATS = /\.(wav|mp3|m4a|flac)$/i;
const ACCEPT = ".wav,.mp3,.m4a,.flac";
const MAX_BYTES = 50 * 1024 * 1024;

function fileProblem(file: File | null): string {
    if (!file) return "Choose a recording to upload.";
    if (!FORMATS.test(file.name))
        return "This format is not supported. Choose a WAV, MP3, M4A or FLAC file.";
    if (file.size === 0) return "This file is empty. Choose another recording.";
    if (file.size > MAX_BYTES)
        return "This recording is larger than 50 MB. Choose a smaller file.";
    return "";
}

function uploadProblem(error: unknown): string {
    const status = error instanceof ApiError ? error.status : 502;
    switch (status) {
        case 0:
            return "The upload did not complete. Check the connection and try again; the recording will not be added twice.";
        case 409:
            return "This upload was already sent with different details. Choose the file again.";
        case 413:
            return "This recording is larger than the server allows (50 MB).";
        case 415:
            return "The server could not read this recording. Use a valid WAV, MP3, M4A or FLAC file of up to 60 minutes.";
        case 422:
            return "The server rejected these details. Check them and try again.";
        case 429:
            return "The analysis queue is full. Wait for a recording to finish, then try again.";
        case 503:
            return "Recording storage is not ready. Try again in a moment.";
        default:
            return error instanceof ApiError
                ? error.message
                : "The upload failed. Try again.";
    }
}

function sizeLabel(bytes: number) {
    return bytes < 1024 * 1024
        ? `${Math.max(1, Math.round(bytes / 1024))} KB`
        : `${(bytes / 1024 / 1024).toFixed(1)} MB`;
}

export function UploadDialog({
    onClose,
    onAccepted,
}: {
    onClose: () => void;
    onAccepted: (jobId: string) => void;
}) {
    const { accessToken } = useSession();
    const id = useId();
    const dialog = useRef<HTMLDialogElement>(null);
    const transfer = useRef<AbortController | null>(null);
    // One key per file and details, so a retry can never create a second call.
    const key = useRef("");
    const [file, setFile] = useState<File | null>(null);
    const [callerId, setCallerId] = useState("");
    const [department, setDepartment] = useState("");
    const [progress, setProgress] = useState<number | null>(null);
    const [error, setError] = useState("");
    const [dragging, setDragging] = useState(false);
    const busy = progress !== null;

    useLayoutEffect(() => {
        const element = dialog.current;
        element?.showModal();
        return () => element?.close();
    }, []);
    useEffect(() => () => transfer.current?.abort(), []);

    function choose(candidate: File | null) {
        if (busy || !candidate) return;
        const problem = fileProblem(candidate);
        key.current = "";
        setError(problem);
        setFile(problem ? null : candidate);
    }
    async function submit(event: FormEvent) {
        event.preventDefault();
        if (busy) return;
        const problem = fileProblem(file);
        setError(problem);
        if (problem || !file) return;
        key.current ||= crypto.randomUUID();
        const controller = new AbortController();
        transfer.current = controller;
        setProgress(0);
        try {
            const job = validateResource<JobStatus>(
                "JobStatus",
                await uploadRecording(
                    accessToken,
                    {
                        file,
                        idempotencyKey: key.current,
                        callerId: callerId.trim(),
                        department: department.trim(),
                    },
                    { signal: controller.signal, onProgress: setProgress },
                ),
            );
            onAccepted(job.id);
            dialog.current?.close();
        } catch (problem) {
            setProgress(null);
            setError(
                controller.signal.aborted
                    ? "Upload cancelled."
                    : uploadProblem(problem),
            );
        }
    }
    return (
        // A modal dialog owns Escape and, here, file drops. All of it also works by button.
        // oxlint-disable-next-line jsx-a11y/no-noninteractive-element-interactions
        <dialog
            ref={dialog}
            className={`upload-dialog glass-chrome ${dragging ? "is-dragging" : ""}`}
            aria-labelledby={`${id}-title`}
            aria-describedby={`${id}-intro`}
            // Every way out ends here, once the page behind can take focus again. StrictMode
            // reopens the dialog before this event arrives, hence the check.
            onClose={() => {
                if (!dialog.current?.open) onClose();
            }}
            // During a transfer only "Cancel upload" stops it, never a stray Escape.
            onCancel={(event) => {
                if (busy) event.preventDefault();
            }}
            onKeyDown={(event) => {
                if (busy && event.key === "Escape") event.preventDefault();
            }}
            // The whole dialog takes the drop: a near miss would open the file in the tab.
            onDragOver={(event) => {
                event.preventDefault();
                setDragging(!busy);
            }}
            onDragLeave={() => setDragging(false)}
            onDrop={(event) => {
                event.preventDefault();
                setDragging(false);
                choose(event.dataTransfer.files[0] ?? null);
            }}
        >
            <h2 id={`${id}-title`}>Upload a recording</h2>
            <p id={`${id}-intro`} className="muted">
                The recording is stored by this workspace and queued for
                analysis.
            </p>
            <form onSubmit={submit} noValidate>
                <label className={`dropzone ${busy ? "is-disabled" : ""}`}>
                    <UploadSimple size={26} aria-hidden="true" />
                    <span className="sr-only">Recording file</span>
                    <input
                        type="file"
                        className="sr-only"
                        accept={ACCEPT}
                        disabled={busy}
                        aria-describedby={`${id}-rules ${id}-error`}
                        aria-invalid={Boolean(error) && !file}
                        onChange={(event) => {
                            choose(event.target.files?.[0] ?? null);
                            // Lets the same file be chosen again after an error.
                            event.target.value = "";
                        }}
                    />
                    <strong>
                        {file
                            ? `${file.name} · ${sizeLabel(file.size)}`
                            : "Choose a recording or drop it here"}
                    </strong>
                    <span id={`${id}-rules`}>
                        WAV, MP3, M4A or FLAC · up to 50 MB and 60 minutes
                    </span>
                </label>
                <div className="upload-fields">
                    <label>
                        Caller reference (optional)
                        <input
                            maxLength={255}
                            autoComplete="off"
                            value={callerId}
                            disabled={busy}
                            onChange={(event) => {
                                key.current = "";
                                setCallerId(event.target.value);
                            }}
                        />
                    </label>
                    <label>
                        Department (optional)
                        <input
                            maxLength={255}
                            autoComplete="off"
                            value={department}
                            disabled={busy}
                            onChange={(event) => {
                                key.current = "";
                                setDepartment(event.target.value);
                            }}
                        />
                    </label>
                </div>
                <p className="field-hint">
                    Use an internal reference, not a name or phone number.
                </p>
                <div id={`${id}-error`} role="alert">
                    {error && <p className="error-message">{error}</p>}
                </div>
                {busy && (
                    <div className="upload-progress">
                        <output>
                            {progress < 1
                                ? "Uploading the recording…"
                                : "Checking and storing the recording…"}
                        </output>
                        <progress
                            aria-label="Upload progress"
                            max={100}
                            value={Math.round(progress * 100)}
                        />
                    </div>
                )}
                <div className="upload-actions">
                    <button
                        type="button"
                        className="secondary-button"
                        onClick={() =>
                            busy
                                ? transfer.current?.abort()
                                : dialog.current?.close()
                        }
                    >
                        {busy ? "Cancel upload" : "Close"}
                    </button>
                    <button className="button" disabled={busy}>
                        {busy ? "Uploading…" : "Upload and analyze"}
                    </button>
                </div>
            </form>
        </dialog>
    );
}

const PHASES: Record<string, string> = {
    queued: "Recording uploaded. Waiting for the analysis to start.",
    running: "Analyzing the recording. This usually takes a minute or two.",
    retrying: "The analysis hit a problem and will be retried automatically.",
    cancelling: "The analysis is being cancelled.",
    finished: "Analysis finished. The calls list is up to date.",
    failed: "The analysis failed. Check the recording, then upload it again.",
    cancelled: "The analysis was cancelled.",
};
const SETTLED = ["finished", "failed", "cancelled"];

/** Follows one queued recording until its call can be opened. */
export function UploadedJob({
    id,
    onFinished,
    onDismiss,
}: {
    id: string;
    onFinished: () => void;
    onDismiss: () => void;
}) {
    const job = useApiQuery<JobStatus>(
        `/api/v1/jobs/${id}`,
        "JobStatus",
        true,
        (data) => (data && SETTLED.includes(data.status) ? false : 3000),
    );
    const status = job.data?.status ?? "queued";
    useEffect(() => {
        if (status === "finished") onFinished();
    }, [status, onFinished]);
    return (
        <div className="upload-job">
            <Status value={status} />
            <output>
                {job.isError && !SETTLED.includes(status)
                    ? "The analysis status is unavailable. Checking again…"
                    : (PHASES[status] ?? "The recording is being processed.")}
            </output>
            {job.data?.call_id && status === "finished" && (
                <Link className="record-link" to={`/calls/${job.data.call_id}`}>
                    Open the new call
                </Link>
            )}
            <button className="text-button" onClick={onDismiss}>
                Dismiss
            </button>
        </div>
    );
}
