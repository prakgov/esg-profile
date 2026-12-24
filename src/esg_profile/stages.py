"""The pipeline's stages, in the order they run."""

import logging
from collections.abc import Callable, Mapping
from dataclasses import dataclass

from duckdb import DuckDBPyConnection
from pydantic import SecretStr

from esg_profile import forbes
from esg_profile.adapters.duckdb import companies
from esg_profile.adapters.kaggle.company_list import KaggleCompanyList
from esg_profile.config import Settings
from esg_profile.ports import CompanyListSource

logger = logging.getLogger(__name__)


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


def _run_forbes(context: StageContext) -> None:
    source: CompanyListSource = KaggleCompanyList(
        context.settings.forbes.dataset, context.secrets["KAGGLE_API_TOKEN"]
    )
    snapshot = source.fetch()
    parsed = forbes.parse(snapshot.content)
    selected = forbes.select_top(parsed.companies, context.settings.top_n)
    companies.save(context.connection, context.run_id, snapshot, parsed, selected)
    logger.info(
        "selected %d of %d companies from %s (sha256 %s)",
        len(selected),
        len(parsed.companies),
        snapshot.source,
        parsed.checksum[:12],
    )


def _stub(name: str) -> Stage:
    def run(context: StageContext) -> None:
        raise NotImplementedError(f"stage {name} is not implemented yet")

    return Stage(name, run)


# Each later issue replaces its stub and declares the secrets that stage needs.
STAGES: tuple[Stage, ...] = (
    Stage("forbes", _run_forbes, required_secrets=("KAGGLE_API_TOKEN",)),
    _stub("identifiers"),
    _stub("market"),
    _stub("reports"),
    _stub("extract"),
    _stub("score"),
    _stub("gold"),
)
