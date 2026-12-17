"""Read-only training runs for Model lab."""

from collections.abc import Callable
from typing import Annotated

from fastapi import APIRouter, Depends, Query
from sqlalchemy.engine import Engine

from services.api.auth import Principal
from services.api.routes.jobs import get_identity
from services.api.training import service
from src.database.connection import session_scope


def training_router(engine: Callable[[], Engine]) -> APIRouter:
    router = APIRouter()

    @router.get("/training-runs", response_model=service.TrainingRunPage)
    def runs(
        identity: Annotated[Principal, Depends(get_identity)],
        limit: Annotated[int, Query(ge=1, le=50)] = 20,
        offset: Annotated[int, Query(ge=0, le=10000)] = 0,
    ) -> service.TrainingRunPage:
        with session_scope(engine(), tenant_id=identity.tenant_id) as session:
            return service.training_runs(session, identity, limit, offset)

    return router
