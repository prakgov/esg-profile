"""Logging to stderr and a file, with the current run and stage on every line."""

import logging
import time
from collections.abc import Iterator
from contextlib import contextmanager
from contextvars import ContextVar
from pathlib import Path

# Fixed rather than configurable: it must work when the configuration itself is broken.
LOG_FILE = Path("data/logs/esg-profile.log")

_run_and_stage: ContextVar[tuple[str, str]] = ContextVar("run_and_stage", default=("-", "-"))


@contextmanager
def log_context(run_id: str, stage: str) -> Iterator[None]:
    token = _run_and_stage.set((run_id, stage))
    try:
        yield
    finally:
        _run_and_stage.reset(token)


def _add_context(record: logging.LogRecord) -> bool:
    record.run_id, record.stage = _run_and_stage.get()
    return True


def configure_logging(root: Path) -> None:
    log_file = root / LOG_FILE
    log_file.parent.mkdir(parents=True, exist_ok=True)

    formatter = logging.Formatter(
        "%(asctime)sZ %(levelname)s run=%(run_id)s stage=%(stage)s %(name)s: %(message)s",
        datefmt="%Y-%m-%dT%H:%M:%S",
    )
    formatter.converter = time.gmtime

    package_logger = logging.getLogger("esg_profile")
    package_logger.setLevel(logging.INFO)
    for old in package_logger.handlers[:]:
        package_logger.removeHandler(old)
        old.close()
    for handler in (logging.StreamHandler(), logging.FileHandler(log_file, encoding="utf-8")):
        handler.setFormatter(formatter)
        # On the handler, not the logger, so records from child loggers get the fields too.
        handler.addFilter(_add_context)
        package_logger.addHandler(handler)
