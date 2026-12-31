# Reglas Operativas del Proyecto (AGENTS.md)

Este documento define las normas de desarrollo y conducta técnica para cualquier agente de IA o desarrollador que trabaje en el repositorio **InfraGraph Analyzer**.

---

## 1. Reglas de Operación y Control de Cambios

1. **Avance Atómico (1 archivo a la vez):**
   * No generes múltiples archivos de código en una sola respuesta a menos que se solicite explícitamente.
   * Crea o edita un componente por paso, explicando claramente qué hace y por qué.
2. **Pausa y Confirmación Obligatoria:**
   * Al completar una tarea o crear un archivo, detente y solicita confirmación/validación del usuario antes de pasar a la siguiente tarea.
3. **Comprensión Total del Código:**
   * Todo código introducido debe ser legible, autoexplicativo y modular. No usar trucos oscuros o atajos no documentados.

---

## 2. Estándares Tecnológicos y Comandos

- **Lenguaje:** Python 3.11+
- **Framework Web:** FastAPI con routers modulares, OpenAPI/Swagger y ciclo de vida moderno mediante `lifespan` (prohibido usar `@app.on_event`).
- **Configuración:** `pydantic-settings` (`BaseSettings`) para la carga y validación tipada de variables de entorno.
- **Validación y Modelado:** Pydantic v2 exclusivamente (uso de `BaseModel`, tipado estricto, sin sintaxis de Pydantic v1).
- **Linter & Formatter:** Ruff, siguiendo siempre la configuración definida en `pyproject.toml`.
- **Base de Datos de Grafos:** Neo4j Community Edition (driver oficial `neo4j` para Python).
- **Testing:** `pytest` con pruebas unitarias y de integración bien delimitadas.
- **Comandos de validación obligatorios:** Antes de dar por cerrada cualquier tarea de código, verificar siempre:
  - `ruff check .`
  - `ruff format --check .`
  - `pytest`

---

## 3. Control de Versiones y Convenciones de Commits (Git)

- **Sin commits ni pushes autónomos:** No ejecutar `git commit` ni `git push` de forma autónoma. Al cerrar cada tarea, sugerir al usuario el comando `git commit` exacto listo para ejecutar.
- **Conventional Commits (en inglés):** Todos los mensajes de commit sugeridos deben seguir el estándar Conventional Commits:
  - `feat: <description>` para nuevas funcionalidades.
  - `fix: <description>` para corrección de errores.
  - `docs: <description>` para cambios en documentación.
  - `test: <description>` para añadir o modificar pruebas.
  - `refactor: <description>` para reestructuración de código sin alterar comportamiento.
  - `chore: <description>` para configuración de herramientas, dependencias o tareas auxiliares.

---

## 4. Filosofía del Alcance (Scope Discipline)

- **v1 (MVP Core — Completada):** Motor algorítmico determinista (`shortestPath`, nodos críticos / cuellos de botella), validación Pydantic v2, ingesta declarativa JSON (`scenarios/`), API REST con FastAPI y despliegue con Docker Compose y datos seed.
- **v2 (En curso — Hitos secuenciales v2.1 → v2.4):**
  - **v2.1:** Visualizador web interactivo ligero (HTML/CSS/JS + Cytoscape.js servido por FastAPI en `/`).
  - **v2.2:** Simulador *What-If* de mitigación no destructivo (`POST /api/v1/simulate-mitigation`) y escenario multi-ruta.
  - **v2.3:** GraphRAG fundamentado en catálogo MITRE ATT&CK con Vector Index nativo en Neo4j (`mock` / `gemini` / `openai` vía `httpx`).
  - **v2.4:** Servidor MCP determinista (`src/infragraph/mcp_server.py`) sobre las operaciones ya probadas.
  - Respetar el orden secuencial de hitos y no adelantar componentes de hitos posteriores sin cerrar el actual.
- **Descartado:** `Text-to-Cypher` está descartado explícitamente tanto en la API como en MCP (para evitar alucinaciones sintácticas en consultas al grafo).

---

## 5. Seguridad y Gestión de Secretos

- Prohibido escribir credenciales, URIs, contraseñas reales de Neo4j o API keys de LLM (`GEMINI_API_KEY`, `OPENAI_API_KEY`) en texto plano dentro del código fuente o imprimirlas en logs.
- **Prohibido leer, imprimir o modificar `.env` con valores reales.**
- Toda configuración sensible debe leerse desde variables de entorno (`.env`, ignorado en Git) mediante `pydantic-settings`, y cualquier nueva variable debe documentarse con valores ficticios de ejemplo en `.env.example`.

---

## 6. Fuente de Verdad del Proyecto

- Antes de diseñar esquemas Pydantic, consultas Cypher, endpoints o herramientas MCP, consulta obligatoriamente `README.md`, `docs/phase_1_benchmark_uvp.md`, `docs/phase_2_prd_data_model.md` y `docs/phase_3_v2_ui_graphrag.md`.

---

## 7. Idioma y Convenciones de Código

- **Idioma:**
  - Código fuente, identificadores, nombres de tests, docstrings y mensajes de commit en **inglés** (acorde al código base y al historial Git del proyecto).
  - Explicaciones, resúmenes y comunicación con el usuario en **español**.
- **Estructura del repositorio:**
  - Código de la aplicación en `src/infragraph/` (routers en `src/infragraph/routers/`, assets web en `src/infragraph/static/`).
  - Tests en `tests/`.
  - Escenarios declarativos JSON en `scenarios/`.
  - Especificaciones y documentación técnica en `docs/`.
