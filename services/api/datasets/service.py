"""Register dataset cards and export training candidates with their current permissions.

Only an administrator exports records or registers a version. Supervisors read the registry.
Nothing here returns transcript text, audio, people or sample identifiers to the browser: the
export is for the offline snapshot builder and holds hashes and opaque references.
"""

from __future__ import annotations

import hashlib
import re
from datetime import UTC, datetime, timedelta
from typing import Literal
from uuid import UUID

from fastapi import HTTPException
from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from ml.datasets.snapshot import Card, SourceRecord
from services.api.auth import Principal
from services.api.datasets.contracts import (
    DatasetVersionPage,
    DatasetVersionView,
    TrainingRecords,
)
from services.api.db.models import Call, CallAnnotation, DatasetVersion
from services.api.review_queue.service import latest_permissions
from services.reviews.call_contracts import CorrectionPayload
from services.reviews.call_service import eligible

RECORD_LIMIT = 5000
LANGUAGE = re.compile(r"[A-Za-z]{2,3}(?:-[A-Za-z0-9]{2,8})*")


def training_records(session: Session, identity: Principal) -> TrainingRecords:
    if identity.role != "admin":
        raise HTTPException(403)
    rows = session.execute(
        select(CallAnnotation, Call)
        .join(
            Call, (Call.id == CallAnnotation.call_id) & (Call.tenant_id == CallAnnotation.tenant_id)
        )
        .where(CallAnnotation.tenant_id == identity.tenant_id, Call.expires_at > func.now())
        .order_by(CallAnnotation.id)
        .limit(RECORD_LIMIT + 1)
    ).all()
    permissions = latest_permissions(
        session, identity.tenant_id, [row.call_id for row, _ in rows[:RECORD_LIMIT]]
    )
    records = []
    for row, call in rows[:RECORD_LIMIT]:
        permission, ever_granted = permissions.get(row.call_id, (None, False))
        status: Literal["approved", "pending", "denied", "revoked"]
        if permission is None:
            status = "pending"
        elif not permission.consent_to_train:
            status = "revoked" if ever_granted else "denied"
        elif call.legal_hold or permission.audio_sha256 != row.source_digest:
            status = "denied"  # on hold, or the permission covers a different recording
        else:
            status = "approved"
        payload = CorrectionPayload.model_validate(row.payload)
        text = "\n".join(segment.text for segment in payload.segments)
        keys = set(row.group_keys)
        if permission is not None and permission.conversation_digest:
            keys.add(permission.conversation_digest)
        records.append(
            SourceRecord(
                sample_id=f"call:{row.call_id}",
                origin="platform",
                source_id="platform-reviews",
                source_version=f"r{row.revision}",
                audio_sha256=row.source_digest,
                transcript_sha256=hashlib.sha256(text.encode()).hexdigest(),
                group_keys=tuple(sorted(keys)),
                language=call.language if LANGUAGE.fullmatch(call.language or "") else "und",
                duration_seconds=float(row.original["duration_seconds"]),
                label_status="human_verified" if eligible(row) else "unreviewed",
                label_evidence_ref=f"review:{row.id}" if eligible(row) else None,
                rights_status=status,
                rights_basis="consent",
                rights_evidence_ref=f"permission:{permission.id}" if permission else "none",
                # The platform's evaluation partition never becomes training data.
                train=row.partition == "train" and row.consent_to_train,
                evaluate=True,  # held-out validation is part of the same training purpose
                reviewed_on=(permission.created_at if permission else row.created_at)
                .astimezone(UTC)
                .date(),
                # The last full day on which the call is still retained.
                retention_until=(call.expires_at.astimezone(UTC) - timedelta(days=1)).date(),
            )
        )
    return TrainingRecords(records=records, truncated=len(rows) > RECORD_LIMIT)


def _view(row: DatasetVersion, superseded: set[str]) -> DatasetVersionView:
    card = Card.model_validate_json(row.card_json)
    status: Literal["current", "superseded", "expired"] = "current"
    if card.valid_until < datetime.now(UTC).date():
        status = "expired"
    elif card.dataset_sha256 in superseded:
        status = "superseded"
    return DatasetVersionView(
        id=UUID(row.id),
        card=card,
        permitted_percent=round(100 * card.included / card.candidates, 1),
        status=status,
        registered_at=row.created_at,
    )


def register(session: Session, identity: Principal, card: Card) -> DatasetVersionView:
    if identity.role != "admin":
        raise HTTPException(403)
    if card.leakage_count or card.as_of > datetime.now(UTC).date() + timedelta(days=1):
        raise HTTPException(422)
    known = session.scalar(
        select(DatasetVersion.id).where(
            DatasetVersion.tenant_id == identity.tenant_id,
            DatasetVersion.name == card.name,
            DatasetVersion.dataset_sha256 == card.parent_sha256,
        )
    )
    if card.parent_sha256 and known is None:
        raise HTTPException(409)  # lineage must be registered in order
    row = DatasetVersion(
        tenant_id=identity.tenant_id,
        name=card.name,
        dataset_sha256=card.dataset_sha256,
        parent_sha256=card.parent_sha256,
        card_json=card.model_dump_json(),
        registered_by=identity.user_id,
    )
    session.add(row)
    try:
        session.flush()
    except IntegrityError as exc:
        raise HTTPException(409) from exc
    return _view(row, set())


def versions(session: Session, identity: Principal, limit: int, offset: int) -> DatasetVersionPage:
    if identity.role not in {"supervisor", "admin"}:
        raise HTTPException(403)
    own = DatasetVersion.tenant_id == identity.tenant_id
    parents = select(DatasetVersion.parent_sha256).where(own)
    superseded = {sha for sha in session.scalars(parents) if sha}
    rows = session.scalars(
        select(DatasetVersion)
        .where(own)
        .order_by(DatasetVersion.created_at.desc(), DatasetVersion.id)
        .limit(limit)
        .offset(offset)
    )
    return DatasetVersionPage(
        items=[_view(row, superseded) for row in rows], limit=limit, offset=offset
    )
