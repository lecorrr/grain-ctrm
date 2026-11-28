from datetime import date

from django.db import connection, transaction

from grain_ctrm.risk.positions import position_buckets

# Set-based on purpose: one statement aggregates every open contract inside PostgreSQL,
# instead of streaming hundreds of thousands of rows to Python and back.
_INSERT_SNAPSHOT = """
    INSERT INTO position_snapshots (
        as_of, book_id, commodity_id, delivery_month,
        long_qty, short_qty, long_cost, short_cost, market_price, mtm, created_at
    )
    SELECT %s, b.book_id, b.commodity_id, b.delivery_month,
           b.long_qty, b.short_qty, ROUND(b.long_cost, 2), ROUND(b.short_cost, 2),
           b.market_price, b.mtm, now()
    FROM ({buckets}) AS b
"""


def snapshot_positions(as_of: date) -> int:
    """Replace the snapshot of `as_of` with the open positions now. Safe to run again."""
    buckets = position_buckets(as_of=as_of, by_book=True).order_by()
    buckets_sql, params = buckets.query.sql_with_params()
    with transaction.atomic(), connection.cursor() as cursor:
        cursor.execute("DELETE FROM position_snapshots WHERE as_of = %s", [as_of])
        # The inner SQL comes from the ORM compiler, with its values as bound parameters.
        cursor.execute(_INSERT_SNAPSHOT.format(buckets=buckets_sql), [as_of, *params])
        written: int = cursor.rowcount
    return written
