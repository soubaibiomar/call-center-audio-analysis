"""Upload to result in one trace, tenant-scoped views and no customer text in telemetry."""

import json
import logging
from uuid import uuid4

from fastapi import FastAPI
from fastapi.testclient import TestClient
from langgraph.graph import END, StateGraph
from typing_extensions import TypedDict

from services.api.app import create_app
from services.api.settings import ApiSettings
from services.observability.metrics import REGISTRY
from services.observability.tracing import STORE, adopt, correlation, record
from src.graph.workflow import node_span
from src.services.analysis import AnalysisService
from tests.api.test_api import fixture_report
from tests.conftest import make_wav_bytes


class State(TypedDict, total=False):
    step: int
    report: object
    status: str


def graph_workflow():
    """A real LangGraph run whose nodes use the production span wrapper."""
    graph = StateGraph(State)
    names = ["intake_step", "transcribe_step", "knowledge_step", "summarize_and_qa_step"]
    for name in names:
        graph.add_node(name, node_span(name, lambda s: {"step": s.get("step", 0) + 1}))
    graph.add_node(
        "report_step",
        node_span("report_step", lambda s: {"report": fixture_report(), "status": "completed"}),
    )
    graph.set_entry_point(names[0])
    for left, right in zip(names, names[1:] + ["report_step"], strict=True):
        graph.add_edge(left, right)
    graph.add_edge("report_step", END)
    compiled = graph.compile()

    class Workflow:
        def invoke(self, input):
            return compiled.invoke({"step": 0})

    return Workflow()


class Audit:
    def log(self, **kwargs):
        logging.getLogger("audit").info("audit %s", kwargs.get("action"))


def traced_client(api, keys):
    runtime = api[7]
    settings = ApiSettings(
        issuer="https://identity.example.test",
        audience="project28-api",
        public_key=keys[1],
        platform_operator_ids=frozenset({str(api[9]["admin"])}),
    )
    return TestClient(
        create_app(settings, runtime, lambda: AnalysisService(graph_workflow(), runtime, Audit()))
    )


def test_upload_to_result_is_one_trace_with_every_stage(api, keys):
    _, token, *_ = api
    tenant = api[5]
    STORE.clear()
    with traced_client(api, keys) as client:
        response = client.post(
            "/api/v1/calls/analyze",
            headers=token(),
            files={"audio": ("call.wav", make_wav_bytes(0.1))},
        )
        assert response.status_code == 201, response.text
        request_id = response.headers["x-request-id"]
    spans = STORE.trace(request_id)
    stages = [s.stage for s in spans]
    assert {"request", "audio", "asr", "rag", "graph"} <= set(stages)
    assert all(s.attributes["tenant_id"] == tenant for s in spans)
    (request,) = [s for s in spans if s.stage == "request"]
    assert request.attributes["route"] == "/api/v1/calls/analyze"
    assert request.attributes["http_status"] == 201
    # The request span encloses every node span.
    assert all(s.started_at >= request.started_at for s in spans)


def test_durable_job_trace_continues_in_the_worker(api, keys):
    """POST /jobs adopts the job ID; the worker opens the same ID (Redis is not in this image)."""
    _, token, *_ = api
    tenant = api[5]
    job_id = str(uuid4())
    app: FastAPI = create_app(
        ApiSettings(issuer="https://identity.example.test", audience="project28-api",
                    public_key=keys[1]),
        api[7],
    )  # fmt: skip

    @app.post("/api/v1/test-adopt")
    def enqueue() -> dict[str, str]:
        adopt(job_id)
        record("audio", "upload_store", 2.0)
        return {"id": job_id}

    app.router.routes.insert(0, app.router.routes.pop())
    STORE.clear()
    with TestClient(app) as client:
        response = client.post("/api/v1/test-adopt", headers=token())
        assert response.status_code == 200
    with correlation(job_id, tenant=tenant):
        record("queue", "wait", 40.0)
        node_span("transcribe_step", lambda s: s)({})
    spans = STORE.trace(job_id)
    assert [s.stage for s in spans] == ["audio", "request", "queue", "asr"]
    assert spans[1].attributes["request_id"] == response.headers["x-request-id"]


def test_views_are_role_and_workspace_scoped_and_contain_no_customer_text(api, keys, caplog):
    _, token, *_ = api
    report = fixture_report()
    texts = [s.text for s in report.transcription.segments if len(s.text) > 8]
    assert texts
    caplog.set_level(logging.DEBUG)
    STORE.clear()
    with traced_client(api, keys) as client:
        client.post(
            "/api/v1/calls/analyze",
            headers=token(),
            files={"audio": ("c.wav", make_wav_bytes(0.1))},
        )
        with correlation(tenant=str(uuid4())):  # another workspace's span
            record("asr", "decode", 5.0)
        assert client.get("/api/v1/observability/summary", headers=token()).status_code == 403
        summary = client.get("/api/v1/observability/summary", headers=token("supervisor"))
        assert summary.status_code == 200
        body = summary.json()
        assert (
            client.get("/api/v1/observability/metrics", headers=token("supervisor")).status_code
            == 403
        )
        scrape = client.get("/api/v1/observability/metrics", headers=token("admin"))
        assert scrape.status_code == 200
        assert scrape.headers["content-type"].startswith("text/plain; version=0.0.4")
        assert f'tenant_id="{api[5]}"' in scrape.text
    assert sum(s["count"] for s in body["stages"] if s["stage"] == "asr") == 1  # not the other
    assert body["traces"] and body["policy"]["exporter"] == "none"
    assert {a["name"] for a in body["alarms"]} >= {"job_p95_seconds", "request_error_rate"}
    assert all(i["kind"] == "indicator" for i in body["indicators"])
    exported = json.dumps([s.__dict__ for s in STORE.spans()]) + scrape.text + json.dumps(body)
    exported += REGISTRY.render() + caplog.text
    for text in texts:
        assert text not in exported
