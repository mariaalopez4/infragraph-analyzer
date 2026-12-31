"""Unit tests for the Neo4j GraphRepository layer using mocked sessions."""

from typing import Any
from unittest.mock import MagicMock

from infragraph.models import RelationshipType, TopologyScenario
from infragraph.repository import GraphRepository


def _build_mock_db() -> tuple[MagicMock, MagicMock]:
    """Creates a mocked Neo4jDatabase and its session context manager."""
    mock_db = MagicMock()
    mock_session = MagicMock()
    mock_db.driver.session.return_value.__enter__.return_value = mock_session
    return mock_db, mock_session


def test_seed_scenario_executes_write_transaction_and_returns_counts() -> None:
    """Verifies atomic seeding wipes old data and loads all nodes and edges."""
    mock_db, mock_session = _build_mock_db()
    mock_tx = MagicMock()

    # Execute the real _seed_transaction callback with our mocked transaction
    mock_session.execute_write.side_effect = lambda fn, scenario: fn(mock_tx, scenario)

    scenario = TopologyScenario.model_validate(
        {
            "scenario_name": "Unit Test Fintech",
            "hosts": [
                {
                    "id": "srv-web",
                    "name": "Web",
                    "ip": "203.0.113.15",
                    "is_exposed": True,
                },
                {
                    "id": "srv-internal",
                    "name": "Backend",
                    "ip": "10.0.2.40",
                    "is_exposed": False,
                },
            ],
            "vulnerabilities": [
                {
                    "cve_id": "CVE-2023-38606",
                    "severity": "CRITICAL",
                    "cvss_score": 9.8,
                    "description": "RCE",
                }
            ],
            "users": [
                {
                    "username": "deploy_user",
                    "role": "DevOps",
                    "is_privileged": True,
                }
            ],
            "critical_assets": [
                {
                    "id": "db-production",
                    "name": "Cards DB",
                    "asset_type": "DATABASE",
                    "business_impact": "CATASTROPHIC",
                }
            ],
            "relationships": [
                {"source": "srv-web", "type": "EXPOSES", "target": "CVE-2023-38606"},
                {"source": "deploy_user", "type": "HAS_SESSION", "target": "srv-web"},
                {
                    "source": "deploy_user",
                    "type": "CAN_SSH_TO",
                    "target": "srv-internal",
                },
                {
                    "source": "srv-internal",
                    "type": "ACCESSES",
                    "target": "db-production",
                },
            ],
        }
    )

    repo = GraphRepository(db=mock_db)
    summary = repo.seed_scenario(scenario)

    assert summary == {
        "hosts": 2,
        "vulnerabilities": 1,
        "users": 1,
        "critical_assets": 1,
        "relationships": 4,
    }
    mock_session.execute_write.assert_called_once()

    # 1 delete + 4 node batches + 4 relationship batches = 9 Cypher calls
    assert mock_tx.run.call_count == 9
    first_query = mock_tx.run.call_args_list[0].args[0]
    assert first_query == "MATCH (n) DETACH DELETE n"

    all_queries = " ".join(call.args[0] for call in mock_tx.run.call_args_list)
    assert "[:EXPOSES]" in all_queries
    assert "[:HAS_SESSION]" in all_queries
    assert "[:CAN_SSH_TO]" in all_queries
    assert "[:ACCESSES]" in all_queries


def test_find_attack_path_returns_steps_with_entry_vulnerability() -> None:
    """Verifies attack vector assembly, CVE insertion, and chokepoint extraction."""
    mock_db, mock_session = _build_mock_db()
    mock_record: dict[str, Any] = {
        "path_nodes": [
            {"id": "srv-web", "type": "Host", "is_exposed": True},
            {"id": "deploy_user", "type": "User", "is_exposed": False},
            {"id": "srv-internal", "type": "Host", "is_exposed": False},
            {"id": "db-production", "type": "CriticalAsset", "is_exposed": False},
        ],
        "entry_vuln": {
            "id": "CVE-2023-38606",
            "severity": "CRITICAL",
            "cvss_score": 9.8,
            "description": "Remote Code Execution",
        },
    }
    mock_session.run.return_value.single.return_value = mock_record

    repo = GraphRepository(db=mock_db)
    response = repo.find_attack_path("srv-web", "db-production")

    assert response.found is True
    assert response.hops_count == 4
    assert len(response.attack_vector) == 5
    assert [step.node for step in response.attack_vector] == [
        "srv-web",
        "CVE-2023-38606",
        "deploy_user",
        "srv-internal",
        "db-production",
    ]
    assert [step.step for step in response.attack_vector] == [1, 2, 3, 4, 5]
    assert response.attack_vector[0].action == "Entry point (Internet exposed)"
    assert "CRITICAL" in response.attack_vector[1].action
    assert response.chokepoints == ["deploy_user", "srv-internal"]


