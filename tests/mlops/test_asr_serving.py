"""Ledger decisions change the speech model that is really used, in batch and in live calls."""

import hashlib
from types import SimpleNamespace
from uuid import uuid4

import pytest

from ml.asr.incremental import Word
from ml.registry.serving import in_canary
from services.api.db.models import AnalysisJob
from services.api.model_deploy.contracts import ServingPlan
from services.api.schemas import JobStatus
from services.observability.tracing import STORE
from services.serving.asr import AsrServing, CallSelection, resolve_asr_slot
from services.streaming.asr import GovernedWhisper, LocalWhisper
from services.workers.jobs import view
from src.agents.transcription import run_transcription
from src.services.asr_selection import AsrSlot, asr_selection
from tests.conftest import make_intake_result, make_wav_bytes

TENANT = "11111111-1111-4111-8111-111111111111"
CANARY = next(k for k in map(str, range(100)) if in_canary(k, 50))
OTHER = next(k for k in map(str, range(100)) if not in_canary(k, 50))


class Engine:
    """Speaks its own name; a model called "broken" loads but cannot decode real audio."""

    def __init__(self, directory):
        self.name = directory.name

    def transcribe(self, audio, **options):
        if self.name == "broken" and isinstance(audio, str):
            raise RuntimeError("decoder failure")
        segment = SimpleNamespace(
            text=self.name, start=0.0, end=1.0, avg_logprob=-0.1, no_speech_prob=0.0
        )
        return iter([segment]), None


def model(root, name):
    (root / name).mkdir(parents=True)
    (root / name / "model.bin").write_bytes(name.encode())
    return hashlib.sha256(name.encode()).hexdigest()


def plan(root, champion="champion", challenger=None, baseline=None, percent=50):
    facts = {}
    for role, name in (("champion", champion), ("challenger", challenger), ("baseline", baseline)):
        if name:
            path = root / name / "model.bin"
            sha = hashlib.sha256(name.encode()).hexdigest() if path.exists() else "0" * 64
            facts |= {f"{role}_id": uuid4(), f"{role}_version": name}
            facts |= {f"{role}_runtime_sha256": sha}
    mode = {"mode": "canary", "percent": percent} if challenger else {}
    return ServingPlan(family="asr", **facts, **mode)


@pytest.fixture
def root(tmp_path):
    for name in ("champion", "candidate", "baseline", "broken"):
        model(tmp_path / "models", name)
    return tmp_path / "models"


@pytest.fixture
def loads():
    return []


@pytest.fixture
def serving(root, loads):
    def load(directory):
        loads.append(directory.name)
        return Engine(directory)

    return AsrServing(root, load, lambda engine: True)


def resolve(serving, plan, key=OTHER, **extra):
    return resolve_asr_slot(serving, plan, tenant=TENANT, routing_key=key, **extra)


def test_the_approved_model_serves_with_its_provenance(serving, root, loads):
    ledger = plan(root)
    slot = resolve(serving, ledger)
    assert (slot.engine.name, slot.stage, slot.reason) == ("champion", "primary", "approved")
    assert slot.model_version_id == str(ledger.champion_id) and slot.version == "champion"
    assert resolve(serving, ledger).engine is slot.engine and loads == ["champion"]


def test_an_empty_or_unreadable_ledger_keeps_the_configured_model(serving):
    empty = resolve(serving, ServingPlan(family="asr"), fallback_model="default")
    assert (empty.engine, empty.stage, empty.reason) == ("default", "fallback", "no_approved_model")
    assert empty.model_version_id is None
    assert resolve(serving, None).reason == "plan_unavailable"


def test_the_canary_split_is_deterministic_and_close_to_its_percentage(serving, root):
    ledger = plan(root, challenger="candidate", percent=20)
    keys = [str(uuid4()) for _ in range(2000)]
    first = [resolve(serving, ledger, key).stage for key in keys]
    assert first == [resolve(serving, ledger, key).stage for key in keys]
    restarted = AsrServing(root, Engine, lambda engine: True)
    assert first == [resolve(restarted, ledger, key).stage for key in keys]
    assert 0.15 < first.count("canary") / len(keys) < 0.25
    assert set(first) == {"canary", "primary"}


