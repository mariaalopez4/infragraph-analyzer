# Fase 3: Especificación v2.0 — Visualizador Web, Simulador What-If, GraphRAG MITRE y MCP

> **Proyecto:** InfraGraph Analyzer  
> **Versión objetivo:** 2.0.0  
> **Prerrequisito cumplido:** v1.0.0 (MVP Core: modelo Neo4j, loader JSON, motor determinista, API FastAPI, Docker Compose y 54 tests pasando).  
> **Estado:** Aprobado para Implementación por Hitos (v2.1 → v2.4)

---

## 1. Visión y Estrategia de Entrega por Hitos (v2.1 → v2.4)

Para mantener el avance atómico, limpio y 100% verificable, la **v2.0** se divide en **cuatro hitos secuenciales** construidos sobre el motor determinista de la v1. Cada hito deja la aplicación completamente operativa, probada y desplegable con `docker compose up -d --build`:

```mermaid
graph LR
    subgraph "Clientes"
        UI["UI Web Ligera<br/>(HTML/CSS/JS + Cytoscape.js)"]
        AGENT["Agente IA / Cliente MCP<br/>(Claude, Cursor, Antigravity)"]
    end

    subgraph "Contenedor FastAPI + MCP"
        STATIC["StaticFiles (/)"]
        API["REST API (/api/v1/...)"]
        MCP["MCP Server<br/>(mcp_server.py)"]
        REPO["GraphRepository<br/>(Cypher determinista + What-If)"]
        EXP["ExplainerService<br/>(GraphRAG MITRE: Mock / Gemini / OpenAI)"]
    end

    subgraph "Contenedor Neo4j 5.26"
        DB["Grafo de Infraestructura<br/>+ Catálogo MITRE ATT&CK<br/>+ Vector Index nativo"]
    end

    UI -- "GET /" --> STATIC
    UI -- "/graph, /attack-path,<br/>/simulate-mitigation, /explain-path" --> API
    AGENT -- "MCP Tools (stdio)" --> MCP
    API --> REPO
    API --> EXP
    MCP --> REPO
    MCP --> EXP
    REPO --> DB
    EXP -- "Usa ruta verificada + MITRE<br/>(sin Text-to-Cypher)" --> REPO
```

### Decisiones de Arquitectura Acordadas

| Decisión | Elección | Motivo |
| :--- | :--- | :--- |
| **Orden de construcción** | **v2.1 UI** → **v2.2 What-If** → **v2.3 GraphRAG MITRE** → **v2.4 MCP** | Entrega valor visual rápido, añade simulación determinista real, fundamenta la IA con MITRE ATT&CK en Neo4j y remata exponiendo herramientas seguras por MCP. |
| **Stack de Frontend** | **HTML/CSS/JS ligero + Cytoscape.js** servido por FastAPI | Cero complejidad extra de Node/npm/contenedores; un único `docker compose up` sirve la API y la web en `http://localhost:8000/`. |
| **Simulación What-If** | **Consultas Cypher no destructivas** (`$excluded_nodes`, `$excluded_edges`) | Recalcula rutas alternativas al instante sin mutar ni corromper el grafo almacenado en Neo4j. |
| **GraphRAG + Vector Index** | **Catálogo MITRE ATT&CK en Neo4j 5.26** + embeddings ligeros (`mock` offline + `gemini`/`openai` opcional) | Aprovecha `CREATE VECTOR INDEX` nativo de Neo4j Community sin inflar Docker con PyTorch ni exigir API keys para demos o tests. |
| **Text-to-Cypher** | **Descartado explícitamente** | Tanto la API como el servidor MCP exponen consultas parametrizadas y deterministas; ningún LLM genera Cypher libre. |

---

## 2. Hito v2.1 — Visualizador Web Interactivo (UI)

### 2.1. Nuevos Endpoints de Soporte en la API

Añadimos dos endpoints de solo lectura al router existente (`/api/v1`) para alimentar el visor sin hardcodear datos en el frontend:

#### `GET /api/v1/graph`
Devuelve todos los nodos y relaciones de infraestructura actualmente cargados en Neo4j en un formato listo para Cytoscape.js.

