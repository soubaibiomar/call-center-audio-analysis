"""Decide, record and undo. Every change is one or two append-only rows in one transaction."""

from __future__ import annotations

import re
from collections import defaultdict
from dataclasses import dataclass
from uuid import UUID

from fastapi import HTTPException
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from ml.registry.entry import RegistryEntry
from ml.registry.gates import GateReport, ServingCheck, evaluate, load_policy
from ml.training.summary import TrainingSummary
from services.api.auth import Principal
from services.api.db.models import ModelDecision, ModelVersion, TrainingRun
from services.api.model_deploy.contracts import (
    ALLOWED_FROM,
    Action,
    Blocked,
    DecisionRequest,
    DecisionView,
    DeploymentPage,
    DeploymentView,
    RecordedAction,
    ServingPlan,
    State,
)
from src.security.pii_redactor import redact_pii


@dataclass
class Record:
    """A version with everything needed to decide about it."""

    model: ModelVersion
    run: TrainingRun | None
    decisions: list[ModelDecision]

    @property
    def state(self) -> State:
        return self.decisions[-1].to_state if self.decisions else "candidate"  # type: ignore[return-value]

    @property
    def percent(self) -> int | None:
        return self.decisions[-1].percent if self.decisions else None

    @property
    def gates(self) -> GateReport | None:
        for decision in reversed(self.decisions):
            if decision.gate_report:
                return GateReport.model_validate_json(decision.gate_report)
        return None


def _records(session: Session, tenant: str, family: str | None = None) -> list[Record]:
    query = (
        select(ModelVersion, TrainingRun)
        .outerjoin(
            TrainingRun,
            (TrainingRun.model_version_id == ModelVersion.id)
            & (TrainingRun.tenant_id == ModelVersion.tenant_id)
            & (TrainingRun.status == "completed"),
        )
        # A version without a hash cannot be verified, so nobody can decide about it.
        .where(ModelVersion.tenant_id == tenant, ModelVersion.checksum_sha256.is_not(None))
        .order_by(ModelVersion.created_at.desc(), ModelVersion.id)
        .limit(200)
    )
    if family:
        query = query.where(ModelVersion.family == family)
    rows = session.execute(query).all()
    history: dict[str, list[ModelDecision]] = defaultdict(list)
    for decision in session.scalars(
        select(ModelDecision)
        .where(
            ModelDecision.tenant_id == tenant,
            ModelDecision.model_version_id.in_([model.id for model, _ in rows]),
        )
        .order_by(ModelDecision.sequence)
    ):
        history[decision.model_version_id].append(decision)
    return [Record(model, run, history[model.id]) for model, run in rows]


def _lock(session: Session, tenant: str, family: str) -> None:
    """Two decisions about one family never interleave, so there is never a second champion."""
    session.execute(
        select(func.pg_advisory_xact_lock(func.hashtextextended(f"model:{tenant}:{family}", 0)))
    )


def _blocked(record: Record, action: Action, records: list[Record], user: str) -> str | None:
    """Why this person cannot take this action now, in plain words. None when they can."""
    if record.state not in ALLOWED_FROM[action]:
        return f"Not possible while the model is {record.state}."
    if action == "evaluate" and record.run is None:
        return "There is no training run to evaluate."
    if action == "approve":
        report = record.gates
        if report is None or not report.passed:
            return "Some criteria failed or were not measured."
        if record.run is not None and record.run.requested_by_user_id == user:
            return "The person who requested the training cannot approve it."
    family = [r for r in records if r.model.family == record.model.family]
    if action in {"shadow", "canary"}:
        if not any(r.state == "deployed" for r in family):
            return "There is no deployed model to fall back to."
        if any(r.state in {"shadow", "canary"} and r is not record for r in family):
            return "Another model is already being tried on calls."
    if action == "rollback" and _previous(record, family) is None:
        return "There is no earlier model to restore."
    return None


def _previous(champion: Record, family: list[Record]) -> Record | None:
    """The model this champion replaced, if it has not been used or rejected since."""
    replaced = next(
        (d.related_version_id for d in reversed(champion.decisions) if d.action == "deploy"), None
    )
    return next(
        (r for r in family if r.model.id == replaced and r.state == "retired"),
        None,
    )


