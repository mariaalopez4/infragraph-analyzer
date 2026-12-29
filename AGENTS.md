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

- **v1 (MVP Core):** Enfoque estricto en el motor algorítmico determinista (`shortestPath`, nodos críticos / cuellos de botella), validación Pydantic v2, ingesta declarativa JSON (`scenarios/`), API REST con FastAPI y despliegue con Docker Compose y datos seed.
- **v2 (Diferida):** Módulo GraphRAG (*AI Security Explainer / Remediation*) e interfaz web frontend interactiva. Prohibido adelantar código de v2 durante la v1.
- **Descartado:** `Text-to-Cypher` está descartado explícitamente (para evitar alucinaciones sintácticas en consultas al grafo).

---

## 5. Seguridad y Gestión de Secretos

- Prohibido escribir credenciales, URIs o contraseñas reales de Neo4j en texto plano dentro del código fuente.
- **Prohibido leer, imprimir o modificar `.env` con valores reales.**
- Toda configuración sensible debe leerse desde variables de entorno (`.env`, ignorado en Git) mediante `pydantic-settings`, y cualquier nueva variable debe documentarse con valores ficticios de ejemplo en `.env.example`.

---

## 6. Fuente de Verdad del Proyecto

- Antes de diseñar esquemas Pydantic, consultas Cypher o endpoints, consulta obligatoriamente `README.md`, `docs/phase_1_benchmark_uvp.md` y `docs/phase_2_prd_data_model.md`.

---

## 7. Idioma y Convenciones de Código

- **Idioma:**
  - Código fuente, identificadores, nombres de tests, docstrings y mensajes de commit en **inglés** (acorde al código base y al historial Git del proyecto).
  - Explicaciones, resúmenes y comunicación con el usuario en **español**.
- **Estructura del repositorio:**
  - Código de la aplicación en `src/infragraph/` (routers en `src/infragraph/routers/`).
  - Tests en `tests/`.
  - Escenarios declarativos JSON en `scenarios/`.
  - Especificaciones y documentación técnica en `docs/`.
