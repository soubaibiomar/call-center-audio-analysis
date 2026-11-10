"""HTTP/WS execution of finalize, revision updates and explicit decoder recovery."""

from dataclasses import replace

import pytest

from services.streaming.asr import LocalWhisper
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


def test_local_silero_failure_pauses_analysis_without_ending_call(live, tmp_path, monkeypatch):
    (tmp_path / "model.bin").touch()
    broker = live[2]
    broker.asr = LocalWhisper(str(tmp_path))
    broker.settings = replace(broker.settings, silero_vad=True)

    def fail(_pcm):
        raise RuntimeError("private detector failure")

    monkeypatch.setattr(LocalWhisper, "speech_frames", staticmethod(fail))
    room = create(live)
    akey, bkey = issue(live, room), issue(live, room, "peer")
    url = f"/api/v1/live/socket/{room['id']}"
    with (
        live[0].websocket_connect(url, headers={"Origin": ORIGIN}) as a,
        live[0].websocket_connect(url, headers={"Origin": ORIGIN}) as b,
    ):
        a.send_json({"ticket": akey})
        receive_session(a)
        b.send_json({"ticket": bkey})
        receive_session(b)
        revision = authorize(live, room, a, b)["consent_revision"]
        response = upload(live, room, revision)
        assert response.status_code == 503
        assert "private detector failure" not in response.text
        owned = broker.rooms[room["id"]]
        assert not broker.allowed(owned) and broker.work.empty()
        assert all(
            not p.buffer and p.media_state == "connected" for p in owned.participants.values()
        )


def test_explicit_finalize_is_scoped_versioned_and_idempotent(live, monkeypatch):
    monkeypatch.setattr(
        live[3],
        "transcribe",
        lambda pcm: [
            LiveTranscriptSpan(
                start_seconds=0,
                end_seconds=1,
                text="00 00 00, appelez +212 6 00 00 00 00 ou +33 6 00.",
            )
        ],
    )
    room = create(live)
    url = f"/api/v1/live/sessions/{room['id']}"
    assert (
        live[0]
        .post(url + "/finalize", headers=headers(live), json={"consent_revision": 0})
        .status_code
        == 403
    )
    akey, bkey = issue(live, room), issue(live, room, "peer")
    with (
        live[0].websocket_connect(
            f"/api/v1/live/socket/{room['id']}", headers={"Origin": ORIGIN}
        ) as a,
        live[0].websocket_connect(
            f"/api/v1/live/socket/{room['id']}", headers={"Origin": ORIGIN}
        ) as b,
    ):
        a.send_json({"ticket": akey})
        receive_session(a)
        b.send_json({"ticket": bkey})
        receive_session(b)
        state = authorize(live, room, a, b)
        rev = state["consent_revision"]
        for seq in range(2):
            assert upload(live, room, rev, seq).status_code == 200
        expected = "[REDACTED_PHONE], appelez [REDACTED_PHONE] ou [REDACTED_PHONE]."
        for _ in range(24):
            event = a.receive_json()
            if event["type"] == "transcript":
                break
        assert event["transcript"]["state"] == "provisional"
        assert event["transcript"]["text"] == expected
        response = live[0].post(
            url + "/finalize", headers=headers(live), json={"consent_revision": rev - 1}
        )
        assert response.status_code == 409
        response = live[0].post(
            url + "/finalize", headers=headers(live), json={"consent_revision": rev}
        )
        assert response.json() == {"scheduled_windows": 1}
        assert live[0].post(
            url + "/finalize", headers=headers(live), json={"consent_revision": rev}
        ).json() == {"scheduled_windows": 0}
        for _ in range(24):
            event = a.receive_json()
            if (
                event["type"] == "transcript"
                and event.get("transcript", {}).get("state") == "final"
            ):
                break
        assert event["transcript"]["reason"] == "manual"
        assert event["transcript"]["timing"] == "interpolated"
        assert event["transcript"]["text"] == expected
        assert [segment["text"] for segment in event["segments"]] == [expected]


@pytest.mark.parametrize("permanent", [False, True])
def test_decoder_failure_retries_once_then_recovers_or_revokes(live, monkeypatch, permanent):
    original = live[3].transcribe
    attempts = []

    def failing(pcm):
        attempts.append(len(pcm))
        if len(attempts) == 1 or permanent:
            raise RuntimeError("private inference diagnostic")
        return original(pcm)

    monkeypatch.setattr(live[3], "transcribe", failing)
    room = create(live)
    akey, bkey = issue(live, room), issue(live, room, "peer")
    with (
        live[0].websocket_connect(
            f"/api/v1/live/socket/{room['id']}", headers={"Origin": ORIGIN}
        ) as a,
        live[0].websocket_connect(
            f"/api/v1/live/socket/{room['id']}", headers={"Origin": ORIGIN}
        ) as b,
    ):
        a.send_json({"ticket": akey})
        receive_session(a)
        b.send_json({"ticket": bkey})
        receive_session(b)
        state = authorize(live, room, a, b)
        rev = state["consent_revision"]
        for seq in range(2):
            assert upload(live, room, rev, seq).status_code == 200
        events = []
        for _ in range(24):
            event = a.receive_json()
            events.append(event)
            if permanent and event.get("code") == "analysis_failed":
                break
            if (
                not permanent
                and event.get("transcript")
                and event["transcript"]["state"] == "provisional"
            ):
                break
        assert len(attempts) == 2
        assert any(e.get("code") == "analysis_retrying" for e in events)
        assert any(e.get("transcript") and e["transcript"]["state"] == "failed" for e in events)
        assert "private inference diagnostic" not in str(events)
        if permanent:
            assert upload(live, room, rev, 2).status_code == 403
            assert not live[2].allowed(live[2].rooms[room["id"]])
        else:
            assert events[-1]["transcript"]["revision"] == 2
