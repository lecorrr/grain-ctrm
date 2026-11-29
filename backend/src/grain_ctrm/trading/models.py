from decimal import Decimal
from typing import Self

from django.conf import settings
from django.db import models
from django.db.models import Q
from django.db.models.functions import Now
from django.utils import timezone

from grain_ctrm.accounts.models import User
from grain_ctrm.refdata.models import Book, Commodity, Counterparty


class MonthStart(models.Func):
    """First day of the month of a date.

    The cast to `timestamp` keeps the expression immutable, so it can back a generated
    column. `date_trunc` on a plain `date` resolves to the `timestamptz` variant, which
    depends on the session time zone.
    """

    template = "(date_trunc('month', %(expressions)s::timestamp))::date"
    output_field = models.DateField()


# Upper limits for contract terms. No grain contract comes near them; they stop a mistyped
# figure and keep what follows from the terms, such as the tolerance band and the
# notional, within the precision the database and the API carry.
MAX_QUANTITY = Decimal(10_000_000)  # tonnes
MAX_PRICE = Decimal(100_000)  # USD per tonne


class Side(models.TextChoices):
    BUY = "buy", "Purchase"
    SELL = "sell", "Sale"


class Status(models.TextChoices):
    DRAFT = "draft", "Draft"
    CONFIRMED = "confirmed", "Confirmed"
    COMPLETED = "completed", "Completed"
    CANCELLED = "cancelled", "Cancelled"


class Incoterm(models.TextChoices):
    EXW = "EXW", "Ex works"
    FCA = "FCA", "Free carrier"
    CPT = "CPT", "Carriage paid to"
    DAP = "DAP", "Delivered at place"
    FOB = "FOB", "Free on board"
    CIF = "CIF", "Cost, insurance and freight"


class ContractQuerySet(models.QuerySet["Contract"]):
    def visible_to(self, user: User) -> Self:
        if user.has_perm("refdata.view_all_books"):
            return self.all()
        return self.filter(book__traders=user)


