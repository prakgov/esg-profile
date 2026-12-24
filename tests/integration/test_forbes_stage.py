"""The approved BDD scenarios for issue #2, run through the real CLI with only Kaggle faked."""

import hashlib
import shutil
from datetime import UTC, datetime, timedelta
from decimal import Decimal
from pathlib import Path
from typing import Any

import duckdb
import kagglehub
import kagglehub.config
import pytest
from typer.testing import CliRunner

from esg_profile import cli

FIXTURE = Path(__file__).resolve().parents[1] / "fixtures/forbes.csv"
LOG_FILE = "data/logs/esg-profile.log"
TOKEN = "do-not-print-me"


class FakeKaggle:
    """Stands in for kagglehub's download, serving the files in `folder`."""

    def __init__(self, folder: Path) -> None:
        self.folder = folder
        self.csv = folder / "forbes.csv"
        # The real file starts with a byte-order mark, so the fake one does too.
        self.csv.write_text(FIXTURE.read_text(encoding="utf-8"), encoding="utf-8-sig")
        self.handles: list[str] = []
        self.tokens: list[str] = []
        self.error: Exception | None = None

    def download(self, handle: str) -> str:
        self.handles.append(handle)
        if self.error:
            raise self.error
        return str(self.folder)

    def replace(self, old: str, new: str) -> None:
        text = self.csv.read_text(encoding="utf-8")
        assert old in text
        self.csv.write_text(text.replace(old, new), encoding="utf-8")


