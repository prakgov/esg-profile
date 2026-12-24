"""Writes to bronze.forbes_list and silver.companies."""

from collections.abc import Sequence

from duckdb import DuckDBPyConnection

from esg_profile.forbes import Company, ForbesList
from esg_profile.ports import Snapshot


def save(
    connection: DuckDBPyConnection,
    run_id: str,
    snapshot: Snapshot,
    forbes: ForbesList,
    companies: Sequence[Company],
) -> None:
    """Store the snapshot and replace the selected companies, both or neither."""
    # An error leaves the transaction open; closing the connection rolls it back.
    connection.begin()
    _add_snapshot(connection, run_id, snapshot, forbes)
    _replace_companies(connection, run_id, forbes.checksum, companies)
    connection.commit()


def _add_snapshot(
    connection: DuckDBPyConnection, run_id: str, snapshot: Snapshot, forbes: ForbesList
) -> None:
    # One statement for the whole file: inserting row by row is slow in a columnar database.
    # The key contains the file's checksum, so a file that is already stored adds nothing.
    columns = [list(column) for column in zip(*forbes.rows, strict=True)]
    connection.execute(
        "INSERT INTO bronze.forbes_list (checksum, source, retrieved_at, run_id, row_number,"
        " rank, company, headquarters, industry,"
        " sales_usd_b, profit_usd_b, assets_usd_b, market_value_usd_b)"
        " SELECT ?, ?, ?, ?, unnest(?::INTEGER[])"
        + ", unnest(?::VARCHAR[])" * len(columns)
        + " ON CONFLICT DO NOTHING",
        [
            forbes.checksum,
            snapshot.source,
            snapshot.retrieved_at,
            run_id,
            list(range(1, len(forbes.rows) + 1)),
            *columns,
        ],
    )


def _replace_companies(
    connection: DuckDBPyConnection, run_id: str, checksum: str, companies: Sequence[Company]
) -> None:
    # Not a plain delete and insert: DuckDB can reject re-adding a key deleted in the same
    # transaction.
    connection.execute(
        "DELETE FROM silver.companies WHERE company NOT IN (SELECT unnest(?::VARCHAR[]))",
        [[company.name for company in companies]],
    )
    connection.executemany(
        "INSERT OR REPLACE INTO silver.companies (company, rank, row_number, headquarters,"
        " country, industry, sales_usd_b, assets_usd_b, market_value_usd_b,"
        " snapshot_checksum, run_id) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
        [
            [
                company.name,
                company.rank,
                company.row_number,
                company.headquarters,
                company.country,
                company.industry,
                company.sales_usd_b,
                company.assets_usd_b,
                company.market_value_usd_b,
                checksum,
                run_id,
            ]
            for company in companies
        ],
    )
