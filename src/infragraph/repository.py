"""Graph repository layer for Neo4j ingestion and attack-path queries.

Translates validated Pydantic domain models into parameterized Cypher queries
using the Neo4j driver managed by Neo4jDatabase.
"""

from collections import defaultdict
from typing import Any

from neo4j import ManagedTransaction

from infragraph.db import Neo4jDatabase
from infragraph.models import (
    AttackPathResponse,
    AttackStep,
    ChokepointDetail,
    CriticalNodesResponse,
    GraphEdge,
    GraphNode,
    GraphResponse,
    RelationshipType,
    TopologyScenario,
)

# Parameterized Cypher templates for each allowed relationship type.
# Cypher does not permit dynamic relationship type parameters ([:$type]),
# so we map each enum member explicitly to prevent Cypher injection.
_RELATIONSHIP_QUERIES: dict[RelationshipType, str] = {
    RelationshipType.EXPOSES: """
        UNWIND $rels AS r
        MATCH (src:Host {id: r.source}), (dst:Vulnerability {cve_id: r.target})
        MERGE (src)-[:EXPOSES]->(dst)
    """,
    RelationshipType.HAS_SESSION: """
        UNWIND $rels AS r
        MATCH (src:User {username: r.source}), (dst:Host {id: r.target})
        MERGE (src)-[:HAS_SESSION]->(dst)
    """,
    RelationshipType.CAN_SSH_TO: """
        UNWIND $rels AS r
        MATCH (src:User {username: r.source}), (dst:Host {id: r.target})
        MERGE (src)-[:CAN_SSH_TO]->(dst)
    """,
    RelationshipType.ACCESSES: """
        UNWIND $rels AS r
        MATCH (src:Host {id: r.source}), (dst:CriticalAsset {id: r.target})
        MERGE (src)-[:ACCESSES]->(dst)
    """,
}

_ATTACK_PATH_QUERY = """
MATCH (start:Host {id: $start_host_id}), (target:CriticalAsset {id: $target_asset_id})
MATCH p = SHORTEST 1 (start)
    ((:Host)<-[:HAS_SESSION]-(:User)-[:CAN_SSH_TO]->(:Host))*
    (:Host)-[:ACCESSES]->(target)
OPTIONAL MATCH (start)-[:EXPOSES]->(v:Vulnerability)
WITH p, v
ORDER BY v.cvss_score DESC
WITH p, head(collect(v)) AS entry_vuln
RETURN
    [n IN nodes(p) | {
        id: coalesce(n.id, n.username, n.cve_id),
        type: head(labels(n)),
        is_exposed: coalesce(n.is_exposed, false)
    }] AS path_nodes,
    CASE
        WHEN entry_vuln IS NOT NULL THEN {
            id: entry_vuln.cve_id,
            severity: entry_vuln.severity,
            cvss_score: entry_vuln.cvss_score,
            description: entry_vuln.description
        }
        ELSE null
    END AS entry_vuln
"""

_CRITICAL_NODES_QUERY = """
MATCH (all_nodes)
WITH count(all_nodes) AS total_nodes
MATCH (n)
WHERE n:Host OR n:User
OPTIONAL MATCH (n)-[:HAS_SESSION|CAN_SSH_TO|ACCESSES|EXPOSES]-(neighbor)
WITH total_nodes, n, count(DISTINCT neighbor) AS connected_count
OPTIONAL MATCH (n)-[:CAN_SSH_TO|ACCESSES*1..6]->(asset:CriticalAsset)
WITH total_nodes, n, connected_count, count(DISTINCT asset) AS reachable_assets
RETURN
    total_nodes,
    coalesce(n.id, n.username) AS node_id,
    head(labels(n)) AS node_type,
    connected_count,
    reachable_assets,
    coalesce(n.is_privileged, false) AS is_privileged,
    coalesce(n.is_exposed, false) AS is_exposed
ORDER BY
    reachable_assets DESC,
    is_privileged DESC,
    connected_count DESC,
    node_id ASC
LIMIT $limit
"""


_FULL_GRAPH_NODES_QUERY = """
MATCH (n)
WHERE n:Host OR n:Vulnerability OR n:User OR n:CriticalAsset
RETURN
    coalesce(n.id, n.username, n.cve_id) AS id,
    coalesce(n.name, n.username, n.cve_id) AS label,
    head(labels(n)) AS type,
    properties(n) AS props
ORDER BY type ASC, id ASC
"""

_FULL_GRAPH_EDGES_QUERY = """
MATCH (src)-[r:EXPOSES|HAS_SESSION|CAN_SSH_TO|ACCESSES]->(dst)
WHERE (src:Host OR src:Vulnerability OR src:User OR src:CriticalAsset)
  AND (dst:Host OR dst:Vulnerability OR dst:User OR dst:CriticalAsset)
RETURN
    coalesce(src.id, src.username, src.cve_id) AS source,
    type(r) AS rel_type,
    coalesce(dst.id, dst.username, dst.cve_id) AS target
ORDER BY source ASC, rel_type ASC, target ASC
"""

