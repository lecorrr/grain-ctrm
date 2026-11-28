from django.db import models
from django.db.models import Q
from django.db.models.functions import Now
from django.utils import timezone

from grain_ctrm.refdata.models import Commodity


class Source(models.TextChoices):
    SYNTHETIC = "synthetic", "Synthetic"
    CSV = "csv", "CSV file"


class MarketPrice(models.Model):
    """Settlement price in USD per tonne for one delivery month, published on `as_of`."""

    commodity = models.ForeignKey(
        Commodity,
        on_delete=models.PROTECT,
        related_name="prices",
        # market_prices_one_per_day starts with commodity_id and serves the same lookups.
        db_index=False,
    )
    delivery_month = models.DateField(help_text="First day of the delivery month")
    as_of = models.DateField()
    price = models.DecimalField(max_digits=19, decimal_places=2)
    source = models.CharField(max_length=10, choices=Source.choices)
    created_at = models.DateTimeField(default=timezone.now, db_default=Now())

    class Meta:
        db_table = "market_prices"
        constraints = [
            # Also answers "latest price on or before a day" with an index-only scan.
            models.UniqueConstraint(
                fields=["commodity", "delivery_month", "as_of"],
                include=["price"],
                name="market_prices_one_per_day",
            ),
            models.CheckConstraint(condition=Q(price__gt=0), name="market_prices_price_positive"),
            models.CheckConstraint(
                condition=Q(delivery_month__day=1), name="market_prices_month_starts_on_day_1"
            ),
            models.CheckConstraint(
                condition=Q(source__in=Source.values), name="market_prices_source_valid"
            ),
        ]

    def __str__(self) -> str:
        return f"{self.commodity_id} {self.delivery_month:%Y-%m} @ {self.as_of}: {self.price}"
