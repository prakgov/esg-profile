"""The pipeline's stages, in the order they run."""

from collections.abc import Callable, Mapping
from dataclasses import dataclass

from duckdb import DuckDBPyConnection
from pydantic import SecretStr

from esg_profile.config import Settings


@dataclass(frozen=True)
class StageContext:
    run_id: str
    settings: Settings
    secrets: Mapping[str, SecretStr]
    connection: DuckDBPyConnection


@dataclass(frozen=True)
class Stage:
    name: str
    run: Callable[[StageContext], None]
    required_secrets: tuple[str, ...] = ()


def _stub(name: str) -> Stage:
    def run(context: StageContext) -> None:
        raise NotImplementedError(f"stage {name} is not implemented yet")

    return Stage(name, run)


# Each later issue replaces its stub and declares the secrets that stage needs.
STAGES: tuple[Stage, ...] = (
    _stub("forbes"),
    _stub("identifiers"),
    _stub("market"),
    _stub("reports"),
    _stub("extract"),
    _stub("score"),
    _stub("gold"),
)
