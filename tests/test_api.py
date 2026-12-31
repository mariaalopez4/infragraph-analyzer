"""Unit tests for the FastAPI REST API v1 endpoints and application lifespan."""

from collections.abc import Iterator
from unittest.mock import MagicMock, patch

import pytest
from fastapi.testclient import TestClient
from neo4j.exceptions import ServiceUnavailable

from infragraph.main import app
from infragraph.models import (
    AttackPathResponse,
    AttackStep,
    ChokepointDetail,
    CriticalNodesResponse,
    GraphEdge,
    GraphNode,
    GraphResponse,
    RelationshipType,
)
from infragraph.routers.api import get_db, get_repository


@pytest.fixture(autouse=True)
def reset_dependency_overrides() -> Iterator[None]:
    """Ensures FastAPI dependency overrides never leak between tests."""
    yield
    app.dependency_overrides.clear()


def _client() -> TestClient:
    """Returns a TestClient that exercises routes without triggering lifespan."""
    return TestClient(app)


# ------------------------------------------------------------------------------
# GET /api/v1/health
# ------------------------------------------------------------------------------


def test_health_check_returns_200_when_neo4j_connected() -> None:
    """Verifies healthy status 200 when Neo4j connectivity check succeeds."""
    mock_db = MagicMock()
    mock_db.verify_connectivity.return_value = True
    app.dependency_overrides[get_db] = lambda: mock_db

    response = _client().get("/api/v1/health")

    assert response.status_code == 200
    assert response.json() == {"status": "ok", "neo4j_connected": True}
    mock_db.verify_connectivity.assert_called_once()


def test_health_check_returns_503_when_neo4j_disconnected() -> None:
    """Verifies degraded status 503 when Neo4j connectivity check fails."""
    mock_db = MagicMock()
    mock_db.verify_connectivity.return_value = False
    app.dependency_overrides[get_db] = lambda: mock_db

    response = _client().get("/api/v1/health")

    assert response.status_code == 503
    assert response.json() == {"status": "degraded", "neo4j_connected": False}


# ------------------------------------------------------------------------------
# POST /api/v1/attack-path
# ------------------------------------------------------------------------------


def test_attack_path_returns_found_vector() -> None:
    """Verifies shortest attack path response serialization and repo delegation."""
    mock_repo = MagicMock()
    mock_repo.find_attack_path.return_value = AttackPathResponse(
        found=True,
        hops_count=2,
        attack_vector=[
            AttackStep(
                step=1,
                node="srv-web",
                type="Host",
                action="Entry point (Internet exposed)",
            ),
            AttackStep(
                step=2,
                node="deploy_user",
                type="User",
                action="Compromised credential used for lateral pivot",
            ),
            AttackStep(
                step=3,
                node="db-production",
                type="CriticalAsset",
                action="Target critical asset reached (Data breach achieved)",
            ),
        ],
        chokepoints=["deploy_user"],
    )
    app.dependency_overrides[get_repository] = lambda: mock_repo

    response = _client().post(
        "/api/v1/attack-path",
        json={"start_host_id": "srv-web", "target_asset_id": "db-production"},
    )

    assert response.status_code == 200
    body = response.json()
    assert body["found"] is True
    assert body["hops_count"] == 2
    assert body["chokepoints"] == ["deploy_user"]
    mock_repo.find_attack_path.assert_called_once_with(
        start_host_id="srv-web",
        target_asset_id="db-production",
    )


def test_attack_path_returns_not_found_when_segmented() -> None:
    """Verifies clean negative response when no valid path exists."""
    mock_repo = MagicMock()
    mock_repo.find_attack_path.return_value = AttackPathResponse(
        found=False,
        hops_count=0,
        attack_vector=[],
        chokepoints=[],
    )
    app.dependency_overrides[get_repository] = lambda: mock_repo

    response = _client().post(
        "/api/v1/attack-path",
        json={"start_host_id": "srv-web", "target_asset_id": "db-production"},
    )

    assert response.status_code == 200
    assert response.json() == {
        "found": False,
        "hops_count": 0,
        "attack_vector": [],
        "chokepoints": [],
    }


def test_attack_path_rejects_invalid_payload_with_422() -> None:
    """Verifies Pydantic v2 validation rejects missing or unexpected fields."""
    mock_repo = MagicMock()
    app.dependency_overrides[get_repository] = lambda: mock_repo

    response = _client().post(
        "/api/v1/attack-path",
        json={"start_host_id": "srv-web", "unknown_field": "bad"},
    )

    assert response.status_code == 422
    mock_repo.find_attack_path.assert_not_called()


def test_attack_path_returns_503_on_neo4j_error() -> None:
    """Verifies Neo4j outages are translated into HTTP 503 without leaking details."""
    mock_repo = MagicMock()
    mock_repo.find_attack_path.side_effect = ServiceUnavailable("DB Down")
    app.dependency_overrides[get_repository] = lambda: mock_repo

    response = _client().post(
        "/api/v1/attack-path",
        json={"start_host_id": "srv-web", "target_asset_id": "db-production"},
    )

    assert response.status_code == 503
    assert response.json() == {"detail": "Graph database is currently unavailable."}


