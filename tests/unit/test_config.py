from collections import Counter
from pathlib import Path

import pytest
from pydantic import ValidationError

from esg_profile.config import ConfigError, find_project_root, load_settings


def edit(path: Path, old: str, new: str) -> None:
    text = path.read_text(encoding="utf-8")
    assert old in text
    path.write_text(text.replace(old, new, 1), encoding="utf-8")


def test_committed_config_describes_the_pilot(project: Path) -> None:
    settings = load_settings(project)

    assert settings.top_n == 3
    assert settings.fiscal_years == (2023, 2024, 2025)
    assert settings.llm.deployment is None
    assert settings.llm.prompt_version == "v1"
    assert Counter(kpi.pillar for kpi in settings.kpis) == {
        "environmental": 3,
        "social": 3,
        "governance": 3,
    }


def test_relative_paths_resolve_against_the_project_root(project: Path) -> None:
    paths = load_settings(project).paths

    assert paths.data_dir == project / "data"
    assert paths.raw_reports_dir == project / "data/raw/reports"
    assert paths.warehouse_file == project / "data/warehouse.duckdb"
    assert paths.sql_dir == project / "sql"


def test_absolute_paths_are_kept(project: Path, tmp_path: Path) -> None:
    elsewhere = tmp_path / "elsewhere"
    edit(
        project / "configs/default.toml",
        'data_dir = "data"',
        f'data_dir = "{elsewhere.as_posix()}"',
    )

    assert load_settings(project).paths.data_dir == elsewhere


@pytest.mark.parametrize("subdir", [".", "nested", "nested/deeper"])
def test_root_is_found_from_any_folder_inside_the_project(project: Path, subdir: str) -> None:
    start = project / subdir
    start.mkdir(parents=True, exist_ok=True)

    assert find_project_root(start) == project


def test_missing_project_root_fails_loudly(tmp_path: Path) -> None:
    with pytest.raises(ConfigError, match="configs"):
        find_project_root(tmp_path)


@pytest.mark.parametrize(
    ("file", "old", "new", "field"),
    [
        ("default.toml", "top_n = 3", "", "top_n"),
        ("default.toml", "top_n = 3", "top_n = 0", "top_n"),
        ("default.toml", "[2023, 2024, 2025]", "[]", "fiscal_years"),
        ("default.toml", "[2023, 2024, 2025]", "[2024, 2023]", "fiscal_years"),
        ("default.toml", "[2023, 2024, 2025]", "[2023, 2023]", "fiscal_years"),
        ("default.toml", "[2023, 2024, 2025]", "[2023, 2023, 2024]", "fiscal_years"),
        ("default.toml", 'sql_dir = "sql"', "sql_dir = 7", "paths.sql_dir"),
        ("default.toml", "top_n = 3", "top_n = 3\ntop_m = 4", "top_m"),
        ("default.toml", 'prompt_version = "v1"', 'prompt_version = ""', "llm.prompt_version"),
        ("default.toml", 'prompt_version = "v1"', 'prompt_version = " "', "llm.prompt_version"),
        (
            "kpi_mapping.toml",
            '["employee turnover", "turnover rate", "attrition"]',
            "[]",
            "keywords",
        ),
        ("kpi_mapping.toml", 'pillar = "social"', 'pillar = "sociable"', "pillar"),
        ("kpi_mapping.toml", 'id = "co2_emissions"', 'id = "energy_consumption"', "kpis"),
    ],
)
def test_invalid_config_names_the_file_and_field(
    project: Path, file: str, old: str, new: str, field: str
) -> None:
    edit(project / "configs" / file, old, new)

    with pytest.raises(ConfigError) as error:
        load_settings(project)

    assert file in str(error.value)
    assert field in str(error.value)


def test_smallest_valid_config_is_accepted(project: Path) -> None:
    edit(project / "configs/default.toml", "top_n = 3", "top_n = 1")
    edit(project / "configs/default.toml", "[2023, 2024, 2025]", "[2023]")
    edit(project / "configs/default.toml", '"v1"', '"1"')
    (project / "configs/kpi_mapping.toml").write_text(
        '[[kpis]]\nid = "k"\npillar = "social"\ngri_code = "4"\nkeywords = ["w"]\n',
        encoding="utf-8",
    )

    settings = load_settings(project)

    assert (settings.top_n, settings.fiscal_years, len(settings.kpis)) == (1, (2023,), 1)


def test_empty_kpi_list_is_rejected(project: Path) -> None:
    (project / "configs/kpi_mapping.toml").write_text("kpis = []", encoding="utf-8")

    with pytest.raises(ConfigError, match=r"kpi_mapping\.toml: kpis"):
        load_settings(project)


def test_settings_cannot_be_changed_during_a_run(project: Path) -> None:
    settings = load_settings(project)

    with pytest.raises(ValidationError):
        settings.top_n = 100  # type: ignore[misc]


@pytest.mark.parametrize("file", ["default.toml", "kpi_mapping.toml"])
def test_missing_or_malformed_file_is_named(project: Path, file: str) -> None:
    path = project / "configs" / file
    path.write_text("not = = toml", encoding="utf-8")
    with pytest.raises(ConfigError, match=file):
        load_settings(project)

    path.unlink()
    with pytest.raises(ConfigError, match=file):
        load_settings(project)
