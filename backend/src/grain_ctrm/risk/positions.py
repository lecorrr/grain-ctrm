"""Open positions and their mark-to-market value, aggregated in PostgreSQL.

For a bucket (commodity and delivery month, optionally per book):

    mtm = market_price * (long_qty - short_qty) - (long_cost - short_cost)

where the quantities are open tonnes of confirmed contracts and the costs are those tonnes
at the contract prices. It equals the sum over contracts of
side * open_qty * (market_price - contract_price).
"""

from datetime import date
from decimal import Decimal
from typing import Any

from django.db.models import DecimalField, F, OuterRef, Q, QuerySet, Subquery, Sum, Value
from django.db.models.functions import NullIf, Round

from grain_ctrm.market.models import MarketPrice
from grain_ctrm.refdata.models import Book
from grain_ctrm.trading.models import Contract, Side, Status
from grain_ctrm.trading.queries import open_notional, open_quantity

MONEY = DecimalField(max_digits=19, decimal_places=2)


def latest_price(as_of: date) -> Subquery:
    """Latest price of the outer row's commodity and delivery month published by as_of."""
    prices = (
        MarketPrice.objects.filter(
            commodity_id=OuterRef("commodity_id"),
            delivery_month=OuterRef("delivery_month"),
            as_of__lte=as_of,
        )
        .order_by("-as_of")
        .values("price")[:1]
    )
    return Subquery(prices, output_field=MONEY)


def position_buckets(
    *,
    as_of: date,
    books: QuerySet[Book] | None = None,
    commodity_id: int | None = None,
    by_book: bool = False,
) -> QuerySet[Contract, dict[str, Any]]:
    """Open position per commodity and delivery month, or per book too with `by_book`.

    `books=None` means every book. Market prices are the latest published by `as_of`.
    """
    contracts = Contract.objects.filter(status=Status.CONFIRMED)
    if books is not None:
        contracts = contracts.filter(book__in=books)
    if commodity_id is not None:
        contracts = contracts.filter(commodity_id=commodity_id)
    group = ["commodity_id", "delivery_month"]
    if by_book:
        group.insert(0, "book_id")
    bought = Q(side=Side.BUY)
    sold = Q(side=Side.SELL)
    zero = Value(Decimal(0))
    buckets: QuerySet[Contract, dict[str, Any]] = (
        contracts.values(*group)
        .annotate(
            long_qty=Sum(open_quantity(), filter=bought, default=zero),
            short_qty=Sum(open_quantity(), filter=sold, default=zero),
            long_cost=Sum(open_notional(), filter=bought, default=zero),
            short_cost=Sum(open_notional(), filter=sold, default=zero),
            market_price=latest_price(as_of),
        )
        .filter(Q(long_qty__gt=0) | Q(short_qty__gt=0))
        .annotate(
            avg_buy_price=Round(F("long_cost") / NullIf(F("long_qty"), zero), 2),
            avg_sell_price=Round(F("short_cost") / NullIf(F("short_qty"), zero), 2),
            mtm=Round(
                F("market_price") * (F("long_qty") - F("short_qty"))
                - (F("long_cost") - F("short_cost")),
                2,
                output_field=MONEY,
            ),
        )
        .order_by(*group)
    )
    return buckets
