"""Every rule the database enforces, broken on purpose once."""

from collections.abc import Callable
from datetime import date
from decimal import Decimal
from typing import Any

import pytest
from django.db import IntegrityError, transaction

from grain_ctrm.market.models import MarketPrice
from grain_ctrm.refdata.models import Commodity, Counterparty
from grain_ctrm.risk.models import PositionSnapshot
from grain_ctrm.trading.models import Contract, Delivery, Status
from tests.factories import (
    BookFactory,
    CommodityFactory,
    ContractFactory,
    CounterpartyFactory,
    DeliveryFactory,
    MarketPriceFactory,
)

pytestmark = pytest.mark.django_db


def update(model: Any, obj: Any, **values: Any) -> Callable[[], object]:
    return lambda: model.objects.filter(pk=obj.pk).update(**values)


CONTRACT_RULES = [
    ("contracts_side_valid", {"side": "hold"}),
    ("contracts_status_valid", {"status": "open"}),
    ("contracts_incoterm_valid", {"incoterm": "XYZ"}),
    ("contracts_quantity_positive", {"quantity": Decimal(0)}),
    ("contracts_quantity_within_limit", {"quantity": Decimal("10000000.001")}),
    ("contracts_price_positive", {"price": Decimal("-1.00")}),
    ("contracts_price_within_limit", {"price": Decimal("100000.01")}),
    ("contracts_tolerance_in_range", {"tolerance_pct": Decimal("10.01")}),
    ("contracts_delivery_period_ordered", {"delivery_to": date(2026, 11, 30)}),
    ("contracts_delivered_not_negative", {"delivered_quantity": Decimal(-1)}),
    ("contracts_delivered_within_tolerance", {"delivered_quantity": Decimal("1050.001")}),
    ("contracts_confirmed_at_matches_status", {"confirmed_at": None}),
    ("contracts_closed_at_matches_status", {"status": Status.COMPLETED}),
]


@pytest.mark.parametrize(("constraint", "values"), CONTRACT_RULES)
def test_contract_rules(constraint: str, values: dict[str, Any]) -> None:
    contract = ContractFactory.create(confirmed=True, quantity=Decimal(1000))

    with pytest.raises(IntegrityError, match=constraint), transaction.atomic():
        update(Contract, contract, **values)()


def test_drafts_cannot_have_deliveries() -> None:
    draft = ContractFactory.create()

    with pytest.raises(IntegrityError, match="contracts_draft_not_delivered"):
        update(Contract, draft, delivered_quantity=Decimal(1))()


@pytest.mark.parametrize(
    ("constraint", "break_it"),
    [
        (
            "deliveries_one_per_ticket",
            lambda d: DeliveryFactory.create(contract=d.contract, ticket_number=d.ticket_number),
        ),
        ("deliveries_quantity_positive", lambda d: update(Delivery, d, quantity=Decimal(0))()),
        (
            "market_prices_one_per_day",
            lambda p: MarketPriceFactory.create(
                commodity=p.commodity, delivery_month=p.delivery_month, as_of=p.as_of
            ),
        ),
        ("market_prices_price_positive", lambda p: update(MarketPrice, p, price=0)()),
        (
            "market_prices_month_starts_on_day_1",
            lambda p: update(MarketPrice, p, delivery_month=date(2026, 12, 2))(),
        ),
        ("market_prices_source_valid", lambda p: update(MarketPrice, p, source="feed")()),
    ],
)
def test_delivery_and_price_rules(constraint: str, break_it: Callable[[Any], object]) -> None:
    subject = (
        DeliveryFactory.create()
        if constraint.startswith("deliveries")
        else MarketPriceFactory.create()
    )

    with pytest.raises(IntegrityError, match=constraint), transaction.atomic():
        break_it(subject)


@pytest.mark.parametrize(
    ("constraint", "break_it"),
    [
        (
            "counterparties_credit_limit_not_negative",
            lambda: CounterpartyFactory.create(credit_limit=Decimal("-0.01")),
        ),
        ("counterparties_country_iso2", lambda: CounterpartyFactory.create(country="ua")),
        ("commodities_code_format", lambda: CommodityFactory.create(code="wheat")),
    ],
)
def test_reference_data_rules(constraint: str, break_it: Callable[[], object]) -> None:
    with pytest.raises(IntegrityError, match=constraint), transaction.atomic():
        break_it()


@pytest.mark.parametrize(
    ("constraint", "values"),
    [
        ("position_snapshots_quantities_not_negative", {"long_qty": Decimal(-1)}),
        ("position_snapshots_mtm_needs_price", {"market_price": None}),
    ],
)
def test_snapshot_rules(constraint: str, values: dict[str, Any]) -> None:
    row: dict[str, Any] = {
        "as_of": date(2026, 11, 27),
        "book": BookFactory.create(),
        "commodity": CommodityFactory.create(),
        "delivery_month": date(2026, 12, 1),
        "long_qty": Decimal(10),
        "short_qty": Decimal(0),
        "long_cost": Decimal(2300),
        "short_cost": Decimal(0),
        "market_price": Decimal(240),
        "mtm": Decimal(100),
    }
    PositionSnapshot.objects.create(**row)

    with pytest.raises(IntegrityError, match=constraint), transaction.atomic():
        PositionSnapshot.objects.create(**(row | {"as_of": date(2026, 11, 28)} | values))
    with pytest.raises(IntegrityError, match="position_snapshots_one_per_bucket"):
        PositionSnapshot.objects.create(**row)


def test_reference_data_in_use_cannot_be_deleted() -> None:
    contract = ContractFactory.create()

    for model, pk in [
        (Counterparty, contract.counterparty_id),
        (Commodity, contract.commodity_id),
    ]:
        with pytest.raises(Exception, match="protected"), transaction.atomic():
            model._default_manager.filter(pk=pk).delete()