* **Response Body (`200 OK`):**
```json
{
  "nodes": [
    {
      "id": "srv-web",
      "label": "Public Web App",
      "type": "Host",
      "properties": { "ip": "203.0.113.15", "is_exposed": true }
    },
    {
      "id": "CVE-2023-38606",
      "label": "CVE-2023-38606",
      "type": "Vulnerability",
      "properties": { "severity": "CRITICAL", "cvss_score": 9.8 }
    }
  ],
  "edges": [
    {
      "id": "srv-web->EXPOSES->CVE-2023-38606",
      "source": "srv-web",
      "target": "CVE-2023-38606",
      "type": "EXPOSES"
    }
  ]
}
```

#### `GET /api/v1/scenarios`
Lista los escenarios JSON declarativos disponibles en `scenarios/` reutilizando `list_available_scenarios()` de `loader.py`.

* **Response Body (`200 OK`):**
```json
{
  "scenarios": [
    "fintech_compromise.json",
    "scenario_secure_segmented.json"
  ]
}
```

### 2.2. Interfaz Web (`src/infragraph/static/`)

Servida directamente por FastAPI en `http://localhost:8000/` (manteniendo Swagger intacto en `/docs`):

* **`index.html`:** estructura limpia en dos columnas (lienzo del grafo a la izquierda + panel de control/resultados a la derecha).
* **`styles.css`:** tema oscuro orientado a ciberseguridad con leyenda de colores por entidad:
  * `Host` (azul, con borde destacado si `is_exposed: true`)
  * `Vulnerability` (naranja/ámbar)
  * `User` (morado, con indicador si `is_privileged: true`)
  * `CriticalAsset` (rojo/dorado tipo "joya de la corona")
* **`app.js`:** lógica de cliente usando `fetch()` + **Cytoscape.js**:
  1. **Carga inicial:** consulta `GET /api/v1/scenarios`, `GET /api/v1/graph` y `GET /api/v1/critical-nodes`, dibuja el grafo y rellena los desplegables de *Host origen* y *Activo crítico*.
  2. **Cambio de escenario:** al elegir otro escenario y pulsar **"Cargar escenario"**, llama a `POST /api/v1/scenarios/seed?scenario_name=...` y recarga el grafo automáticamente.
  3. **Simulación de ruta de ataque:** al pulsar **"Analizar ruta"**, llama a `POST /api/v1/attack-path`:
     * Si `found: true`: ilumina en rojo los nodos y aristas del camino de ataque, marca los *chokepoints* y muestra los pasos numerados.
     * Si `found: false`: muestra un estado verde de **"Sin ruta de ataque detectada (arquitectura segmentada)"**.
  4. **Inspector de nodos:** al hacer clic en cualquier nodo del grafo, muestra sus propiedades reales (`ip`, `cvss_score`, `is_privileged`, `business_impact`, etc.).

---

## 3. Hito v2.2 — Simulador *What-If* de Mitigación en Vivo

### 3.1. Qué resuelve

Permite a un ingeniero de seguridad responder al instante: *"¿Si revoco esta sesión, parcheo este servidor o corto esta regla SSH, el activo crítico queda protegido o el atacante tiene un camino alternativo?"*

### 3.2. Nuevo Escenario Multi-Ruta

Añadimos `scenarios/enterprise_redundant_paths.json` con **dos rutas de ataque paralelas** hacia `db-production` (una ruta más corta vía `deploy_user → srv-internal` y una ruta alternativa vía `backup_admin → srv-backup`). Así se demuestra visualmente cómo mitigar un solo nodo revela una ruta secundaria que antes pasaba desapercibida.

### 3.3. Nuevo Endpoint: `POST /api/v1/simulate-mitigation`

Ejecuta el algoritmo `SHORTEST 1` en modo **solo lectura** (sin borrar nada en Neo4j), filtrando los nodos y aristas deshabilitados en la simulación y comparando el estado *antes* vs. *después*.

