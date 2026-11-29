from datetime import date
from decimal import Decimal
from typing import Any

from django.db.models import QuerySet
from drf_spectacular.types import OpenApiTypes
from drf_spectacular.utils import extend_schema_field
from rest_framework import serializers

from grain_ctrm.accounts.models import User
from grain_ctrm.core.fields import money_field, tonnes_field
from grain_ctrm.refdata.fields import CommodityField
from grain_ctrm.refdata.models import Book, Commodity, Counterparty
from grain_ctrm.trading.models import (
    MAX_PRICE,
    MAX_QUANTITY,
    Contract,
    Delivery,
    Incoterm,
    Side,
)


class _BookRefSerializer(serializers.ModelSerializer[Book]):
    class Meta:
        model = Book
        fields = ["id", "name"]


class _CounterpartyRefSerializer(serializers.ModelSerializer[Counterparty]):
    class Meta:
        model = Counterparty
        fields = ["id", "name"]


class _CommodityRefSerializer(serializers.ModelSerializer[Commodity]):
    class Meta:
        model = Commodity
        fields = ["id", "code"]


class ContractSerializer(serializers.ModelSerializer[Contract]):
    reference = serializers.CharField(read_only=True)
    book = _BookRefSerializer(read_only=True)
    counterparty = _CounterpartyRefSerializer(read_only=True)
    commodity = _CommodityRefSerializer(read_only=True)
    open_quantity = tonnes_field(read_only=True)
    min_quantity = tonnes_field(read_only=True)
    max_quantity = tonnes_field(read_only=True)

    class Meta:
        model = Contract
        fields = [
            "id",
            "reference",
            "side",
            "status",
            "book",
            "counterparty",
            "commodity",
            "quantity",
            "tolerance_pct",
            "price",
            "incoterm",
            "delivery_from",
            "delivery_to",
            "delivery_month",
            "delivered_quantity",
            "open_quantity",
            "min_quantity",
            "max_quantity",
            "created_at",
            "confirmed_at",
            "closed_at",
        ]
        read_only_fields = fields


def _check_period(delivery_from: date, delivery_to: date) -> None:
    if delivery_to < delivery_from:
        raise serializers.ValidationError({"delivery_to": "Must not be before delivery_from."})


class _TermsSerializer(serializers.Serializer[Contract]):
    quantity = tonnes_field(
        min_value=Decimal("0.001"),
        max_value=MAX_QUANTITY,
        error_messages={"max_value": f"At most {MAX_QUANTITY:,} t in one contract."},
    )
    tolerance_pct = serializers.DecimalField(
        max_digits=4, decimal_places=2, min_value=Decimal(0), max_value=Decimal(10)
    )
    price = money_field(
        min_value=Decimal("0.01"),
        max_value=MAX_PRICE,
        error_messages={"max_value": f"At most {MAX_PRICE:,} USD per tonne."},
    )
    incoterm = serializers.ChoiceField(choices=Incoterm.choices)
    delivery_from = serializers.DateField()
    delivery_to = serializers.DateField()


@extend_schema_field(OpenApiTypes.INT)
class _VisibleBookField(serializers.PrimaryKeyRelatedField[Book]):
    """A book the user cannot see is answered like one that does not exist."""

    def get_queryset(self) -> QuerySet[Book]:
        user: User = self.context["user"]
        return Book.objects.visible_to(user)


class ContractCreateSerializer(_TermsSerializer):
    """Terms of a new contract. Needs the requesting user in the context."""

    side = serializers.ChoiceField(choices=Side.choices)
    book = _VisibleBookField()
    counterparty = serializers.PrimaryKeyRelatedField(
        queryset=Counterparty.objects.filter(is_active=True)
    )
    commodity = CommodityField()
    tolerance_pct = serializers.DecimalField(
        max_digits=4,
        decimal_places=2,
        min_value=Decimal(0),
        max_value=Decimal(10),
        default=Decimal("5.00"),
    )

    def validate(self, attrs: dict[str, Any]) -> dict[str, Any]:
        _check_period(attrs["delivery_from"], attrs["delivery_to"])
        return attrs


class ContractUpdateSerializer(_TermsSerializer):
    """Partial update of a draft. Side, book, counterparty and commodity are fixed at
    creation."""

    def validate(self, attrs: dict[str, Any]) -> dict[str, Any]:
        contract = self.instance
        if contract is None:
            raise TypeError("ContractUpdateSerializer needs the contract being edited")
        _check_period(
            attrs.get("delivery_from", contract.delivery_from),
            attrs.get("delivery_to", contract.delivery_to),
        )
        return attrs


class DeliverySerializer(serializers.ModelSerializer[Delivery]):
    created_by = serializers.CharField(source="created_by.username", read_only=True)

    class Meta:
        model = Delivery
        fields = ["id", "ticket_number", "delivered_on", "quantity", "created_by", "created_at"]
        read_only_fields = fields


class DeliveryCreateSerializer(serializers.Serializer[Delivery]):
    """A new weighbridge ticket. Needs `today`, the desk's business date, in the context."""

    ticket_number = serializers.RegexField(r"^[A-Za-z0-9][A-Za-z0-9/-]{0,31}$")
    delivered_on = serializers.DateField()
    quantity = tonnes_field(min_value=Decimal("0.001"))

    def validate_delivered_on(self, value: date) -> date:
        today: date = self.context["today"]
        if value > today:
            raise serializers.ValidationError("Must not be in the future.")
        return value
