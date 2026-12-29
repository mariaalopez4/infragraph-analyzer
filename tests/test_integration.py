"""End-to-end integration tests against a live Neo4j database.

These tests verify real Cypher execution, scenario seeding, shortest attack-path
discovery, negative segmentation checks, and chokepoint ranking through the
FastAPI application. When Neo4j is not running locally, the suite skips cleanly.
"""

from collections.abc import Iterator

import pytest
from fastapi.testclient import TestClient

from infragraph.db import Neo4jDatabase
from infragraph.main import app


@pytest.fixture(scope="module")
def live_client() -> Iterator[TestClient]:
    """Provides a FastAPI TestClient wired to a live Neo4j instance via lifespan."""
    with Neo4jDatabase() as probe_db:
        if not probe_db.verify_connectivity():
            pytest.skip(
                "Live Neo4j instance is not reachable; start Docker Compose to "
                "run integration tests."
            )

    with TestClient(app) as client:
        yield client
        # Restore the default Fintech scenario after integration tests complete
        client.post("/api/v1/scenarios/seed")


def test_integration_health_endpoint_reports_ok(live_client: TestClient) -> None:
    """Verifies /api/v1/health returns 200 OK against a live Neo4j instance."""
    response = live_client.get("/api/v1/health")

    assert response.status_code == 200
    assert response.json() == {"status": "ok", "neo4j_connected": True}


def test_integration_fintech_attack_path_found(live_client: TestClient) -> None:
    """Verifies deterministic shortest path discovery on fintech_compromise.json."""
    seed_response = live_client.post(
        "/api/v1/scenarios/seed?scenario_name=fintech_compromise"
    )
    assert seed_response.status_code == 200
    assert seed_response.json()["counts"] == {
        "hosts": 3,
        "vulnerabilities": 2,
        "users": 2,
        "critical_assets": 1,
        "relationships": 6,
    }

    response = live_client.post(
        "/api/v1/attack-path",
        json={"start_host_id": "srv-web", "target_asset_id": "db-production"},
    )

    assert response.status_code == 200
    body = response.json()
    assert body["found"] is True
    assert body["hops_count"] == 4
    assert [step["node"] for step in body["attack_vector"]] == [
        "srv-web",
        "CVE-2023-38606",
        "deploy_user",
        "srv-internal",
        "db-production",
    ]
    assert body["chokepoints"] == ["deploy_user", "srv-internal"]


def test_integration_critical_nodes_ranks_deploy_user(
    live_client: TestClient,
) -> None:
    """Verifies chokepoint ranking returns deploy_user as a top critical node."""
    live_client.post("/api/v1/scenarios/seed?scenario_name=fintech_compromise")

    response = live_client.get("/api/v1/critical-nodes?limit=5")

    assert response.status_code == 200
    body = response.json()
    assert body["total_analyzed"] == 8
    assert len(body["top_chokepoints"]) >= 1
    assert body["top_chokepoints"][0]["node_id"] == "deploy_user"
    assert body["top_chokepoints"][0]["type"] == "User"


def test_integration_secure_segmented_scenario_blocks_attack_path(
    live_client: TestClient,
) -> None:
    """Verifies negative test: segmented architecture has no public attack path."""
    seed_response = live_client.post(
        "/api/v1/scenarios/seed?scenario_name=scenario_secure_segmented"
    )
    assert seed_response.status_code == 200
    assert (
        seed_response.json()["scenario_name"] == "Fintech Segmented Secure Architecture"
    )

    response = live_client.post(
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


def test_integration_custom_scenario_body_seed_and_direct_access(
    live_client: TestClient,
) -> None:
    """Verifies custom JSON scenario ingestion and direct host-to-asset path."""
    custom_scenario = {
        "scenario_name": "Integration Direct Access",
        "version": "1.0",
        "hosts": [
            {
                "id": "srv-app",
                "name": "Internal App",
                "ip": "10.0.1.20",
                "is_exposed": False,
            }
        ],
        "critical_assets": [
            {
                "id": "vault-prod",
                "name": "Secrets Vault",
                "asset_type": "SECRET_VAULT",
                "business_impact": "CATASTROPHIC",
            }
        ],
        "relationships": [
            {"source": "srv-app", "type": "ACCESSES", "target": "vault-prod"}
        ],
    }

    seed_response = live_client.post("/api/v1/scenarios/seed", json=custom_scenario)
    assert seed_response.status_code == 200

    path_response = live_client.post(
        "/api/v1/attack-path",
        json={"start_host_id": "srv-app", "target_asset_id": "vault-prod"},
    )
    assert path_response.status_code == 200
    body = path_response.json()
    assert body["found"] is True
    assert body["hops_count"] == 1
    assert [step["node"] for step in body["attack_vector"]] == [
        "srv-app",
        "vault-prod",
    ]
    assert body["chokepoints"] == []