def _append(
    session: Session,
    record: Record,
    *,
    action: RecordedAction,
    to: State,
    actor: str,
    reason: str,
    percent: int | None = None,
    related: str | None = None,
    report: GateReport | None = None,
) -> None:
    decision = ModelDecision(
        tenant_id=record.model.tenant_id,
        model_version_id=record.model.id,
        sequence=len(record.decisions) + 1,
        action=action,
        from_state=record.state,
        to_state=to,
        checksum_sha256=record.model.checksum_sha256,
        reason=reason,
        percent=percent,
        related_version_id=related,
        gate_report=report.model_dump_json() if report else None,
        actor_user_id=actor,
    )
    session.add(decision)
    session.flush()
    record.decisions.append(decision)


def _view(record: Record, records: list[Record], identity: Principal) -> DeploymentView:
    allowed: list[Action] = []
    blocked: list[Blocked] = []
    for action in ALLOWED_FROM:
        reason = _blocked(record, action, records, identity.user_id)
        if reason is None and identity.role == "admin":
            allowed.append(action)
        elif record.state in ALLOWED_FROM[action]:
            blocked.append(
                Blocked(action=action, reason=reason or "Only an administrator can decide.")
            )
    return DeploymentView(
        id=UUID(record.model.id),
        family=record.model.family,
        version=record.model.version,
        checksum_sha256=record.model.checksum_sha256 or "",
        state=record.state,
        percent=record.percent,
        gates=record.gates,
        allowed=allowed,
        blocked=blocked,
        history=[
            DecisionView(
                action=d.action,  # type: ignore[arg-type]
                from_state=d.from_state,  # type: ignore[arg-type]
                to_state=d.to_state,  # type: ignore[arg-type]
                reason=d.reason,
                percent=d.percent,
                actor_user_id=UUID(d.actor_user_id),
                checksum_sha256=d.checksum_sha256,
                created_at=d.created_at,
            )
            for d in record.decisions
        ],
    )


def deployments(session: Session, identity: Principal) -> DeploymentPage:
    if identity.role not in {"supervisor", "admin"}:
        raise HTTPException(403)
    records = _records(session, identity.tenant_id)
    return DeploymentPage(items=[_view(r, records, identity) for r in records])


def decide(
    session: Session, identity: Principal, model_id: UUID, request: DecisionRequest
) -> DeploymentView:
    if identity.role != "admin":
        raise HTTPException(403)
    family = session.scalar(
        select(ModelVersion.family).where(
            ModelVersion.tenant_id == identity.tenant_id, ModelVersion.id == str(model_id)
        )
    )
    if family is None:
        raise HTTPException(404)
    _lock(session, identity.tenant_id, family)
    records = _records(session, identity.tenant_id, family)
    record = next((r for r in records if r.model.id == str(model_id)), None)
    if record is None:
        raise HTTPException(404)
    if record.model.checksum_sha256 != request.expected_sha256:
        raise HTTPException(409)
    if _blocked(record, request.action, records, identity.user_id):
        raise HTTPException(409)

    actor, reason = identity.user_id, redact_pii(request.reason.strip()).redacted_text[:500]

    def add(target: Record, action: RecordedAction, to: State, **extra: object) -> None:
        _append(session, target, action=action, to=to, actor=actor, reason=reason, **extra)  # type: ignore[arg-type]

    match request.action:
        case "evaluate":
            add(record, "evaluate", "evaluated", report=_report(record))
        case "approve":
            add(record, "approve", "approved")
        case "reject":
            add(record, "reject", "rejected")
        case "shadow":
            add(record, "shadow", "shadow")
        case "canary":
            add(record, "canary", "canary", percent=request.percent)
        case "deploy":
            champion = next((r for r in records if r.state == "deployed"), None)
            if champion:
                add(champion, "replace", "retired", related=record.model.id)
            add(record, "deploy", "deployed", related=champion.model.id if champion else None)
        case "rollback":
            previous = _previous(record, records)
            assert previous is not None  # checked by _blocked
            add(record, "rollback", "rejected", related=previous.model.id)
            add(previous, "restore", "deployed", related=record.model.id)
    return _view(record, records, identity)


