from pathlib import Path

import duckdb
import pytest

from esg_profile.adapters.duckdb.warehouse import WarehouseError, open_warehouse


def snapshot(connection: duckdb.DuckDBPyConnection) -> list[tuple[object, ...]]:
    return connection.execute(
        "SELECT table_schema, table_name, column_name, data_type, is_nullable"
        " FROM information_schema.columns ORDER BY ALL"
    ).fetchall()


def test_setup_creates_the_layers_and_run_table(project: Path) -> None:
    with open_warehouse(project / "data/warehouse.duckdb", project / "sql") as connection:
        schemas = {
            row[0]
            for row in connection.execute(
                "SELECT schema_name FROM information_schema.schemata LIMIT 100"
            ).fetchall()
        }
        columns = [row[2] for row in snapshot(connection) if row[1] == "pipeline_runs"]

    assert {"bronze", "silver", "gold", "meta"} <= schemas
    assert set(columns) == {"run_id", "stage", "started_at", "finished_at", "status", "error"}


def test_setup_twice_leaves_schema_and_rows_unchanged(project: Path) -> None:
    database = project / "data/warehouse.duckdb"
    query = "SELECT * FROM meta.pipeline_runs LIMIT 10"
    with open_warehouse(database, project / "sql") as connection:
        connection.execute(
            "INSERT INTO meta.pipeline_runs VALUES ('r', 's', now(), NULL, 'running', NULL)"
        )
        before = snapshot(connection), connection.execute(query).fetchall()

    with open_warehouse(database, project / "sql") as connection:
        assert (snapshot(connection), connection.execute(query).fetchall()) == before


def test_sessions_use_utc_whatever_the_machine_timezone(project: Path) -> None:
    with open_warehouse(project / "data/warehouse.duckdb", project / "sql") as connection:
        assert connection.execute("SELECT current_setting('TimeZone')").fetchone() == ("UTC",)
        assert connection.cursor().execute("SELECT current_setting('TimeZone')").fetchone() == (
            "UTC",
        )


def test_missing_parent_folders_are_created(project: Path) -> None:
    database = project / "new/deeper/warehouse.duckdb"

    with open_warehouse(database, project / "sql"):
        assert database.exists()


def test_layer_sql_is_applied(project: Path) -> None:
    (project / "sql/bronze").mkdir(exist_ok=True)
    (project / "sql/bronze/example.sql").write_text(
        "CREATE TABLE IF NOT EXISTS bronze.example (id INTEGER)", encoding="utf-8"
    )

    with open_warehouse(project / "data/warehouse.duckdb", project / "sql") as connection:
        assert connection.execute("SELECT count(*) FROM bronze.example").fetchone() == (0,)


def test_broken_sql_names_the_file_and_applies_nothing(project: Path) -> None:
    (project / "sql/meta/zz_broken.sql").write_text("CREATE TABEL x", encoding="utf-8")
    database = project / "data/warehouse.duckdb"

    with (
        pytest.raises(WarehouseError, match=r"zz_broken\.sql"),
        open_warehouse(database, project / "sql"),
    ):
        pass

    with duckdb.connect(database) as connection:
        assert snapshot(connection) == []


def test_missing_sql_folder_fails_loudly(project: Path) -> None:
    with (
        pytest.raises(WarehouseError, match="no-such-folder"),
        open_warehouse(project / "data/warehouse.duckdb", project / "no-such-folder"),
    ):
        pass


def test_unopenable_database_names_the_file(project: Path) -> None:
    database = project / "broken.duckdb"
    database.write_text("this is not a duckdb file" * 1000, encoding="utf-8")

    with (
        pytest.raises(WarehouseError, match=r"broken\.duckdb"),
        open_warehouse(database, project / "sql"),
    ):
        pass
