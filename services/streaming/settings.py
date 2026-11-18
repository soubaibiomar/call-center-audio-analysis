"""Opt-in live transport; plaintext signaling is limited to explicit loopback origins."""

import os
from dataclasses import dataclass
from urllib.parse import urlsplit


@dataclass(frozen=True)
class LiveSettings:
    enabled: bool = False
    origins: tuple[str, ...] = ()
    model_path: str = ""
    ttl_seconds: int = 600
    max_sessions: int = 8
    pending_windows: int = 4
    silero_vad: bool = False
    asr_device: str = "cpu"
    asr_language: str | None = None
    # STEP_27 grounded assistance: opt-in, per-subscriber rate limit and generation bound.
    assist_enabled: bool = False
    assist_min_interval_seconds: float = 8.0
    assist_timeout_seconds: float = 20.0
    # STEP_28: on GPU out-of-memory, move live ASR to CPU INT8 instead of pausing analysis.
    asr_cpu_fallback: bool = True

    def __post_init__(self) -> None:
        if self.enabled and os.getenv("WEB_CONCURRENCY", "1") != "1":
            raise ValueError("Ephemeral browser calling requires one ASGI worker")
        if not 10 <= self.ttl_seconds <= 600 or not 1 <= self.max_sessions <= 8:
            raise ValueError("Live session limits exceed the local demo budget")
        if not 1 <= self.pending_windows <= 4:
            raise ValueError("Pending ASR windows must remain bounded to at most four")
        if not 2 <= self.assist_min_interval_seconds <= 120:
            raise ValueError("Assistance interval must stay between 2 and 120 seconds")
        if not 1 <= self.assist_timeout_seconds <= 60:
            raise ValueError("Assistance timeout must stay between 1 and 60 seconds")
        if self.enabled and not self.origins:
            raise ValueError("Enabled live transport needs explicit allowed origins")
        for origin in self.origins:
            parsed = urlsplit(origin)
            if (
                parsed.scheme not in {"http", "https"}
                or not parsed.hostname
                or parsed.username
                or parsed.password
                or parsed.query
                or parsed.fragment
                or parsed.path
                or origin.endswith("/")
                or parsed.scheme == "http"
                and parsed.hostname not in {"127.0.0.1", "localhost", "::1"}
            ):
                raise ValueError("Use exact HTTPS origins or explicit loopback HTTP origins")

    @classmethod
    def from_env(cls) -> "LiveSettings":
        return cls(
            enabled=os.getenv("LIVE_ENABLED", "false").lower() == "true",
            origins=tuple(
                x.strip() for x in os.getenv("LIVE_ALLOWED_ORIGINS", "").split(",") if x.strip()
            ),
            model_path=os.getenv("LIVE_ASR_MODEL_PATH", ""),
            silero_vad=os.getenv("LIVE_SILERO_VAD", "false").lower() == "true",
            asr_device=os.getenv("LIVE_ASR_DEVICE", "cpu").strip().lower(),
            asr_language=os.getenv("LIVE_ASR_LANGUAGE", "").strip().lower() or None,
            assist_enabled=os.getenv("LIVE_ASSIST_ENABLED", "false").lower() == "true",
            assist_min_interval_seconds=float(os.getenv("LIVE_ASSIST_MIN_INTERVAL_SECONDS", "8")),
            assist_timeout_seconds=float(os.getenv("LIVE_ASSIST_TIMEOUT_SECONDS", "20")),
            asr_cpu_fallback=os.getenv("LIVE_ASR_CPU_FALLBACK", "true").lower() == "true",
        )