_NODE_IDENTITY_KEYS = frozenset({"id", "name", "username", "cve_id"})


def _build_step_action(node_type: str, is_entry: bool, is_exposed: bool) -> str:
    """Builds a human-readable security action label for a step in an attack path."""
    if is_entry:
        return (
            "Entry point (Internet exposed)"
            if is_exposed
            else "Entry point (Internal host)"
        )
    if node_type == "User":
        return "Compromised credential used for lateral pivot"
    if node_type == "Host":
        return "Lateral SSH movement to internal host"
    if node_type == "CriticalAsset":
        return "Target critical asset reached (Data breach achieved)"
    return "Attack step traversed"


def _build_risk_reason(
    node_type: str,
    reachable_assets: int,
    connected_count: int,
    is_privileged: bool,
    is_exposed: bool,
) -> str:
    """Generates a deterministic risk explanation for a chokepoint node."""
    if node_type == "User":
        prefix = "Privileged account" if is_privileged else "User account"
        if reachable_assets > 0:
            return (
                f"{prefix} with lateral reach to {reachable_assets} critical asset(s)"
            )
        return f"{prefix} with {connected_count} active host connection(s)"

    prefix = "Internet-exposed host" if is_exposed else "Internal host"
    if reachable_assets > 0:
        return (
            f"{prefix} with access to {reachable_assets} critical asset(s) "
            f"and {connected_count} direct connection(s)"
        )
    return f"{prefix} with {connected_count} direct graph connection(s)"


