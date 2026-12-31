"""FastAPI application entrypoint and lifecycle management for InfraGraph Analyzer."""

import logging
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI
from fastapi.staticfiles import StaticFiles
from neo4j.exceptions import DriverError, Neo4jError

from infragraph import __version__
from infragraph.config import get_settings
from infragraph.db import Neo4jDatabase
from infragraph.loader import DEFAULT_SCENARIO_NAME, load_scenario_by_name
from infragraph.repository import GraphRepository
from infragraph.routers.api import router as api_router

logger = logging.getLogger(__name__)


def _seed_default_scenario(db: Neo4jDatabase) -> None:
    """Loads and seeds the default Fintech scenario into Neo4j on startup."""
    try:
        scenario = load_scenario_by_name(DEFAULT_SCENARIO_NAME)
        counts = GraphRepository(db=db).seed_scenario(scenario)
        logger.info(
            "Seeded default scenario '%s' on startup: %s",
            scenario.scenario_name,
            counts,
        )
    except (FileNotFoundError, ValueError, DriverError, Neo4jError, OSError) as exc:
        logger.warning(
            "Could not seed default scenario '%s' on startup: %s",
            DEFAULT_SCENARIO_NAME,
            exc,
        )


@asynccontextmanager
async def lifespan(fastapi_app: FastAPI) -> AsyncIterator[None]:
    """Manages Neo4j connection startup, initial seeding, and clean shutdown."""
    settings = get_settings()
    logging.basicConfig(
        level=getattr(logging, settings.log_level.upper(), logging.INFO)
    )

    db = Neo4jDatabase(settings=settings)
    fastapi_app.state.db = db

    if db.verify_connectivity():
        _seed_default_scenario(db)
    else:
        logger.warning("Neo4j is not reachable on startup; skipping automatic seed.")

    try:
        yield
    finally:
        db.close()


def _resolve_static_dir() -> Path | None:
    """Resolves the frontend static assets directory for local and Docker runs."""
    candidates = [
        Path(__file__).resolve().parent / "static",
        Path.cwd() / "src" / "infragraph" / "static",
    ]
    for candidate in candidates:
        if candidate.is_dir():
            return candidate
    return None


app = FastAPI(
    title="InfraGraph Analyzer",
    description=(
        "Graph-based infrastructure attack path analysis and "
        "lateral movement engine powered by Neo4j."
    ),
    version=__version__,
    lifespan=lifespan,
)

app.include_router(api_router)

_static_dir = _resolve_static_dir()
if _static_dir is not None:
    app.mount("/", StaticFiles(directory=_static_dir, html=True), name="static")
else:
    logger.warning("Static UI directory not found; serving REST API only.")