# ------------------------------------------------------------------------------
# GET /api/v1/critical-nodes
# ------------------------------------------------------------------------------


def test_critical_nodes_returns_ranked_chokepoints() -> None:
    """Verifies limit query parameter forwarding and chokepoint serialization."""
    mock_repo = MagicMock()
    mock_repo.get_critical_nodes.return_value = CriticalNodesResponse(
        total_analyzed=8,
        top_chokepoints=[
            ChokepointDetail(
                node_id="deploy_user",
                type="User",
                impact_percentage=85.0,
                risk_reason="Privileged account with lateral reach to 1 asset",
            )
        ],
    )
    app.dependency_overrides[get_repository] = lambda: mock_repo

    response = _client().get("/api/v1/critical-nodes?limit=3")

    assert response.status_code == 200
    body = response.json()
    assert body["total_analyzed"] == 8
    assert body["top_chokepoints"][0]["node_id"] == "deploy_user"
    mock_repo.get_critical_nodes.assert_called_once_with(limit=3)


@pytest.mark.parametrize("invalid_limit", [0, -1, 51])
def test_critical_nodes_rejects_out_of_range_limit(invalid_limit: int) -> None:
    """Verifies query validation rejects limits outside the [1, 50] range."""
    mock_repo = MagicMock()
    app.dependency_overrides[get_repository] = lambda: mock_repo

    response = _client().get(f"/api/v1/critical-nodes?limit={invalid_limit}")

    assert response.status_code == 422
    mock_repo.get_critical_nodes.assert_not_called()


# ------------------------------------------------------------------------------
# GET /api/v1/graph & GET /api/v1/scenarios
# ------------------------------------------------------------------------------


def test_get_full_graph_returns_nodes_and_edges() -> None:
    """Verifies full graph endpoint serialization and repository delegation."""
    mock_repo = MagicMock()
    mock_repo.get_full_graph.return_value = GraphResponse(
        nodes=[
            GraphNode(
                id="srv-web",
                label="Public Web App",
                type="Host",
                properties={"ip": "203.0.113.15", "is_exposed": True},
            ),
            GraphNode(
                id="CVE-2023-38606",
                label="CVE-2023-38606",
                type="Vulnerability",
                properties={"severity": "CRITICAL", "cvss_score": 9.8},
            ),
        ],
        edges=[
            GraphEdge(
                id="srv-web->EXPOSES->CVE-2023-38606",
                source="srv-web",
                target="CVE-2023-38606",
                type=RelationshipType.EXPOSES,
            )
        ],
    )
    app.dependency_overrides[get_repository] = lambda: mock_repo

    response = _client().get("/api/v1/graph")

    assert response.status_code == 200
    body = response.json()
    assert len(body["nodes"]) == 2
    assert body["nodes"][0]["id"] == "srv-web"
    assert body["nodes"][0]["properties"]["is_exposed"] is True
    assert body["edges"] == [
        {
            "id": "srv-web->EXPOSES->CVE-2023-38606",
            "source": "srv-web",
            "target": "CVE-2023-38606",
            "type": "EXPOSES",
        }
    ]
    mock_repo.get_full_graph.assert_called_once()


def test_get_full_graph_returns_503_on_neo4j_error() -> None:
    """Verifies Neo4j failures on GET /api/v1/graph return HTTP 503."""
    mock_repo = MagicMock()
    mock_repo.get_full_graph.side_effect = ServiceUnavailable("DB Down")
    app.dependency_overrides[get_repository] = lambda: mock_repo

    response = _client().get("/api/v1/graph")

    assert response.status_code == 503
    assert response.json() == {"detail": "Graph database is currently unavailable."}


def test_list_scenarios_returns_available_filenames() -> None:
    """Verifies GET /api/v1/scenarios returns built-in scenario filenames."""
    response = _client().get("/api/v1/scenarios")

    assert response.status_code == 200
    scenarios = response.json()["scenarios"]
    assert "fintech_compromise.json" in scenarios
    assert "scenario_secure_segmented.json" in scenarios
    assert scenarios == sorted(scenarios)


# ------------------------------------------------------------------------------
# POST /api/v1/scenarios/seed
# ------------------------------------------------------------------------------


def test_seed_scenario_loads_default_when_no_body_or_query() -> None:
    """Verifies seeding without arguments loads fintech_compromise.json."""
    mock_repo = MagicMock()
    expected_counts = {
        "hosts": 3,
        "vulnerabilities": 1,
        "users": 2,
        "critical_assets": 1,
        "relationships": 6,
    }
    mock_repo.seed_scenario.return_value = expected_counts
    app.dependency_overrides[get_repository] = lambda: mock_repo

    response = _client().post("/api/v1/scenarios/seed")

    assert response.status_code == 200
    assert response.json() == {
        "scenario_name": "Fintech Customer DB Compromise",
        "version": "1.0",
        "counts": expected_counts,
    }
    mock_repo.seed_scenario.assert_called_once()


