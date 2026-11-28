from typing import Self

from django.conf import settings
from django.db import models
from django.db.models import Exists, OuterRef, Q, Value
from django.db.models.functions import Now
from django.utils import timezone

from grain_ctrm.accounts.models import User


class Commodity(models.Model):
    code = models.CharField(max_length=12, unique=True)
    name = models.CharField(max_length=100)

    class Meta:
        db_table = "commodities"
        ordering = ["code"]
        verbose_name_plural = "commodities"
        constraints = [
            models.CheckConstraint(
                condition=Q(code__regex=r"^[A-Z]{3,12}$"), name="commodities_code_format"
            ),
        ]

    def __str__(self) -> str:
        return self.code


class Counterparty(models.Model):
    name = models.CharField(max_length=200, unique=True)
    country = models.CharField(max_length=2, help_text="ISO 3166-1 alpha-2 code")
    credit_limit = models.DecimalField(
        max_digits=19, decimal_places=2, help_text="USD, against the open notional"
    )
    is_active = models.BooleanField(default=True)
    created_at = models.DateTimeField(default=timezone.now, db_default=Now())

    class Meta:
        db_table = "counterparties"
        ordering = ["name"]
        verbose_name_plural = "counterparties"
        constraints = [
            models.CheckConstraint(
                condition=Q(credit_limit__gte=0), name="counterparties_credit_limit_not_negative"
            ),
            models.CheckConstraint(
                condition=Q(country__regex=r"^[A-Z]{2}$"), name="counterparties_country_iso2"
            ),
        ]

    def __str__(self) -> str:
        return self.name


class BookQuerySet(models.QuerySet["Book"]):
    def visible_to(self, user: User) -> Self:
        if user.has_perm("refdata.view_all_books"):
            return self.all()
        return self.filter(traders=user)

    def with_can_trade(self, user: User) -> Self:
        if not user.has_perm("trading.add_contract"):
            return self.annotate(can_trade=Value(False))
        membership = Book.traders.through.objects.filter(book_id=OuterRef("pk"), user_id=user.pk)
        return self.annotate(can_trade=Exists(membership))


class Book(models.Model):
    """A trading book: positions are reported per book and traders are given access by book."""

    name = models.CharField(max_length=100, unique=True)
    traders = models.ManyToManyField(settings.AUTH_USER_MODEL, related_name="books", blank=True)

    objects = BookQuerySet.as_manager()

    class Meta:
        db_table = "books"
        ordering = ["name"]
        permissions = [("view_all_books", "Can see the contracts and positions of every book")]

    def __str__(self) -> str:
        return self.name

    def has_trader(self, user: User) -> bool:
        return self.traders.filter(pk=user.pk).exists()
