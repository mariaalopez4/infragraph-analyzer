"""Unit tests for the declarative JSON scenario loader."""

from pathlib import Path

import pytest
from pydantic import ValidationError

from infragraph.loader import (
    DEFAULT_SCENARIO_NAME,
    list_available_scenarios,
    load_scenario_by_name,
    load_scenario_from_file,
)


def test_load_default_fintech_scenario() -> None:
    """Verifies that the bundled fintech_compromise.json loads and validates."""
    scenario = load_scenario_by_name(DEFAULT_SCENARIO_NAME)
    assert scenario.scenario_name == "Fintech Customer DB Compromise"
    assert len(scenario.hosts) == 3
    assert len(scenario.relationships) == 6

    # Loading without the .json extension should work identically
    by_stem = load_scenario_by_name("fintech_compromise")
    assert by_stem == scenario


def test_load_secure_segmented_scenario() -> None:
    """Verifies that the bundled negative-test segmented scenario validates."""
    scenario = load_scenario_by_name("scenario_secure_segmented")
    assert scenario.scenario_name == "Fintech Segmented Secure Architecture"
    assert len(scenario.hosts) == 2
    assert len(scenario.relationships) == 4


def test_list_available_scenarios_includes_bundled_files() -> None:
    """Verifies discovery of bundled JSON scenario files."""
    scenarios = list_available_scenarios()
    assert "fintech_compromise.json" in scenarios
    assert "scenario_secure_segmented.json" in scenarios


def test_load_missing_file_raises_file_not_found(tmp_path: Path) -> None:
    """Verifies that loading a non-existent file raises FileNotFoundError."""
    missing = tmp_path / "does_not_exist.json"
    with pytest.raises(FileNotFoundError):
        load_scenario_from_file(missing)


def test_load_invalid_json_raises_validation_error(tmp_path: Path) -> None:
    """Verifies that invalid JSON or broken referential integrity fails validation."""
    broken_file = tmp_path / "broken.json"
    broken_file.write_text(
        '{"scenario_name": "Broken", "relationships": '
        '[{"source": "ghost", "type": "ACCESSES", "target": "db"}]}',
        encoding="utf-8",
    )
    with pytest.raises(ValidationError):
        load_scenario_from_file(broken_file)


@pytest.mark.parametrize(
    "bad_name",
    ["", "   ", "../fintech_compromise", "nested/scenario.json", "..\\secret"],
)
def test_load_scenario_by_name_rejects_invalid_or_traversal_names(
    bad_name: str,
) -> None:
    """Verifies that empty names and path traversal inputs raise ValueError."""
    with pytest.raises(ValueError):
        load_scenario_by_name(bad_name)
