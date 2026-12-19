"""Loopback-only synthetic STEP_23 preview, never a production identity provider."""

import asyncio
import json
import os
import time
from datetime import UTC, datetime, timedelta
from pathlib import Path
from uuid import UUID, uuid4

import jwt
import uvicorn
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric import rsa
from sqlalchemy import create_engine
from sqlalchemy.engine import make_url
from sqlalchemy.orm import Session

from ml.emotion.contracts import EmotionResult, EmotionSignal
from services.api.app import create_app
from services.api.db.models import DatasetVersion, ExternalIdentity, Job, ModelVersion, Tenant, User
from services.api.settings import ApiSettings
from services.knowledge.grounding import PolicyAnswer, PolicyEvidence
from services.streaming.contracts import LiveTranscriptSpan
from src.database.connection import get_engine
from src.graph.state import ActionItem, ComplianceFlag, TranscriptionSegment
from src.services.model_runs import ModelRun
from tests.api.test_api import fixture_report
from tests.conftest import make_wav_bytes
from tests.integration.test_postgresql_persistence import add_report


class ScriptedASR:
    """STEP_27 preview only: scripted recognition so assistance can be exercised in a real
    browser call without a local Whisper checkpoint. It is not speech recognition."""

    text = "My parcel delivery is late and the tracking has not moved."

    def transcribe(self, pcm: bytes) -> list[LiveTranscriptSpan]:
        return [LiveTranscriptSpan(start_seconds=0, end_seconds=1, text=self.text)]


def step27_live(port: int) -> dict[str, object]:
    """Synthetic policies + lexical test-double retrieval, scoped to the caller's tenant."""
    from services.knowledge.grounding import RankedPolicyService
    from services.streaming.settings import LiveSettings
    from src.agents.live_assist import LiveAssistGraph
    from tests.live_assist.fixtures import MemoryStore, chunks_for, documents

    def factory(identity):  # type: ignore[no-untyped-def]
        tenant = UUID(identity.tenant_id)
        memory = MemoryStore(list(chunks_for(documents(tenant)).values()))
        return LiveAssistGraph(
            RankedPolicyService(
                memory.retriever(tenant, "support", identity.role),
                tenant_id=tenant,
                department="support",
                role=identity.role,
            )
        )

    return {
        "live_settings": LiveSettings(
            enabled=True,
            origins=(f"http://127.0.0.1:{port}",),
            assist_enabled=True,
            assist_min_interval_seconds=4,
        ),
        "live_asr": ScriptedASR(),
        "live_assist": factory,
    }


def step28_live(port: int) -> dict[str, object]:
    """STEP_28 preview: real cached Whisper (path/device from env) plus STEP_27 assistance."""
    from services.streaming.asr import LocalWhisper

    live = step27_live(port)
    path = os.environ["PROJECT28_PREVIEW_ASR_PATH"]
    device = os.getenv("PROJECT28_PREVIEW_ASR_DEVICE", "cuda")
    asr = LocalWhisper(
        path, device=device, language=os.getenv("PROJECT28_PREVIEW_ASR_LANGUAGE") or None
    )
    for _ in range(3):  # warm-up: first CUDA decode compiles kernels
        asr.transcribe_words(bytes(64000))
    live["live_asr"] = asr
    return live


