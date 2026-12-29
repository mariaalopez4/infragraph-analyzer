# Fase 3: Especificación v2.0 — Visualizador Web Interactivo y Motor GraphRAG

> **Proyecto:** InfraGraph Analyzer  
> **Versión objetivo:** 2.0.0  
> **Prerrequisito cumplido:** v1.0.0 (MVP Core: modelo Neo4j, loader JSON, motor determinista, API FastAPI, Docker Compose y 54 tests pasando).  
> **Estado:** Propuesta para Validación  

---

## 1. Visión y Estrategia de Entrega (v2.1 → v2.2)

Para mantener el avance atómico, limpio y fácil de aprender, la **v2.0** se divide en dos hitos secuenciales construidos sobre la API v1 ya validada:

```mermaid
graph LR
    subgraph "Navegador del Usuario"
        UI["UI Web Ligera<br/>(HTML/CSS/JS + Cytoscape.js)"]
    end

    subgraph "Contenedor FastAPI (1 solo servicio)"
        STATIC["StaticFiles (/)"]
        API["REST API (/api/v1/...)"]
        REPO["GraphRepository<br/>(Cypher determinista)"]
        EXP["ExplainerService<br/>(GraphRAG: Mock / Gemini / OpenAI)"]
    end

    subgraph "Contenedor Neo4j"
        DB["Neo4j 5.26<br/>(Grafo de Infraestructura)"]
    end

    UI -- "GET /" --> STATIC
    UI -- "GET /graph, POST /attack-path,<br/>POST /scenarios/seed" --> API
    UI -- "POST /explain-path" --> API
    API --> REPO
    API --> EXP
    REPO --> DB
    EXP -- "Usa ruta verificada<br/>(sin Text-to-Cypher)" --> REPO
```

### Decisiones de Arquitectura Acordadas

| Decisión | Elección | Motivo |
| :--- | :--- | :--- |
| **Orden de construcción** | **1.º Visualizador Web (v2.1)** → **2.º GraphRAG IA (v2.2)** | Permite ver e interactuar visualmente con el grafo cuanto antes sobre el motor que ya funciona. |
| **Stack de Frontend** | **HTML/CSS/JS ligero + Cytoscape.js** servido por FastAPI | Cero complejidad extra de Node/npm/contenedores; un único `docker compose up` sirve la API y la web en `http://localhost:8000/`. |
| **Proveedor de IA (GraphRAG)** | **Configurable (`mock`, `gemini`, `openai`)** con modo `mock` por defecto | Permite ejecutar demos y tests 100% gratis y sin API key, y activar un LLM real cambiando solo variables en `.env`. |
| **Text-to-Cypher** | **Descartado explícitamente** | Evita alucinaciones sintácticas o consultas inseguras; Neo4j siempre calcula la ruta de forma determinista y el LLM solo la explica y propone mitigación. |

---

## 2. Hito v2.1 — Visualizador Web Interactivo (UI)

### 2.1. Nuevos Endpoints de Soporte en la API

Para que la interfaz web pueda dibujar el grafo completo y listar escenarios disponibles sin hardcodear datos en el frontend, añadimos dos endpoints de solo lectura al router existente (`/api/v1`):

#### `GET /api/v1/graph`
Devuelve todos los nodos y relaciones actualmente cargados en Neo4j en un formato listo para Cytoscape.js.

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
* **`styles.css`:** tema oscuro moderno orientado a seguridad, con leyenda de colores por entidad:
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

## 3. Hito v2.2 — Motor GraphRAG (Explicación y Remediación con IA)

### 3.1. Flujo Determinista + Explicabilidad (Sin Alucinaciones)

```mermaid
sequenceDiagram
    participant U as Usuario / UI
    participant API as FastAPI (/explain-path)
    participant Neo as Neo4j (GraphRepository)
    participant AI as ExplainerService (Mock/Gemini/OpenAI)

    U->>API: POST /api/v1/explain-path {start_host_id, target_asset_id}
    API->>Neo: find_attack_path(start, target)
    Neo-->>API: AttackPathResponse (ruta verificada + chokepoints)
    API->>AI: explain(attack_path, node_context)
    AI-->>API: Resumen ejecutivo + explicación técnica + remediación
    API-->>U: AttackPathExplanationResponse (200 OK)
```

* Si `found` es `false`, el explicador devuelve directamente una validación positiva explicando que la segmentación actual bloquea el movimiento lateral (sin desperdiciar llamadas a un LLM externo).
* Si `found` es `true`, el explicador recibe **solo hechos verificados por Neo4j** (nodos, CVEs, privilegios y *chokepoints*) y genera un plan de mitigación estructurado.