class GraphRepository:
    """Executes Neo4j graph ingestion and deterministic security analysis queries."""

    def __init__(self, db: Neo4jDatabase) -> None:
        self._db = db

    def seed_scenario(self, scenario: TopologyScenario) -> dict[str, int]:
        """Replaces the Neo4j graph with the provided TopologyScenario atomically.

        Args:
            scenario: Validated TopologyScenario to load into Neo4j.

        Returns:
            Summary counts of loaded nodes and relationships.
        """
        with self._db.driver.session() as session:
            return session.execute_write(self._seed_transaction, scenario)

    @staticmethod
    def _seed_transaction(
        tx: ManagedTransaction, scenario: TopologyScenario
    ) -> dict[str, int]:
        """Writes all scenario entities and relationships in a single transaction."""
        tx.run("MATCH (n) DETACH DELETE n")

        if scenario.hosts:
            tx.run(
                """
                UNWIND $hosts AS h
                MERGE (n:Host {id: h.id})
                SET n.name = h.name, n.ip = h.ip, n.is_exposed = h.is_exposed
                """,
                hosts=[host.model_dump() for host in scenario.hosts],
            )

        if scenario.vulnerabilities:
            tx.run(
                """
                UNWIND $vulnerabilities AS v
                MERGE (n:Vulnerability {cve_id: v.cve_id})
                SET n.severity = v.severity,
                    n.cvss_score = v.cvss_score,
                    n.description = v.description
                """,
                vulnerabilities=[
                    vuln.model_dump(mode="json") for vuln in scenario.vulnerabilities
                ],
            )

        if scenario.users:
            tx.run(
                """
                UNWIND $users AS u
                MERGE (n:User {username: u.username})
                SET n.role = u.role, n.is_privileged = u.is_privileged
                """,
                users=[user.model_dump() for user in scenario.users],
            )

        if scenario.critical_assets:
            tx.run(
                """
                UNWIND $assets AS a
                MERGE (n:CriticalAsset {id: a.id})
                SET n.name = a.name,
                    n.asset_type = a.asset_type,
                    n.business_impact = a.business_impact
                """,
                assets=[
                    asset.model_dump(mode="json") for asset in scenario.critical_assets
                ],
            )

        grouped_rels: dict[RelationshipType, list[dict[str, str]]] = defaultdict(list)
        for rel in scenario.relationships:
            grouped_rels[rel.type].append({"source": rel.source, "target": rel.target})

        for rel_type, rel_items in grouped_rels.items():
            tx.run(_RELATIONSHIP_QUERIES[rel_type], rels=rel_items)

        return {
            "hosts": len(scenario.hosts),
            "vulnerabilities": len(scenario.vulnerabilities),
            "users": len(scenario.users),
            "critical_assets": len(scenario.critical_assets),
            "relationships": len(scenario.relationships),
        }

    def find_attack_path(
        self, start_host_id: str, target_asset_id: str
    ) -> AttackPathResponse:
        """Finds the shortest valid attack path from a host to a critical asset.

        Args:
            start_host_id: Identifier of the starting Host node.
            target_asset_id: Identifier of the target CriticalAsset node.

        Returns:
            AttackPathResponse describing whether a path exists, its steps,
            and intermediate chokepoints.
        """
        with self._db.driver.session() as session:
            result = session.run(
                _ATTACK_PATH_QUERY,
                start_host_id=start_host_id,
                target_asset_id=target_asset_id,
            )
            record = result.single()

        if record is None:
            return AttackPathResponse(
                found=False,
                hops_count=0,
                attack_vector=[],
                chokepoints=[],
            )

        path_nodes: list[dict[str, Any]] = record["path_nodes"]
        entry_vuln: dict[str, Any] | None = record["entry_vuln"]

        steps: list[AttackStep] = []
        step_number = 1

        for index, node in enumerate(path_nodes):
            is_entry = index == 0
            steps.append(
                AttackStep(
                    step=step_number,
                    node=node["id"],
                    type=node["type"],
                    action=_build_step_action(
                        node_type=node["type"],
                        is_entry=is_entry,
                        is_exposed=bool(node.get("is_exposed", False)),
                    ),
                )
            )
            step_number += 1

            # Include the highest-severity CVE exposed on the entry host
            # immediately after the entry step to mirror the exploitation chain.
            if is_entry and entry_vuln is not None:
                steps.append(
                    AttackStep(
                        step=step_number,
                        node=entry_vuln["id"],
                        type="Vulnerability",
                        action=(
                            f"Exploitation of {entry_vuln['severity']} CVE "
                            f"(CVSS {entry_vuln['cvss_score']}) allows session theft"
                        ),
                    )
                )
                step_number += 1

        # Chokepoints are the intermediate nodes between entry host and target asset.
        chokepoints = [node["id"] for node in path_nodes[1:-1]]

        return AttackPathResponse(
            found=True,
            hops_count=len(steps) - 1,
            attack_vector=steps,
            chokepoints=chokepoints,
        )

    def get_critical_nodes(self, limit: int = 5) -> CriticalNodesResponse:
        """Computes top chokepoint nodes ranked by asset reach and connectivity.

        Args:
            limit: Maximum number of chokepoints to return.

        Returns:
            CriticalNodesResponse with total analyzed nodes and ranked chokepoints.
        """
        with self._db.driver.session() as session:
            result = session.run(_CRITICAL_NODES_QUERY, limit=limit)
            records = list(result)

        if not records:
            return CriticalNodesResponse(total_analyzed=0, top_chokepoints=[])

        total_analyzed = int(records[0]["total_nodes"])
        denominator = max(total_analyzed - 1, 1)
        top_chokepoints: list[ChokepointDetail] = []

        for record in records:
            connected_count = int(record["connected_count"])
            reachable_assets = int(record["reachable_assets"])
            raw_impact = ((connected_count + reachable_assets) / denominator) * 100.0
            impact_percentage = round(min(raw_impact, 100.0), 1)

            top_chokepoints.append(
                ChokepointDetail(
                    node_id=record["node_id"],
                    type=record["node_type"],
                    impact_percentage=impact_percentage,
                    risk_reason=_build_risk_reason(
                        node_type=record["node_type"],
                        reachable_assets=reachable_assets,
                        connected_count=connected_count,
                        is_privileged=bool(record["is_privileged"]),
                        is_exposed=bool(record["is_exposed"]),
                    ),
                )
            )

        return CriticalNodesResponse(
            total_analyzed=total_analyzed,
            top_chokepoints=top_chokepoints,
        )

    def get_full_graph(self) -> GraphResponse:
        """Returns all infrastructure nodes and directed edges stored in Neo4j.

        Explicitly restricts results to infrastructure entity labels so auxiliary
        knowledge nodes (such as MITRE ATT&CK entries) are excluded from the UI
        topology view.

        Returns:
            GraphResponse formatted for interactive rendering in Cytoscape.js.
        """
        with self._db.driver.session() as session:
            node_records = list(session.run(_FULL_GRAPH_NODES_QUERY))
            edge_records = list(session.run(_FULL_GRAPH_EDGES_QUERY))

        nodes = [
            GraphNode(
                id=record["id"],
                label=record["label"],
                type=record["type"],
                properties={
                    key: value
                    for key, value in dict(record["props"] or {}).items()
                    if key not in _NODE_IDENTITY_KEYS
                },
            )
            for record in node_records
        ]

        edges = [
            GraphEdge(
                id=f"{record['source']}->{record['rel_type']}->{record['target']}",
                source=record["source"],
                target=record["target"],
                type=RelationshipType(record["rel_type"]),
            )
            for record in edge_records
        ]

        return GraphResponse(nodes=nodes, edges=edges)
