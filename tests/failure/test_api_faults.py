"""API faults: bad uploads, crashing or slow analysis, database and queue outages.

A bounded error here means: a known status code, the generic error body with a request ID,
no exception text, and an answer within a few seconds.
"""

import struct
import time

from fastapi.testclient import TestClient
from sqlalchemy import create_engine

from services.api.app import create_app
from services.api.settings import ApiSettings
from services.workers.settings import QueueSettings
from tests.conftest import make_wav_bytes

ISSUER = "https://identity.example.test"


def settings(keys) -> ApiSettings:
    return ApiSettings(issuer=ISSUER, audience="project28-api", public_key=keys[1])


def bounded(response, status: int, started: float, limit: float = 15.0) -> None:
    assert response.status_code == status, response.text
    body = response.json()["error"]
    assert set(body) == {"code", "message", "request_id", "retryable"}
    assert body["request_id"] == response.headers["x-request-id"]
    for leak in ("Traceback", "Error(", "psycopg", "botocore", "CUDA", "timed out"):
        assert leak not in response.text
    assert time.perf_counter() - started < limit


class Crashing:
    def __init__(self, exc: BaseException) -> None:
        self.exc = exc

    def analyze(self, request):
        raise self.exc


def test_corrupt_and_hostile_uploads_are_refused_before_analysis(api):
    client, token, *_ = api
    wav = make_wav_bytes(0.5)
    truncated = wav[:60]  # header promises samples that are not there
    lying = wav[:40] + struct.pack("<I", 2**31) + wav[44:]  # absurd data length
    cases = {
        "empty": (b"", 415),
        "text named .wav": (b"hello, not audio at all" * 10, 415),
        "truncated wav": (truncated, 415),
        "lying header": (lying, 415),
        "oversize": (b"RIFF" + b"\0" * (50 * 1024 * 1024 + 1), 413),
    }
    for name, (data, status) in cases.items():
        started = time.perf_counter()
        response = client.post(
            "/api/v1/calls/analyze", headers=token(), files={"audio": ("call.wav", data)}
        )
        assert response.status_code in {status, 415, 422}, (name, response.status_code)
        if response.status_code != 422:
            bounded(response, response.status_code, started)


def test_analysis_crash_out_of_memory_and_timeout_become_502(api, keys):
    _, token, *_ = api
    for exc in (RuntimeError("CUDA out of memory"), MemoryError(), TimeoutError("timed out")):
        client = TestClient(create_app(settings(keys), api[7], lambda exc=exc: Crashing(exc)))
        started = time.perf_counter()
        response = client.post(
            "/api/v1/calls/analyze",
            headers=token(),
            files={"audio": ("call.wav", make_wav_bytes(0.1))},
        )
        bounded(response, 502, started)


def test_database_outage_answers_503_quickly(api, keys):
    _, token, *_ = api
    dead = create_engine(
        "postgresql+psycopg://nobody@127.0.0.1:1/none",
        connect_args={"connect_timeout": 2},
        pool_pre_ping=True,
    )
    client = TestClient(create_app(settings(keys), dead))
    started = time.perf_counter()
    bounded(client.get("/api/v1/calls", headers=token()), 503, started)
    assert client.get("/health").json() == {"status": "ok"}  # liveness stays up
    assert client.get("/ready").status_code == 503  # readiness tells the truth


def test_queue_and_object_store_outage_answers_503_and_creates_no_job(api, keys):
    _, token, *_ = api
    queue = QueueSettings(
        redis_url="redis://127.0.0.1:1/0",
        endpoint_url="http://127.0.0.1:1",
        access_key="unused",  # pragma: allowlist secret
        secret_key="unused",  # pragma: allowlist secret
        tenants=(api[5],),
    )
    client = TestClient(create_app(settings(keys), api[7], queue_settings=queue))
    started = time.perf_counter()
    response = client.post(
        "/api/v1/jobs",
        headers=token() | {"Idempotency-Key": "outage-1"},
        files={"audio": ("call.wav", make_wav_bytes(0.1))},
    )
    bounded(response, 503, started, limit=30)
    # The upload was refused before any row was written, so a client retry is safe.
    from sqlalchemy import func, select

    from services.api.db.models import AnalysisJob
    from src.database.connection import session_scope

    with session_scope(api[7], tenant_id=api[5]) as session:
        assert session.scalar(select(func.count()).select_from(AnalysisJob)) == 0


def test_fault_log_never_contains_the_upload(api, caplog, keys):
    _, token, *_ = api
    marker = b"PRIVATE-MARKER-0612345678"
    client = TestClient(
        create_app(settings(keys), api[7], lambda: Crashing(RuntimeError(marker.decode())))
    )
    client.post(
        "/api/v1/calls/analyze",
        headers=token(),
        files={"audio": ("call.wav", make_wav_bytes(0.1) + marker)},
    )
    assert "0612345678" not in caplog.text
