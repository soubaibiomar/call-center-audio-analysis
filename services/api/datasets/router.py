"""Dataset versions for Model Lab, and the administrator's export for the snapshot builder."""

from collections.abc import Callable
from typing import Annotated

from fastapi import APIRouter, Depends, Query
from sqlalchemy.engine import Engine

from ml.datasets.snapshot import Card
from services.api.auth import Principal
from services.api.datasets import service
from services.api.datasets.contracts import (
    DatasetVersionPage,
    DatasetVersionView,
    TrainingRecords,
)
from services.api.routes.jobs import get_identity
from src.database.connection import session_scope

Identity = Annotated[Principal, Depends(get_identity)]


def datasets_router(engine: Callable[[], Engine]) -> APIRouter:
    router = APIRouter()

    @router.get("/training-records", response_model=TrainingRecords)
    def training_records(identity: Identity) -> TrainingRecords:
        with session_scope(engine(), tenant_id=identity.tenant_id) as session:
            return service.training_records(session, identity)

    @router.post("/dataset-versions", response_model=DatasetVersionView, status_code=201)
    def register(card: Card, identity: Identity) -> DatasetVersionView:
        with session_scope(engine(), tenant_id=identity.tenant_id) as session:
            return service.register(session, identity, card)

    @router.get("/dataset-versions", response_model=DatasetVersionPage)
    def versions(
        identity: Identity,
        limit: Annotated[int, Query(ge=1, le=100)] = 50,
        offset: Annotated[int, Query(ge=0, le=10000)] = 0,
    ) -> DatasetVersionPage:
        with session_scope(engine(), tenant_id=identity.tenant_id) as session:
            return service.versions(session, identity, limit, offset)

    return router