def step29_seed(session: Session, tenant: str, users: dict[str, str]) -> None:
    """Synthetic operations data for the STEP_29 analytics preview (21 days, 2 teams)."""
    from services.api.db.models import CallAnnotation, CallAnnotationEvent, User

    session.execute(User.__table__.update().where(User.id == users["agent"]).values(team="North"))
    session.execute(User.__table__.update().where(User.id == users["empty"]).values(team="South"))
    versions = [str(uuid4()), str(uuid4())]
    session.add_all(
        [
            ModelVersion(id=versions[0], tenant_id=tenant, family="analysis", version="v1"),
            ModelVersion(id=versions[1], tenant_id=tenant, family="analysis", version="v2"),
        ]
    )
    session.flush()
    today = datetime.now(UTC).replace(hour=9, minute=0, second=0, microsecond=0)
    labels = ["resolved", "resolved", "unresolved", "escalated"]
    languages = ["fr", "ar", "ary", "en", "fr"]
    for index in range(42):
        owner = users["agent"] if index % 3 else users["empty"]
        report = fixture_report()
        call = add_report(session, report, tenant, owner)
        call.processed_at = today - timedelta(days=index % 21, hours=index % 5)
        call.status = (
            "failed" if index % 13 == 0 else "flagged_for_review" if index % 7 == 0 else "completed"
        )
        call.qa_score = None if call.status == "failed" or index % 11 == 0 else 2.5 + index % 5 / 2
        call.resolution_status = None if call.status == "failed" else labels[index % 4]
        call.language = languages[index % 5]
        call.model_version_id = versions[0] if index % 21 > 6 else versions[1]
        session.flush()
        if call.status != "failed" and index % 3 == 0:
            approved = index % 2 == 0
            annotation = CallAnnotation(
                tenant_id=tenant,
                call_id=call.id,
                original={"duration_seconds": 60 + index * 7},
                original_digest="0" * 64,
                source_digest="1" * 64,
                source_attestation="synthetic preview fixture",
                group_keys=[f"preview-{index}"],
                partition="evaluation",
                consent_to_train=False,
                consent_evidence="",
                payload={
                    "segments": [],
                    "qa_override": None,
                    "resolution_outcome": labels[(index + 1) % 4],
                },
                state="approved" if approved else "submitted",
                author_id=users["supervisor"],
                submitter_id=users["supervisor"],
                approver_id=users["admin"] if approved else None,
            )
            session.add(annotation)
            session.flush()
            submitted = call.processed_at + timedelta(hours=1)
            events = [("submit", submitted)]
            if approved:
                events.append(("approve", submitted + timedelta(hours=1 + index % 9)))
            for revision, (action, when) in enumerate(events, 2):
                session.add(
                    CallAnnotationEvent(
                        tenant_id=tenant,
                        annotation_id=annotation.id,
                        actor_id=users["admin"],
                        action=action,
                        revision=revision,
                        payload={},
                        payload_digest=str(revision) * 64,
                        created_at=when,
                    )
                )


def step30_seed(
    session: Session, tenant: str, users: dict[str, str], *, actions: bool = False
) -> None:
    """Approved reviews with real review snapshots for the STEP_30/31 coaching previews.

    ``actions`` (STEP_31) gives every other call an agent action item, so the baseline
    single-call follow-up has a suggested step on some items and none on others.
    """
    from services.api.db.models import CallAnnotation, User
    from services.reviews.call_contracts import ReviewSnapshot
    from src.graph.state import ActionItem, QADimensionScore

    session.execute(
        User.__table__.update()
        .where(User.id.in_([users["agent"], users["empty"]]))
        .values(team="North")
    )
    plan = [("agent", 2, 5)] * 4 + [("agent", 4, 5), ("agent", 3, 3)] + [("empty", 2, 4)] * 2
    for index, (owner, clarity, professionalism) in enumerate(plan):
        report = fixture_report()
        if actions and index % 2 == 0:
            report.summary.action_items = [
                ActionItem(description="Email the customer the corrected invoice", owner="agent")
            ]
        report.qa_scores.communication_clarity = QADimensionScore(
            score=clarity, justification=f"Reviewer-checked closing summary note {index}."
        )
        report.qa_scores.professionalism = QADimensionScore(
            score=professionalism, justification=f"Opening and closing followed the guide {index}."
        )
        for dimension in ("empathy", "problem_resolution", "compliance"):
            setattr(
                report.qa_scores,
                dimension,
                QADimensionScore(score=3, justification="Neutral synthetic rubric note."),
            )
        call = add_report(session, report, tenant, users[owner])
        call.processed_at = datetime.now(UTC) - timedelta(days=1 + index)
        session.flush()
        snapshot = ReviewSnapshot(
            transcription=report.transcription,
            qa_scores=report.qa_scores,
            duration_seconds=report.intake.audio_properties.duration_seconds,
            model_runs=report.model_runs,
        ).model_dump(mode="json")
        session.add(
            CallAnnotation(
                tenant_id=tenant,
                call_id=call.id,
                original=snapshot,
                original_digest="0" * 64,
                source_digest="1" * 64,
                source_attestation="synthetic coaching preview fixture",
                group_keys=[f"coaching-{index}"],
                partition="train",
                consent_to_train=True,
                consent_evidence="Synthetic preview permission",
                payload={
                    "segments": [
                        {
                            "segment_index": i,
                            "text": segment.text,
                            "speaker_role": "Agent" if i % 2 == 0 else "Customer",
                            "uncertain": False,
                        }
                        for i, segment in enumerate(report.transcription.segments)
                    ],
                    "qa_override": None,
                    "resolution_outcome": "resolved" if index % 2 else "unresolved",
                },
                state="approved",
                revision=4,
                author_id=users["supervisor"],
                submitter_id=users["supervisor"],
                approver_id=users["admin"],
            )
        )


