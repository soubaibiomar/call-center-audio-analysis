"""What the platform keeps about a registered model. No MLflow import, text or sample name."""

from __future__ import annotations

from datetime import datetime
from typing import Literal

from pydantic import ConfigDict, Field, computed_field

from src.datasets.manifest import Digest, StrictModel, Token


class RegistryEntry(StrictModel):
    """Written after the stored weights were downloaded again and hashed."""

    model_config = ConfigDict(strict=False)

    schema_version: Literal["registry-entry-v1"] = "registry-entry-v1"
    experiment: Token
    run_id: str = Field(pattern=r"^[a-f0-9]{32}$")
    registered_model: Token
    registered_version: int = Field(ge=1)
    # Registering never promotes. STEP_36 decides about the champion.
    alias: Literal["candidate"] = "candidate"
    model_sha256: Digest
    artifact_bytes: int = Field(ge=1)
    artifact_verified_at: datetime
    dataset_sha256: Digest
    config_sha256: Digest
    source_sha256: Digest
    code_commit: str = Field(pattern=r"^[a-f0-9]{40}$")
    logged_metrics: int = Field(ge=1)

    @property
    def uri(self) -> str:
        return f"models:/{self.registered_model}/{self.registered_version}"


LINEAGE = ("dataset_sha256", "config_sha256", "source_sha256", "code_commit", "model_sha256")


class Provenance(StrictModel):
    """Share of the required lineage facts that were recorded for a set of runs."""

    recorded: int = Field(ge=0)
    required: int = Field(ge=0)

    @computed_field  # type: ignore[prop-decorator]
    @property
    def percent(self) -> float | None:
        return round(100 * self.recorded / self.required, 1) if self.required else None


def provenance(entries: list[RegistryEntry | None]) -> Provenance:
    """A run without a registry entry counts as missing every fact."""
    recorded = sum(bool(getattr(e, name)) for e in entries if e for name in LINEAGE)
    return Provenance(recorded=recorded, required=len(entries) * len(LINEAGE))