class Contract(models.Model):
    """A physical forward contract to buy or sell a commodity.

    Quantities are metric tonnes and prices USD per tonne. `delivered_quantity` is the sum
    of the contract's deliveries, kept up to date under a row lock by
    `services.record_delivery`, so open positions are computed without reading deliveries.
    """

    side = models.CharField(max_length=4, choices=Side.choices)
    status = models.CharField(max_length=9, choices=Status.choices, default=Status.DRAFT)
    book = models.ForeignKey(Book, on_delete=models.PROTECT, related_name="contracts")
    counterparty = models.ForeignKey(
        Counterparty, on_delete=models.PROTECT, related_name="contracts"
    )
    commodity = models.ForeignKey(Commodity, on_delete=models.PROTECT, related_name="contracts")
    quantity = models.DecimalField(max_digits=12, decimal_places=3)
    tolerance_pct = models.DecimalField(
        max_digits=4,
        decimal_places=2,
        default=Decimal("5.00"),
        help_text="Delivered quantity may differ from the contract quantity by this much",
    )
    price = models.DecimalField(max_digits=19, decimal_places=2)
    incoterm = models.CharField(max_length=3, choices=Incoterm.choices)
    delivery_from = models.DateField()
    delivery_to = models.DateField()
    delivery_month = models.GeneratedField(
        expression=MonthStart("delivery_from"),
        output_field=models.DateField(),
        db_persist=True,
    )
    delivered_quantity = models.DecimalField(
        max_digits=12, decimal_places=3, default=Decimal(0), db_default=Decimal(0)
    )
    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="+"
    )
    created_at = models.DateTimeField(default=timezone.now, db_default=Now())
    # Null until the contract is confirmed.
    confirmed_at = models.DateTimeField(null=True, blank=True)
    # Null until the contract is completed or cancelled.
    closed_at = models.DateTimeField(null=True, blank=True)

    objects = ContractQuerySet.as_manager()

    class Meta:
        db_table = "contracts"
        constraints = [
            models.CheckConstraint(condition=Q(side__in=Side.values), name="contracts_side_valid"),
            models.CheckConstraint(
                condition=Q(status__in=Status.values), name="contracts_status_valid"
            ),
            models.CheckConstraint(
                condition=Q(incoterm__in=Incoterm.values), name="contracts_incoterm_valid"
            ),
            models.CheckConstraint(condition=Q(quantity__gt=0), name="contracts_quantity_positive"),
            models.CheckConstraint(
                condition=Q(quantity__lte=MAX_QUANTITY), name="contracts_quantity_within_limit"
            ),
            models.CheckConstraint(condition=Q(price__gt=0), name="contracts_price_positive"),
            models.CheckConstraint(
                condition=Q(price__lte=MAX_PRICE), name="contracts_price_within_limit"
            ),
            models.CheckConstraint(
                condition=Q(tolerance_pct__gte=0, tolerance_pct__lte=10),
                name="contracts_tolerance_in_range",
            ),
            models.CheckConstraint(
                condition=Q(delivery_to__gte=models.F("delivery_from")),
                name="contracts_delivery_period_ordered",
            ),
            models.CheckConstraint(
                condition=Q(delivered_quantity__gte=0),
                name="contracts_delivered_not_negative",
            ),
            models.CheckConstraint(
                condition=Q(
                    delivered_quantity__lte=models.F("quantity")
                    * (1 + models.F("tolerance_pct") / 100)
                ),
                name="contracts_delivered_within_tolerance",
            ),
            models.CheckConstraint(
                condition=~Q(status=Status.DRAFT) | Q(delivered_quantity=0),
                name="contracts_draft_not_delivered",
            ),
            # Written as implications, so an unknown status trips only contracts_status_valid.
            models.CheckConstraint(
                condition=~Q(status=Status.DRAFT, confirmed_at__isnull=False)
                & ~Q(status__in=[Status.CONFIRMED, Status.COMPLETED], confirmed_at__isnull=True),
                name="contracts_confirmed_at_matches_status",
            ),
            models.CheckConstraint(
                condition=~Q(
                    status__in=[Status.COMPLETED, Status.CANCELLED], closed_at__isnull=True
                )
                & ~Q(status__in=[Status.DRAFT, Status.CONFIRMED], closed_at__isnull=False),
                name="contracts_closed_at_matches_status",
            ),
        ]
        indexes = [
            # Open positions read only this index: one entry per confirmed contract, with
            # every column the aggregation needs.
            models.Index(
                fields=["commodity", "delivery_month"],
                include=["book", "side", "quantity", "delivered_quantity", "price"],
                condition=Q(status=Status.CONFIRMED),
                name="contracts_open_by_bucket",
            ),
            # Credit checks and the exposure report sum the open notional per counterparty.
            models.Index(
                fields=["counterparty"],
                include=["quantity", "delivered_quantity", "price"],
                condition=Q(status=Status.CONFIRMED),
                name="contracts_open_by_counterparty",
            ),
        ]

    def __str__(self) -> str:
        return self.reference

    @property
    def reference(self) -> str:
        prefix = "P" if self.side == Side.BUY else "S"
        return f"{prefix}-{self.pk:06d}"

    @property
    def min_quantity(self) -> Decimal:
        """Least quantity that completes the contract."""
        return self.quantity * (1 - self.tolerance_pct / 100)

    @property
    def max_quantity(self) -> Decimal:
        """Most quantity that may be delivered."""
        return self.quantity * (1 + self.tolerance_pct / 100)

    @property
    def open_quantity(self) -> Decimal:
        return max(self.quantity - self.delivered_quantity, Decimal(0))


class Delivery(models.Model):
    """One weighbridge ticket delivered against a contract. Quantity is net tonnes."""

    contract = models.ForeignKey(
        Contract,
        on_delete=models.PROTECT,
        related_name="deliveries",
        # deliveries_one_per_ticket starts with contract_id and serves the same lookups.
        db_index=False,
    )
    ticket_number = models.CharField(max_length=32)
    delivered_on = models.DateField()
    quantity = models.DecimalField(max_digits=12, decimal_places=3)
    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="+"
    )
    created_at = models.DateTimeField(default=timezone.now, db_default=Now())

    class Meta:
        db_table = "deliveries"
        verbose_name_plural = "deliveries"
        constraints = [
            models.UniqueConstraint(
                fields=["contract", "ticket_number"], name="deliveries_one_per_ticket"
            ),
            models.CheckConstraint(
                condition=Q(quantity__gt=0), name="deliveries_quantity_positive"
            ),
        ]

    def __str__(self) -> str:
        return self.ticket_number
