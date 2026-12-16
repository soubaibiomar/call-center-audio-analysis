"""Active-learning queue (operators) and training permissions (administrators)."""

from collections.abc import Callable
from typing import Annotated

from fastapi import APIRouter, Depends, Query
from sqlalchemy.engine import Engine

from services.api.auth import Principal
from services.api.review_queue import service
from services.api.review_queue.contracts import (
    ActiveLearningQueue,
    PermissionRequest,
    PermissionView,
)
from services.api.routes.jobs import get_identity
from src.database.connection import session_scope

Identity = Annotated[Principal, Depends(get_identity)]


def review_queue_router(engine: Callable[[], Engine]) -> APIRouter:
    router = APIRouter(prefix="/active-learning")

    @router.post("/permissions", response_model=PermissionView, status_code=201)
    def permission(data: PermissionRequest, identity: Identity) -> PermissionView:
        with session_scope(engine(), tenant_id=identity.tenant_id) as session:
            return service.record_permission(session, identity, data)

    @router.get("/queue", response_model=ActiveLearningQueue)
    def queue(
        identity: Identity,
        budget_hours: Annotated[float, Query(gt=0, le=40)] = 8.0,
        limit: Annotated[int, Query(ge=1, le=100)] = 50,
    ) -> ActiveLearningQueue:
        with session_scope(engine(), tenant_id=identity.tenant_id) as session:
            return service.queue(session, identity, budget_hours, limit)

    return router
