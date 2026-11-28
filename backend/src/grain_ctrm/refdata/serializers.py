from decimal import Decimal

from rest_framework import serializers

from grain_ctrm.refdata.models import Book, Commodity, Counterparty


class CommoditySerializer(serializers.ModelSerializer[Commodity]):
    class Meta:
        model = Commodity
        fields = ["id", "code", "name"]


class BookSerializer(serializers.ModelSerializer[Book]):
    can_trade = serializers.BooleanField(read_only=True)

    class Meta:
        model = Book
        fields = ["id", "name", "can_trade"]


class CounterpartySerializer(serializers.ModelSerializer[Counterparty]):
    class Meta:
        model = Counterparty
        fields = ["id", "name", "country", "credit_limit", "is_active"]
        read_only_fields = ["id", "name", "country"]
        extra_kwargs = {"credit_limit": {"min_value": Decimal(0)}}
