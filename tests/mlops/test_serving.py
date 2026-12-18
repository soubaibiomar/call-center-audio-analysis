"""Model activation, canary, shadow and rollback with small fake engines."""

import hashlib

import pytest

from ml.registry.serving import ModelLoadError, ModelRef, ModelSlot, in_canary


class Fake:
    def __init__(self, text):
        self.text, self.calls = text, 0

    def transcribe(self, audio, language):
        self.calls += 1
        if self.text == "broken":
            raise RuntimeError("out of memory")
        return self.text


def ref(root, name, text=None):
    folder = root / name
    folder.mkdir()
    data = (text or name).encode()
    (folder / "model.safetensors").write_bytes(data)
    return ModelRef(name, hashlib.sha256(data).hexdigest(), folder)


@pytest.fixture
def slot():
    return ModelSlot(
        load=lambda d: Fake((d / "model.safetensors").read_text()),
        health=lambda e: e.text != "unhealthy",
    )


def test_rollback_restores_the_exact_previous_version(slot, tmp_path):
    old, new = ref(tmp_path, "v1"), ref(tmp_path, "v2")
    slot.activate(old)
    slot.activate(new)
    assert slot.transcribe("call", None, "fr").version == "v2"
    assert slot.rollback() == old
    result = slot.transcribe("call", None, "fr")
    assert (result.version, result.text) == ("v1", "v1")
    with pytest.raises(ModelLoadError, match="no previous"):
        slot.rollback()


def test_a_bad_model_never_replaces_the_champion(slot, tmp_path):
    slot.activate(ref(tmp_path, "v1"))
    tampered = ref(tmp_path, "v2")
    (tampered.directory / "model.safetensors").write_bytes(b"changed after approval")
    missing = ModelRef("v3", "0" * 64, tmp_path / "nowhere")
    for bad, reason in (
        (tampered, "approved hash"),
        (missing, "missing"),
        (ref(tmp_path, "v4", "unhealthy"), "health check"),
    ):
        with pytest.raises(ModelLoadError, match=reason):
            slot.activate(bad)
        assert slot.transcribe("call", None, "fr").version == "v1"


def test_rollback_refuses_a_previous_model_that_was_changed(slot, tmp_path):
    old = ref(tmp_path, "v1")
    slot.activate(old)
    slot.activate(ref(tmp_path, "v2"))
    (old.directory / "model.safetensors").write_bytes(b"changed")
    with pytest.raises(ModelLoadError, match="approved hash"):
        slot.rollback()
    assert slot.transcribe("call", None, "fr").version == "v2"


def test_canary_is_stable_and_close_to_its_share(slot, tmp_path):
    slot.activate(ref(tmp_path, "v1"))
    slot.challenge(ref(tmp_path, "v2"), "canary", 10)
    calls = [f"call-{i}" for i in range(5000)]
    chosen = {c for c in calls if slot.transcribe(c, None, "fr").version == "v2"}
    assert 400 <= len(chosen) <= 600
    assert chosen == {c for c in calls if in_canary(c, 10)}
    assert chosen <= {c for c in calls if in_canary(c, 25)}  # growing a canary moves nobody back
    with pytest.raises(ValueError, match="between 1 and 50"):
        slot.challenge(ref(tmp_path, "v3"), "canary", 80)


def test_a_failing_canary_loses_no_call_and_is_stopped(slot, tmp_path):
    slot.activate(ref(tmp_path, "v1"))
    slot.challenge(ref(tmp_path, "v2", "broken"), "canary", 50)
    results = [slot.transcribe(f"call-{i}", None, "fr") for i in range(200)]
    assert all(r.version == "v1" and r.text == "v1" for r in results)
    assert sum(r.fell_back for r in results) == 3
    assert slot.challenger is None and slot.mode == "off"


def test_shadow_never_changes_the_answer(slot, tmp_path):
    slot.activate(ref(tmp_path, "v1"))
    slot.challenge(ref(tmp_path, "v2"), "shadow")
    result = slot.transcribe("call", None, "fr")
    assert (result.text, result.version, result.shadow_text) == ("v1", "v1", "v2")
    slot.challenge(ref(tmp_path, "v3", "broken"), "shadow")
    results = [slot.transcribe("call", None, "fr") for _ in range(5)]
    assert all(r.text == "v1" and r.shadow_text is None for r in results)
    assert slot.mode == "off"
