"""Worker faults: GPU out of memory, LLM timeout, corrupt audio, duplicates, exhausted retries.

Each test checks three things: the error is bounded (a short code, no exception text stored),
the source audio survives, and no call is lost or duplicated.
"""

import threading
import time
from datetime import timedelta

from sqlalchemy import func, select, update

from services.api.db.models import AnalysisJob
from services.workers.jobs import now, submit
from services.workers.runner import JobRunner
from src.agents.intake import run_intake
from src.agents.report import compile_report
from src.database.connection import session_scope
from src.database.models import CallRecord
from src.security.audit import AuditLogger
from src.services.analysis import AnalysisService
from tests.conftest import make_qa_scores, make_summary, make_transcription, make_wav_bytes


def service(engine, behaviour):
    """``behaviour(call_number)`` returns None (succeed), raises, or returns a failed state."""

    class Workflow:
        calls = 0

        def invoke(self, input):
            Workflow.calls += 1
            outcome = behaviour(Workflow.calls)
            if outcome is not None:
                return outcome
            intake = run_intake(input["audio_input"])
            report = compile_report(
                intake,
                make_transcription(call_id=intake.call_id),
                make_summary(call_id=intake.call_id),
                make_qa_scores(call_id=intake.call_id),
                "synthetic-failure-test",
            )
            return {"status": "completed", "report": report}

    return (lambda: AnalysisService(Workflow(), engine, AuditLogger(engine=engine))), Workflow


def job_row(engine, tenant, job_id):
    with session_scope(engine, tenant_id=tenant) as session:
        job = session.scalar(select(AnalysisJob).where(AnalysisJob.id == job_id))
        return job.status, job.error_code, dict(job.metrics), job.attempts, job.call_id


def due_now(engine, tenant, job_id):
    with session_scope(engine, tenant_id=tenant) as session:
        session.execute(
            update(AnalysisJob)
            .where(AnalysisJob.id == job_id)
            .values(next_attempt_at=now() - timedelta(seconds=1))
        )


def calls_for(engine, tenant, call_id):
    if call_id is None:
        return 0
    with session_scope(engine, tenant_id=tenant) as session:
        return session.scalar(
            select(func.count()).select_from(CallRecord).where(CallRecord.call_id == str(call_id))
        )


def submitted(memjobs, key):
    engine, store, settings, identity = memjobs
    return str(submit(engine, store, settings, identity, make_wav_bytes(0.1), key).id)


def test_gpu_out_of_memory_is_retried_once_then_recovers_without_losing_the_call(memjobs):
    engine, store, settings, identity = memjobs
    job = submitted(memjobs, "oom")
    original = dict(store.objects)

    def oom_once(call):
        if call == 1:
            raise RuntimeError("CUDA out of memory. Tried to allocate 2.00 GiB")
        return None

    factory, workflow = service(engine, oom_once)
    runner = JobRunner(engine, store, settings, "cpu", factory)
    failed_at = time.perf_counter()
    runner.run(identity.tenant_id, job)
    status, code, metrics, attempts, _ = job_row(engine, identity.tenant_id, job)
    assert (status, code, attempts) == ("retrying", "analysis_failed", 1)
    assert "memory" not in str(metrics) and store.objects == original  # bounded, source kept
    due_now(engine, identity.tenant_id, job)
    runner.run(identity.tenant_id, job)
    recovery = time.perf_counter() - failed_at
    status, code, _, attempts, call_id = job_row(engine, identity.tenant_id, job)
    assert (status, code, attempts) == ("finished", None, 2)
    assert calls_for(engine, identity.tenant_id, call_id) == 1 and workflow.calls == 2
    assert recovery < 30
    print(f"RECOVERY_SECONDS oom {recovery:.3f}")


def test_llm_timeout_ends_as_a_bounded_retryable_failure(memjobs):
    engine, store, settings, identity = memjobs
    job = submitted(memjobs, "llm-timeout")
    timed_out = {"status": "failed", "error": "Summarization: Request timed out after 120 s"}
    factory, workflow = service(engine, lambda call: timed_out)
    runner = JobRunner(engine, store, settings, "cpu", factory)
    started = time.perf_counter()
    for _ in range(4):  # more deliveries than attempts: no retry storm
        runner.run(identity.tenant_id, job)
        due_now(engine, identity.tenant_id, job)
    status, code, metrics, attempts, call_id = job_row(engine, identity.tenant_id, job)
    assert status == "failed" and attempts == settings.max_attempts == workflow.calls
    assert code in {"analysis_failed", "report_not_committed"}
    assert "timed out" not in str(metrics) and call_id is None
    assert time.perf_counter() - started < 30
    assert len(store.objects) == 1  # the upload is still there for a manual re-run


def test_corrupt_stored_audio_is_a_permanent_failure_and_never_reaches_the_model(memjobs):
    engine, store, settings, identity = memjobs
    job = submitted(memjobs, "corrupt")
    key = next(iter(store.objects))
    data = bytearray(store.objects[key])
    data[60] ^= 0xFF  # same size, one flipped byte inside the samples
    store.objects[key] = bytes(data)
    factory, workflow = service(engine, lambda call: None)
    JobRunner(engine, store, settings, "cpu", factory).run(identity.tenant_id, job)
    status, code, _, _, _ = job_row(engine, identity.tenant_id, job)
    assert (status, code) == ("failed", "audio_integrity_failed")
    assert workflow.calls == 0


def test_duplicate_and_concurrent_deliveries_produce_exactly_one_call(memjobs):
    engine, store, settings, identity = memjobs
    job = submitted(memjobs, "dup")
    assert submitted(memjobs, "dup") == job  # idempotent submission
    release = threading.Event()

    def slow(call):
        release.wait(5)
        return None

    factory, workflow = service(engine, slow)
    runner = JobRunner(engine, store, settings, "cpu", factory)
    threads = [
        threading.Thread(target=runner.run, args=(identity.tenant_id, job)) for _ in range(3)
    ]
    for thread in threads:
        thread.start()
    time.sleep(0.5)
    release.set()
    for thread in threads:
        thread.join(10)
    runner.run(identity.tenant_id, job)  # a late redelivery after success
    status, _, _, attempts, call_id = job_row(engine, identity.tenant_id, job)
    assert status == "finished" and attempts == 1 and workflow.calls == 1
    assert calls_for(engine, identity.tenant_id, call_id) == 1


def test_retry_is_scheduled_after_a_backoff_not_immediately(memjobs):
    engine, store, settings, identity = memjobs
    job = submitted(memjobs, "backoff")
    factory, _ = service(engine, lambda call: (_ for _ in ()).throw(RuntimeError("boom")))
    before = now()
    JobRunner(engine, store, settings, "cpu", factory).run(identity.tenant_id, job)
    with session_scope(engine, tenant_id=identity.tenant_id) as session:
        row = session.scalar(select(AnalysisJob).where(AnalysisJob.id == job))
        scheduled = (row.next_attempt_at - before).total_seconds()
        status = row.status
    # backoff_seconds * 2 ** (attempt - 1), capped at 300 s (services/workers/jobs.py)
    assert status == "retrying" and 0 < scheduled <= settings.backoff_seconds + 5
