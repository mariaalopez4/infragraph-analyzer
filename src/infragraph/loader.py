"""Declarative JSON scenario loader and validator for InfraGraph Analyzer."""

from pathlib import Path

from infragraph.models import TopologyScenario

DEFAULT_SCENARIO_NAME = "fintech_compromise.json"


def get_scenarios_dir() -> Path:
    """Resolves the scenarios directory for both local development and Docker runs."""
    cwd_candidate = Path.cwd() / "scenarios"
    if cwd_candidate.is_dir():
        return cwd_candidate
    return Path(__file__).resolve().parents[2] / "scenarios"


def load_scenario_from_file(file_path: Path) -> TopologyScenario:
    """Reads a JSON file from disk and validates it as a TopologyScenario.

    Args:
        file_path: Path to the declarative JSON scenario file.

    Returns:
        A strictly validated TopologyScenario instance.

    Raises:
        FileNotFoundError: If the scenario file does not exist.
        pydantic.ValidationError: If the JSON syntax or domain schema is invalid.
    """
    if not file_path.is_file():
        raise FileNotFoundError(f"Scenario file not found: {file_path}")

    raw_json = file_path.read_text(encoding="utf-8")
    return TopologyScenario.model_validate_json(raw_json)


def load_scenario_by_name(
    scenario_name: str,
    scenarios_dir: Path | None = None,
) -> TopologyScenario:
    """Loads a named scenario JSON from the scenarios directory safely.

    Accepts either a stem (e.g. 'fintech_compromise') or a full filename
    (e.g. 'fintech_compromise.json'), while rejecting path traversal attempts.

    Args:
        scenario_name: Name of the scenario file to load.
        scenarios_dir: Optional override directory containing scenario JSON files.

    Returns:
        A strictly validated TopologyScenario instance.

    Raises:
        ValueError: If scenario_name contains path separators or traversal segments.
        FileNotFoundError: If no matching scenario file exists.
    """
    cleaned_name = scenario_name.strip()
    if not cleaned_name:
        raise ValueError("Scenario name must not be empty.")

    filename = (
        cleaned_name if cleaned_name.endswith(".json") else f"{cleaned_name}.json"
    )
    if Path(filename).name != filename or ".." in filename:
        raise ValueError(f"Invalid scenario name: '{scenario_name}'")

    base_dir = scenarios_dir or get_scenarios_dir()
    return load_scenario_from_file(base_dir / filename)


def list_available_scenarios(scenarios_dir: Path | None = None) -> list[str]:
    """Lists all available JSON scenario filenames sorted alphabetically."""
    base_dir = scenarios_dir or get_scenarios_dir()
    if not base_dir.is_dir():
        return []
    return sorted(path.name for path in base_dir.glob("*.json") if path.is_file())