### 3.2. Nuevo Endpoint: `POST /api/v1/explain-path`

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
  "executive_summary": "A 4-hop attack path connects Internet-exposed host 'srv-web' to critical asset 'db-production' via CVE-2023-38606 and credential pivot on 'deploy_user'.",
  "technical_walkthrough": [
    "Step 1-2: Attacker exploits CRITICAL vulnerability CVE-2023-38606 on exposed host 'srv-web'.",
    "Step 3-4: Active session of privileged user 'deploy_user' enables lateral SSH pivot to 'srv-internal'.",
    "Step 5: From 'srv-internal', direct network access compromises 'db-production'."
  ],
  "remediation_steps": [
    {
      "priority": "P0",
      "target_node": "deploy_user",
      "action": "Revoke active session on srv-web and enforce least-privilege SSH segmentation to break the chokepoint."
    },
    {
      "priority": "P1",
      "target_node": "CVE-2023-38606",
      "action": "Patch the vulnerable service exposed on srv-web (CVSS 9.8)."
    }
  ]
}
```

### 3.3. Configuración de Proveedores y Seguridad

Nuevas variables opcionales en `config.py` y documentadas con valores ficticios en `.env.example`:

| Variable | Valor por defecto | Descripción |
| :--- | :--- | :--- |
| `LLM_PROVIDER` | `"mock"` | Proveedor activo: `mock`, `gemini` o `openai`. |
| `LLM_MODEL` | `""` | Nombre de modelo opcional (por defecto `gemini-2.5-flash` o `gpt-4o-mini` según proveedor). |
| `GEMINI_API_KEY` | `""` | Clave opcional para Google Gemini API (solo si `LLM_PROVIDER=gemini`). |
| `OPENAI_API_KEY` | `""` | Clave opcional para OpenAI API (solo si `LLM_PROVIDER=openai`). |
| `LLM_TIMEOUT_SECONDS` | `20` | Tiempo máximo de espera antes de devolver error controlado o fallback. |

* Las llamadas externas se harán con **`httpx`** (ligero y sin SDKs pesados), añadiendo `httpx` a las dependencias base en `pyproject.toml` cuando iniciemos v2.2.
* Prohibido imprimir o registrar en logs cualquier API key.

---

## 4. Plan de Implementación Atómica (Paso a Paso)

Cada paso toca **1 componente a la vez**, con validación (`ruff check .`, `ruff format --check .`, `pytest`) y pausa de confirmación:

### Bloque v2.1 — Visualizador Web Interactivo
1. **Esquemas del grafo completo** en `src/infragraph/models.py` (`GraphNode`, `GraphEdge`, `GraphResponse`, `ScenarioListResponse`).
2. **Consulta de grafo completo** en `src/infragraph/repository.py` (`get_full_graph()`).
3. **Endpoints de soporte** en `src/infragraph/routers/api.py` (`GET /api/v1/graph` y `GET /api/v1/scenarios`) + tests en `tests/test_api.py` y `tests/test_repository.py`.
4. **Frontend interactivo** en `src/infragraph/static/` (`index.html`, `styles.css`, `app.js` con Cytoscape.js).
5. **Servir la UI desde FastAPI** en `src/infragraph/main.py` (`StaticFiles` en `/` y redirección limpia).
6. **Validación en vivo en Docker** (`docker compose up -d --build`) y prueba visual en `http://localhost:8000/`.

### Bloque v2.2 — Motor GraphRAG (Explicador y Remediación)
7. **Configuración tipada de LLM** en `src/infragraph/config.py`, `.env.example` y `pyproject.toml`.
8. **Esquemas de explicación** en `src/infragraph/models.py` (`RemediationStep`, `AttackPathExplanationResponse`).
9. **Servicio GraphRAG** en `src/infragraph/explainer.py` (estrategias `MockExplainer`, `GeminiExplainer`, `OpenAIExplainer`).
10. **Endpoint `POST /api/v1/explain-path`** en `src/infragraph/routers/api.py` + tests unitarios (`tests/test_explainer.py` y `tests/test_api.py`).
11. **Integración en la UI** (`app.js`): botón *"Explicar y Mitigar (IA)"* con panel de informe y remediación priorizada.
12. **Documentación final v2.0** en `README.md`.

---

## 5. Criterios de Aceptación de la v2.0

1. **Zero-Friction UI:** Al abrir `http://localhost:8000/` tras `docker compose up -d --build`, el grafo del escenario Fintech se dibuja automáticamente sin pasos manuales.
2. **Interactividad real:** Cambiar a `scenario_secure_segmented.json` desde la web actualiza Neo4j, redibuja el grafo y al analizar `srv-web → db-production` confirma que la ruta está bloqueada.
3. **GraphRAG sin alucinaciones y sin barrera de pago:** `POST /api/v1/explain-path` funciona inmediatamente con `LLM_PROVIDER=mock` devolviendo explicaciones coherentes con los nodos reales de Neo4j, y soporta `gemini` / `openai` al configurar la API key en `.env`.
4. **Calidad intacta:** `ruff check .`, `ruff format --check .` y toda la suite `pytest` (unitarios + integración) pasando al 100%.
