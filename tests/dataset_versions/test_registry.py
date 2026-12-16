"""Real HTTP + PostgreSQL: reviewed calls -> snapshot -> registry -> revocation."""

import json
from datetime import UTC, datetime

import pytest
from pydantic import TypeAdapter
from sqlalchemy import text, update
from sqlalchemy.exc import DBAPIError
from sqlalchemy.orm import Session

from ml.datasets.snapshot import (
    SnapshotNotUsableError,
    SourceRecord,
    assert_usable,
    build,
    card,
)
from services.api.db.models import Call
from tests.active_learning.test_queue import permit, seeded
from tests.coaching.test_workflow import review

RECORDS = TypeAdapter(list[SourceRecord])


def export(api, role="admin"):
    return api[0].get("/api/v1/training-records", headers=api[1](role))


def records(api):
    body = export(api).json()
    assert body["truncated"] is False
    return RECORDS.validate_json(json.dumps(body["records"]))


@pytest.fixture
def reviewed(api):
    """Six approved reviews: four permitted, one without permission, one on legal hold."""
    calls = []
    for i in range(6):
        call_id, sha = (
            seeded(api, f"dataset{i}x", 0.9, language="fr" if i % 2 else "en"),
            f"{i}" * 64,
        )
        assert review(api, call_id, sha)
        if i != 4:
            assert permit(api, call_id, sha).status_code == 201
        calls.append(call_id)
    with Session(api[8]) as session, session.begin():
        session.execute(update(Call).where(Call.id == calls[5]).values(legal_hold=True))
    return calls


def test_reviewed_calls_become_a_version_and_a_revocation_removes_them(api, reviewed):
    client, token, admin = api[0], api[1], api[8]
    today = datetime.now(UTC).date()
    source = records(api)
    status = {r.sample_id: r.rights_status for r in source}
    assert [status[f"call:{c}"] for c in reviewed] == [*["approved"] * 4, "pending", "denied"]
    assert "dataset0x" not in export(api).text  # no transcript text leaves the platform

    first = build(source, name="calls", as_of=today, seed="s1")
    assert {i.record.sample_id for i in first.items} == {f"call:{c}" for c in reviewed[:4]}
    assert first.excluded["rights_not_approved"] == 2
    body = card(first).model_dump(mode="json")
    created = client.post("/api/v1/dataset-versions", headers=token("admin"), json=body)
    assert created.status_code == 201, created.text
    assert created.json()["permitted_percent"] == 66.7
    again = client.post("/api/v1/dataset-versions", headers=token("admin"), json=body)
    assert again.status_code == 409

    # Consent withdrawn: the frozen version can no longer be trained on, the next excludes it.
    train = [i.record.sample_id for i in first.items if i.split == "train"]
    victim = train[0].removeprefix("call:")
    sha = next(r.audio_sha256 for r in source if r.sample_id == train[0])
    assert permit(api, victim, sha, consent=False).json()["revoked"] is True
    with pytest.raises(SnapshotNotUsableError, match="revoked"):
        assert_usable(first, today=today, current=records(api))
    second = build(records(api), name="calls", as_of=today, seed="s1", parent=first)
    assert train[0] not in {i.record.sample_id for i in second.items}
    assert second.excluded["revoked"] == 1
    assert_usable(second, today=today, current=records(api))
    posted = client.post(
        "/api/v1/dataset-versions",
        headers=token("admin"),
        json=card(second).model_dump(mode="json"),
    )
    assert posted.status_code == 201, posted.text

    page = client.get("/api/v1/dataset-versions", headers=token("supervisor"))
    assert [i["status"] for i in page.json()["items"]] == ["current", "superseded"]
    assert all(c not in page.text for c in reviewed)  # aggregates only
    with Session(admin) as session, pytest.raises(DBAPIError, match="append-only"):
        session.execute(text("UPDATE dataset_versions SET name='rewritten'"))


def test_registry_refuses_wrong_roles_lineage_and_inconsistent_cards(api, reviewed):
    client, token = api[0], api[1]
    today = datetime.now(UTC).date()
    first = build(records(api), name="calls", as_of=today, seed="s1")
    body = card(first).model_dump(mode="json")
    post = lambda data, role="admin": client.post(  # noqa: E731
        "/api/v1/dataset-versions", headers=token(role), json=data
    )
    for role in ("agent", "supervisor"):
        assert export(api, role).status_code == 403
        assert post(body, role).status_code == 403
    assert client.get("/api/v1/dataset-versions", headers=token("agent")).status_code == 403
    assert post(body | {"included": 99}).status_code == 422
    assert post(body | {"leakage_count": 1}).status_code == 422
    assert post(body | {"sample_ids": ["private"]}).status_code == 422
    assert post(body | {"parent_sha256": "b" * 64}).status_code == 409
    expired = body | {"as_of": "2026-01-01", "valid_until": "2026-02-01"}
    assert post(expired).json()["status"] == "expired"
