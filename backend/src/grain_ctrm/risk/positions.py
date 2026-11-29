"""Open positions and their mark-to-market value, aggregated in PostgreSQL.

For a bucket (commodity and delivery month, optionally per book):

    mtm = market_price * (long_qty - short_qty) - (long_cost - short_cost)

where the quantities are open tonnes of confirmed contracts and the costs are those tonnes
at the contract prices. It equals the sum over contracts of
side * open_qty * (market_price - contract_price).

The totals come from the ORM and the price lookup is a LATERAL join on them, so it runs
once per bucket. A correlated subquery in the ORM's SELECT would land in the GROUP BY and
run once per contract instead (docs/performance.md).
"""

from datetime import date
from decimal import Decimal
from typing import Any

from django.core.exceptions import EmptyResultSet
from django.db import connection
from django.db.models import Q, QuerySet, Sum, Value

from grain_ctrm.refdata.models import Book
from grain_ctrm.trading.models import Contract, Side, Status
from grain_ctrm.trading.queries import open_notional, open_quantity

_GROUPS = {
    False: ("commodity_id", "delivery_month"),
    True: ("book_id", "commodity_id", "delivery_month"),
}

# {columns} is one of the constant column lists above and {totals} is ORM-compiled SQL;
# every value is a bound parameter.
_PRICED_TOTALS = """
    SELECT {columns}, t.long_qty, t.short_qty, t.long_cost, t.short_cost,
           p.price AS market_price,
           ROUND(t.long_cost / NULLIF(t.long_qty, 0), 2) AS avg_buy_price,
           ROUND(t.short_cost / NULLIF(t.short_qty, 0), 2) AS avg_sell_price,
           ROUND(p.price * (t.long_qty - t.short_qty) - (t.long_cost - t.short_cost), 2) AS mtm
    FROM ({totals}) AS t
    LEFT JOIN LATERAL (
        SELECT m.price
        FROM market_prices AS m
        WHERE m.commodity_id = t.commodity_id
          AND m.delivery_month = t.delivery_month
          AND m.as_of <= %s
        ORDER BY m.as_of DESC
        LIMIT 1
    ) AS p ON true
    WHERE t.long_qty > 0 OR t.short_qty > 0
    ORDER BY {columns}
"""


def position_buckets(
    *,
    as_of: date,
    books: QuerySet[Book] | None = None,
    commodity_id: int | None = None,
    by_book: bool = False,
) -> list[dict[str, Any]]:
    """Open position per commodity and delivery month, or per book too with `by_book`.

    `books=None` means every book. Market prices are the latest published by `as_of`.
    """
    try:
        sql, params = position_buckets_sql(
            as_of=as_of, books=books, commodity_id=commodity_id, by_book=by_book
        )
    except EmptyResultSet:
        # Django can tell from the filters alone that no contract matches, such as a book id
        # past the column's range, and then compiles no SQL; a queryset would just be empty.
        return []
    with connection.cursor() as cursor:
        cursor.execute(sql, params)
        names = [column.name for column in cursor.description]
        return [dict(zip(names, row, strict=True)) for row in cursor.fetchall()]


def position_buckets_sql(
    *,
    as_of: date,
    books: QuerySet[Book] | None = None,
    commodity_id: int | None = None,
    by_book: bool = False,
) -> tuple[str, list[Any]]:
    totals_sql, totals_params = _open_totals(
        books=books, commodity_id=commodity_id, group=_GROUPS[by_book]
    ).query.sql_with_params()
    columns = ", ".join(f"t.{name}" for name in _GROUPS[by_book])
    return _PRICED_TOTALS.format(columns=columns, totals=totals_sql), [*totals_params, as_of]


def _open_totals(
    *, books: QuerySet[Book] | None, commodity_id: int | None, group: tuple[str, ...]
) -> QuerySet[Contract, dict[str, Any]]:
    contracts = Contract.objects.filter(status=Status.CONFIRMED)
    if books is not None:
        contracts = contracts.filter(book__in=books)
    if commodity_id is not None:
        contracts = contracts.filter(commodity_id=commodity_id)
    bought = Q(side=Side.BUY)
    sold = Q(side=Side.SELL)
    zero = Value(Decimal(0))
    totals: QuerySet[Contract, dict[str, Any]] = (
        contracts.values(*group)
        .annotate(
            long_qty=Sum(open_quantity(), filter=bought, default=zero),
            short_qty=Sum(open_quantity(), filter=sold, default=zero),
            long_cost=Sum(open_notional(), filter=bought, default=zero),
            short_cost=Sum(open_notional(), filter=sold, default=zero),
        )
        .order_by()
    )
    return totals
