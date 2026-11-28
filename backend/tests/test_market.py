from collections.abc import Collection
from datetime import date
from decimal import Decimal
from pathlib import Path

import pytest
from hypothesis import given
from hypothesis import strategies as st
from rest_framework.test import APIClient

from grain_ctrm import celery_app
from grain_ctrm.market.models import MarketPrice, Source
from grain_ctrm.market.providers import (
    CsvDirectoryProvider,
    PriceFileError,
    PricePoint,
    ProviderUnavailableError,
    SyntheticProvider,
    add_months,
    parse_price_csv,
)
from grain_ctrm.market.services import import_prices
from grain_ctrm.market.tasks import import_prices_task
from grain_ctrm.refdata.models import Commodity
from tests.factories import CommodityFactory, MarketPriceFactory

AS_OF = date(2026, 11, 27)
months = st.dates(min_value=date(2000, 1, 1), max_value=date(2090, 12, 1)).map(
    lambda d: d.replace(day=1)
)


@given(month=months, count=st.integers(min_value=-120, max_value=120))
def test_add_months_is_undone_by_subtracting(month: date, count: int) -> None:
    moved = add_months(month, count)

    assert moved.day == 1
    assert add_months(moved, -count) == month
    assert (moved.year - month.year) * 12 + moved.month - month.month == count


def test_synthetic_prices_are_repeatable_with_a_forward_carry() -> None:
    provider = SyntheticProvider(months_forward=12)

    points = provider.fetch(AS_OF, ["WHEAT", "CORN"])

    assert points == provider.fetch(AS_OF, ["CORN", "WHEAT"])
    wheat = [p for p in points if p.commodity_code == "WHEAT"]
    assert [p.delivery_month for p in wheat] == [
        add_months(date(2026, 11, 1), i) for i in range(12)
    ]
    assert all(p.price > 0 and p.price == p.price.quantize(Decimal("0.01")) for p in wheat)
    assert wheat[-1].price > wheat[0].price
    assert provider.fetch(date(2026, 11, 28), ["WHEAT"])[0].price != wheat[0].price


def test_parse_a_price_file() -> None:
    points = parse_price_csv(
        "commodity,delivery_month,price\nWHEAT,2026-12,231.25\nCORN,2027-03, 205\n",
        origin="prices.csv",
    )

    assert points == [
        PricePoint("WHEAT", date(2026, 12, 1), Decimal("231.25")),
        PricePoint("CORN", date(2027, 3, 1), Decimal(205)),
    ]


@pytest.mark.parametrize(
    ("text", "message"),
    [
        ("commodity;delivery_month;price\n", "header must be commodity,delivery_month,price"),
        ("commodity,delivery_month,price\n", "no prices"),
        ("commodity,delivery_month,price\nwheat,2026-12,1\n", "line 2: commodity 'wheat'"),
        ("commodity,delivery_month,price\nWHEAT,2026-13,1\n", "line 2: delivery_month"),
        ("commodity,delivery_month,price\nWHEAT,2026-12,abc\n", "line 2: price 'abc' is not"),
        ("commodity,delivery_month,price\nWHEAT,2026-12,1.001\n", "at most 2 decimals"),
        ("commodity,delivery_month,price\nWHEAT,2026-12,-4\n", "must be positive"),
        ("commodity,delivery_month,price\nWHEAT,2026-12,NaN\n", "must be positive"),
        (
            "commodity,delivery_month,price\nWHEAT,2026-12,1\nWHEAT,2026-12,2\n",
            "line 3: repeats line 2",
        ),
    ],
)
def test_bad_price_files_are_rejected_whole(text: str, message: str) -> None:
    with pytest.raises(PriceFileError, match=message):
        parse_price_csv(text, origin="prices.csv")


def test_every_bad_line_is_reported() -> None:
    text = "commodity,delivery_month,price\nWHEAT,2026-12,x\nCORN,2026-12,1\nBARLEY,bad,1\n"

    with pytest.raises(PriceFileError, match=r"2 bad line\(s\): line 2: .*; line 4: "):
        parse_price_csv(text, origin="prices.csv")


@given(
    st.lists(
        st.builds(
            PricePoint,
            commodity_code=st.sampled_from(["WHEAT", "CORN", "SUNSEED"]),
            delivery_month=months,
            price=st.decimals(min_value=Decimal("0.01"), max_value=Decimal(99999), places=2),
        ),
        min_size=1,
        max_size=20,
        unique_by=lambda p: (p.commodity_code, p.delivery_month),
    )
)
def test_price_files_round_trip(points: list[PricePoint]) -> None:
    lines = [f"{p.commodity_code},{p.delivery_month:%Y-%m},{p.price}" for p in points]

    parsed = parse_price_csv("commodity,delivery_month,price\n" + "\n".join(lines), "x.csv")

    assert parsed == points


