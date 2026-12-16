"""Build the active-learning queue from stored calls and record training permissions.

Candidates are unexpired, not yet enrolled calls with stored ASR segments. Each one gets
restrictions from:

* its latest training permission (none, or revoked);
* a legal hold;
* the evaluation partition binding of its audio or conversation key (STEP_24 key convention).

Restricted calls never reach scoring.
"""

from __future__ import annotations

import hashlib
from collections import defaultdict
from datetime import UTC, datetime
from uuid import UUID

from fastapi import HTTPException
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from ml.active_learning.selection import (
    Candidate,
    LabelledContext,
    Restriction,
    SegmentSignal,
    SelectionConfig,
)
from ml.active_learning.selection import (
    select as select_queue,
)
from services.api.auth import Principal
from services.api.db.models import (
    Call,
    CallAnnotation,
    EmotionPartitionKey,
    Segment,
    TrainingPermission,
)
from services.api.review_queue.contracts import (
    ActiveLearningQueue,
    PermissionRequest,
    PermissionView,
    PriorityItem,
    QueueSettingsView,
)
from src.security.injection_detector import detect_injection
from src.security.pii_redactor import redact_pii

OPERATORS = {"supervisor", "admin"}
POOL_LIMIT = 2000  # most recent calls considered per request
CONTEXT_TEXTS = 500  # most recent approved transcripts used for novelty
CAVEATS = [
    "Priorities rank calls for human review; low confidence is not a label and not a "
    "verdict on the call.",
    "Only calls with a current administrator-recorded training permission are ranked; "
    "restricted calls are counted, never shown.",
    "Review time per call is an assumption (minutes of review per audio minute), not a "
    "measurement.",
    "Owner and language caps limit concentration; caller, department, speaker and emotion "
    "data are not inputs.",
]


def _digest(value: str) -> str:
    return hashlib.sha256(value.encode()).hexdigest()


def record_permission(
    session: Session, identity: Principal, data: PermissionRequest
) -> PermissionView:
    if identity.role != "admin":
        raise HTTPException(403)
    call = session.scalar(
        select(Call).where(
            Call.tenant_id == identity.tenant_id,
            Call.id == str(data.call_id),
            Call.expires_at > func.now(),
        )
    )
    if call is None:
        raise HTTPException(404)
    if detect_injection(data.evidence).injection_detected:
        raise HTTPException(422)
    previous = session.scalar(
        select(TrainingPermission.consent_to_train)
        .where(
            TrainingPermission.tenant_id == identity.tenant_id,
            TrainingPermission.call_id == call.id,
        )
        .order_by(TrainingPermission.created_at.desc(), TrainingPermission.id.desc())
        .limit(1)
    )
    row = TrainingPermission(
        tenant_id=identity.tenant_id,
        call_id=call.id,
        consent_to_train=data.consent_to_train,
        audio_sha256=data.audio_sha256,
        # Same convention as review enrollment: sha256("conversation:<key>").
        conversation_digest=(
            _digest(f"conversation:{data.conversation_key}") if data.conversation_key else None
        ),
        evidence=redact_pii(data.evidence).redacted_text[:300],
        recorded_by=identity.user_id,
        created_at=datetime.now(UTC),
    )
    session.add(row)
    session.flush()
    return PermissionView(
        id=UUID(row.id),
        call_id=UUID(call.id),
        consent_to_train=row.consent_to_train,
        revoked=bool(previous) and not row.consent_to_train,
        created_at=row.created_at,
    )


def _latest_permissions(
    session: Session, tenant: str, call_ids: list[str]
) -> dict[str, tuple[TrainingPermission, bool]]:
    """Latest permission per call, plus whether any earlier row had granted it."""
    rows = session.scalars(
        select(TrainingPermission)
        .where(TrainingPermission.tenant_id == tenant, TrainingPermission.call_id.in_(call_ids))
        .order_by(TrainingPermission.created_at, TrainingPermission.id)
    ).all()
    latest: dict[str, tuple[TrainingPermission, bool]] = {}
    for row in rows:
        _, granted = latest.get(row.call_id, (row, False))
        latest[row.call_id] = (row, granted or row.consent_to_train)
    return latest


def _labelled_context(session: Session, tenant: str) -> tuple[LabelledContext, set[str]]:
    rows = session.execute(
        select(CallAnnotation.call_id, CallAnnotation.state, CallAnnotation.partition,
               CallAnnotation.consent_to_train, CallAnnotation.original, CallAnnotation.payload,
               Call.language)
        .join(Call, (Call.tenant_id == CallAnnotation.tenant_id)
              & (Call.id == CallAnnotation.call_id))
        .where(CallAnnotation.tenant_id == tenant)
        .order_by(CallAnnotation.updated_at.desc())
    ).all()  # fmt: skip
    annotated = {row.call_id for row in rows}
    minutes: dict[str, float] = defaultdict(float)
    texts: list[str] = []
    for row in rows:
        if row.state != "approved" or row.partition != "train" or not row.consent_to_train:
            continue
        language = (row.language or "unknown").lower()
        minutes[language] += float(row.original.get("duration_seconds", 0.0)) / 60.0
        if len(texts) < CONTEXT_TEXTS:
            texts.append(" ".join(s.get("text", "") for s in row.payload.get("segments", [])))
    return LabelledContext(minutes_by_language=dict(minutes), texts=tuple(texts)), annotated


