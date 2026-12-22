"""Opens the DuckDB warehouse and brings its schema up to date."""

from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path

import duckdb

LAYERS = ("bronze", "silver", "gold", "meta")


class WarehouseError(Exception):
    """The database could not be opened or its schema could not be applied."""


@contextmanager
def open_warehouse(database: Path, sql_dir: Path) -> Iterator[duckdb.DuckDBPyConnection]:
    if not sql_dir.is_dir():
        raise WarehouseError(f"SQL folder not found: {sql_dir}")
    database.parent.mkdir(parents=True, exist_ok=True)
    try:
        # Without this, dates derived from timestamps would depend on the machine's timezone.
        connection = duckdb.connect(database, config={"TimeZone": "UTC"})
    except duckdb.Error as error:
        raise WarehouseError(f"cannot open {database}: {error}") from error
    try:
        _apply_schema(connection, sql_dir)
        yield connection
    finally:
        connection.close()


def _apply_schema(connection: duckdb.DuckDBPyConnection, sql_dir: Path) -> None:
    """Create every layer and table in one transaction, so a bad file leaves nothing behind."""
    connection.begin()
    for layer in LAYERS:
        connection.execute(f"CREATE SCHEMA IF NOT EXISTS {layer}")
        for file in sorted((sql_dir / layer).glob("*.sql")):
            try:
                connection.execute(file.read_text(encoding="utf-8"))
            except duckdb.Error as error:
                # Closing the connection rolls the open transaction back.
                raise WarehouseError(f"cannot apply {file}: {error}") from error
    connection.commit()
