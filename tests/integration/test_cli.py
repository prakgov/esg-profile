"""The approved BDD scenarios for issue #1, run through the real CLI."""

import logging
from collections.abc import Callable
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

import duckdb
import pytest
from typer.testing import CliRunner

import esg_profile
from esg_profile import cli
from esg_profile.stages import STAGES, Stage, StageContext

STAGE_NAMES = ["forbes", "identifiers", "market", "reports", "extract", "score", "gold"]
LOG_FILE = "data/logs/esg-profile.log"


def run_cli(*args: str) -> Any:
    return CliRunner().invoke(cli.app, list(args))


def recorded_runs(project: Path) -> list[tuple[Any, ...]]:
    with duckdb.connect(project / "data/warehouse.duckdb", read_only=True) as connection:
        return connection.execute(
            "SELECT run_id, stage, status, error, started_at, finished_at"
            " FROM meta.pipeline_runs ORDER BY started_at LIMIT 100"
        ).fetchall()


@pytest.fixture
def use_stages(monkeypatch: pytest.MonkeyPatch) -> Callable[..., None]:
    def install(*stages: Stage) -> None:
        monkeypatch.setattr(cli, "STAGES", stages)

    return install


def succeed(context: StageContext) -> None:
    context.connection.execute("CREATE TABLE IF NOT EXISTS silver.proof AS SELECT 1 AS id")


def fail(context: StageContext) -> None:
    raise RuntimeError("source is down")


def test_given_valid_config_when_a_stage_works_then_exit_0_and_succeeded(
    project: Path, use_stages: Callable[..., None]
) -> None:
    use_stages(Stage("works", succeed))
    before = datetime.now(UTC)

    result = run_cli("run", "works")

    assert result.exit_code == 0, result.output
    [(run_id, stage, status, error, started_at, finished_at)] = recorded_runs(project)
    assert (stage, status, error) == ("works", "succeeded", None)
    assert run_id
    assert before - timedelta(seconds=1) <= started_at <= finished_at <= datetime.now(UTC)


@pytest.mark.parametrize("name", STAGE_NAMES[1:])
def test_given_a_stub_stage_when_run_then_exit_1_and_failed_with_reason(
    project: Path, name: str
) -> None:
    result = run_cli("run", name)

    assert result.exit_code == 1
    assert isinstance(result.exception, SystemExit), "the error must not escape as a traceback"
    assert f"{name} is not implemented yet" in result.output
    [(_, stage, status, error, _, finished_at)] = recorded_runs(project)
    assert (stage, status) == (name, "failed")
    assert "not implemented yet" in error
    assert finished_at is not None


def test_given_a_failing_stage_when_run_all_then_later_stages_do_not_run(
    project: Path, use_stages: Callable[..., None]
) -> None:
    use_stages(Stage("first", succeed), Stage("second", fail), Stage("third", succeed))

    result = run_cli("run", "all")

    assert result.exit_code == 1
    runs = recorded_runs(project)
    assert [(run[1], run[2], run[3]) for run in runs] == [
        ("first", "succeeded", None),
        ("second", "failed", "RuntimeError: source is down"),
    ]
    assert len({run[0] for run in runs}) == 1


def test_given_working_stages_when_run_all_then_all_run_in_order(
    project: Path, use_stages: Callable[..., None]
) -> None:
    use_stages(Stage("first", succeed), Stage("second", succeed))

    assert run_cli("run", "all").exit_code == 0
    assert run_cli("run", "all").exit_code == 0

    runs = recorded_runs(project)
    assert [run[1] for run in runs] == ["first", "second"] * 2
    assert len({run[0] for run in runs}) == 2