def step32_seed(session: Session, tenant: str, users: dict[str, str]) -> dict[str, str]:
    """Permitted, restricted and duplicated synthetic calls for the active-learning preview.

    Labelled context comes from the STEP_30 approved English reviews. Returns name -> call id.
    """
    import hashlib
    from random import Random

    from services.api.db.models import Call, EmotionPartitionKey, TrainingPermission

    step30_seed(session, tenant, users)
    session.execute(
        Call.__table__.update()
        .where(Call.tenant_id == tenant, Call.language.is_(None))
        .values(language="en")
    )
    # Distinct synthetic vocabulary per call, so transcripts are not near-identical templates.
    words = {
        "en": "invoice refund parcel router contract upgrade billing password delivery warranty "
        "roaming balance outage tariff appointment cancel transfer statement fibre handset",
        "fr": "facture remboursement colis livraison contrat abonnement paiement retard compte "
        "panne forfait rendez-vous resiliation garantie releve transfert box mobile tarif",
        "ar": "fatoura istirdad tard tawsil aqd ishtirak daf3 hisab inqita3 baqa maw3id ilgha "
        "daman kashf tahwil hatif jihaz shabaka raseed",
    }
    plan = [
        # name, language, confidence, minutes, owner, sha, permission, extra
        ("ar_low", "ar", 0.42, 4.0, "agent", "a1", "grant", None),
        ("fr_low", "fr", 0.55, 3.5, "empty", "a2", "grant", None),
        ("en_low", "en", 0.48, 5.0, "agent", "a3", "grant", None),
        ("en_low_copy", "en", 0.50, 5.0, "empty", "a3", "grant", None),  # same recording
        ("en_mid", "en", 0.78, 3.0, "agent", "a4", "grant", None),
        ("fr_mid", "fr", 0.83, 2.5, "agent", "a5", "grant", None),
        ("en_high", "en", 0.95, 2.0, "empty", "a6", "grant", None),
        ("ar_mid", "ar", 0.74, 6.0, "agent", "a7", "grant", None),
        ("no_permit", "en", 0.30, 3.0, "agent", "b1", None, None),
        ("revoked", "fr", 0.35, 3.0, "agent", "b2", "revoke", None),
        ("on_hold", "ar", 0.30, 3.0, "empty", "b3", "grant", "hold"),
        ("eval_bound", "en", 0.30, 3.0, "agent", "b4", "grant", "evaluation"),
    ]
    named: dict[str, str] = {}
    for index, (name, language, confidence, minutes, owner, sha, permission, extra) in enumerate(
        plan
    ):
        report = fixture_report()
        seconds = minutes * 60
        segments = 6
        report.intake.audio_properties.duration_seconds = seconds
        report.transcription.segments = [
            TranscriptionSegment(
                text=" ".join(
                    Random(f"{name}-{i}").sample(words[language].split(), 7) + [f"{name}{i}"]
                ),
                start_time=i * seconds / segments,
                end_time=(i + 1) * seconds / segments,
                speaker="Agent" if i % 2 == 0 else "Customer",
                # Alternate around the call's level so some segments fall below 0.6.
                confidence=max(0.05, min(0.99, confidence + (0.08 if i % 2 else -0.08))),
                low_confidence=confidence < 0.6,
            )
            for i in range(segments)
        ]
        call = add_report(session, report, tenant, users[owner])
        call.language = language
        call.processed_at = datetime.now(UTC) - timedelta(hours=2 + index)
        call.legal_hold = extra == "hold"
        session.flush()
        named[name] = call.id
        audio = sha * 32
        if extra == "evaluation":
            session.add(
                EmotionPartitionKey(
                    tenant_id=tenant,
                    key_digest=hashlib.sha256(f"audio:{audio}".encode()).hexdigest(),
                    partition="evaluation",
                )
            )
        grants = {"grant": [True], "revoke": [True, False]}.get(permission or "", [])
        for order, consent in enumerate(grants):
            session.add(
                TrainingPermission(
                    tenant_id=tenant,
                    call_id=call.id,
                    consent_to_train=consent,
                    audio_sha256=audio,
                    evidence="Synthetic preview consent record",
                    recorded_by=users["admin"],
                    created_at=datetime.now(UTC) - timedelta(minutes=10 - order),
                )
            )
    session.flush()
    return named