def test_a_shadow_model_never_answers(serving, root, loads):
    ledger = plan(root, challenger="candidate").model_copy(update={"mode": "shadow"})
    assert resolve(serving, ledger, CANARY).engine.name == "champion" and loads == ["champion"]


def test_rollback_restores_the_previous_model(serving, root):
    assert resolve(serving, plan(root, "candidate", baseline="champion")).engine.name == "candidate"
    restored = resolve(serving, plan(root, "champion"))
    assert (restored.engine.name, restored.stage) == ("champion", "primary")


@pytest.mark.parametrize("damage", ["corrupt", "missing", "unrecorded", "unhealthy"])
def test_a_bad_champion_falls_back_to_the_last_approved_model(root, damage, caplog):
    serving = AsrServing(
        root, Engine, lambda e: not (damage == "unhealthy" and e.name == "candidate")
    )
    ledger = plan(root, "candidate", baseline="baseline")
    weights = root / "candidate/model.bin"
    if damage == "corrupt":
        weights.write_bytes(b"changed after approval")
    elif damage == "missing":
        weights.unlink()
    elif damage == "unrecorded":
        ledger = ledger.model_copy(update={"champion_runtime_sha256": None})
    slot = resolve(serving, ledger)
    assert (slot.engine.name, slot.stage) == ("baseline", "fallback")
    assert slot.model_version_id == str(ledger.baseline_id)
    expected = {"unrecorded": "runtime_not_recorded", "unhealthy": "artifact_rejected"}
    assert slot.reason == expected.get(damage, "artifact_unavailable")
    assert str(ledger.champion_id) in caplog.text and str(root) not in caplog.text


def test_a_file_changed_between_lookup_and_load_is_refused(serving, root, loads, monkeypatch):
    ledger = plan(root)
    find = serving._find

    def swap(wanted):
        directory = find(wanted)
        (directory / "model.bin").write_bytes(b"swapped")
        return directory

    monkeypatch.setattr(serving, "_find", swap)
    slot = resolve(serving, ledger)
    assert (slot.stage, slot.reason, slot.model_version_id) == (
        "fallback",
        "artifact_rejected",
        None,
    )
    assert loads == []


def test_at_most_two_models_stay_loaded(serving, root, loads):
    for name in ("champion", "candidate", "baseline", "champion"):
        resolve(serving, plan(root, name))
        assert len(serving._engines) <= 2
    assert loads == ["champion", "candidate", "baseline", "champion"]


def transcribe(selection, path):
    intake = make_intake_result()
    intake.audio_path = str(path)
    with asr_selection(selection):
        return run_transcription(intake, model_size="must-not-load")


def test_a_canary_that_fails_mid_call_is_decoded_again_then_stopped(serving, root, tmp_path):
    ledger = plan(root, challenger="broken")
    audio = tmp_path / "call.wav"
    audio.write_bytes(make_wav_bytes(0.1))
    for expected in ["canary_failed"] * 3 + ["canary_stopped"]:
        call = CallSelection(serving, ledger, tenant=TENANT, routing_key=CANARY)
        assert transcribe(call, audio).full_text == "champion"
        assert (call.current.stage, call.current.reason) == ("fallback", expected)
        assert call.current.model_version_id == str(ledger.champion_id)
    # A new decision starts from zero, and another workspace was never affected.
    assert resolve(serving, plan(root, challenger="candidate"), CANARY).stage == "canary"


def test_a_failing_champion_reports_the_error(serving, root, tmp_path):
    audio = tmp_path / "call.wav"
    audio.write_bytes(make_wav_bytes(0.1))
    call = CallSelection(serving, plan(root, "broken"), tenant=TENANT, routing_key=OTHER)
    with pytest.raises(RuntimeError, match="decoder failure"):
        transcribe(call, audio)