def _report(record: Record) -> GateReport:
    assert record.run is not None  # checked by _blocked
    stored = record.model.metrics
    entry = stored.get("registry")
    serving = stored.get("serving")
    return evaluate(
        TrainingSummary.model_validate(record.run.metrics),
        RegistryEntry.model_validate(entry) if entry else None,
        ServingCheck.model_validate(serving) if serving else None,
        load_policy(),
    )


def _runtime(record: Record) -> str | None:
    value = record.model.metrics.get("runtime")
    sha = value.get("model_bin_sha256") if isinstance(value, dict) else None
    return sha if isinstance(sha, str) else None


def serving_plan(session: Session, tenant: str, family: str) -> ServingPlan:
    """Read by workers. A rejected, retired or merely approved model is never returned."""
    plan = ServingPlan(family=family)
    records = _records(session, tenant, family)
    for record in records:
        if record.state == "deployed":
            plan.champion_id = UUID(record.model.id)
            plan.champion_sha256 = record.model.checksum_sha256
            plan.champion_version = record.model.version
            plan.champion_runtime_sha256 = _runtime(record)
            baseline = _previous(record, records)
            if baseline:
                plan.baseline_id = UUID(baseline.model.id)
                plan.baseline_version = baseline.model.version
                plan.baseline_runtime_sha256 = _runtime(baseline)
        elif record.state in {"shadow", "canary"}:
            plan.challenger_id = UUID(record.model.id)
            plan.challenger_sha256 = record.model.checksum_sha256
            plan.challenger_version = record.model.version
            plan.challenger_runtime_sha256 = _runtime(record)
            plan.mode = "shadow" if record.state == "shadow" else "canary"
            plan.percent = record.percent or 0
    return plan


def record_serving(session: Session, tenant: str, check: ServingCheck) -> str:
    """Owner connection only. Attach a measured serving check to the candidate it measured."""
    model = session.scalar(
        select(ModelVersion)
        .where(
            ModelVersion.tenant_id == tenant,
            ModelVersion.checksum_sha256 == check.candidate.model_sha256,
        )
        .with_for_update()
    )
    if model is None:
        raise ValueError("no registered model has these weights")
    model.metrics = {**model.metrics, "serving": check.model_dump(mode="json")}
    session.flush()
    return str(model.id)


def record_runtime(session: Session, tenant: str, model_sha256: str, runtime_sha256: str) -> str:
    """Owner connection only. Tie the converted ``model.bin`` to the version it was made from.

    Written once: replacing it later would swap the served weights behind an existing approval.
    """
    if not re.fullmatch(r"[a-f0-9]{64}", runtime_sha256):
        raise ValueError("the runtime hash must be a SHA-256 in lower-case hex")
    model = session.scalar(
        select(ModelVersion)
        .where(ModelVersion.tenant_id == tenant, ModelVersion.checksum_sha256 == model_sha256)
        .with_for_update()
    )
    if model is None:
        raise ValueError("no registered model has these weights")
    known = model.metrics.get("runtime")
    if known and known.get("model_bin_sha256") != runtime_sha256:
        raise ValueError("this version already has another converted file; register a new version")
    model.metrics = {**model.metrics, "runtime": {"model_bin_sha256": runtime_sha256}}
    session.flush()
    return str(model.id)


def install_champion(
    session: Session, tenant: str, user: str, *, family: str, version: str, sha256: str, reason: str
) -> str:
    """Owner connection only. Record the model already in use, so there is a way back to it."""
    _lock(session, tenant, family)
    if any(r.state == "deployed" for r in _records(session, tenant, family)):
        raise ValueError("this family already has a deployed model")
    model = ModelVersion(
        tenant_id=tenant,
        family=family,
        version=version,
        checksum_sha256=sha256,
        status="candidate",
        metrics={},
    )
    session.add(model)
    session.flush()
    record = Record(model, None, [])
    _append(session, record, action="install", to="deployed", actor=user, reason=reason)
    return str(model.id)
