"""List deployment states and record administrator decisions."""

from collections.abc import Callable
from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends
from sqlalchemy.engine import Engine

from services.api.auth import Principal
from services.api.model_deploy import service
from services.api.model_deploy.contracts import DecisionRequest, DeploymentPage, DeploymentView
from services.api.routes.jobs import get_identity
from src.database.connection import session_scope

Identity = Annotated[Principal, Depends(get_identity)]


def model_deploy_router(engine: Callable[[], Engine]) -> APIRouter:
    router = APIRouter()

    @router.get("/model-deployments", response_model=DeploymentPage)
    def deployments(identity: Identity) -> DeploymentPage:
        with session_scope(engine(), tenant_id=identity.tenant_id) as session:
            return service.deployments(session, identity)

    @router.post(
        "/model-versions/{model_id}/decisions", response_model=DeploymentView, status_code=201
    )
    def decide(model_id: UUID, request: DecisionRequest, identity: Identity) -> DeploymentView:
        with session_scope(engine(), tenant_id=identity.tenant_id) as session:
            return service.decide(session, identity, model_id, request)

    return router
