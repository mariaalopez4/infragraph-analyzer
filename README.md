# InfraGraph Analyzer

[![Release](https://img.shields.io/github/v/release/mariaalopez4/infragraph-analyzer)](https://github.com/mariaalopez4/infragraph-analyzer/releases)
![Python](https://img.shields.io/badge/Python-3.11%2B-3776AB?logo=python&logoColor=white)
![FastAPI](https://img.shields.io/badge/FastAPI-009688?logo=fastapi&logoColor=white)
![Neo4j](https://img.shields.io/badge/Neo4j-4581C3?logo=neo4j&logoColor=white)
[![License: MIT](https://img.shields.io/github/license/mariaalopez4/infragraph-analyzer)](LICENSE)

Graph-based infrastructure attack path analysis and lateral movement engine built with Neo4j and FastAPI.

## Problem Statement

In modern infrastructure, security vulnerabilities rarely occur in a vacuum. A low-severity vulnerability on a public web server, an active deployment credential left in memory, and an overly permissive internal SSH rule can be chained together into a complete breach path:

```mermaid
graph LR
    H1["(:Host {name: 'srv-web'})"] -->|EXPOSES| V["(:Vulnerability {cve: 'CVE-2023-38606'})"]
    U["(:User {username: 'deploy_user'})"] -->|HAS_SESSION| H1
    U -->|CAN_SSH_TO| H2["(:Host {name: 'srv-internal'})"]
    H2 -->|ACCESSES| CA["(:CriticalAsset {name: 'db-production'})"]
```

Relational queries struggle to compute multi-hop reachability across large networks. InfraGraph Analyzer models hosts, credentials, vulnerabilities, and assets as a directed graph in Neo4j to compute deterministic shortest attack paths, identify high-centrality chokepoints, and evaluate defense-in-depth segmentation.

## Project Status

This repository implements the **v1 MVP Core** (`v1.0.0`): deterministic shortest-path and chokepoint analysis in Neo4j, declarative JSON scenario ingestion, FastAPI REST endpoints with OpenAPI/Swagger documentation, unit test coverage, and zero-friction Docker Compose deployment.

Detailed specifications:
* [Market Benchmark and Scope (Phase 1)](docs/phase_1_benchmark_uvp.md)
* [Product Requirements and Data Model Specification (Phase 2)](docs/phase_2_prd_data_model.md)
* [v2.0 Interactive UI, What-If Simulator, GraphRAG & MCP Specification (Phase 3)](docs/phase_3_v2_ui_graphrag.md)

## Quickstart (Docker Compose)

**Prerequisites:** [Git](https://git-scm.com/) and [Docker](https://docs.docker.com/get-docker/) (with Docker Compose) installed and running.

1. **Clone the repository and enter the project directory:**
```bash
git clone https://github.com/mariaalopez4/infragraph-analyzer.git
cd infragraph-analyzer
```

2. **Create your local environment file from the template:**
```bash
cp .env.example .env
```
*(Uses preconfigured local development defaults for Neo4j and FastAPI; `.env` is ignored by Git.)*

3. **Build and start Neo4j + FastAPI** (automatically seeds the default `fintech_compromise.json` scenario):
```bash
docker compose up -d --build
```

Once both containers report `healthy` (check with `docker compose ps`):
* **Swagger UI (Interactive API Docs):** http://localhost:8000/docs
* **Health Check:** `GET http://localhost:8000/api/v1/health`
* **Neo4j Browser:** http://localhost:7474

To stop the containers when finished:
```bash
docker compose down
```

### Try It with `curl`

1. **Calculate shortest attack path** (preloaded Fintech scenario):
```bash
curl -X POST http://localhost:8000/api/v1/attack-path \
  -H "Content-Type: application/json" \
  -d '{"start_host_id": "srv-web", "target_asset_id": "db-production"}'
```

2. **Inspect top infrastructure chokepoints:**
```bash
curl "http://localhost:8000/api/v1/critical-nodes?limit=5"
```

3. **Switch to the segmented secure scenario (negative test):**
```bash
curl -X POST "http://localhost:8000/api/v1/scenarios/seed?scenario_name=scenario_secure_segmented"
```

### Local Development & Validation

Install the package with development dependencies in a Python 3.11+ virtual environment:

```bash
pip install -e ".[dev]"
ruff check .
ruff format --check .
pytest
```
*(Unit tests run without external services; end-to-end Neo4j integration tests execute automatically when Neo4j is running locally and skip cleanly otherwise.)*

## API Endpoints

| Method | Endpoint | Description |
| :--- | :--- | :--- |
| `GET` | `/api/v1/health` | Verifies API liveness and Neo4j connectivity (`200` / `503`). |
| `POST` | `/api/v1/attack-path` | Computes the shortest valid attack path from an entry host to a critical asset. |
| `GET` | `/api/v1/critical-nodes` | Ranks hosts and users by critical asset reach and graph connectivity. |
| `POST` | `/api/v1/scenarios/seed` | Atomically loads a built-in scenario (`?scenario_name=...`) or custom JSON body into Neo4j. |

### Attack Path Audit (`POST /api/v1/attack-path`)

Analyzes whether a lateral movement path exists between an initial entry host and a targeted crown jewel.

**Request:**
```json
{
  "start_host_id": "srv-web",
  "target_asset_id": "db-production"
}
```

**Response:**
```json
{
  "found": true,
  "hops_count": 4,
  "attack_vector": [
    { "step": 1, "node": "srv-web", "type": "Host", "action": "Entry point (Internet exposed)" },
    { "step": 2, "node": "CVE-2023-38606", "type": "Vulnerability", "action": "Exploitation of CRITICAL CVE (CVSS 9.8) allows session theft" },
    { "step": 3, "node": "deploy_user", "type": "User", "action": "Compromised credential used for lateral pivot" },
    { "step": 4, "node": "srv-internal", "type": "Host", "action": "Lateral SSH movement to internal host" },
    { "step": 5, "node": "db-production", "type": "CriticalAsset", "action": "Target critical asset reached (Data breach achieved)" }
  ],
  "chokepoints": ["deploy_user", "srv-internal"]
}
```

## Architecture and Technology Choices

* **Runtime:** Python 3.11+
* **REST API:** FastAPI with modular routers and strict Pydantic v2 validation.
* **Graph Database:** Neo4j Community Edition via the official Python driver, using Cypher graph traversal algorithms.
* **Code Quality:** Ruff for linting and formatting, pytest for unit and integration testing.
* **Containerization:** Docker Compose for reproducible local deployment with seeded scenario datasets.

## Development Roadmap

### Phase 1: Specifications (Completed)
- [x] Architecture design and comparative benchmark (`docs/phase_1_benchmark_uvp.md`).
- [x] Domain model and API contract specifications (`docs/phase_2_prd_data_model.md`).

### Phase 2: Core Engine & REST API (Completed)
- [x] Pydantic v2 schemas for domain entities (`Host`, `Vulnerability`, `User`, `CriticalAsset`).
- [x] Declarative JSON scenario loader (`scenarios/` test fixtures).
- [x] Neo4j graph repository and Cypher shortest-path algorithms.
- [x] FastAPI endpoints: `/api/v1/health`, `/api/v1/attack-path`, `/api/v1/critical-nodes`, and `/api/v1/scenarios/seed`.
- [x] Docker Compose setup with automated seed data loading and healthchecks.
- [x] Unit test suite covering models, config, DB lifecycle, loader, repository, and REST API.
- [x] Live Neo4j integration test suite with pytest.

### Phase 3: Interactive Platform, GraphRAG & MCP (v2.0 — In Progress)
- [ ] **v2.1:** Interactive graph topology web visualizer (Cytoscape.js served by FastAPI).
- [ ] **v2.2:** Non-destructive What-If mitigation simulator (`POST /api/v1/simulate-mitigation`) and multi-path scenario.
- [ ] **v2.3:** Grounded MITRE ATT&CK GraphRAG remediation engine using Neo4j native Vector Index.
- [ ] **v2.4:** Deterministic MCP server exposing verified graph analysis operations to AI agents.

## License

MIT License. See [LICENSE](LICENSE) for details.
