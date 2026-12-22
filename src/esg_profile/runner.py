"""Runs stages in order and records the outcome of each one."""

import logging
from collections.abc import Callable, Mapping, Sequence
from uuid import uuid4

from duckdb import DuckDBPyConnection
from pydantic import SecretStr

from esg_profile.adapters.duckdb import pipeline_runs
from esg_profile.config import ConfigError, Settings
from esg_profile.logs import log_context
from esg_profile.stages import Stage, StageContext

logger = logging.getLogger(__name__)

SecretLoader = Callable[[Sequence[str]], Mapping[str, SecretStr]]


class StageFailedError(Exception):
    """A stage raised; the cause is logged and recorded in meta.pipeline_runs."""


def run_stages(
    stages: Sequence[Stage],
    settings: Settings,
    connection: DuckDBPyConnection,
    load_secrets: SecretLoader,
) -> None:
    """Run the stages under one run_id, stopping at the first failure."""
    run_id = uuid4().hex
    # A cursor has its own transaction, so a stage that crashes inside an open transaction
    # rolls back its own work but not the record of its failure.
    with connection.cursor() as tracking:
        for stage in stages:
            with log_context(run_id, stage.name):
                _run_stage(stage, run_id, settings, connection, tracking, load_secrets)


def _run_stage(
    stage: Stage,
    run_id: str,
    settings: Settings,
    connection: DuckDBPyConnection,
    tracking: DuckDBPyConnection,
    load_secrets: SecretLoader,
) -> None:
    pipeline_runs.start(tracking, run_id, stage.name)
    logger.info("stage started")
    try:
        secrets = load_secrets(stage.required_secrets)
        stage.run(StageContext(run_id, settings, secrets, connection))
    # BaseException, so that Ctrl+C is recorded as a failure too. Every path re-raises.
    except BaseException as error:
        reason = f"{type(error).__name__}: {error}"
        pipeline_runs.finish(tracking, run_id, stage.name, "failed", reason)
        if isinstance(error, ConfigError):
            logger.error("stage failed: %s", error)
            raise
        logger.exception("stage failed")
        if isinstance(error, Exception):
            raise StageFailedError(f"stage {stage.name} failed") from error
        raise
    pipeline_runs.finish(tracking, run_id, stage.name, "succeeded")
    logger.info("stage succeeded")
