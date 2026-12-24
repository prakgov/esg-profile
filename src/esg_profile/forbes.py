"""Parses the Forbes Global 2000 file and selects the top companies."""

import csv
import hashlib
import io
import logging
from collections.abc import Sequence
from dataclasses import dataclass
from decimal import Decimal, InvalidOperation

COLUMNS = [
    "Rank",
    "Company",
    "Headquarters",
    "Industry",
    "Sales ($B)",
    "Profit ($B)",
    "Assets ($B)",
    "Market Value ($B)",
]

logger = logging.getLogger(__name__)


class ForbesListError(Exception):
    """The file is not a usable Forbes list."""


@dataclass(frozen=True)
class Company:
    row_number: int
    rank: int
    name: str
    headquarters: str | None
    country: str | None
    industry: str | None
    sales_usd_b: Decimal | None
    assets_usd_b: Decimal | None
    market_value_usd_b: Decimal | None


@dataclass(frozen=True)
class ForbesList:
    checksum: str
    rows: Sequence[Sequence[str]]  # raw text, in file order
    companies: Sequence[Company]


def parse(content: bytes) -> ForbesList:
    """Check every row, not just the selected ones: one bad value means a damaged file."""
    try:
        text = content.decode("utf-8-sig")
    except UnicodeDecodeError as error:
        raise ForbesListError(f"the file is not UTF-8: {error}") from error

    try:
        header, *rows = list(csv.reader(io.StringIO(text, newline=""), strict=True)) or [[]]
    except csv.Error as error:
        raise ForbesListError(f"the file is not valid CSV: {error}") from error
    if header != COLUMNS:
        raise ForbesListError(f"unexpected columns: {header}, expected {COLUMNS}")

    companies: list[Company] = []
    names: set[str] = set()
    for row_number, row in enumerate(rows, start=1):
        try:
            company = _parse_row(row_number, row)
            if company.name in names:
                raise ValueError(f"Company {company.name!r} is listed twice")
        except ValueError as error:
            raise ForbesListError(f"row {row_number}: {error}") from error
        names.add(company.name)
        companies.append(company)
    return ForbesList(hashlib.sha256(content).hexdigest(), rows, companies)


def select_top(companies: Sequence[Company], top_n: int) -> Sequence[Company]:
    """Return exactly top_n companies. File order decides between companies sharing a rank."""
    if len(companies) < top_n:
        raise ForbesListError(f"top_n is {top_n} but the list has only {len(companies)} companies")
    ranked = sorted(companies, key=lambda company: (company.rank, company.row_number))
    selected = ranked[:top_n]
    cutoff = selected[-1].rank
    left_out = [company.name for company in ranked[top_n:] if company.rank == cutoff]
    if left_out:
        logger.warning("top_n = %d splits a tie at rank %d; left out: %s", top_n, cutoff, left_out)
    return selected


def _parse_row(row_number: int, row: Sequence[str]) -> Company:
    if len(row) != len(COLUMNS):
        raise ValueError(f"expected {len(COLUMNS)} values, found {len(row)}")
    # Profit is skipped on purpose: the source lost its minus signs, so losses look like profits.
    rank, name, headquarters, industry, sales, _, assets, market_value = map(str.strip, row)
    if not (rank.isdecimal() and int(rank) >= 1):
        raise ValueError(f"Rank is not a positive whole number: {rank!r}")
    if not name:
        raise ValueError("Company is blank")
    return Company(
        row_number=row_number,
        rank=int(rank),
        name=name,
        headquarters=headquarters or None,
        # "City, Country", or just "Country".
        country=headquarters.rpartition(",")[2].strip() or None,
        industry=industry or None,
        sales_usd_b=_amount("Sales", sales),
        assets_usd_b=_amount("Assets", assets),
        market_value_usd_b=_amount("Market Value", market_value),
    )


def _amount(column: str, text: str) -> Decimal | None:
    if not text:
        return None
    try:
        amount = Decimal(text)
    except InvalidOperation:
        raise ValueError(f"{column} is not a number: {text!r}") from None
    # Decimal also accepts "NaN" and "Infinity".
    if not amount.is_finite():
        raise ValueError(f"{column} is not a number: {text!r}")
    return amount