def queue(
    session: Session, identity: Principal, budget_hours: float, limit: int
) -> ActiveLearningQueue:
    if identity.role not in OPERATORS:
        raise HTTPException(403)
    tenant = identity.tenant_id
    context, annotated = _labelled_context(session, tenant)
    calls = session.scalars(
        select(Call)
        .where(Call.tenant_id == tenant, Call.expires_at > func.now())
        .order_by(Call.processed_at.desc(), Call.id)
        .limit(POOL_LIMIT)
    ).all()
    pool = [c for c in calls if c.id not in annotated]
    ids = [c.id for c in pool]
    segments: dict[str, list[Segment]] = defaultdict(list)
    for segment in session.scalars(
        select(Segment)
        .where(Segment.tenant_id == tenant, Segment.call_id.in_(ids))
        .order_by(Segment.call_id, Segment.position)
    ):
        segments[segment.call_id].append(segment)
    permissions = _latest_permissions(session, tenant, ids)
    keys = {
        key
        for row, _ in permissions.values()
        for key in (_digest(f"audio:{row.audio_sha256}"), row.conversation_digest)
        if key
    }
    evaluation = set(
        session.scalars(
            select(EmotionPartitionKey.key_digest).where(
                EmotionPartitionKey.tenant_id == tenant,
                EmotionPartitionKey.partition == "evaluation",
                EmotionPartitionKey.key_digest.in_(keys),
            )
        )
    )
    candidates: list[Candidate] = []
    calls_by_id = {c.id: c for c in pool}
    for call in pool:
        timed = [s for s in segments[call.id] if s.end_seconds > s.start_seconds]
        if not timed:
            continue  # no stored ASR segments: nothing to prioritise on
        restrictions: list[Restriction] = []
        group_keys: tuple[str, ...] = ()
        permission = permissions.get(call.id)
        if permission is None:
            restrictions.append("no_training_permission")
        else:
            row, ever_granted = permission
            if not row.consent_to_train:
                restrictions.append(
                    "permission_revoked" if ever_granted else "no_training_permission"
                )
            audio_key = _digest(f"audio:{row.audio_sha256}")
            group_keys = tuple(k for k in (audio_key, row.conversation_digest) if k)
            if any(k in evaluation for k in group_keys):
                restrictions.append("evaluation_partition")
        if call.legal_hold:
            restrictions.append("legal_hold")
        candidates.append(
            Candidate(
                sample_id=call.id,
                group_keys=group_keys,
                owner_key=_digest(f"owner:{call.owner_user_id}")[:16],
                language=call.language,
                duration_seconds=max(s.end_seconds for s in timed),
                segments=tuple(
                    SegmentSignal(confidence=s.confidence, seconds=s.end_seconds - s.start_seconds)
                    for s in timed
                ),
                primary_text=" ".join(s.text for s in timed),
                secondary_text=None,  # no second ASR hypothesis is stored for uploaded calls
                restrictions=tuple(restrictions),
            )
        )
    config = SelectionConfig(budget_hours=budget_hours, max_items=limit)
    result = select_queue(candidates, context, config)
    disagreement = any(c.secondary_text is not None for c in candidates)
    caveats = list(CAVEATS)
    if not disagreement:
        caveats.append(
            "ASR disagreement is not available: no second ASR hypothesis is stored, so its "
            "weight is redistributed."
        )
    by_id = {c.sample_id: c for c in candidates}
    return ActiveLearningQueue(
        items=[
            PriorityItem(
                rank=item.rank,
                call_id=UUID(item.sample_id),
                processed_at=calls_by_id[item.sample_id].processed_at,
                language=item.language,
                duration_seconds=round(by_id[item.sample_id].duration_seconds, 1),
                review_minutes=item.review_minutes,
                score=item.score,
                signals=dict(item.signals),
                chips=list(item.chips),
                reasons=list(item.reasons),
                uncertain=item.uncertain,
                low_confidence_share=item.low_confidence_share,
            )
            for item in result.items
        ],
        pool=result.pool,
        eligible=result.eligible,
        already_labelled=len(calls) - len(pool),
        excluded=dict(result.excluded),
        duplicates_skipped=result.duplicates_skipped,
        near_duplicates_skipped=result.near_duplicates_skipped,
        over_budget_skipped=result.over_budget_skipped,
        budget_minutes=result.budget_minutes,
        used_minutes=result.used_minutes,
        caps_relaxed=result.caps_relaxed,
        disagreement_available=disagreement,
        labelled_minutes_by_language={
            k: round(v, 1) for k, v in sorted(context.minutes_by_language.items())
        },
        settings=QueueSettingsView(
            weights=dict(config.weights),
            method=config.method,
            review_minutes_per_audio_minute=config.review_minutes_per_audio_minute,
            low_confidence=config.low_confidence,
            near_duplicate=config.near_duplicate,
            max_owner_share=config.max_owner_share,
            max_language_share=config.max_language_share,
            language_target_minutes=config.language_target_minutes,
            config_digest=result.config_digest,
        ),
        caveats=caveats,
    )
