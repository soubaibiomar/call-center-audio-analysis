"""Learning status per model family, computed from the records the platform keeps (STEP_37)."""

from __future__ import annotations

from collections import Counter

from fastapi import HTTPException
from pydantic import BaseModel, ConfigDict
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from ml.families import CONTRACTS, Family, FamilyStatus, LabelCounts, assess
from services.api.auth import Principal
from services.api.db.models import CallAnnotation, EmotionItem, ModelVersion, TrainingRun
from services.api.model_deploy.service import serving_plan
from services.reviews.call_service import eligible

EMOTIONS = {"neutral", "happy", "angry", "sad"}


class FamilyPage(BaseModel):
    model_config = ConfigDict(extra="forbid")

    families: list[FamilyStatus]


def _call_labels(session: Session) -> dict[Family, Counter[str]]:
    """Labels inside approved call reviews: text (ASR), speaker roles, QA overrides."""
    counts: dict[Family, Counter[str]] = {f: Counter() for f in ("asr", "diarization", "qa")}
    for row in session.scalars(select(CallAnnotation).where(CallAnnotation.state == "approved")):
        trainable = row.partition == "train" and row.consent_to_train
        where = "evaluation" if row.partition == "evaluation" else "train"
        if where == "evaluation":
            counts["asr"]["evaluation"] += 1
        else:
            counts["asr"]["train" if eligible(row) else "unusable"] += 1
        for segment in row.payload.get("segments", []):
            sure = segment["speaker_role"] != "Unknown" and not segment["uncertain"]
            if where == "evaluation" and sure:
                counts["diarization"]["evaluation"] += 1
            else:
                counts["diarization"]["train" if trainable and sure else "unusable"] += 1
        if row.payload.get("qa_override") is not None:
            if where == "evaluation":
                counts["qa"]["evaluation"] += 1
            else:
                counts["qa"]["train" if trainable else "unusable"] += 1
    return counts


def _emotion_labels(session: Session) -> Counter[str]:
    counts: Counter[str] = Counter()
    rows = session.execute(
        select(EmotionItem.partition, EmotionItem.consent_to_train, EmotionItem.adjudicated_label)
        .where(EmotionItem.adjudicated_label.is_not(None))
    )  # fmt: skip
    for partition, consent, label in rows:
        if label not in EMOTIONS:
            counts["unusable"] += 1
        elif partition == "evaluation":
            counts["evaluation"] += 1
        else:
            counts["train" if consent else "unusable"] += 1
    return counts


def _runs(session: Session) -> Counter[str]:
    rows = session.execute(
        select(ModelVersion.family, func.count())
        .join(
            TrainingRun,
            (TrainingRun.model_version_id == ModelVersion.id)
            & (TrainingRun.tenant_id == ModelVersion.tenant_id),
        )
        .where(TrainingRun.status == "completed")
        .group_by(ModelVersion.family)
    )
    return Counter({family: count for family, count in rows})


def families(session: Session, identity: Principal) -> FamilyPage:
    if identity.role not in {"supervisor", "admin"}:
        raise HTTPException(403)
    labels: dict[Family, Counter[str]] = {
        **_call_labels(session),
        "emotion": _emotion_labels(session),
    }
    runs = _runs(session)
    page = []
    for family, contract in CONTRACTS.items():
        plan = serving_plan(session, identity.tenant_id, family)
        in_use = (
            session.scalar(
                select(ModelVersion.version).where(ModelVersion.id == str(plan.champion_id))
            )
            if plan.champion_id
            else None
        )
        count = labels[family]
        page.append(
            assess(
                contract,
                LabelCounts(
                    train=count["train"], evaluation=count["evaluation"], unusable=count["unusable"]
                ),
                runs[family],
                in_use,
            )
        )
    return FamilyPage(families=page)