* **Request Body:**
```json
{
  "start_host_id": "srv-web",
  "target_asset_id": "db-production",
  "excluded_node_ids": ["deploy_user"],
  "excluded_edges": [
    { "source": "backup_admin", "target": "srv-backup", "type": "CAN_SSH_TO" }
  ]
}
```
* **Response Body (`200 OK`):**
```json
{
  "baseline_path": { "found": true, "hops_count": 4, "attack_vector": ["..."], "chokepoints": ["deploy_user", "srv-internal"] },
  "simulated_path": { "found": false, "hops_count": 0, "attack_vector": [], "chokepoints": [] },
  "mitigation_effective": true,
  "alternative_path_found": false,
  "excluded_node_ids": ["deploy_user"],
  "excluded_edges": [
    { "source": "backup_admin", "target": "srv-backup", "type": "CAN_SSH_TO" }
  ],
  "summary": "Target asset 'db-production' is isolated after applying the simulated mitigations."
}
```

### 3.4. Interacción en la UI

* Al seleccionar cualquier nodo o arista en Cytoscape.js aparece el botón **"Simular mitigación"** (toggle).
* Los elementos mitigados se atenúan visualmente (estilo tachado/discontinuo) y Neo4j recalcula al instante:
  * **Verde:** activo aislado (`mitigation_effective: true`).
  * **Ámbar/Rojo:** alerta de **ruta alternativa detectada** (`alternative_path_found: true`), iluminando el nuevo camino de ataque en el grafo.
* Botón **"Restablecer simulación"** para volver al estado real del grafo con un clic.

---

## 4. Hito v2.3 — GraphRAG Real con MITRE ATT&CK y Vector Index en Neo4j

### 4.1. Conocimiento Fundamentado en Neo4j (Sin Alucinaciones)

En lugar de pedirle a un LLM que invente recomendaciones desde cero, almacenamos un catálogo curado de **MITRE ATT&CK** dentro del propio Neo4j (`5.26-community`):

* Nodos `:MitreKnowledge` (con `technique_id`, `mitigation_id`, `title`, `category`, `guidance`, `embedding`).
* **Vector Index nativo de Neo4j** (`CREATE VECTOR INDEX mitre_knowledge_embedding_idx IF NOT EXISTS ...`) consultado mediante `db.index.vector.queryNodes(...)` para recuperar las fichas MITRE más relevantes para los pasos reales del ataque (explotación de CVE expuesto, robo de sesión activa, movimiento lateral por SSH, acceso a base de datos).
* **Cero peso extra en Docker:** las fichas MITRE incluyen embeddings ligeros precalculados para que el Vector Index funcione **100% offline, rápido y gratis** en modo `mock` y en `pytest`, y soporta además generación de respuestas con `gemini` o `openai` configurando `.env`.

### 4.2. Flujo Determinista + GraphRAG

```mermaid
sequenceDiagram
    participant U as Usuario / UI
    participant API as FastAPI (/explain-path)
    participant Neo as Neo4j (GraphRepository)
    participant AI as ExplainerService (Mock/Gemini/OpenAI)

    U->>API: POST /api/v1/explain-path {start_host_id, target_asset_id}
    API->>Neo: find_attack_path(start, target)
    Neo-->>API: AttackPathResponse (ruta verificada + chokepoints)
    API->>Neo: retrieve_mitre_guidance(path_context) [Vector Index]
    Neo-->>API: Fichas MITRE ATT&CK recuperadas (T1190, T1021.004, M1026...)
    API->>AI: explain(attack_path, mitre_references)
    AI-->>API: Resumen ejecutivo + walkthrough + remediación fundamentada
    API-->>U: AttackPathExplanationResponse (200 OK)
```

* Si `found` es `false`, el explicador devuelve directamente una validación positiva confirmando que la segmentación bloquea el movimiento lateral (sin consumir llamadas a LLM).

### 4.3. Nuevo Endpoint: `POST /api/v1/explain-path`