def test_the_public_job_status_keeps_numbers_and_leaves_provenance_out():
    slot = AsrSlot("primary", "approved", None, str(uuid4()), "v2", "0" * 64)
    job = AnalysisJob(
        id=str(uuid4()), status="finished", attempts=1, queue="cpu",
        metrics={"execution_ms": 12.5, "asr": slot.provenance()},
    )  # fmt: skip
    status = view(job)
    assert status.metrics == {"execution_ms": 12.5} and status.progress is None
    with pytest.raises(ValueError):  # only the known block is dropped, not every bad value
        JobStatus.model_validate({**status.model_dump(), "metrics": {"execution_ms": "slow"}})


# Live calls


class LiveEngine(LocalWhisper):
    def transcribe_words(self, pcm):
        if self.path.name == "broken" and any(pcm):
            raise RuntimeError("decoder failure")
        return [Word(0.0, 1.0, self.path.name)]


class Live:
    def __init__(self, root):
        model(root, "default")
        self.now, self.reads, self.plan = 0.0, 0, ServingPlan(family="asr")
        self.asr = GovernedWhisper(
            LiveEngine(str(root / "default")), self.read, clock=lambda: self.now, engine=LiveEngine
        )

    def read(self, tenant):
        self.reads += 1
        if isinstance(self.plan, Exception):
            raise self.plan
        return self.plan

    def say(self, utterance, *, room=OTHER, final=True):
        words = self.asr.recognize(TENANT, room, utterance, b"\1\0" * 1600, final=final)
        return words[0].text


@pytest.fixture
def live(root):
    return Live(root)


def test_live_approval_and_rollback_apply_at_the_next_utterance(live, root):
    assert live.say("u1") == "default"
    live.plan = plan(root, "candidate", baseline="champion")
    assert live.say("u2") == "default"  # inside the refresh interval
    live.now = 15
    assert live.say("u3", final=False) == "candidate"
    live.plan, live.now = plan(root, "champion"), 30
    assert live.say("u3") == "candidate"  # the utterance in progress keeps its model
    assert live.say("u4") == "champion"
    assert live.reads == 3 and not live.asr._pinned


def test_live_canary_follows_the_room_and_never_loses_an_utterance(live, root):
    live.plan = plan(root, challenger="candidate")
    assert [live.say(f"c{i}", room=CANARY) for i in range(3)] == ["candidate"] * 3
    assert live.say("o", room=OTHER) == "champion"
    live.plan, live.now = plan(root, challenger="broken"), 15
    assert [live.say(f"b{i}", room=CANARY) for i in range(5)] == ["champion"] * 5


def test_live_keeps_the_last_plan_when_the_database_is_down(live, root, caplog):
    live.plan = plan(root)
    assert live.say("u1") == "champion"
    live.plan, live.now = RuntimeError("postgresql://private"), 15
    assert live.say("u2") == "champion"
    assert "last known plan" in caplog.text and "private" not in caplog.text


def test_live_moves_every_model_to_the_cpu_and_verifies_it_again(live, root):
    live.plan = plan(root)
    live.asr.default.device = live.asr.default.configured_device = "cuda"
    assert live.say("u1") == "champion"
    assert [e.engine.device for e in live.asr.serving._engines.values()] == ["cuda"]
    assert live.asr.fallback_to_cpu() and not live.asr.serving._engines
    assert live.say("u2") == "champion" and live.asr.device == "cpu"
    assert [e.engine.device for e in live.asr.serving._engines.values()] == ["cpu"]
    assert not live.asr.fallback_to_cpu()
    (root / "champion/model.bin").write_bytes(b"changed on disk")
    live.asr.restore_device()
    assert live.say("u3") == "default" and live.asr.device == "cuda"


def test_live_provenance_is_traced_without_content(live, root):
    room = next(k for k in (str(uuid4()) for _ in range(100)) if in_canary(k, 50))
    live.plan = plan(root, challenger="candidate")
    live.say("u1", room=room)
    (span,) = [s for s in STORE.trace(room) if s.name == "asr_model"]
    assert span.attributes == {
        "model": str(live.plan.challenger_id), "outcome": "canary", "code": "canary",
        "tenant_id": TENANT,
    }  # fmt: skip
