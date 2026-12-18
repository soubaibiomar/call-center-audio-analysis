"""Read-only learning status per model family."""

from collections.abc import Callable
from typing import Annotated

from fastapi import APIRouter, Depends
from sqlalchemy.engine import Engine

from services.api.auth import Principal
from services.api.model_families import service
from services.api.model_families.service import FamilyPage
from services.api.routes.jobs import get_identity
from src.database.connection import session_scope

Identity = Annotated[Principal, Depends(get_identity)]


def model_families_router(engine: Callable[[], Engine]) -> APIRouter:
    router = APIRouter()

    @router.get("/model-families", response_model=FamilyPage)
    def families(identity: Identity) -> FamilyPage:
        with session_scope(engine(), tenant_id=identity.tenant_id) as session:
            return service.families(session, identity)

    return router
