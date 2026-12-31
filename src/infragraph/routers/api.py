"""REST API v1 router for InfraGraph Analyzer.

Exposes the deterministic attack-path engine, chokepoint analysis,
idempotent scenario seeding, and Neo4j health check endpoints.
"""

import logging
from typing import Annotated

from fastapi import (
    APIRouter,
    Body,
    Depends,
    HTTPException,
    Query,
    Request,
    Response,
    status,
)
from neo4j.exceptions import DriverError, Neo4jError
from pydantic import Field

from infragraph.db import Neo4jDatabase
from infragraph.loader import (
    DEFAULT_SCENARIO_NAME,
    list_available_scenarios,
    load_scenario_by_name,
)
from infragraph.models import (
    AttackPathRequest,
    AttackPathResponse,
    BaseEntity,
    CriticalNodesResponse,
    GraphResponse,
    ScenarioListResponse,
    TopologyScenario,
)
from infragraph.repository import GraphRepository

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/api/v1")


# ------------------------------------------------------------------------------
# Router-specific Response Schemas
# ------------------------------------------------------------------------------


class HealthResponse(BaseEntity):
    """Response payload for API and Neo4j connectivity health checks."""

    status: str = Field(..., description="Overall service status ('ok' or 'degraded')")
    neo4j_connected: bool = Field(
        ..., description="Whether Neo4j responded to a live connectivity probe"
    )


class SeedResponse(BaseEntity):
    """Response payload summarizing an idempotent graph seeding operation."""

    scenario_name: str = Field(..., description="Name of the loaded scenario")
    version: str = Field(..., description="Schema version of the loaded scenario")
    counts: dict[str, int] = Field(
        ..., description="Counts of nodes and relationships written to Neo4j"
    )


# ------------------------------------------------------------------------------
# Dependency Injection Providers
# ------------------------------------------------------------------------------


def get_db(request: Request) -> Neo4jDatabase:
    """Retrieves the shared Neo4jDatabase instance managed by app lifespan."""
    db: Neo4jDatabase | None = getattr(request.app.state, "db", None)
    if db is None:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Graph database client is not initialized.",
        )
    return db


def get_repository(
    db: Annotated[Neo4jDatabase, Depends(get_db)],
) -> GraphRepository:
    """Builds a GraphRepository bound to the active Neo4jDatabase client."""
    return GraphRepository(db=db)


# ------------------------------------------------------------------------------
# API v1 Endpoints
# ------------------------------------------------------------------------------


@router.get(
    "/health",
    response_model=HealthResponse,
    tags=["Health"],
    summary="Check API and Neo4j health",
)
def health_check(
    response: Response,
    db: Annotated[Neo4jDatabase, Depends(get_db)],
) -> HealthResponse:
    """Verifies that the REST API is up and Neo4j is reachable."""
    is_connected = db.verify_connectivity()
    if not is_connected:
        response.status_code = status.HTTP_503_SERVICE_UNAVAILABLE
        return HealthResponse(status="degraded", neo4j_connected=False)
    return HealthResponse(status="ok", neo4j_connected=True)


@router.post(
    "/attack-path",
    response_model=AttackPathResponse,
    tags=["Analysis"],
    summary="Calculate shortest attack path",
)
def find_attack_path(
    payload: AttackPathRequest,
    repo: Annotated[GraphRepository, Depends(get_repository)],
) -> AttackPathResponse:
    """Computes the shortest valid attack path from a Host to a CriticalAsset."""
    try:
        return repo.find_attack_path(
            start_host_id=payload.start_host_id,
            target_asset_id=payload.target_asset_id,
        )
    except (DriverError, Neo4jError, OSError) as exc:
        logger.exception("Neo4j error while computing attack path.")
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Graph database is currently unavailable.",
        ) from exc


@router.get(
    "/critical-nodes",
    response_model=CriticalNodesResponse,
    tags=["Analysis"],
    summary="Identify top infrastructure chokepoints",
)
def get_critical_nodes(
    repo: Annotated[GraphRepository, Depends(get_repository)],
    limit: Annotated[
        int,
        Query(
            ge=1,
            le=50,
            description="Maximum number of top chokepoints to return",
        ),
    ] = 5,
) -> CriticalNodesResponse:
    """Ranks hosts and users by critical asset reach and graph connectivity."""
    try:
        return repo.get_critical_nodes(limit=limit)
    except (DriverError, Neo4jError, OSError) as exc:
        logger.exception("Neo4j error while computing critical nodes.")
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Graph database is currently unavailable.",
        ) from exc


@router.get(
    "/graph",
    response_model=GraphResponse,
    tags=["Analysis"],
    summary="Retrieve full infrastructure graph topology",
)
def get_full_graph(
    repo: Annotated[GraphRepository, Depends(get_repository)],
) -> GraphResponse:
    """Returns all infrastructure nodes and directed edges for UI visualization."""
    try:
        return repo.get_full_graph()
    except (DriverError, Neo4jError, OSError) as exc:
        logger.exception("Neo4j error while fetching full graph topology.")
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Graph database is currently unavailable.",
        ) from exc


@router.get(
    "/scenarios",
    response_model=ScenarioListResponse,
    tags=["Scenarios"],
    summary="List available built-in topology scenarios",
)
def list_scenarios() -> ScenarioListResponse:
    """Lists all declarative JSON scenario filenames available for seeding."""
    return ScenarioListResponse(scenarios=list_available_scenarios())


@router.post(
    "/scenarios/seed",
    response_model=SeedResponse,
    tags=["Scenarios"],
    summary="Seed Neo4j with a topology scenario",
)
def seed_scenario(
    repo: Annotated[GraphRepository, Depends(get_repository)],
    scenario_name: Annotated[
        str | None,
        Query(
            description=(
                "Built-in scenario name to load (e.g. 'fintech_compromise' or "
                "'scenario_secure_segmented'). Ignored when a JSON body is sent."
            )
        ),
    ] = None,
    scenario: Annotated[
        TopologyScenario | None,
        Body(description="Optional custom declarative TopologyScenario JSON payload"),
    ] = None,
) -> SeedResponse:
    """Replaces the Neo4j graph atomically with a custom or built-in scenario."""
    if scenario is not None:
        target_scenario = scenario
    else:
        requested_name = scenario_name or DEFAULT_SCENARIO_NAME
        try:
            target_scenario = load_scenario_by_name(requested_name)
        except ValueError as exc:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail=str(exc),
            ) from exc
        except FileNotFoundError as exc:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail=str(exc),
            ) from exc

    try:
        counts = repo.seed_scenario(target_scenario)
    except (DriverError, Neo4jError, OSError) as exc:
        logger.exception("Neo4j error while seeding topology scenario.")
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Graph database is currently unavailable.",
        ) from exc

    return SeedResponse(
        scenario_name=target_scenario.scenario_name,
        version=target_scenario.version,
        counts=counts,
    )
