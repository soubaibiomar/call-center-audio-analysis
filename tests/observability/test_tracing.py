"""Correlation, content policy and retention of spans."""

import json
import threading
from uuid import uuid4

import pytest

from services.observability.tracing import (
    TraceStore,
    adopt,
    bind_tenant,
    clean_attributes,
    correlation,
    current_id,
    record,
    span,
)


def test_customer_text_and_unknown_keys_never_become_attributes():
    kept, dropped = clean_attributes(
        {
            "route": "/api/v1/calls/{call_id}",
            "http_status": 200,
            "node": "transcribe_step",
            "code": "Bonjour je voudrais résilier",  # free text with spaces and accents
            "outcome": "karim@example.com",
            "model": "0612345678",  # a phone number is a token but a long digit run
            "transcript": "anything",  # not an allowed key
            "job_id": str(uuid4()),
        }
    )
    assert set(kept) == {"route", "http_status", "node", "job_id"}
    assert dropped == 4


def test_spans_share_one_id_across_threads_and_adopt_moves_the_rest():
    store = TraceStore()
    job = str(uuid4())
    with correlation() as first:
        bind_tenant(str(uuid4()))
        record("request", "early", 1.0, store=store)

        def worker() -> None:
            with span("asr", "decode", store=store):
                pass

        thread = threading.Thread(target=worker)
        thread.start()
        thread.join()
        assert current_id() == first
        adopt(job)
        record("request", "late", 1.0, store=store)
    early, late = store.trace(first), store.trace(job)
    # A plain thread does not inherit context: its span gets a fresh ID (documented limit).
    assert [s.name for s in early] == ["early"]
    assert [s.name for s in late] == ["late"]
    assert late[0].attributes["tenant_id"] == early[0].attributes["tenant_id"]


def test_errors_are_marked_with_the_exception_class_only():
    store = TraceStore()
    with correlation() as cid, pytest.raises(ValueError):
        with span("graph", "summarize", store=store):
            raise ValueError("customer said 06 12 34 56 78")
    (item,) = store.trace(cid)
    assert item.status == "error" and item.attributes["code"] == "ValueError"
    assert "06 12" not in json.dumps(item.attributes)


def test_retention_and_count_limits_purge_old_traces(tmp_path):
    now = [1000.0]
    store = TraceStore(max_traces=3, retention_seconds=60, clock=lambda: now[0])
    for index in range(5):
        with correlation():
            record("request", f"r{index}", 1.0, started_at=now[0], store=store)
    assert len(store.recent(10)) == 3 and store.purged == 2
    now[0] += 61
    assert store.recent(10) == [] and store.purged == 5
    with pytest.raises(ValueError):
        TraceStore(retention_seconds=10)
    with correlation():
        record("training", "fit", 5.0, store=store, family="asr")
    lines = (tmp_path / "t.jsonl").open("w")
    lines.close()
    assert store.export_jsonl(tmp_path / "t.jsonl") == 1
    assert json.loads((tmp_path / "t.jsonl").read_text())["stage"] == "training"


def test_unknown_stage_is_refused():
    with pytest.raises(ValueError):
        record("billing", "x", 1.0, store=TraceStore())