def test_given_a_missing_secret_when_run_then_exit_2_and_failed_naming_it(
    project: Path, use_stages: Callable[..., None], monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("SERP_API_KEY", "do-not-print-me")
    use_stages(Stage("needs", succeed, required_secrets=("SERP_API_KEY", "KAGGLE_API_TOKEN")))

    result = run_cli("run", "needs")

    assert result.exit_code == 2
    assert "KAGGLE_API_TOKEN" in result.output
    [(_, _, status, error, _, _)] = recorded_runs(project)
    assert status == "failed"
    assert "KAGGLE_API_TOKEN" in error
    log = (project / LOG_FILE).read_text(encoding="utf-8")
    assert "do-not-print-me" not in result.output + error + log


def test_given_secrets_when_run_then_the_stage_receives_only_what_it_declared(
    project: Path, use_stages: Callable[..., None]
) -> None:
    (project / ".env").write_text("KAGGLE_API_TOKEN=k\nSERP_API_KEY=s\n", encoding="utf-8")
    seen: dict[str, str] = {}

    def capture(context: StageContext) -> None:
        seen.update({name: value.get_secret_value() for name, value in context.secrets.items()})

    use_stages(Stage("needs", capture, required_secrets=("KAGGLE_API_TOKEN",)))

    assert run_cli("run", "needs").exit_code == 0
    assert seen == {"KAGGLE_API_TOKEN": "k"}


def test_given_broken_config_when_run_then_exit_2_and_the_log_names_field_and_file(
    project: Path,
) -> None:
    config = project / "configs/default.toml"
    config.write_text(
        config.read_text(encoding="utf-8").replace("top_n = 3", "top_n = 0"), encoding="utf-8"
    )

    result = run_cli("run", "forbes")

    assert result.exit_code == 2
    log = (project / LOG_FILE).read_text(encoding="utf-8")
    for text in (result.output, log):
        assert "top_n" in text
        assert "default.toml" in text
    assert not (project / "data/warehouse.duckdb").exists()


def test_given_a_subfolder_when_run_then_data_still_lands_in_the_project_root(
    project: Path, use_stages: Callable[..., None], monkeypatch: pytest.MonkeyPatch
) -> None:
    use_stages(Stage("works", succeed))
    subfolder = project / "docs/deep"
    subfolder.mkdir(parents=True)

    assert run_cli("run", "works").exit_code == 0
    monkeypatch.chdir(subfolder)
    assert run_cli("run", "works").exit_code == 0

    assert len(recorded_runs(project)) == 2
    assert list(subfolder.iterdir()) == []


def test_given_no_project_when_run_then_exit_2(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.chdir(tmp_path)

    result = run_cli("run", "forbes")

    assert result.exit_code == 2
    assert "configs" in result.stderr


def test_given_an_unusable_database_when_run_then_exit_1_and_logged(project: Path) -> None:
    (project / "data").mkdir()
    (project / "data/warehouse.duckdb").write_text("not a database" * 1000, encoding="utf-8")

    result = run_cli("run", "forbes")

    assert result.exit_code == 1
    assert "warehouse.duckdb" in (project / LOG_FILE).read_text(encoding="utf-8")


def test_given_an_unknown_stage_when_run_then_exit_2(project: Path) -> None:
    result = run_cli("run", "nonsense")

    assert result.exit_code == 2
    assert "nonsense" in result.output


def test_given_an_interrupt_when_running_then_the_run_is_recorded_as_failed(
    project: Path, use_stages: Callable[..., None]
) -> None:
    def interrupt(context: StageContext) -> None:
        raise KeyboardInterrupt

    use_stages(Stage("slow", interrupt), Stage("next", succeed))

    assert run_cli("run", "all").exit_code != 0
    [(_, stage, status, error, _, _)] = recorded_runs(project)
    assert (stage, status) == ("slow", "failed")
    assert "KeyboardInterrupt" in error


def test_given_a_crash_inside_a_transaction_when_run_then_the_failure_is_still_recorded(
    project: Path, use_stages: Callable[..., None]
) -> None:
    def crash(context: StageContext) -> None:
        context.connection.begin()
        context.connection.execute("CREATE TABLE silver.half_written (id INTEGER)")
        raise RuntimeError("lost halfway")

    use_stages(Stage("crash", crash))

    assert run_cli("run", "crash").exit_code == 1
    [(_, _, status, error, _, _)] = recorded_runs(project)
    assert (status, error) == ("failed", "RuntimeError: lost halfway")
    with duckdb.connect(project / "data/warehouse.duckdb", read_only=True) as connection:
        assert (
            connection.execute("FROM duckdb_tables() WHERE table_name = 'half_written'").fetchall()
            == []
        )


def test_log_lines_carry_run_id_and_stage_from_any_module(
    project: Path, use_stages: Callable[..., None]
) -> None:
    def chatty(context: StageContext) -> None:
        logging.getLogger("esg_profile.some.module").info("hello from inside")

    use_stages(Stage("chatty", chatty))
    run_cli("run", "chatty")

    [(run_id, *_)] = recorded_runs(project)
    log = (project / LOG_FILE).read_text(encoding="utf-8")
    [line] = [line for line in log.splitlines() if "hello from inside" in line]
    assert f"run={run_id}" in line
    assert "stage=chatty" in line


def test_repeated_runs_in_one_process_do_not_duplicate_log_lines(
    project: Path, use_stages: Callable[..., None]
) -> None:
    use_stages(Stage("works", succeed))

    run_cli("run", "works")
    run_cli("run", "works")

    log = (project / LOG_FILE).read_text(encoding="utf-8")
    assert log.count("stage succeeded") == 2


def test_tracebacks_never_show_local_variables() -> None:
    assert cli.app.pretty_exceptions_show_locals is False


def test_help_lists_every_stage_in_pipeline_order() -> None:
    assert [stage.name for stage in STAGES] == STAGE_NAMES

    result = run_cli("--help")

    assert result.exit_code == 0
    positions = [result.output.index(name) for name in STAGE_NAMES]
    assert positions == sorted(positions)


def test_package_entry_point_delegates_to_the_cli(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr("sys.argv", ["esg-profile", "--help"])

    with pytest.raises(SystemExit) as exit_info:
        esg_profile.main()

    assert exit_info.value.code == 0