@pytest.fixture
def kaggle(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> FakeKaggle:
    folder = tmp_path / "kaggle"
    folder.mkdir()
    fake = FakeKaggle(folder)
    monkeypatch.setenv("KAGGLE_API_TOKEN", TOKEN)
    monkeypatch.setattr(kagglehub, "dataset_download", fake.download)
    monkeypatch.setattr(kagglehub.config, "set_kaggle_api_token", fake.tokens.append)
    return fake


def run_forbes() -> Any:
    return CliRunner().invoke(cli.app, ["run", "forbes"])


def query(project: Path, sql: str) -> list[tuple[Any, ...]]:
    with duckdb.connect(
        project / "data/warehouse.duckdb", read_only=True, config={"TimeZone": "UTC"}
    ) as connection:
        return connection.execute(sql).fetchall()


def set_config(project: Path, old: str, new: str) -> None:
    config = project / "configs/default.toml"
    text = config.read_text(encoding="utf-8")
    assert old in text
    config.write_text(text.replace(old, new), encoding="utf-8")


def selected(project: Path) -> list[str]:
    rows = query(project, "SELECT company FROM silver.companies ORDER BY rank, row_number")
    return [row[0] for row in rows]


def stored(project: Path) -> tuple[list[tuple[Any, ...]], list[tuple[Any, ...]]]:
    return (
        query(project, "FROM bronze.forbes_list ORDER BY checksum, row_number"),
        query(project, "FROM silver.companies ORDER BY rank, row_number"),
    )


def test_given_top_n_3_when_run_then_silver_has_the_three_top_ranked_companies(
    project: Path, kaggle: FakeKaggle
) -> None:
    result = run_forbes()

    assert result.exit_code == 0, result.output
    d = Decimal
    us, fr = "United States", "France"
    assert query(
        project,
        "SELECT rank, row_number, company, headquarters, country, industry,"
        " sales_usd_b, assets_usd_b, market_value_usd_b"
        " FROM silver.companies ORDER BY rank LIMIT 10",
    ) == [
        (
            1,
            2,
            "Alpha Bank",
            f"Springfield, {us}",
            us,
            "Banking",
            d("284.79"),
            d("4900"),
            d("797.99"),
        ),
        (
            2,
            1,
            "Bêta Énergie",
            f"Lyon, {fr}",
            fr,
            "Oil & Gas Operations",
            d("200.5"),
            d("400"),
            d("300.75"),
        ),
        # Blanks become NULL, never 0 or an empty string.
        (3, 5, "Gamma Health", fr, fr, None, d("150"), d("75.125"), None),
    ]


def test_given_a_snapshot_when_run_then_bronze_keeps_raw_text_with_provenance(
    project: Path, kaggle: FakeKaggle
) -> None:
    before = datetime.now(UTC)
    assert run_forbes().exit_code == 0

    assert query(
        project,
        "SELECT row_number, rank, company, headquarters, industry, sales_usd_b, profit_usd_b,"
        " assets_usd_b, market_value_usd_b FROM bronze.forbes_list WHERE row_number IN (3, 5)"
        " ORDER BY row_number",
    ) == [
        (
            3,
            "4",
            "Delta Motors",
            "Nagoya, Japan",
            "Consumer Durables",
            "90.1",
            "0.2715",
            "110.0",
            "55.5",
        ),
        (5, "3", "Gamma Health", "France", "", "150.0", "1.5", "75.125", ""),
    ]
    [(count, checksum, source, retrieved_at, run_id)] = query(
        project,
        "SELECT count(*), checksum, source, retrieved_at, run_id FROM bronze.forbes_list"
        " GROUP BY ALL",
    )
    assert count == 6
    assert checksum == hashlib.sha256(kaggle.csv.read_bytes()).hexdigest()
    assert source == f"kaggle:{kaggle.handles[0]}"
    assert before - timedelta(seconds=1) <= retrieved_at <= datetime.now(UTC)
    assert query(project, "SELECT run_id FROM meta.pipeline_runs") == [(run_id,)]
    assert query(project, "SELECT DISTINCT snapshot_checksum, run_id FROM silver.companies") == [
        (checksum, run_id)
    ]


def test_given_a_snapshot_with_profits_when_run_then_silver_has_no_profit_column(
    project: Path, kaggle: FakeKaggle
) -> None:
    assert run_forbes().exit_code == 0

    columns = query(
        project,
        "SELECT column_name FROM information_schema.columns"
        " WHERE table_schema = 'silver' AND table_name = 'companies'",
    )
    assert columns
    assert not [name for (name,) in columns if "profit" in name]


def test_given_the_same_snapshot_when_rerun_then_no_rows_are_added(
    project: Path, kaggle: FakeKaggle
) -> None:
    assert run_forbes().exit_code == 0
    [bronze, _] = stored(project)

    assert run_forbes().exit_code == 0

    assert stored(project)[0] == bronze
    assert selected(project) == ["Alpha Bank", "Bêta Énergie", "Gamma Health"]


def test_given_a_changed_snapshot_when_run_then_bronze_keeps_both_and_silver_uses_the_new_one(
    project: Path, kaggle: FakeKaggle
) -> None:
    assert run_forbes().exit_code == 0
    kaggle.replace("5,Zeta Retail", "1,Zeta Retail")

    assert run_forbes().exit_code == 0

    counts = "SELECT count(*), count(DISTINCT checksum) FROM bronze.forbes_list"
    assert query(project, counts) == [(12, 2)]
    assert selected(project) == ["Alpha Bank", "Zeta Retail", "Bêta Énergie"]

    # Going back to the first snapshot must follow this run's file, not the newest one stored.
    kaggle.replace("1,Zeta Retail", "5,Zeta Retail")
    assert run_forbes().exit_code == 0
    assert query(project, counts) == [(12, 2)]
    assert selected(project) == ["Alpha Bank", "Bêta Énergie", "Gamma Health"]


def test_given_an_odd_number_of_rows_when_run_then_every_row_is_numbered(
    project: Path, kaggle: FakeKaggle
) -> None:
    kaggle.replace('5,Zeta Retail,"São Paulo, Brazil",Retailing,60.0,2.0,30.0,20.0\n', "")

    result = run_forbes()

    assert result.exit_code == 0, result.output
    rows = query(project, "SELECT row_number FROM bronze.forbes_list ORDER BY row_number")
    assert rows == [(1,), (2,), (3,), (4,), (5,)]


def test_given_a_tie_at_the_cutoff_when_run_then_file_order_decides_and_a_warning_is_logged(
    project: Path, kaggle: FakeKaggle
) -> None:
    set_config(project, "top_n = 3", "top_n = 4")

    result = run_forbes()

    assert result.exit_code == 0, result.output
    assert selected(project) == ["Alpha Bank", "Bêta Énergie", "Gamma Health", "Delta Motors"]
    [warning] = [line for line in result.output.splitlines() if "WARNING" in line]
    assert "rank 4" in warning
    assert "Epsilon Foods" in warning


@pytest.mark.parametrize("top_n", [3, 5, 6])
def test_given_no_tie_at_the_cutoff_when_run_then_exactly_top_n_and_no_warning(
    project: Path, kaggle: FakeKaggle, top_n: int
) -> None:
    set_config(project, "top_n = 3", f"top_n = {top_n}")

    result = run_forbes()

    assert result.exit_code == 0, result.output
    assert len(selected(project)) == top_n
    assert "WARNING" not in result.output


@pytest.mark.parametrize(
    ("old", "new", "reason"),
    [
        ("Assets ($B)", "Total", "columns"),
        ("Rank", "Position", "columns"),
        ('"Lyon, France"', '"Lyon, France"x', "not valid CSV"),
        ("3,Gamma Health", "third,Gamma Health", "row 5: Rank"),
        ("3,Gamma Health", "0,Gamma Health", "row 5: Rank"),
        ("3,Gamma Health", ",Gamma Health", "row 5: Rank"),
        ("150.0", "lots", "row 5: Sales"),
        ("75.125", "NaN", "row 5: Assets"),
        # Not one of the selected companies, but a sign that the file is damaged.
        ("60.0", "lots", "row 6: Sales"),
        ("3,Gamma Health", "3,", "row 5: Company"),
        ("Gamma Health,France,", "Gamma Health,", "row 5: expected 8 values, found 7"),
        ("Gamma Health,France,", "Gamma Health,France,,", "row 5: expected 8 values, found 9"),
        # Bronze accepts this text but Silver cannot hold it, so neither may keep anything.
        ("150.0", "1" + "0" * 13, "DECIMAL"),
        ("Gamma Health", "Alpha Bank", "row 5: Company 'Alpha Bank'"),
    ],
)
def test_given_malformed_data_when_run_then_the_stage_fails_and_existing_data_is_unchanged(
    project: Path, kaggle: FakeKaggle, old: str, new: str, reason: str
) -> None:
    assert run_forbes().exit_code == 0
    before = stored(project)
    kaggle.replace(old, new)

    result = run_forbes()

    assert result.exit_code == 1
    [(error,)] = query(project, "SELECT error FROM meta.pipeline_runs WHERE status = 'failed'")
    assert reason in error
    assert stored(project) == before


def test_given_fewer_rows_than_top_n_when_run_then_it_fails_with_both_numbers(
    project: Path, kaggle: FakeKaggle
) -> None:
    set_config(project, "top_n = 3", "top_n = 7")

    result = run_forbes()

    assert result.exit_code == 1
    assert "top_n is 7 but the list has only 6" in result.output
    assert stored(project) == ([], [])


def test_given_a_file_that_is_not_utf8_when_run_then_it_fails(
    project: Path, kaggle: FakeKaggle
) -> None:
    kaggle.csv.write_bytes(FIXTURE.read_text(encoding="utf-8").encode("cp1252"))

    result = run_forbes()

    assert result.exit_code == 1
    assert "not UTF-8" in result.output


@pytest.mark.parametrize("files", [[], ["forbes.csv", "other.csv"]])
def test_given_not_exactly_one_csv_when_run_then_it_fails_naming_what_was_found(
    project: Path, kaggle: FakeKaggle, files: list[str]
) -> None:
    kaggle.csv.unlink()
    for name in files:
        shutil.copy(FIXTURE, kaggle.folder / name)

    result = run_forbes()

    assert result.exit_code == 1
    assert f"expected one CSV file, found {files}" in result.output


def test_given_a_failed_download_when_run_then_it_fails_clearly_without_the_token(
    project: Path, kaggle: FakeKaggle
) -> None:
    kaggle.error = ConnectionError("kaggle is down")

    result = run_forbes()

    assert result.exit_code == 1
    assert "kaggle is down" in result.output
    assert kaggle.tokens == [TOKEN]
    log = (project / LOG_FILE).read_text(encoding="utf-8")
    [(error,)] = query(project, "SELECT error FROM meta.pipeline_runs")
    assert TOKEN not in result.output + log + error


def test_given_no_token_when_run_then_exit_2_naming_it_and_nothing_is_downloaded(
    project: Path, kaggle: FakeKaggle, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.delenv("KAGGLE_API_TOKEN")

    result = run_forbes()

    assert result.exit_code == 2
    assert "KAGGLE_API_TOKEN" in result.output
    assert kaggle.handles == []


def test_given_an_unpinned_dataset_when_run_then_the_config_is_rejected(
    project: Path, kaggle: FakeKaggle
) -> None:
    set_config(project, "/versions/4", "")

    result = run_forbes()

    assert result.exit_code == 2
    assert "forbes.dataset" in result.output
    assert kaggle.handles == []
