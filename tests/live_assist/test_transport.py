"""Real HTTP/WS execution: private cited suggestions, feedback, rate limit and cancel."""

from services.streaming.contracts import LiveTranscriptSpan
from tests.streaming.test_transport import (
    ORIGIN,
    authorize,
    create,
    headers,
    issue,
    receive_session,
    upload,
)

QUESTION = "My parcel delivery is late and the tracking has not moved."


def events_until(socket, predicate, limit=60):
    seen = []
    for _ in range(limit):
        event = socket.receive_json()
        seen.append(event)
        if predicate(event):
            return seen
    raise AssertionError(f"Expected event not received: {[e['type'] for e in seen]}")


def assist_state(state):
    return lambda e: e["type"] == "assist" and e["assist"]["state"] == state


def speak_and_finalize(live, room, rev, first_sequence):
    for seq in range(first_sequence, first_sequence + 2):
        assert upload(live, room, rev, seq, role="peer").status_code == 200
    response = live[0].post(
        f"/api/v1/live/sessions/{room['id']}/finalize",
        headers=headers(live, "peer"),
        json={"consent_revision": rev},
    )
    assert response.status_code == 200, response.text


def test_cited_private_suggestion_feedback_rate_limit_and_cancel(assisted, monkeypatch):
    live = assisted
    monkeypatch.setattr(
        live[3],
        "transcribe",
        lambda pcm: [LiveTranscriptSpan(start_seconds=0, end_seconds=1, text=QUESTION)],
    )
    config = live[0].get("/api/v1/live/config", headers=headers(live)).json()
    assert config["assist_available"] is True and config["assist_min_interval_seconds"] == 30
    room = create(live)
    url = f"/api/v1/live/sessions/{room['id']}"
    toggle = {"enabled": True, "consent_revision": 0}
    assert live[0].put(url + "/assist", headers=headers(live), json=toggle).status_code == 403
    akey, bkey = issue(live, room), issue(live, room, "peer")
    with (
        live[0].websocket_connect(
            f"/api/v1/live/socket/{room['id']}", headers={"Origin": ORIGIN}
        ) as agent,
        live[0].websocket_connect(
            f"/api/v1/live/socket/{room['id']}", headers={"Origin": ORIGIN}
        ) as customer,
    ):
        agent.send_json({"ticket": akey})
        receive_session(agent)
        customer.send_json({"ticket": bkey})
        receive_session(customer)
        rev = authorize(live, room, agent, customer)["consent_revision"]
        stale = {"enabled": True, "consent_revision": rev - 1}
        assert live[0].put(url + "/assist", headers=headers(live), json=stale).status_code == 409
        bad_origin = live[1]() | {"Origin": "https://untrusted.example"}
        toggle = {"enabled": True, "consent_revision": rev}
        assert live[0].put(url + "/assist", headers=bad_origin, json=toggle).status_code == 403
        enabled = live[0].put(url + "/assist", headers=headers(live), json=toggle)
        assert enabled.json() == {"enabled": True, "available": True, "min_interval_seconds": 30}

        speak_and_finalize(live, room, rev, 0)
        seen = events_until(agent, assist_state("ready"))
        pending = next(e for e in seen if e["type"] == "assist")
        assert pending["assist"]["state"] == "pending"
        final = [
            e for e in seen if e["type"] == "transcript" and e["transcript"]["state"] == "final"
        ]
        assert final and final[-1]["transcript"]["text"] == QUESTION
        ready = seen[-1]["assist"]
        policy = live[5][next(iter(live[5]))]["delivery"]
        assert ready["citation"]["source_id"] == policy.citation_id
        assert ready["citation"]["passage"] in policy.text
        assert ready["text"] in policy.text.replace("\n", " ")
        assert ready["citation"]["section"] == "Delivery delays"
        assert ready["delivery"] == "agent_only" and ready["auto_send"] is False
        assert ready["human_control"] == "agent_decides"
        assert ready["trigger_utterance_id"] == final[-1]["transcript"]["utterance_id"]
        assert seen[-1]["consent_revision"] == rev

        # The other participant never receives assistance events: everything queued for it
        # before its pong was delivered first, and none is an assist event.
        customer.send_json({"type": "ping"})
        other = events_until(customer, lambda e: e["type"] == "pong")
        assert all(e["type"] != "assist" for e in other)

        sid = ready["suggestion_id"]
        feedback = url + "/assist/feedback"
        copied = {"suggestion_id": sid, "action": "copied"}
        rated = {"suggestion_id": sid, "action": "rated", "helpful": True}
        assert live[0].post(feedback, headers=headers(live), json=copied).json() == {
            "recorded": True
        }
        assert live[0].post(feedback, headers=headers(live), json=copied).json() == {
            "recorded": False
        }
        assert live[0].post(feedback, headers=headers(live), json=rated).status_code == 200
        unrated = {"suggestion_id": sid, "action": "rated"}
        assert live[0].post(feedback, headers=headers(live), json=unrated).status_code == 422
        assert live[0].post(feedback, headers=headers(live, "peer"), json=copied).status_code == 404

        # Second final customer turn inside the 30-second interval is rate-limited.
        speak_and_finalize(live, room, rev, 2)
        limited = events_until(agent, assist_state("rate_limited"))[-1]["assist"]
        assert limited["reason"] == "Suggestions are rate-limited"
        assert 0 < limited["retry_after_seconds"] <= 30
        cancel = live[0].post(url + "/assist/cancel", headers=headers(live))
        assert cancel.json() == {"cancelled": 0}

        assert live[0].get("/api/v1/live/assist/metrics", headers=headers(live)).status_code == 403
        metrics = (
            live[0].get("/api/v1/live/assist/metrics", headers=headers(live, "supervisor")).json()
        )
        assert metrics["requested"] == 1 and metrics["ready"] == 1
        assert metrics["rate_limited"] == 1 and metrics["copied"] == 1
        assert metrics["helpful"] == 1 and metrics["latency_samples"] == 1
        assert metrics["prompt_token_estimate_max"] > 0

        off = {"enabled": False, "consent_revision": rev}
        assert live[0].put(url + "/assist", headers=headers(live), json=off).json()["enabled"] is (
            False
        )
    assert live[2].assistant.rooms == {}


def test_assistance_routes_cannot_message_customers(assisted):
    schema = assisted[0].get("/openapi.json").json()
    assist_paths = sorted(p for p in schema["paths"] if "assist" in p)
    assert assist_paths == [
        "/api/v1/live/assist/metrics",
        "/api/v1/live/sessions/{room_id}/assist",
        "/api/v1/live/sessions/{room_id}/assist/cancel",
        "/api/v1/live/sessions/{room_id}/assist/feedback",
    ]
    suggestion = schema["components"]["schemas"]["AssistSuggestion"]["properties"]
    assert suggestion["auto_send"]["const"] is False
    assert suggestion["delivery"]["const"] == "agent_only"
    feedback = schema["components"]["schemas"]["AssistFeedback"]["properties"]["action"]
    assert "send" not in str(feedback)
