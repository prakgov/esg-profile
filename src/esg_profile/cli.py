"""Command-line entry point. Exit codes: 0 success, 1 stage failed, 2 usage or config error."""

import logging
from functools import partial
from pathlib import Path
from typing import Annotated

import typer

from esg_profile.adapters.duckdb.warehouse import WarehouseError, open_warehouse
from esg_profile.config import ConfigError, find_project_root, load_settings
from esg_profile.logs import configure_logging
from esg_profile.runner import StageFailedError, run_stages
from esg_profile.secrets import load_secrets
from esg_profile.stages import STAGES

EXIT_FAILED = 1
EXIT_CONFIG = 2
ALL = "all"

logger = logging.getLogger(__name__)

app = typer.Typer(
    no_args_is_help=True,
    add_completion=False,
    # Local variables in a traceback could include secrets.
    pretty_exceptions_show_locals=False,
)


@app.callback(help=f"ESG profile pipeline. Stages: {', '.join(stage.name for stage in STAGES)}.")
def main() -> None:
    # Having a callback makes Typer keep `run` as a subcommand while it is the only command.
    pass


@app.command()
def run(
    stage: Annotated[str, typer.Argument(help="Stage name, or 'all' to run every stage in order.")],
) -> None:
    """Run one pipeline stage, or all of them, stopping at the first failure."""
    selected = [candidate for candidate in STAGES if stage in (ALL, candidate.name)]
    if not selected:
        choices = ", ".join([*(candidate.name for candidate in STAGES), ALL])
        raise typer.BadParameter(f"unknown stage '{stage}'; choose from: {choices}")

    try:
        root = find_project_root(Path.cwd())
    except ConfigError as error:
        # Without a project root there is no log file to write to.
        typer.echo(f"error: {error}", err=True)
        raise typer.Exit(EXIT_CONFIG) from error

    configure_logging(root)
    try:
        settings = load_settings(root)
    except ConfigError as error:
        logger.error("%s", error)
        raise typer.Exit(EXIT_CONFIG) from error

    try:
        with open_warehouse(settings.paths.warehouse_file, settings.paths.sql_dir) as connection:
            run_stages(
                selected, settings, connection, partial(load_secrets, env_file=root / ".env")
            )
    except WarehouseError as error:
        logger.error("%s", error)
        raise typer.Exit(EXIT_FAILED) from error
    # The runner has already logged and recorded these two.
    except ConfigError as error:
        raise typer.Exit(EXIT_CONFIG) from error
    except StageFailedError as error:
        raise typer.Exit(EXIT_FAILED) from error
