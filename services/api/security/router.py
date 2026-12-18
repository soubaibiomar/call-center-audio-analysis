"""What protects this workspace, for the signed-in person (STEP_38). Read-only."""

from __future__ import annotations

import os
from collections.abc import Callable
from pathlib import Path
from typing import Annotated, Literal
from urllib.parse import urlsplit

from fastapi import APIRouter, Depends
from pydantic import BaseModel, ConfigDict
from sqlalchemy import select
from sqlalchemy.engine import Engine

from services.api.auth import Principal
from services.api.db.models import Tenant
from services.api.routes.jobs import get_identity
from services.api.settings import ApiSettings
from src.database.connection import session_scope

Role = Literal["agent", "supervisor", "admin"]
Identity = Annotated[Principal, Depends(get_identity)]


class Permission(BaseModel):
    model_config = ConfigDict(extra="forbid")

    capability: str
    roles: list[Role]
    example: str  # one endpoint whose answer was checked for every role (tests/security)


# Verified against the running API for every role in tests/security/test_access.py.
PERMISSIONS: list[Permission] = [
    Permission(capability="See calls, reports and dashboards (agents: their own calls only)",
               roles=["agent", "supervisor", "admin"], example="GET /api/v1/calls"),
    Permission(capability="Review emotion labels and see review metrics",
               roles=["supervisor", "admin"], example="GET /api/v1/emotion-reviews"),
    Permission(capability="See coaching metrics and evaluation results",
               roles=["supervisor", "admin"], example="GET /api/v1/coaching/metrics"),
    Permission(capability="See the annotation queue, dataset versions and training runs",
               roles=["supervisor", "admin"], example="GET /api/v1/training-runs"),
    Permission(capability="See model deployments and learning status",
               roles=["supervisor", "admin"], example="GET /api/v1/model-deployments"),
    Permission(capability="Export approved review and emotion training data",
               roles=["admin"], example="GET /api/v1/call-review-dataset"),
    Permission(capability="See all model versions and training records",
               roles=["admin"], example="GET /api/v1/training-records"),
    Permission(capability="Approve, deploy or roll back a model",
               roles=["admin"], example="POST /api/v1/model-versions/{id}/decisions"),
]  # fmt: skip


class SignIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    method: str
    issuer_host: str
    max_token_minutes: int
    passwords_stored_here: bool


class Protection(BaseModel):
    model_config = ConfigDict(extra="forbid")

    retention_days: int
    upload_limit_mb: int
    reads_per_minute: int
    writes_per_minute: int
    failed_sign_ins_per_minute: int
    logs_redacted: bool
    training_needs_separate_permission: bool
    backup_encryption: str
    backup_key_configured: bool


class SecuritySummary(BaseModel):
    model_config = ConfigDict(extra="forbid")

    role: Role
    user_id: str
    tenant_id: str
    sign_in: SignIn
    protection: Protection
    permissions: list[Permission]


def security_router(engine: Callable[[], Engine], settings: ApiSettings) -> APIRouter:
    router = APIRouter()

    @router.get("/security/summary", response_model=SecuritySummary)
    def summary(identity: Identity) -> SecuritySummary:
        with session_scope(engine(), tenant_id=identity.tenant_id) as session:
            retention = session.scalar(
                select(Tenant.retention_days).where(Tenant.id == identity.tenant_id)
            )
        key = os.getenv("PROJECT28_BACKUP_KEY_FILE", "")
        limits = settings.rate_limits
        return SecuritySummary(
            role=identity.role,  # type: ignore[arg-type]
            user_id=identity.user_id,
            tenant_id=identity.tenant_id,
            sign_in=SignIn(
                method="Single sign-on token (OIDC, RS256 signature checked on every request)",
                issuer_host=urlsplit(settings.issuer).hostname or "",
                max_token_minutes=60,
                passwords_stored_here=False,
            ),
            protection=Protection(
                retention_days=retention or 0,
                upload_limit_mb=settings.max_upload_bytes // (1024 * 1024),
                reads_per_minute=limits.reads_per_minute,
                writes_per_minute=limits.writes_per_minute,
                failed_sign_ins_per_minute=limits.auth_failures_per_minute,
                logs_redacted=True,
                training_needs_separate_permission=True,
                backup_encryption="AES-256-GCM, key kept outside the backup",
                backup_key_configured=bool(key) and Path(key).is_file(),
            ),
            permissions=PERMISSIONS,
        )

    return router
