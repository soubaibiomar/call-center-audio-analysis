"""Bounded signaling, consent, capture and event contracts; audio is never a WS message."""

from typing import Annotated, Literal
from uuid import UUID

from pydantic import Field, StringConstraints, model_validator

from services.reviews.contracts import Strict


class LiveConfig(Strict):
    enabled: bool
    analysis_available: bool
    model_id: str | None
    transport: Literal["webrtc-direct"] = "webrtc-direct"
    sample_rate: Literal[16000] = 16000
    session_limit_seconds: int = 600
    assist_available: bool = False
    assist_min_interval_seconds: float = 0


class LivePeer(Strict):
    user_id: UUID
    display_name: str


class LiveCreate(Strict):
    peer_user_id: UUID


class LiveConsent(Strict):
    microphone: bool
    analysis: bool

    @model_validator(mode="after")
    def analysis_needs_microphone(self) -> "LiveConsent":
        if self.analysis and not self.microphone:
            raise ValueError("Microphone consent is required before analysis")
        return self


MediaState = Literal["new", "connecting", "connected", "disconnected", "failed", "closed"]


class LiveParticipant(LivePeer):
    microphone: bool
    analysis: bool
    socket_connected: bool
    media_state: MediaState
    accepted_samples: int


class LiveSessionView(Strict):
    id: UUID
    initiator_user_id: UUID
    participants: list[LiveParticipant]
    consent_revision: int
    capture_allowed: bool
    remaining_seconds: int


class LiveSessions(Strict):
    items: list[LiveSessionView]


class LivePeers(Strict):
    items: list[LivePeer]


class LiveTicket(Strict):
    ticket: str
    expires_in_seconds: int


class SocketAuth(Strict):
    ticket: Annotated[str, StringConstraints(min_length=32, max_length=128)]


class LiveSignal(Strict):
    kind: Literal["offer", "answer", "ice"]
    sdp: str | None = Field(default=None, max_length=32768)
    candidate: str | None = Field(default=None, max_length=2048)
    sdp_mid: str | None = Field(default=None, max_length=64)
    sdp_mline_index: int | None = Field(default=None, ge=0, le=2)

    @model_validator(mode="after")
    def audio_only(self) -> "LiveSignal":
        if self.kind in {"offer", "answer"}:
            if not self.sdp or self.candidate is not None:
                raise ValueError("Expected audio session description")
            media = [line for line in self.sdp.splitlines() if line.startswith("m=")]
            if len(media) != 1 or not media[0].startswith("m=audio "):
                raise ValueError("Only one audio media section is allowed")
            if "a=fingerprint:sha-256 " not in self.sdp:
                raise ValueError("DTLS fingerprint is required")
        elif self.sdp is not None:
            raise ValueError("ICE messages cannot carry session descriptions")
        return self


class SocketMessage(Strict):
    type: Literal["signal", "connection", "ping"]
    signal: LiveSignal | None = None
    media_state: MediaState | None = None

    @model_validator(mode="after")
    def appropriate_fields(self) -> "SocketMessage":
        if (self.type == "signal") != (self.signal is not None):
            raise ValueError("Invalid signaling message")
        if (self.type == "connection") != (self.media_state is not None):
            raise ValueError("Invalid connection message")
        return self


class LiveTranscriptSpan(Strict):
    start_seconds: float = Field(ge=0, allow_inf_nan=False)
    end_seconds: float = Field(ge=0, allow_inf_nan=False)
    text: str = Field(max_length=4000)


class TranscriptRevision(Strict):
    utterance_id: UUID
    revision: int = Field(ge=1)
    state: Literal["provisional", "final", "failed"]
    text: str = Field(max_length=4000)
    start_seconds: float = Field(ge=0, allow_inf_nan=False)
    end_seconds: float = Field(ge=0, allow_inf_nan=False)
    agreed_prefix_words: int = Field(ge=0, le=500)
    reason: Literal["silence", "window_limit", "manual", "partial"]
    timing: Literal["word", "interpolated"]
    window_start_seconds: float = Field(ge=0, allow_inf_nan=False)
    window_end_seconds: float = Field(ge=0, allow_inf_nan=False)
    ready_to_event_ms: float = Field(ge=0, allow_inf_nan=False)
    inference_ms: float = Field(ge=0, allow_inf_nan=False)


class TranscriptFlush(Strict):
    consent_revision: int = Field(ge=0)


class FlushReceipt(Strict):
    scheduled_windows: int = Field(ge=0, le=1)