def test_csv_provider_reads_the_file_of_the_day(tmp_path: Path) -> None:
    (tmp_path / "prices-2026-11-27.csv").write_text(
        "commodity,delivery_month,price\nWHEAT,2026-12,231.25\n", encoding="utf-8"
    )
    provider = CsvDirectoryProvider(tmp_path)

    assert provider.fetch(AS_OF, ["WHEAT"])[0].price == Decimal("231.25")
    with pytest.raises(ProviderUnavailableError, match=r"prices-2026-11-28\.csv: not there yet"):
        provider.fetch(date(2026, 11, 28), ["WHEAT"])


class FixedProvider:
    source = Source.CSV

    def __init__(self, *points: PricePoint) -> None:
        self.points = list(points)

    def fetch(self, as_of: date, commodity_codes: Collection[str]) -> list[PricePoint]:
        return self.points


@pytest.mark.django_db
def test_import_stores_prices_and_overwrites_on_rerun(wheat: Commodity) -> None:
    december = date(2026, 12, 1)
    first = import_prices(AS_OF, FixedProvider(PricePoint("WHEAT", december, Decimal(230))))
    again = import_prices(AS_OF, FixedProvider(PricePoint("WHEAT", december, Decimal(232))))

    assert (first.saved, again.saved) == (1, 1)
    stored = MarketPrice.objects.get()
    assert (stored.price, stored.source, stored.as_of) == (Decimal(232), Source.CSV, AS_OF)


@pytest.mark.django_db
def test_import_skips_and_reports_unknown_commodities(wheat: Commodity) -> None:
    provider = FixedProvider(
        PricePoint("WHEAT", date(2026, 12, 1), Decimal(230)),
        PricePoint("COCOA", date(2026, 12, 1), Decimal(9000)),
    )

    result = import_prices(AS_OF, provider)

    assert result.saved == 1
    assert result.unknown_commodities == ("COCOA",)


@pytest.mark.django_db
def test_import_task_uses_the_configured_provider(wheat: Commodity) -> None:
    saved = import_prices_task.delay("2026-11-27").get()

    assert saved == 12
    assert MarketPrice.objects.filter(as_of=AS_OF, source=Source.SYNTHETIC).count() == 12


class FlakyProvider(FixedProvider):
    def __init__(self, failures: int, error: Exception, *points: PricePoint) -> None:
        super().__init__(*points)
        self.failures = failures
        self.error = error
        self.calls = 0

    def fetch(self, as_of: date, commodity_codes: Collection[str]) -> list[PricePoint]:
        self.calls += 1
        if self.calls <= self.failures:
            raise self.error
        return self.points


@pytest.mark.django_db
def test_import_task_retries_while_the_source_is_unavailable(
    wheat: Commodity, monkeypatch: pytest.MonkeyPatch
) -> None:
    provider = FlakyProvider(
        2, ProviderUnavailableError("not yet"), PricePoint("WHEAT", date(2026, 12, 1), Decimal(1))
    )
    monkeypatch.setattr("grain_ctrm.market.tasks.build_provider", lambda: provider)
    # Eager retries only chain when errors are not propagated straight away.
    monkeypatch.setitem(celery_app.conf, "task_eager_propagates", False)

    assert import_prices_task.apply(args=("2026-11-27",)).get() == 1
    assert provider.calls == 3


@pytest.mark.django_db
def test_import_task_does_not_retry_a_bad_file(
    wheat: Commodity, monkeypatch: pytest.MonkeyPatch
) -> None:
    provider = FlakyProvider(1, PriceFileError("prices.csv: no prices"))
    monkeypatch.setattr("grain_ctrm.market.tasks.build_provider", lambda: provider)
    monkeypatch.setitem(celery_app.conf, "task_eager_propagates", False)

    with pytest.raises(PriceFileError, match="no prices"):
        import_prices_task.apply(args=("2026-11-27",)).get()
    assert provider.calls == 1


@pytest.mark.django_db
def test_forward_curve_uses_the_latest_price_published_by_the_date(
    trader_client: APIClient, wheat: Commodity
) -> None:
    for as_of, month, price in [
        (date(2026, 11, 25), date(2026, 12, 1), 228),
        (date(2026, 11, 26), date(2026, 12, 1), 229),
        (date(2026, 11, 28), date(2026, 12, 1), 300),
        (date(2026, 11, 20), date(2027, 1, 1), 233),
        (date(2026, 11, 26), date(2026, 10, 1), 210),
    ]:
        MarketPriceFactory.create(commodity=wheat, as_of=as_of, delivery_month=month, price=price)
    CommodityFactory.create(code="CORN")

    body = trader_client.get(
        "/api/v1/prices/curve/", {"commodity": "WHEAT", "as_of": "2026-11-27"}
    ).json()

    assert body == {
        "commodity": "WHEAT",
        "as_of": "2026-11-27",
        "points": [
            {"delivery_month": "2026-12-01", "price": "229.00", "price_date": "2026-11-26"},
            {"delivery_month": "2027-01-01", "price": "233.00", "price_date": "2026-11-20"},
        ],
    }


@pytest.mark.django_db
def test_forward_curve_needs_a_known_commodity(trader_client: APIClient) -> None:
    response = trader_client.get("/api/v1/prices/curve/", {"commodity": "GOLD"})

    assert response.status_code == 400
    assert "commodity" in response.json()
