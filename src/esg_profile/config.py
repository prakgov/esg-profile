"""Typed, validated run configuration loaded from the TOML files in configs/."""

import tomllib
from pathlib import Path
from typing import Annotated, Any, Literal

from pydantic import (
    BaseModel,
    ConfigDict,
    Field,
    StringConstraints,
    ValidationError,
    ValidationInfo,
    field_validator,
)

CONFIG_DIR = "configs"
SETTINGS_FILE = "default.toml"
KPI_FILE = "kpi_mapping.toml"

NonEmptyStr = Annotated[str, StringConstraints(min_length=1, strip_whitespace=True)]


class ConfigError(Exception):
    """Configuration or secrets are missing or invalid; the user has to fix them."""


class _Model(BaseModel):
    # Forbidding extra keys turns a misspelled setting into an error instead of a silent default.
    model_config = ConfigDict(frozen=True, extra="forbid")


class Paths(_Model):
    data_dir: Path
    raw_reports_dir: Path
    warehouse_file: Path
    sql_dir: Path

    @field_validator("*")
    @classmethod
    def resolve_against_root(cls, value: Path, info: ValidationInfo) -> Path:
        root: Path = info.context["root"] if info.context else Path()
        return root / value


class ForbesSettings(_Model):
    # A pinned version cannot change underneath us, so refreshing the list is a deliberate edit.
    dataset: Annotated[str, StringConstraints(pattern=r"^[\w-]+/[\w-]+/versions/[1-9]\d*$")]


class LlmSettings(_Model):
    deployment: NonEmptyStr | None = None
    prompt_version: NonEmptyStr


class Kpi(_Model):
    id: NonEmptyStr
    pillar: Literal["environmental", "social", "governance"]
    gri_code: NonEmptyStr
    keywords: Annotated[tuple[NonEmptyStr, ...], Field(min_length=1)]


class Settings(_Model):
    top_n: Annotated[int, Field(ge=1)]
    fiscal_years: Annotated[tuple[int, ...], Field(min_length=1)]
    paths: Paths
    forbes: ForbesSettings
    llm: LlmSettings
    kpis: Annotated[tuple[Kpi, ...], Field(min_length=1)]

    @field_validator("fiscal_years")
    @classmethod
    def years_ascend(cls, years: tuple[int, ...]) -> tuple[int, ...]:
        if list(years) != sorted(set(years)):
            raise ValueError("years must be unique and in ascending order")
        return years

    @field_validator("kpis")
    @classmethod
    def kpi_ids_are_unique(cls, kpis: tuple[Kpi, ...]) -> tuple[Kpi, ...]:
        if len({kpi.id for kpi in kpis}) != len(kpis):
            raise ValueError("KPI ids must be unique")
        return kpis


def find_project_root(start: Path) -> Path:
    """Return the closest folder at or above `start` that contains configs/."""
    start = start.resolve()
    for folder in (start, *start.parents):
        if (folder / CONFIG_DIR).is_dir():
            return folder
    raise ConfigError(f"no {CONFIG_DIR}/ folder found in {start} or any folder above it")


def load_settings(root: Path) -> Settings:
    values = _read_toml(root / CONFIG_DIR / SETTINGS_FILE)
    kpi_values = _read_toml(root / CONFIG_DIR / KPI_FILE)
    try:
        return Settings.model_validate(values | kpi_values, context={"root": root})
    except ValidationError as error:
        raise ConfigError(_describe(error)) from error


def _read_toml(path: Path) -> dict[str, Any]:
    try:
        return tomllib.loads(path.read_text(encoding="utf-8"))
    except (OSError, UnicodeDecodeError, tomllib.TOMLDecodeError) as error:
        raise ConfigError(f"cannot read {path}: {error}") from error


def _describe(error: ValidationError) -> str:
    problems = []
    for detail in error.errors():
        file = KPI_FILE if detail["loc"][0] == "kpis" else SETTINGS_FILE
        field = ".".join(str(part) for part in detail["loc"])
        problems.append(f"{CONFIG_DIR}/{file}: {field}: {detail['msg']}")
    return "; ".join(problems)