def step33_seed(session: Session, tenant: str, users: dict[str, str]) -> None:
    """The committed cards of the synthetic DVC pipeline, plus one whose rights have expired."""
    from ml.datasets.snapshot import Card

    cards = [
        Card.model_validate_json(Path(f"docs/data/cards/synthetic-{v}.json").read_bytes())
        for v in ("v1", "v2")
    ]
    old = {
        "name": "synthetic-expired",
        "dataset_sha256": "e" * 64,
        "as_of": "2026-01-01",
        "valid_until": "2026-02-01",
    }
    cards.insert(0, Card.model_validate(cards[0].model_dump(mode="json") | old))
    for order, card in enumerate(cards):
        session.add(
            DatasetVersion(
                tenant_id=tenant,
                name=card.name,
                dataset_sha256=card.dataset_sha256,
                parent_sha256=card.parent_sha256,
                card_json=card.model_dump_json(),
                registered_by=users["admin"],
                created_at=datetime.now(UTC) - timedelta(minutes=10 - order),
            )
        )
    session.flush()


def step34_seed(session: Session, tenant: str, users: dict[str, str]) -> None:
    """The recorded result of the real STEP_34 training run, exactly as measured."""
    from ml.datasets.snapshot import Card
    from ml.training.summary import TrainingSummary
    from services.api.training.service import record_run

    card = Card.model_validate_json(Path("docs/data/cards/cv22-fr-v1.json").read_bytes())
    session.add(
        DatasetVersion(
            tenant_id=tenant,
            name=card.name,
            dataset_sha256=card.dataset_sha256,
            parent_sha256=None,
            card_json=card.model_dump_json(),
            registered_by=users["admin"],
        )
    )
    session.flush()
    path = Path("docs/implementation/evidence/step34-20261216/training-summary.json")
    summary = TrainingSummary.model_validate_json(path.read_bytes())
    record_run(session, tenant, users["admin"], summary)