def test_seed_scenario_loads_named_builtin_scenario() -> None:
    """Verifies seeding a specific built-in scenario via query parameter."""
    mock_repo = MagicMock()
    expected_counts = {
        "hosts": 2,
        "vulnerabilities": 1,
        "users": 1,
        "critical_assets": 1,
        "relationships": 4,
    }
    mock_repo.seed_scenario.return_value = expected_counts
    app.dependency_overrides[get_repository] = lambda: mock_repo

    response = _client().post(
        "/api/v1/scenarios/seed?scenario_name=scenario_secure_segmented"
    )

    assert response.status_code == 200
    assert response.json()["scenario_name"] == "Fintech Segmented Secure Architecture"
    mock_repo.seed_scenario.assert_called_once()


def test_seed_scenario_accepts_custom_json_body() -> None:
    """Verifies seeding a custom TopologyScenario submitted in the request body."""
    mock_repo = MagicMock()
    expected_counts = {
        "hosts": 1,
        "vulnerabilities": 0,
        "users": 0,
        "critical_assets": 1,
        "relationships": 1,
    }
    mock_repo.seed_scenario.return_value = expected_counts
    app.dependency_overrides[get_repository] = lambda: mock_repo

    custom_payload = {
        "scenario_name": "Custom Minimal Topology",
        "version": "1.0",
        "hosts": [
            {
                "id": "srv-1",
                "name": "App Server",
                "ip": "10.0.0.10",
                "is_exposed": False,
            }
        ],
        "critical_assets": [
            {
                "id": "db-1",
                "name": "Core DB",
                "asset_type": "DATABASE",
                "business_impact": "HIGH",
            }
        ],
        "relationships": [{"source": "srv-1", "type": "ACCESSES", "target": "db-1"}],
    }

    response = _client().post("/api/v1/scenarios/seed", json=custom_payload)

    assert response.status_code == 200
    assert response.json() == {
        "scenario_name": "Custom Minimal Topology",
        "version": "1.0",
        "counts": expected_counts,
    }
    seeded_arg = mock_repo.seed_scenario.call_args.args[0]
    assert seeded_arg.scenario_name == "Custom Minimal Topology"


def test_seed_scenario_returns_404_for_unknown_name() -> None:
    """Verifies requesting a missing built-in scenario returns HTTP 404."""
    mock_repo = MagicMock()
    app.dependency_overrides[get_repository] = lambda: mock_repo

    response = _client().post(
        "/api/v1/scenarios/seed?scenario_name=nonexistent_scenario"
    )

    assert response.status_code == 404
    mock_repo.seed_scenario.assert_not_called()


def test_seed_scenario_returns_400_for_path_traversal() -> None:
    """Verifies path traversal attempts in scenario_name return HTTP 400."""
    mock_repo = MagicMock()
    app.dependency_overrides[get_repository] = lambda: mock_repo

    response = _client().post("/api/v1/scenarios/seed?scenario_name=../secret")

    assert response.status_code == 400
    mock_repo.seed_scenario.assert_not_called()


# ------------------------------------------------------------------------------
# Application Lifespan (main.py)
# ------------------------------------------------------------------------------


def test_lifespan_initializes_db_seeds_default_and_closes_on_shutdown() -> None:
    """Verifies startup connects Neo4j, seeds default data, and closes cleanly."""
    mock_db = MagicMock()
    mock_db.verify_connectivity.return_value = True

    mock_repo = MagicMock()
    mock_repo.seed_scenario.return_value = {"hosts": 3}

    with (
        patch("infragraph.main.Neo4jDatabase", return_value=mock_db),
        patch("infragraph.main.GraphRepository", return_value=mock_repo),
        TestClient(app) as client,
    ):
        health = client.get("/api/v1/health")
        assert health.status_code == 200
        assert app.state.db is mock_db

    mock_db.verify_connectivity.assert_called()
    mock_repo.seed_scenario.assert_called_once()
    mock_db.close.assert_called_once()


# ------------------------------------------------------------------------------
# Static Web UI & OpenAPI Coexistence
# ------------------------------------------------------------------------------


def test_root_serves_web_visualizer_and_assets() -> None:
    """Verifies GET / serves the HTML visualizer and static CSS/JS assets."""
    client = _client()

    index_response = client.get("/")
    assert index_response.status_code == 200
    assert "text/html" in index_response.headers["content-type"]
    assert "InfraGraph Analyzer" in index_response.text

    css_response = client.get("/styles.css")
    assert css_response.status_code == 200
    assert "text/css" in css_response.headers["content-type"]

    js_response = client.get("/app.js")
    assert js_response.status_code == 200
    assert "javascript" in js_response.headers["content-type"]


def test_swagger_docs_remain_accessible_with_static_mount() -> None:
    """Verifies mounting StaticFiles at / does not shadow Swagger or OpenAPI."""
    client = _client()

    docs_response = client.get("/docs")
    assert docs_response.status_code == 200
    assert "text/html" in docs_response.headers["content-type"]

    openapi_response = client.get("/openapi.json")
    assert openapi_response.status_code == 200
    paths = openapi_response.json()["paths"]
    assert "/api/v1/graph" in paths
    assert "/api/v1/scenarios" in paths
