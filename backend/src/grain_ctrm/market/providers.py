"""Where daily prices come from. Each provider turns one outside source into PricePoints."""

import csv
import io
import math
import random
import re
from collections.abc import Collection
from dataclasses import dataclass
from datetime import date
from decimal import Decimal, InvalidOperation
from pathlib import Path
from typing import Protocol

from django.conf import settings

from grain_ctrm.market.models import Source


@dataclass(frozen=True)
class PricePoint:
    commodity_code: str
    delivery_month: date
    price: Decimal


class ProviderUnavailableError(Exception):
    """The source cannot be read right now; retrying later may succeed."""


class PriceFileError(Exception):
    """The source was read and its content is wrong; retrying will not help."""


class PriceProvider(Protocol):
    source: Source

    def fetch(self, as_of: date, commodity_codes: Collection[str]) -> list[PricePoint]: ...


def add_months(month: date, count: int) -> date:
    index = month.year * 12 + month.month - 1 + count
    return date(index // 12, index % 12 + 1, 1)


class SyntheticProvider:
    """Made-up but plausible prices for demos and load tests.

    Deterministic for a given day: a seasonal curve per commodity, a little noise per day
    and a carry of 0.5% per month forward.
    """

    source = Source.SYNTHETIC
    BASE_PRICES = {
        "WHEAT": Decimal(230),
        "CORN": Decimal(205),
        "BARLEY": Decimal(195),
        "SUNSEED": Decimal(520),
        "RAPESEED": Decimal(470),
        "SOYBEAN": Decimal(400),
    }
    _EPOCH = date(2020, 1, 1)

    def __init__(self, months_forward: int = 12) -> None:
        self._months_forward = months_forward

    def fetch(self, as_of: date, commodity_codes: Collection[str]) -> list[PricePoint]:
        first_month = as_of.replace(day=1)
        points = []
        for code in sorted(commodity_codes):
            spot = self._spot(code, as_of)
            for ahead in range(self._months_forward):
                price = spot * (1 + 0.005 * ahead)
                points.append(
                    PricePoint(
                        commodity_code=code,
                        delivery_month=add_months(first_month, ahead),
                        price=Decimal(str(round(price, 2))),
                    )
                )
        return points

    def _spot(self, code: str, as_of: date) -> float:
        base = float(self.BASE_PRICES.get(code, Decimal(250)))
        days = (as_of - self._EPOCH).days
        phase = sum(map(ord, code)) % 365
        seasonal = 0.07 * math.sin(2 * math.pi * (days + phase) / 365.25)
        swing = 0.025 * math.sin(2 * math.pi * (days + phase) / 41)
        rng = random.Random(f"{code}:{as_of.isoformat()}")  # noqa: S311 (demo data, not security)
        noise = rng.gauss(0, 0.004)
        return base * (1 + seasonal + swing + noise)


class CsvDirectoryProvider:
    """Reads `prices-YYYY-MM-DD.csv` files that a market data feed drops into a directory."""

    source = Source.CSV

    def __init__(self, directory: Path) -> None:
        self._directory = directory

    def fetch(self, as_of: date, commodity_codes: Collection[str]) -> list[PricePoint]:
        path = self._directory / f"prices-{as_of.isoformat()}.csv"
        try:
            text = path.read_text(encoding="utf-8")
        except FileNotFoundError as exc:
            raise ProviderUnavailableError(f"{path}: not there yet") from exc
        return parse_price_csv(text, origin=str(path))


_HEADER = ["commodity", "delivery_month", "price"]
_CODE = re.compile(r"[A-Z]{3,12}")
_MONTH = re.compile(r"(\d{4})-(\d{2})")
_MAX_ERRORS_REPORTED = 20
_CENT = Decimal("0.01")
# numeric(19, 2) holds less than 10^17.
_MAX_PRICE = Decimal("1e17")


def parse_price_csv(text: str, origin: str) -> list[PricePoint]:
    """Parse a whole file or reject it: a curve with holes would value positions wrongly."""
    reader = csv.DictReader(io.StringIO(text))
    if reader.fieldnames != _HEADER:
        raise PriceFileError(f"{origin}: header must be {','.join(_HEADER)}")
    points: list[PricePoint] = []
    errors: list[str] = []
    seen: dict[tuple[str, date], int] = {}
    for line, row in enumerate(reader, start=2):
        try:
            point = _parse_row(row)
        except ValueError as exc:
            errors.append(f"line {line}: {exc}")
            continue
        key = (point.commodity_code, point.delivery_month)
        if key in seen:
            errors.append(f"line {line}: repeats line {seen[key]}")
            continue
        seen[key] = line
        points.append(point)
    if errors:
        shown = "; ".join(errors[:_MAX_ERRORS_REPORTED])
        raise PriceFileError(f"{origin}: {len(errors)} bad line(s): {shown}")
    if not points:
        raise PriceFileError(f"{origin}: no prices")
    return points


def _parse_row(row: dict[str, str]) -> PricePoint:
    code = (row.get("commodity") or "").strip()
    if not _CODE.fullmatch(code):
        raise ValueError(f"commodity {code!r} is not a code like WHEAT")
    month_text = (row.get("delivery_month") or "").strip()
    match = _MONTH.fullmatch(month_text)
    if match is None or not 1 <= int(match[2]) <= 12:
        raise ValueError(f"delivery_month {month_text!r} is not YYYY-MM")
    price_text = (row.get("price") or "").strip()
    try:
        price = Decimal(price_text)
    except InvalidOperation as exc:
        raise ValueError(f"price {price_text!r} is not a number") from exc
    if not price.is_finite() or not 0 < price < _MAX_PRICE or price != price.quantize(_CENT):
        raise ValueError(f"price {price_text!r} must be positive with at most 2 decimals")
    return PricePoint(code, date(int(match[1]), int(match[2]), 1), price)


def build_provider() -> PriceProvider:
    if settings.MARKET_DATA_PROVIDER == "csv":
        return CsvDirectoryProvider(Path(settings.MARKET_DATA_DIR))
    return SyntheticProvider()