* **Request Body:** reutiliza `AttackPathRequest` (`start_host_id`, `target_asset_id`).
* **Response Body (`200 OK`):**
```json
{
  "attack_path": {
    "found": true,
    "hops_count": 4,
    "attack_vector": [ "..." ],
    "chokepoints": ["deploy_user", "srv-internal"]
  },
  "provider": "mock",
  "mitre_references": [
    {
      "technique_id": "T1190",
      "mitigation_id": "M1051",
      "title": "Exploit Public-Facing Application — Update Software",
      "score": 0.94
    },
    {
      "technique_id": "T1021.004",
      "mitigation_id": "M1026",
      "title": "Remote Services: SSH — Privileged Account Management",
      "score": 0.91
    }
  ],
  "executive_summary": "A 4-hop attack path connects Internet-exposed host 'srv-web' to critical asset 'db-production' via CVE-2023-38606 and credential pivot on 'deploy_user'.",
  "technical_walkthrough": [
    "Step 1-2: Attacker exploits CRITICAL vulnerability CVE-2023-38606 on exposed host 'srv-web' (MITRE T1190).",
    "Step 3-4: Active session of privileged user 'deploy_user' enables lateral SSH pivot to 'srv-internal' (MITRE T1021.004).",
    "Step 5: From 'srv-internal', direct network access compromises 'db-production'."
  ],
  "remediation_steps": [
    {
      "priority": "P0",
      "target_node": "deploy_user",
      "mitre_id": "M1026",
      "action": "Revoke active session on srv-web and enforce least-privilege SSH segmentation to break the chokepoint."
    },
    {
      "priority": "P1",
      "target_node": "CVE-2023-38606",
      "mitre_id": "M1051",
      "action": "Patch the vulnerable service exposed on srv-web (CVSS 9.8)."
    }
  ]
}
```

### 4.4. Configuración de Proveedores y Seguridad

Nuevas variables opcionales en `config.py` y documentadas con valores ficticios en `.env.example`:

| Variable | Valor por defecto | Descripción |
| :--- | :--- | :--- |
| `LLM_PROVIDER` | `"mock"` | Proveedor activo: `mock`, `gemini` o `openai`. |
| `LLM_MODEL` | `""` | Modelo opcional (por defecto `gemini-2.5-flash` o `gpt-4o-mini` según proveedor). |
| `GEMINI_API_KEY` | `""` | Clave opcional para Google Gemini API (solo si `LLM_PROVIDER=gemini`). |
| `OPENAI_API_KEY` | `""` | Clave opcional para OpenAI API (solo si `LLM_PROVIDER=openai`). |
| `LLM_TIMEOUT_SECONDS` | `20` | Tiempo máximo de espera antes de devolver error controlado o fallback. |

* Las llamadas HTTP externas usarán **`httpx`** (sin SDKs pesados ni dependencias de PyTorch).
* Prohibido imprimir o registrar en logs cualquier API key.

---

## 5. Hito v2.4 — Servidor MCP (`src/infragraph/mcp_server.py`)

### 5.1. Propósito Arquitectónico

En lugar de exponer `Text-to-Cypher` (propenso a alucinaciones), exponemos las operaciones deterministas ya probadas de `GraphRepository` y `ExplainerService` como **herramientas MCP (Model Context Protocol)** en ~100 líneas de Python.

De este modo, cualquier cliente compatible (Claude Desktop, Cursor, Antigravity) puede auditar el grafo en lenguaje natural (*"¿cuál es el cambio mínimo para aislar `db-production`?"*) encadenando herramientas 100% verificables:

| MCP Tool | Descripción | Delegación interna |
| :--- | :--- | :--- |
| `list_scenarios` | Lista los escenarios declarativos disponibles. | `list_available_scenarios()` |
| `seed_scenario` | Carga un escenario por nombre en Neo4j. | `GraphRepository.seed_scenario()` |
| `find_attack_path` | Calcula la ruta de ataque más corta entre un host y un activo crítico. | `GraphRepository.find_attack_path()` |
| `get_critical_nodes` | Devuelve los principales *chokepoints* ordenados por riesgo. | `GraphRepository.get_critical_nodes()` |
| `simulate_mitigation` | Ejecuta un análisis *What-If* excluyendo nodos o aristas concretas. | `GraphRepository.simulate_mitigation()` |
| `explain_attack_path` | Genera el informe GraphRAG fundamentado en MITRE ATT&CK. | `ExplainerService.explain()` |

---

## 6. Plan de Implementación Atómica (Paso a Paso)

Cada paso toca **1 componente a la vez**, con validación (`ruff check .`, `ruff format --check .`, `pytest`) y pausa de confirmación:

### Hito v2.1 — Visualizador Web Interactivo
1. **Esquemas del grafo completo** en `src/infragraph/models.py` (`GraphNode`, `GraphEdge`, `GraphResponse`, `ScenarioListResponse`).
2. **Consulta de grafo completo** en `src/infragraph/repository.py` (`get_full_graph()`) + tests en `tests/test_repository.py`.
3. **Endpoints de soporte** en `src/infragraph/routers/api.py` (`GET /api/v1/graph` y `GET /api/v1/scenarios`) + tests en `tests/test_api.py`.
4. **Frontend interactivo** en `src/infragraph/static/` (`index.html`, `styles.css`, `app.js` con Cytoscape.js).
5. **Servir la UI desde FastAPI** en `src/infragraph/main.py` (`StaticFiles` en `/`).
6. **Validación en vivo en Docker** (`docker compose up -d --build`) y prueba visual en `http://localhost:8000/`.

### Hito v2.2 — Simulador *What-If* de Mitigación
7. **Escenario multi-ruta** en `scenarios/enterprise_redundant_paths.json`.
8. **Esquemas What-If** en `src/infragraph/models.py` (`EdgeSelector`, `MitigationSimulationRequest`, `MitigationSimulationResponse`).
9. **Consulta Cypher What-If no destructiva** en `src/infragraph/repository.py` (`simulate_mitigation()`) + tests unitarios y de integración.
10. **Endpoint `POST /api/v1/simulate-mitigation`** en `src/infragraph/routers/api.py` + tests en `tests/test_api.py`.
11. **Modo What-If interactivo en la UI** (`index.html`, `styles.css`, `app.js`): clic en nodo/arista para simular mitigación y detectar rutas alternativas en vivo.

### Hito v2.3 — GraphRAG Real con MITRE ATT&CK y Vector Index en Neo4j
12. **Catálogo MITRE ATT&CK curado** en `src/infragraph/mitre_catalog.py` (técnicas, mitigaciones y embeddings deterministas ligeros).
13. **Ingesta MITRE + Vector Index nativo en Neo4j** en `src/infragraph/repository.py` (`seed_mitre_knowledge()`, `retrieve_mitre_guidance()`) + tests.
14. **Configuración tipada de LLM** en `src/infragraph/config.py`, `.env.example` y `pyproject.toml` (`httpx` en dependencias base).
15. **Esquemas de explicación GraphRAG** en `src/infragraph/models.py` (`MitreReference`, `RemediationStep`, `AttackPathExplanationResponse`).
16. **Servicio GraphRAG** en `src/infragraph/explainer.py` (`MockExplainer`, `GeminiExplainer`, `OpenAIExplainer`) + tests en `tests/test_explainer.py`.
17. **Endpoint `POST /api/v1/explain-path`** en `src/infragraph/routers/api.py` + integración en la UI (botón *"Explicar y Mitigar (IA)"*).

### Hito v2.4 — Servidor MCP y Documentación Final
18. **Servidor MCP** en `src/infragraph/mcp_server.py` + dependencia `mcp` en `pyproject.toml` + tests unitarios en `tests/test_mcp_server.py`.
19. **Documentación final v2.0** en `README.md` (capturas/guía de UI, simulación What-If, GraphRAG MITRE y conexión MCP).

---

## 7. Criterios de Aceptación de la v2.0

1. **Zero-Friction UI (v2.1):** Al abrir `http://localhost:8000/` tras `docker compose up -d --build`, el grafo se dibuja automáticamente sin pasos manuales y permite cambiar de escenario e inspeccionar nodos.
2. **Simulación What-If real (v2.2):** En `enterprise_redundant_paths.json`, mitigar solo `deploy_user` revela la ruta alternativa en vivo; mitigar ambos cuellos de botella confirma el aislamiento de `db-production` sin alterar los datos en Neo4j.
3. **GraphRAG fundamentado sin barrera de pago (v2.3):** Neo4j recupera fichas MITRE ATT&CK vía Vector Index nativo y `POST /api/v1/explain-path` funciona inmediatamente con `LLM_PROVIDER=mock` (y con `gemini` / `openai` al configurar `.env`).
4. **Auditoría por agentes vía MCP (v2.4):** El servidor MCP expone las herramientas deterministas probadas sin `Text-to-Cypher`.
5. **Calidad intacta:** `ruff check .`, `ruff format --check .` y toda la suite `pytest` (unitarios + integración) pasando al 100% en cada hito.