class AssistCitation(Strict):
    source_id: str = Field(max_length=200)
    passage: str = Field(max_length=4000)
    section: str | None = Field(default=None, max_length=200)
    source: str | None = Field(default=None, max_length=500)
    effective_date: str | None = Field(default=None, max_length=40)
    relevance: float | None = Field(default=None, ge=-1, le=1, allow_inf_nan=False)


class AssistSuggestion(Strict):
    """Private, optional agent-facing suggestion. Never sent to the other participant."""

    suggestion_id: UUID
    state: Literal["pending", "ready", "abstained", "cancelled", "rate_limited", "failed"]
    text: str | None = Field(default=None, max_length=320)
    citation: AssistCitation | None = None
    risk: Literal["standard", "approval_required"] = "standard"
    reason: str | None = Field(default=None, max_length=200)
    generator: Literal["extractive", "qwen", "extractive_fallback"] | None = None
    trigger_utterance_id: UUID | None = None
    retry_after_seconds: float | None = Field(default=None, ge=0, allow_inf_nan=False)
    retrieval_ms: float | None = Field(default=None, ge=0, allow_inf_nan=False)
    generation_ms: float | None = Field(default=None, ge=0, allow_inf_nan=False)
    total_ms: float | None = Field(default=None, ge=0, allow_inf_nan=False)
    prompt_chars: int = Field(default=0, ge=0)
    prompt_token_estimate: int = Field(default=0, ge=0)
    context_chars: int = Field(default=0, ge=0)
    delivery: Literal["agent_only"] = "agent_only"
    human_control: Literal["agent_decides"] = "agent_decides"
    auto_send: Literal[False] = False


class AssistToggle(Strict):
    enabled: bool
    consent_revision: int = Field(ge=0)


class AssistStatus(Strict):
    enabled: bool
    available: bool
    min_interval_seconds: float


class AssistCancelReceipt(Strict):
    cancelled: int = Field(ge=0, le=1)


class AssistFeedback(Strict):
    suggestion_id: UUID
    action: Literal["copied", "used", "dismissed", "rated"]
    helpful: bool | None = None

    @model_validator(mode="after")
    def rating_has_value(self) -> "AssistFeedback":
        if self.action == "rated" and self.helpful is None:
            raise ValueError("A rating needs a helpful value")
        return self


class AssistFeedbackReceipt(Strict):
    recorded: bool


class AssistMetrics(Strict):
    """Tenant-scoped, in-memory counters since API start; no transcript text is retained."""

    requested: int
    ready: int
    abstained: int
    rate_limited: int
    cancelled: int
    failed: int
    copied: int
    used: int
    dismissed: int
    helpful: int
    not_helpful: int
    latency_samples: int
    latency_p50_ms: float | None
    latency_p95_ms: float | None
    prompt_token_estimate_max: int


class LiveEvent(Strict):
    type: Literal["session", "signal", "transcript", "notice", "pong", "terminated", "assist"]
    session: LiveSessionView | None = None
    sender_user_id: UUID | None = None
    signal: LiveSignal | None = None
    segments: list[LiveTranscriptSpan] = Field(default_factory=list, max_length=100)
    consent_revision: int | None = None
    transcript: TranscriptRevision | None = None
    assist: AssistSuggestion | None = None
    emitted_at_unix_ms: float | None = Field(default=None, ge=0, allow_inf_nan=False)
    code: (
        Literal[
            "analysis_failed",
            "analysis_retrying",
            "ended",
            "disconnected",
            "expired",
            "backpressure",
            "degraded_asr_cpu",
            "gpu_unavailable",
        ]
        | None
    ) = None


class AudioReceipt(Strict):
    sequence: int
    accepted_samples: int
    buffered_samples: int
    consent_revision: int


class LatencyStage(Strict):
    stage: str = Field(max_length=40)
    n: int = Field(ge=0)
    p50_ms: float | None = None
    p95_ms: float | None = None
    p99_ms: float | None = None
    max_ms: float | None = None


class GpuSnapshot(Strict):
    name: str = Field(max_length=200)
    used_mb: int = Field(ge=0)
    total_mb: int = Field(ge=0)
    utilization_percent: int = Field(ge=0, le=100)


class DegradationView(Strict):
    mode: Literal["full", "assist_extractive", "assist_paused", "asr_cpu", "analysis_paused"]
    reason: str | None = Field(default=None, max_length=200)
    since_unix: float
    gpu_oom_events: int = Field(ge=0)
    asr_device: str | None = Field(default=None, max_length=20)


class LatencyReport(Strict):
    """Process-local live latency windows (newest 2,048 samples per stage) for developers."""

    stages: list[LatencyStage]
    gpu: GpuSnapshot | None
    process_rss_mb: float | None
    degradation: DegradationView
    active_rooms: int = Field(ge=0)
    pending_windows: int = Field(ge=0)