def test_find_attack_path_without_entry_vulnerability() -> None:
    """Verifies direct internal host access when no entry CVE is exposed."""
    mock_db, mock_session = _build_mock_db()
    mock_record: dict[str, Any] = {
        "path_nodes": [
            {"id": "srv-internal", "type": "Host", "is_exposed": False},
            {"id": "db-production", "type": "CriticalAsset", "is_exposed": False},
        ],
        "entry_vuln": None,
    }
    mock_session.run.return_value.single.return_value = mock_record

    repo = GraphRepository(db=mock_db)
    response = repo.find_attack_path("srv-internal", "db-production")

    assert response.found is True
    assert response.hops_count == 1
    assert len(response.attack_vector) == 2
    assert response.attack_vector[0].action == "Entry point (Internal host)"
    assert response.chokepoints == []


def test_find_attack_path_returns_not_found_when_isolated() -> None:
    """Verifies negative response when no valid attack path exists in Neo4j."""
    mock_db, mock_session = _build_mock_db()
    mock_session.run.return_value.single.return_value = None

    repo = GraphRepository(db=mock_db)
    response = repo.find_attack_path("srv-web", "db-production")

    assert response.found is False
    assert response.hops_count == 0
    assert response.attack_vector == []
    assert response.chokepoints == []


def test_get_critical_nodes_calculates_impact_and_risk_reasons() -> None:
    """Verifies chokepoint ranking, percentage clamping, and risk descriptions."""
    mock_db, mock_session = _build_mock_db()
    mock_session.run.return_value = [
        {
            "total_nodes": 8,
            "node_id": "deploy_user",
            "node_type": "User",
            "connected_count": 2,
            "reachable_assets": 1,
            "is_privileged": True,
            "is_exposed": False,
        },
        {
            "total_nodes": 8,
            "node_id": "srv-web",
            "node_type": "Host",
            "connected_count": 2,
            "reachable_assets": 0,
            "is_privileged": False,
            "is_exposed": True,
        },
    ]

    repo = GraphRepository(db=mock_db)
    response = repo.get_critical_nodes(limit=5)

    assert response.total_analyzed == 8
    assert len(response.top_chokepoints) == 2

    first = response.top_chokepoints[0]
    assert first.node_id == "deploy_user"
    assert first.type == "User"
    assert first.impact_percentage == 42.9
    assert "Privileged account" in first.risk_reason

    second = response.top_chokepoints[1]
    assert second.node_id == "srv-web"
    assert second.type == "Host"
    assert second.impact_percentage == 28.6
    assert "Internet-exposed host" in second.risk_reason


def test_get_critical_nodes_handles_empty_graph() -> None:
    """Verifies empty graph returns zero analyzed nodes and no chokepoints."""
    mock_db, mock_session = _build_mock_db()
    mock_session.run.return_value = []

    repo = GraphRepository(db=mock_db)
    response = repo.get_critical_nodes()

    assert response.total_analyzed == 0
    assert response.top_chokepoints == []


def test_get_full_graph_returns_serialized_nodes_and_edges() -> None:
    """Verifies full graph serialization, property filtering, and edge IDs."""
    mock_db, mock_session = _build_mock_db()
    node_records = [
        {
            "id": "srv-web",
            "label": "Public Web App",
            "type": "Host",
            "props": {
                "id": "srv-web",
                "name": "Public Web App",
                "ip": "203.0.113.15",
                "is_exposed": True,
            },
        },
        {
            "id": "CVE-2023-38606",
            "label": "CVE-2023-38606",
            "type": "Vulnerability",
            "props": {
                "cve_id": "CVE-2023-38606",
                "severity": "CRITICAL",
                "cvss_score": 9.8,
                "description": "RCE",
            },
        },
        {
            "id": "deploy_user",
            "label": "deploy_user",
            "type": "User",
            "props": {
                "username": "deploy_user",
                "role": "DevOps",
                "is_privileged": True,
            },
        },
    ]
    edge_records = [
        {
            "source": "srv-web",
            "rel_type": "EXPOSES",
            "target": "CVE-2023-38606",
        },
        {
            "source": "deploy_user",
            "rel_type": "HAS_SESSION",
            "target": "srv-web",
        },
    ]
    mock_session.run.side_effect = [node_records, edge_records]

    repo = GraphRepository(db=mock_db)
    response = repo.get_full_graph()

    assert len(response.nodes) == 3
    assert response.nodes[0].id == "srv-web"
    assert response.nodes[0].label == "Public Web App"
    assert response.nodes[0].type == "Host"
    assert response.nodes[0].properties == {"ip": "203.0.113.15", "is_exposed": True}

    assert response.nodes[1].properties == {
        "severity": "CRITICAL",
        "cvss_score": 9.8,
        "description": "RCE",
    }
    assert response.nodes[2].properties == {"role": "DevOps", "is_privileged": True}

    assert len(response.edges) == 2
    assert response.edges[0].id == "srv-web->EXPOSES->CVE-2023-38606"
    assert response.edges[0].type == RelationshipType.EXPOSES
    assert response.edges[1].id == "deploy_user->HAS_SESSION->srv-web"
    assert response.edges[1].type == RelationshipType.HAS_SESSION
    assert mock_session.run.call_count == 2


def test_get_full_graph_handles_empty_graph() -> None:
    """Verifies empty Neo4j database returns empty nodes and edges lists."""
    mock_db, mock_session = _build_mock_db()
    mock_session.run.side_effect = [[], []]

    repo = GraphRepository(db=mock_db)
    response = repo.get_full_graph()

    assert response.nodes == []
    assert response.edges == []