def step35_seed(session: Session, tenant: str, users: dict[str, str]) -> None:
    """The real run with its real, verified MLflow registry entry."""
    from ml.registry.entry import RegistryEntry
    from services.api.training.service import record_entry

    step34_seed(session, tenant, users)
    path = Path("docs/implementation/evidence/step35-20261217/registry-entry.json")
    record_entry(session, tenant, RegistryEntry.model_validate_json(path.read_bytes()))


def step36_seed(session: Session, tenant: str, users: dict[str, str], *, demo: bool = True) -> None:
    """The real run and its measured serving check, the current model as champion, and one
    synthetic candidate that passes every criterion, to walk the whole path in the browser."""
    import tempfile

    from ml.registry.entry import RegistryEntry
    from ml.registry.gates import ServingCheck
    from ml.training.summary import TrainingSummary, summarize
    from services.api.model_deploy.service import install_champion, record_serving
    from services.api.training.service import record_entry, record_run
    from tests.mlops.receipts import SHA, write
    from tests.mlops.test_gates import complete, entry, serving

    step35_seed(session, tenant, users)
    real = json.loads(Path("docs/implementation/evidence/step36-20261217/serving.json").read_text())
    record_serving(session, tenant, ServingCheck.model_validate(real["check"]))
    install_champion(
        session, tenant, users["admin"], family="asr", version="darija-small-current",
        sha256=real["check"]["baseline"]["model_sha256"],
        reason="Model in use before STEP_36, recorded so it can be restored.",
    )  # fmt: skip
    if not demo:  # STEP_37 shows real runs only
        return
    with tempfile.TemporaryDirectory() as folder:
        run, evaluation, _ = write(Path(folder), name="synthetic-demo", words=2000)
        demo: TrainingSummary = complete(summarize(run, evaluation))
    from ml.datasets.snapshot import Card

    # A labelled copy of the real card, so the list shows what this synthetic version is.
    real_card = Card.model_validate_json(Path("docs/data/cards/cv22-fr-v1.json").read_bytes())
    demo_card = Card.model_validate(
        real_card.model_dump(mode="json")
        | {"name": "synthetic-demo", "dataset_sha256": SHA["dataset"]}
    )
    session.add(
        DatasetVersion(
            tenant_id=tenant, name=demo_card.name, dataset_sha256=demo_card.dataset_sha256,
            parent_sha256=None, card_json=demo_card.model_dump_json(), registered_by=users["admin"],
        )
    )  # fmt: skip
    session.flush()
    record_run(session, tenant, users["supervisor"], demo)
    record_entry(session, tenant, RegistryEntry.model_validate(entry(demo).model_dump()))
    record_serving(session, tenant, serving(demo))


def step39_import_measured_spans(tenant: str) -> None:
    """Load the spans of the real GPU pipeline run (STEP_39 evidence) into this workspace.

    They are measurements of the actual analysis graph, recorded by
    ``scripts/observability_measure.py``; only the workspace tag is added so the
    tenant-scoped dashboard can show them. Their original timestamps are kept.
    """
    from services.observability.tracing import STORE, SpanRecord

    source = Path("docs/implementation/evidence/step39-20261218/pipeline-measure.spans.jsonl")
    STORE.retention_seconds = 7 * 86400  # preview only: keep the evidence run visible
    for line in source.read_text(encoding="utf-8").splitlines():
        row = json.loads(line)
        row["attributes"] = {**row["attributes"], "tenant_id": tenant}
        STORE.add(SpanRecord(**row))


