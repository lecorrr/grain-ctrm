from django.db import models
from django.db.models import Q
from django.db.models.functions import Now
from django.utils import timezone

from grain_ctrm.refdata.models import Book, Commodity


class PositionSnapshot(models.Model):
    """End-of-day open position of one book in one commodity and delivery month.

    Written by `snapshots.snapshot_positions`, one set of rows per business day. Costs are
    the open quantity times the contract price, in USD.
    """

    as_of = models.DateField()
    book = models.ForeignKey(Book, on_delete=models.PROTECT, related_name="+")
    commodity = models.ForeignKey(
        Commodity,
        on_delete=models.PROTECT,
        related_name="+",
        # position_snapshots_history starts with commodity_id and serves the same lookups.
        db_index=False,
    )
    delivery_month = models.DateField()
    long_qty = models.DecimalField(max_digits=14, decimal_places=3)
    short_qty = models.DecimalField(max_digits=14, decimal_places=3)
    long_cost = models.DecimalField(max_digits=19, decimal_places=2)
    short_cost = models.DecimalField(max_digits=19, decimal_places=2)
    # Null when no price for the delivery month was published by as_of; mtm is null then too.
    market_price = models.DecimalField(max_digits=19, decimal_places=2, null=True)
    mtm = models.DecimalField(max_digits=19, decimal_places=2, null=True)
    created_at = models.DateTimeField(default=timezone.now, db_default=Now())

    class Meta:
        db_table = "position_snapshots"
        constraints = [
            models.UniqueConstraint(
                fields=["as_of", "book", "commodity", "delivery_month"],
                name="position_snapshots_one_per_bucket",
            ),
            models.CheckConstraint(
                condition=Q(long_qty__gte=0, short_qty__gte=0),
                name="position_snapshots_quantities_not_negative",
            ),
            models.CheckConstraint(
                condition=Q(market_price__isnull=True, mtm__isnull=True)
                | Q(market_price__isnull=False, mtm__isnull=False),
                name="position_snapshots_mtm_needs_price",
            ),
        ]
        indexes = [models.Index(fields=["commodity", "as_of"], name="position_snapshots_history")]
        permissions = [("view_exposure", "Can see credit exposure per counterparty")]

    def __str__(self) -> str:
        return f"{self.as_of} book {self.book_id} {self.commodity_id} {self.delivery_month:%Y-%m}"
