"""Coaching plan endpoints: operator generation, edits and decisions; scoped reads."""

from collections.abc import Callable
from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, Query
from sqlalchemy.engine import Engine

from services.api.auth import Principal
from services.api.routes.jobs import get_identity
from services.coaching import service
from services.coaching.contracts import (
    CoachingMetrics,
    CoachingPlanPage,
    CoachingPlanView,
    CoachingRequest,
    PlanDecision,
    PlanEdit,
    PlanHistory,
)
from src.agents.coaching import Coach, TemplateCoach
from src.database.connection import session_scope

Identity = Annotated[Principal, Depends(get_identity)]


def coaching_router(
    engine: Callable[[], Engine], coach: Callable[[], Coach] = TemplateCoach
) -> APIRouter:
    router = APIRouter(prefix="/coaching")

    @router.post("/plans", response_model=CoachingPlanView, status_code=201)
    def generate(data: CoachingRequest, identity: Identity) -> CoachingPlanView:
        with session_scope(engine(), tenant_id=identity.tenant_id) as session:
            return service.generate(session, identity, data, coach())

    @router.get("/plans", response_model=CoachingPlanPage)
    def plans(
        identity: Identity,
        agent_id: Annotated[UUID | None, Query()] = None,
        team: Annotated[str | None, Query(min_length=1, max_length=100)] = None,
    ) -> CoachingPlanPage:
        with session_scope(engine(), tenant_id=identity.tenant_id) as session:
            return CoachingPlanPage(
                items=service.listing(session, identity, str(agent_id) if agent_id else None, team)
            )

    @router.get("/plans/{plan_id}", response_model=CoachingPlanView)
    def plan(plan_id: UUID, identity: Identity) -> CoachingPlanView:
        with session_scope(engine(), tenant_id=identity.tenant_id) as session:
            return service.get(session, identity, str(plan_id))

    @router.patch("/plans/{plan_id}", response_model=CoachingPlanView)
    def edit(plan_id: UUID, data: PlanEdit, identity: Identity) -> CoachingPlanView:
        with session_scope(engine(), tenant_id=identity.tenant_id) as session:
            return service.edit(session, identity, str(plan_id), data)

    @router.post("/plans/{plan_id}/decisions", response_model=CoachingPlanView)
    def decide(plan_id: UUID, data: PlanDecision, identity: Identity) -> CoachingPlanView:
        with session_scope(engine(), tenant_id=identity.tenant_id) as session:
            return service.decide(session, identity, str(plan_id), data)

    @router.get("/plans/{plan_id}/history", response_model=PlanHistory)
    def history(plan_id: UUID, identity: Identity) -> PlanHistory:
        with session_scope(engine(), tenant_id=identity.tenant_id) as session:
            return PlanHistory(items=service.history(session, identity, str(plan_id)))

    @router.get("/metrics", response_model=CoachingMetrics)
    def coaching_metrics(identity: Identity) -> CoachingMetrics:
        with session_scope(engine(), tenant_id=identity.tenant_id) as session:
            return service.metrics(session, identity)

    return router