def main() -> None:
    step = os.getenv("PROJECT28_PREVIEW_STEP", "23")
    port = int(os.getenv("PROJECT28_PREVIEW_PORT", "8784"))
    if step not in {
        "23",
        "24",
        "25",
        "26",
        "27",
        "28",
        "29",
        "30",
        "31",
        "32",
        "33",
        "34",
        "35",
        "36",
        "37",
        "38",
        "39",
        "40",
        "42",
        "44",
    } or port not in {
        8784,
        8786,
        8788,
        8790,
        8792,
        8794,
        8796,
        8798,
        8800,
        8802,
        8804,
        8806,
        8807,
        8808,
        8809,
        8810,
        8811,
        8812,
        8813,
        8814,
    }:
        raise ValueError("Unsupported isolated preview")
    admin_url = Path(os.environ["PROJECT28_TEST_ADMIN_URL_FILE"]).read_text().strip()
    runtime_url = Path(os.environ["PROJECT28_TEST_APP_URL_FILE"]).read_text().strip()
    owner, app_url = make_url(admin_url), make_url(runtime_url)
    # In the STEP_29 Linux test runner the host's loopback database is reached through
    # Docker's host alias; that alias is accepted only in that container mode.
    loopback = {"127.0.0.1"}
    if os.getenv("PROJECT28_PREVIEW_HOST") == "0.0.0.0":
        loopback.add("host.docker.internal")
    if (
        not owner.database
        or "test" not in owner.database
        or owner.database != app_url.database
        or owner.host not in loopback
        or app_url.host not in loopback
    ):
        raise RuntimeError("Preview requires matching, explicitly isolated loopback test databases")
    admin = create_engine(owner, hide_parameters=True)
    runtime = get_engine(runtime_url)
    tenant = str(uuid4())
    users = {role: str(uuid4()) for role in ["admin", "supervisor", "agent", "empty"]}
    issuer, audience = "https://workspace-fixture.example.test", "step23"
    key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    public = (
        key.public_key()
        .public_bytes(serialization.Encoding.PEM, serialization.PublicFormat.SubjectPublicKeyInfo)
        .decode()
    )
    ids = []
    source = Path(f".local/step{step}-synthetic.wav")
    source.write_bytes(make_wav_bytes(4))
    job_id = str(uuid4())
    with Session(admin) as session, session.begin():
        session.add(Tenant(id=tenant, name="STEP23 synthetic validation"))
        session.flush()
        for role, user_id in users.items():
            session.add(
                User(
                    id=user_id,
                    tenant_id=tenant,
                    display_name="Synthetic validation account",
                    role="agent" if role == "empty" else role,
                    enabled=True,
                )
            )
        session.flush()
        for role, user_id in users.items():
            session.add(
                ExternalIdentity(tenant_id=tenant, user_id=user_id, issuer=issuer, subject=role)
            )
        session.add(
            ModelVersion(
                id=str(uuid4()),
                tenant_id=tenant,
                family="synthetic-validation",
                version="fixture-not-trained",
                status="candidate",
            )
        )
        for index, language in enumerate(["ary", "fr", "ar"]):
            report = fixture_report()
            ids.append(str(report.call_id))
            report.processed_at = datetime.now(UTC) - timedelta(days=index)
            report.intake.audio_properties.duration_seconds = 4
            report.transcription.segments = [
                TranscriptionSegment(
                    text="Synthetic opening for playback verification.",
                    start_time=0,
                    end_time=1,
                    speaker="Agent",
                    confidence=0.9,
                    low_confidence=False,
                ),
                TranscriptionSegment(
                    text="Synthetic evidence requiring review.",
                    start_time=1.25,
                    end_time=2.5,
                    speaker="Customer",
                    confidence=0.5,
                    low_confidence=True,
                ),
            ]
            report.transcription.full_text = " ".join(s.text for s in report.transcription.segments)
            report.summary.call_purpose = (
                "Synthetic call analysis fixture — not an operational result"
            )
            report.summary.key_discussion_points = [
                "Fictional support scenario",
                "Playback and citation validation",
            ]
            report.summary.action_items = [
                ActionItem(description="Review this synthetic evidence", owner="agent")
            ]
            report.qa_scores.compliance_flags = [
                ComplianceFlag(
                    violation="Synthetic review flag",
                    severity="medium",
                    transcript_reference=report.transcription.segments[1].text,
                )
            ]
            report.qa_scores.policy_evidence = PolicyAnswer(
                status="supported",
                answer="Synthetic policy example.",
                sources=[
                    PolicyEvidence(
                        source_id="synthetic-policy-v1",
                        passage="Synthetic policy example.",
                        effective_date=datetime.now(UTC) - timedelta(days=1),
                    )
                ],
            )
            report.acoustic_emotion = EmotionResult(
                status="completed",
                signals=[
                    EmotionSignal(
                        start=1.25,
                        end=2.5,
                        label="Unknown",
                        reason="Synthetic uncertain observation",
                        model_id="synthetic-fixture",
                    )
                ],
            )
            report.model_runs = [
                ModelRun(
                    provider="synthetic",
                    model_id="fixture-no-inference",
                    model_version="fixture-only",
                    prompt_revision="fixture-v1",
                    schema_name="Fixture",
                    attempt=1,
                    retries=0,
                    latency_ms=0,
                    structured_output="valid",
                )
            ]
            report.status = "flagged_for_review" if index == 0 else "completed"
            call = add_report(session, report, tenant, users["agent"])
            call.language = language
        session.add(Job(id=job_id, tenant_id=tenant, call_id=ids[0], status="queued", attempts=0))
        if step == "29":
            step29_seed(session, tenant, users)
        if step == "30":
            step30_seed(session, tenant, users)
        if step == "31":
            step30_seed(session, tenant, users, actions=True)
        named: dict[str, str] = {}
        if step == "32":
            named = step32_seed(session, tenant, users)
        if step == "33":
            step33_seed(session, tenant, users)
        if step == "34":
            step34_seed(session, tenant, users)
        if step == "35":
            step35_seed(session, tenant, users)
        if step in {"36", "37", "44"}:  # 44: real runs only, for the STEP_44 demo
            step36_seed(session, tenant, users, demo=step == "36")
    if step == "39":
        step39_import_measured_spans(tenant)
    now = int(time.time())
    tokens = {
        role: jwt.encode(
            dict(iss=issuer, aud=audience, sub=role, tenant_id=tenant, iat=now, exp=now + 3600),
            key,
            algorithm="RS256",
        )
        for role in users
    }
    if step == "40":
        # STEP_40: a correctly signed token that has already expired, to test the UI.
        tokens["expired"] = jwt.encode(
            dict(iss=issuer, aud=audience, sub="admin", tenant_id=tenant, iat=now - 7200,
                 exp=now - 3600),
            key,
            algorithm="RS256",
        )  # fmt: skip
    Path(f".local/step{step}-ui-context.json").write_text(
        json.dumps(
            dict(
                tokens=tokens,
                call_ids=ids,
                job_id=job_id,
                source=str(source),
                tenant=tenant,
                named=named,
            )
        ),
        encoding="utf-8",
    )
    live: dict[str, object] = {}
    if step == "27":
        live = step27_live(port)
    if step in {"28", "44"}:  # 44: the STEP_44 demo, real Whisper on the GPU
        live = step28_live(port)
    app = create_app(
        ApiSettings(issuer=issuer, audience=audience, public_key=public, synthetic_data=True),
        runtime,
        **live,  # type: ignore[arg-type]
    )
    if os.name == "nt" and step in {"25", "26", "27", "28"}:
        # Avoid Windows Proactor shutdown callbacks when a browser drops a socket.
        asyncio.set_event_loop_policy(asyncio.WindowsSelectorEventLoopPolicy())
    # Inside the STEP_29 Linux test runner the server must bind the container interface; the
    # container port is published to 127.0.0.1 on the host only.
    host = os.getenv("PROJECT28_PREVIEW_HOST", "127.0.0.1")
    if host not in {"127.0.0.1", "0.0.0.0"}:
        raise ValueError("Preview binds loopback, or all interfaces inside a container only")
    uvicorn.run(app, host=host, port=port, log_level="warning", ws_max_size=65536, ws_max_queue=8)


if __name__ == "__main__":
    main()
