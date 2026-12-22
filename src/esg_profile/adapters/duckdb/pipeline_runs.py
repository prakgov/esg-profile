"""Writes to meta.pipeline_runs."""

from datetime import UTC, datetime
from typing import Literal

from duckdb import DuckDBPyConnection


def start(connection: DuckDBPyConnection, run_id: str, stage: str) -> None:
    connection.execute(
        "INSERT INTO meta.pipeline_runs (run_id, stage, started_at, status)"
        " VALUES (?, ?, ?, 'running')",
        [run_id, stage, datetime.now(UTC)],
    )


def finish(
    connection: DuckDBPyConnection,
    run_id: str,
    stage: str,
    status: Literal["succeeded", "failed"],
    error: str | None = None,
) -> None:
    connection.execute(
        "UPDATE meta.pipeline_runs SET finished_at = ?, status = ?, error = ?"
        " WHERE run_id = ? AND stage = ?",
        [datetime.now(UTC), status, error, run_id, stage],
    )
