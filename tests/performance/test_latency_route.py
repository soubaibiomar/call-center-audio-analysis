"""Developer latency endpoint: platform-operator gated, transcript-free, real HTTP/WS traffic."""

from dataclasses import replace

from fastapi.testclient import TestClient

from services.api.app import create_app
from services.streaming.settings import LiveSettings
from tests.streaming.test_transport import (
    ORIGIN,
    authorize,
    create,
    headers,
    issue,
    receive_session,
    upload,
)


def test_latency_report_is_operator_only_and_measures_live_stages(live):
    api = live[4]
    base_settings = api[0].app.user_middleware[0].kwargs["auth"].settings
    op_settings = replace(
        base_settings, platform_operator_ids=frozenset({str(api[9]["supervisor"])})
    )
    app = create_app(
        op_settings,
        api[7],
        live_settings=LiveSettings(enabled=True, origins=(ORIGIN,)),
        live_asr=live[3],
    )
    with TestClient(app) as client:
        op_live = (client, api[1], app.state.live_broker, live[3], api)
        assert client.get("/api/v1/live/latency", headers=headers(op_live)).status_code == 403
        assert (
            client.get("/api/v1/live/latency", headers=headers(op_live, "admin")).status_code == 403
        )
        room = create(op_live)
        akey, bkey = issue(op_live, room), issue(op_live, room, "peer")
        url = f"/api/v1/live/socket/{room['id']}"
        with (
            client.websocket_connect(url, headers={"Origin": ORIGIN}) as a,
            client.websocket_connect(url, headers={"Origin": ORIGIN}) as b,
        ):
            a.send_json({"ticket": akey})
            receive_session(a)
            b.send_json({"ticket": bkey})
            receive_session(b)
            rev = authorize(op_live, room, a, b)["consent_revision"]
            for seq in range(3):
                assert upload(op_live, room, rev, seq).status_code == 200
            for _ in range(30):
                event = a.receive_json()
                if event["type"] == "transcript":
                    break
            assert event["type"] == "transcript" and event["emitted_at_unix_ms"] > 0
            report = client.get("/api/v1/live/latency", headers=headers(op_live, "supervisor"))
            assert report.status_code == 200, report.text
            body = report.json()
        stages = {s["stage"]: s for s in body["stages"]}
        assert stages["audio_ingress"]["n"] == 3 and stages["vad"]["n"] == 3
        assert stages["partial_asr"]["n"] >= 1 and stages["queue_wait"]["n"] >= 1
        assert stages["event_delivery"]["n"] >= 1
        assert all(
            s["p50_ms"] <= s["p95_ms"] <= s["p99_ms"] <= s["max_ms"]
            for s in stages.values()
            if s["n"]
        )
        assert body["degradation"]["mode"] == "full" and body["degradation"]["gpu_oom_events"] == 0
        assert body["process_rss_mb"] > 0
        assert "Synthetic test event" not in report.text  # diagnostics never carry transcript text
        restore = "/api/v1/live/degradation/restore"
        assert client.post(restore, headers=headers(op_live)).status_code == 403
        assert client.post(restore, headers=api[1]("supervisor")).status_code == 403  # no Origin
        assert client.post(restore, headers=headers(op_live, "supervisor")).status_code == 200
