"""Interfaces to the outside world. Adapters implement them; stages depend only on these."""

from dataclasses import dataclass
from datetime import datetime
from typing import Protocol


@dataclass(frozen=True)
class Snapshot:
    """A source file exactly as received, with where and when it was read."""

    content: bytes
    source: str
    retrieved_at: datetime


class CompanyListSource(Protocol):
    def fetch(self) -> Snapshot: ...
