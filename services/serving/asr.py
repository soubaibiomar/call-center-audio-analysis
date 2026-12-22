"""Turn the approval ledger into the speech model that is actually loaded (STEP_36).

The ledger names a version; this module finds its converted ``model.bin`` by content, verifies it
right before loading, and falls back in a fixed order: canary, champion, the version the champion
replaced, then the configured default. A version that is not approved for serving, or whose
converted hash was never recorded, is not a candidate at any step.
"""

from __future__ import annotations

import hashlib
import logging
from collections import OrderedDict
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path
from threading import RLock
from typing import Any
from uuid import UUID

from ml.registry.serving import Loaded, ModelLoadError, ModelRef, ModelSlot, in_canary
from services.api.model_deploy.contracts import ServingPlan
from src.services.asr_selection import AsrSlot, Stage

logger = logging.getLogger(__name__)
FILENAME = "model.bin"


@dataclass(frozen=True)
class Version:
    id: UUID
    name: str
    runtime_sha256: str | None


def _version(id: UUID | None, name: str | None, runtime: str | None) -> Version | None:
    return Version(id, name or "", runtime) if id is not None else None


class AsrServing:
    """The loaded engines of one process, plus each workspace's canary error count."""

    def __init__(
        self,
        root: Path | None,
        load: Callable[[Path], Any],
        health: Callable[[Any], bool],
        *,
        max_loaded: int = 2,
    ) -> None:
        self.root, self.load, self.health, self.max_loaded = root, load, health, max_loaded
        self._engines: OrderedDict[str, Loaded] = OrderedDict()
        self._hashes: dict[Path, tuple[tuple[int, int], str]] = {}
        # One slot per workspace: canary routing and the breaker belong to its own decisions.
        self._slots: dict[str, tuple[tuple[object, ...], ModelSlot]] = {}
        self._lock = RLock()

    def slot(self, tenant: str, plan: ServingPlan) -> ModelSlot:
        key = (plan.challenger_id, plan.challenger_runtime_sha256, plan.mode, plan.percent)
        with self._lock:
            known = self._slots.get(tenant)
            if known is None or known[0] != key:
                known = (
                    key,
                    ModelSlot(self.load, self.health, mode=plan.mode, percent=plan.percent),
                )
                self._slots[tenant] = known
            return known[1]

    def engine(self, version: Version) -> Any:
        """The verified engine for this version. Raises ModelLoadError with a reason code."""
        wanted = version.runtime_sha256
        if wanted is None:
            raise ModelLoadError("runtime_not_recorded")
        with self._lock:
            loaded = self._engines.get(wanted)
            if loaded is None:
                directory = self._find(wanted)
                if directory is None:
                    raise ModelLoadError("artifact_unavailable")
                # Release first: two models are the memory budget, not two plus the new one.
                while len(self._engines) >= self.max_loaded:
                    self._engines.popitem(last=False)
                ref = ModelRef(str(version.id), wanted, directory, FILENAME)
                try:
                    loaded = ModelSlot(self.load, self.health).open(ref)
                except ModelLoadError as error:
                    raise ModelLoadError("artifact_rejected") from error
                self._engines[wanted] = loaded
            self._engines.move_to_end(wanted)
            return loaded.engine

    def _find(self, wanted: str) -> Path | None:
        if self.root is None or not self.root.is_dir():
            return None
        for path in sorted(self.root.glob(f"*/{FILENAME}")):
            try:
                stat = path.stat()
                stamp = (stat.st_size, stat.st_mtime_ns)
                known = self._hashes.get(path)
                if known is None or known[0] != stamp:
                    with path.open("rb") as stream:
                        known = (stamp, hashlib.file_digest(stream, "sha256").hexdigest())
                    self._hashes[path] = known
            except OSError:
                continue
            if known[1] == wanted:
                return path.parent
        return None

    def clear(self) -> None:
        """Drop every engine; the next use verifies its file again."""
        with self._lock:
            self._engines.clear()


def resolve_asr_slot(
    serving: AsrServing,
    plan: ServingPlan | None,
    *,
    tenant: str,
    routing_key: str,
    fallback_model: Any = None,
    skip_canary: bool = False,
) -> AsrSlot:
    """Pick the model for one call. Never raises for a bad artifact: it falls back and says why."""
    if plan is None:
        return AsrSlot("fallback", "plan_unavailable", fallback_model)
    slot = serving.slot(tenant, plan)
    challenger = _version(
        plan.challenger_id, plan.challenger_version, plan.challenger_runtime_sha256
    )
    champion = _version(plan.champion_id, plan.champion_version, plan.champion_runtime_sha256)
    baseline = _version(plan.baseline_id, plan.baseline_version, plan.baseline_runtime_sha256)
    failure: str | None = None

    def attempt(version: Version, stage: Stage, reason: str) -> AsrSlot | None:
        nonlocal failure
        try:
            engine = serving.engine(version)
        except ModelLoadError as error:
            failure = str(error)
            logger.warning("ASR version %s not served: %s", version.id, failure)
            return None
        return AsrSlot(stage, reason, engine, str(version.id), version.name, version.runtime_sha256)

    if challenger and plan.mode == "canary" and in_canary(routing_key, plan.percent):
        if skip_canary:
            failure = "canary_failed"
        elif not slot.selects_challenger(routing_key):
            failure = "canary_stopped"  # too many errors: off until the next decision
        else:
            served = attempt(challenger, "canary", "canary")
            if served:
                return served
            slot.challenger_failed()
    for version in (champion, baseline):
        if version is None:
            continue
        # The champion is "primary" only when nothing had to be skipped to reach it.
        stage: Stage = "primary" if failure is None and version is champion else "fallback"
        served = attempt(version, stage, failure or "approved")
        if served:
            return served
    return AsrSlot("fallback", failure or "no_approved_model", fallback_model)


class CallSelection:
    """One call's model: resolved when transcription starts, replaced only if a canary fails."""

    def __init__(
        self, serving: AsrServing, plan: ServingPlan | None, *, tenant: str, routing_key: str
    ) -> None:
        self.serving, self.plan = serving, plan
        self.tenant, self.routing_key = tenant, routing_key
        self.current: AsrSlot | None = None

    def _resolve(self, *, skip_canary: bool) -> AsrSlot:
        self.current = resolve_asr_slot(
            self.serving,
            self.plan,
            tenant=self.tenant,
            routing_key=self.routing_key,
            skip_canary=skip_canary,
        )
        return self.current

    def choose(self) -> AsrSlot:
        return self._resolve(skip_canary=False)

    def failed(self, slot: AsrSlot) -> AsrSlot | None:
        if slot.stage != "canary" or self.plan is None:
            return None
        logger.warning("ASR canary %s failed on a call", slot.model_version_id)
        self.serving.slot(self.tenant, self.plan).challenger_failed()
        return self._resolve(skip_canary=True)


def batch_serving(*, max_loaded: int = 2) -> AsrServing:
    """Serving for whole-file transcription. Artifacts live beside the configured model."""
    from src.agents.transcription import configured_models_root, load_local_model, model_responds

    return AsrServing(
        configured_models_root(), load_local_model, model_responds, max_loaded=max_loaded
    )
