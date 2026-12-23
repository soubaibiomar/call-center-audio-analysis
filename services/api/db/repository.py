"""Transaction-bound normalized persistence; callers must establish tenant identity."""

from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta
from typing import Protocol

from sqlalchemy import case, delete, func, select, text
from sqlalchemy.orm import Session

from services.api.db.contracts import TenantMetrics
from services.api.db.models import AnalysisJob, Base, Call, Segment, Tenant
from services.api.db.settings import LEGACY_TENANT_ID, LEGACY_USER_ID
from src.graph.state import CallReport


class ObjectDeleter(Protocol):
    def delete(self, tenant: str, job: str) -> bool: ...


@dataclass
class ErasureResult:
    deleted_call_ids: list[str] = field(default_factory=list)
    deleted_object_keys: list[str] = field(default_factory=list)
    failed_objects: list[str] = field(default_factory=list)
    scrubbed_eval_items: int = 0


def store_report(
    session: Session,
    report: CallReport,
    tenant_id: str = LEGACY_TENANT_ID,
    owner_user_id: str = LEGACY_USER_ID,
) -> Call:
    """Add normalized rows to the same transaction as the compatibility record."""
    tenant = session.get(Tenant, tenant_id)
    if tenant is None:
        raise ValueError("Tenant has not been provisioned")
    timestamp = report.processed_at
    if timestamp.tzinfo is None:
        timestamp = timestamp.replace(tzinfo=UTC)
    call = Call(
        id=str(report.call_id),
        tenant_id=tenant_id,
        owner_user_id=owner_user_id,
        legacy_call_id=str(report.call_id),
        status=report.status,
        audio_filename=report.intake.audio_path.replace("\\", "/").rsplit("/", 1)[-1],
        language=report.language,
        qa_score=report.qa_scores.overall_score,
        resolution_status=report.summary.resolution_status.value,
        processed_at=timestamp,
        expires_at=timestamp + timedelta(days=tenant.retention_days),
    )
    session.add(call)
    session.flush()
    session.add_all(
        [
            Segment(
                tenant_id=tenant_id,
                call_id=call.id,
                position=index,
                start_seconds=segment.start_time,
                end_seconds=segment.end_time,
                speaker=segment.speaker,
                text=segment.text,
                confidence=segment.confidence,
            )
            for index, segment in enumerate(report.transcription.segments)
        ]
    )
    return call


def scoped_calls(
    session: Session,
    tenant_id: str,
    *,
    owner_user_id: str | None = None,
    status: str | None = None,
    limit: int = 200,
) -> list[Call]:
    if not 1 <= limit <= 1000:
        raise ValueError("limit must be between1 and1000")
    query = select(Call).where(Call.tenant_id == tenant_id)
    if owner_user_id:
        query = query.where(Call.owner_user_id == owner_user_id)
    if status:
        query = query.where(Call.status == status)
    return list(session.scalars(query.order_by(Call.processed_at.desc(), Call.id).limit(limit)))


def _scrub_eval(session: Session, tenant_id: str, call_id: str) -> int:
    count = session.scalar(
        text("SELECT scrub_call_from_coaching_eval(:tenant, :call_id)"),
        {"tenant": tenant_id, "call_id": call_id},
    )
    return int(count or 0)


def erase_call(
    session: Session,
    tenant_id: str,
    call: Call,
    *,
    storage: ObjectDeleter | None = None,
) -> ErasureResult:
    """Erase one call's DB records, scrub coaching-eval evidence, and delete S3 audio.

    Object deletion errors are surfaced explicitly in ``failed_objects`` rather than
    silently ignored, and callers must keep or report failed keys for retry.
    """
    result = ErasureResult()
    job_ids = list(
        session.scalars(
            select(AnalysisJob.id).where(
                AnalysisJob.tenant_id == tenant_id,
                AnalysisJob.call_id == call.id,
            )
        )
    )
    result.scrubbed_eval_items += _scrub_eval(session, tenant_id, call.id)
    if storage is not None:
        for job_id in job_ids:
            obj_ref = f"tenants/{tenant_id}/jobs/{job_id}/audio"
            try:
                if storage.delete(tenant_id, job_id):
                    result.deleted_object_keys.append(obj_ref)
            except Exception:
                result.failed_objects.append(obj_ref)
    records = Base.metadata.tables["call_records"]
    session.execute(
        delete(records).where(
            records.c.tenant_id == tenant_id,
            records.c.call_id == call.legacy_call_id,
        )
    )
    result.deleted_call_ids.append(call.id)
    return result


def expire_calls(
    session: Session,
    tenant_id: str,
    *,
    before: datetime,
    apply: bool = False,
    storage: ObjectDeleter | None = None,
) -> list[str]:
    """Explicit retention action; dry-run by default; never delete held calls/audit."""
    return expire_calls_detailed(
        session, tenant_id, before=before, apply=apply, storage=storage
    ).deleted_call_ids


def expire_calls_detailed(
    session: Session,
    tenant_id: str,
    *,
    before: datetime,
    apply: bool = False,
    storage: ObjectDeleter | None = None,
) -> ErasureResult:
    """Retention erasure returning DB, scrubbed eval, deleted object and failure counts."""
    if before.tzinfo is None:
        raise ValueError("Retention cutoff must include a timezone")
    calls = list(
        session.scalars(
            select(Call).where(
                Call.tenant_id == tenant_id,
                Call.expires_at < before,
                Call.legal_hold.is_(False),
            )
        )
    )
    summary = ErasureResult()
    if not apply:
        summary.deleted_call_ids = [c.legacy_call_id for c in calls]
        return summary
    for call in calls:
        item = erase_call(session, tenant_id, call, storage=storage)
        summary.deleted_call_ids.append(call.legacy_call_id)
        summary.deleted_object_keys.extend(item.deleted_object_keys)
        summary.failed_objects.extend(item.failed_objects)
        summary.scrubbed_eval_items += item.scrubbed_eval_items
    return summary


def expire_cache(
    session: Session, tenant_id: str, *, before: datetime, apply: bool = False
) -> list[int]:
    """Purge ephemeral raw cache separately; legal-hold call records remain intact."""
    if before.tzinfo is None:
        raise ValueError("Retention cutoff must include a timezone")
    table = Base.metadata.tables["transcription_cache"]
    cutoff = before.astimezone(UTC).replace(tzinfo=None)
    ids = list(
        session.scalars(
            select(table.c.id).where(table.c.tenant_id == tenant_id, table.c.created_at < cutoff)
        )
    )
    if apply and ids:
        session.execute(delete(table).where(table.c.tenant_id == tenant_id, table.c.id.in_(ids)))
    return ids


def tenant_metrics(session: Session, tenant_id: str) -> TenantMetrics:
    row = session.execute(
        select(
            func.count(Call.id),
            func.sum(case((Call.status == "completed", 1), else_=0)),
            func.sum(case((Call.status == "failed", 1), else_=0)),
            func.sum(case((Call.status == "flagged_for_review", 1), else_=0)),
            func.avg(Call.qa_score),
        ).where(Call.tenant_id == tenant_id)
    ).one()
    return TenantMetrics(
        total_calls=row[0],
        completed=row[1] or 0,
        failed=row[2] or 0,
        flagged_for_review=row[3] or 0,
        average_qa_score=float(row[4]) if row[4] is not None else None,
    )
