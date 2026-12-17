"""Record a training run (owner command) and list runs (read-only API).

The web application's database role cannot write ``training_runs`` or ``model_versions``, so a
run can only be recorded by whoever operates the database, never through the browser.
"""

from __future__ import annotations

from datetime import datetime
from typing import Literal
from uuid import UUID

from fastapi import HTTPException
from sqlalchemy import select
from sqlalchemy.orm import Session

from ml.registry.entry import Provenance, RegistryEntry, provenance
from ml.training.summary import TrainingSummary
from services.api.auth import Principal
from services.api.db.models import DatasetVersion, ModelVersion, TrainingRun
from services.reviews.contracts import Strict


class TrainingRunView(Strict):
    id: UUID
    family: str
    version: str
    status: Literal["completed"]
    summary: TrainingSummary
    registry: RegistryEntry | None
    recorded_at: datetime


class TrainingRunPage(Strict):
    items: list[TrainingRunView]
    provenance: Provenance  # of the runs on this page
    limit: int
    offset: int


def record_run(session: Session, tenant: str, user: str, summary: TrainingSummary) -> str:
    """Owner connection only. Every run must point at a registered dataset version."""
    dataset = session.scalar(
        select(DatasetVersion.id).where(
            DatasetVersion.tenant_id == tenant,
            DatasetVersion.dataset_sha256 == summary.dataset_sha256,
        )
    )
    if dataset is None:
        raise ValueError("register the dataset version first")
    model = ModelVersion(
        tenant_id=tenant,
        family="asr",
        version=f"{summary.name}-{summary.model_sha256[:12]}",
        checksum_sha256=summary.model_sha256,
        status="candidate",
        metrics={},
    )
    session.add(model)
    session.flush()
    run = TrainingRun(
        tenant_id=tenant,
        model_version_id=model.id,
        requested_by_user_id=user,
        dataset_version=f"{summary.dataset_name}:{summary.dataset_sha256}",
        status="completed",
        metrics=summary.model_dump(mode="json"),
    )
    session.add(run)
    session.flush()
    return run.id


def record_entry(session: Session, tenant: str, entry: RegistryEntry) -> str:
    """Owner connection only. Link a recorded run to its verified MLflow version, once."""
    row = session.execute(
        select(ModelVersion, TrainingRun)
        .join(TrainingRun, TrainingRun.model_version_id == ModelVersion.id)
        .where(
            ModelVersion.tenant_id == tenant,
            TrainingRun.tenant_id == tenant,
            ModelVersion.checksum_sha256 == entry.model_sha256,
        )
        .with_for_update(of=ModelVersion)
    ).first()
    if row is None:
        raise ValueError("no recorded training run has these weights")
    model, run = row
    if TrainingSummary.model_validate(run.metrics).dataset_sha256 != entry.dataset_sha256:
        raise ValueError("the registry entry names another dataset version")
    if model.artifact_uri is not None:
        raise ValueError("this model is already linked to a registry version")
    model.artifact_uri = entry.uri
    model.metrics = {**model.metrics, "registry": entry.model_dump(mode="json")}
    session.flush()
    return str(model.id)


def _entry(model: ModelVersion) -> RegistryEntry | None:
    stored = model.metrics.get("registry")
    return RegistryEntry.model_validate(stored) if stored else None


def training_runs(
    session: Session, identity: Principal, limit: int, offset: int
) -> TrainingRunPage:
    if identity.role not in {"supervisor", "admin"}:
        raise HTTPException(403)
    rows = session.execute(
        select(TrainingRun, ModelVersion)
        .join(
            ModelVersion,
            (ModelVersion.id == TrainingRun.model_version_id)
            & (ModelVersion.tenant_id == TrainingRun.tenant_id),
        )
        .where(TrainingRun.tenant_id == identity.tenant_id, TrainingRun.status == "completed")
        .order_by(TrainingRun.created_at.desc(), TrainingRun.id)
        .limit(limit)
        .offset(offset)
    ).all()
    items = [
        TrainingRunView(
            id=UUID(run.id),
            family=model.family,
            version=model.version,
            status="completed",
            summary=TrainingSummary.model_validate(run.metrics),
            registry=_entry(model),
            recorded_at=run.created_at,
        )
        for run, model in rows
    ]
    return TrainingRunPage(
        items=items,
        provenance=provenance([item.registry for item in items]),
        limit=limit,
        offset=offset,
    )
