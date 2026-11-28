from datetime import timedelta
from typing import Any

from rest_framework import serializers

from grain_ctrm.core.fields import money_field, tonnes_field
from grain_ctrm.refdata.models import Commodity, Counterparty

MAX_HISTORY = timedelta(days=400)


class PositionQuerySerializer(serializers.Serializer[None]):
    as_of = serializers.DateField(required=False)
    book = serializers.IntegerField(required=False, min_value=1)
    commodity = serializers.SlugRelatedField(
        slug_field="code", queryset=Commodity.objects.all(), required=False
    )


class PositionRowSerializer(serializers.Serializer[Any]):
    commodity = serializers.CharField()
    delivery_month = serializers.DateField()
    long_qty = tonnes_field(max_digits=14)
    short_qty = tonnes_field(max_digits=14)
    net_qty = tonnes_field(max_digits=14)
    avg_buy_price = money_field(allow_null=True)
    avg_sell_price = money_field(allow_null=True)
    market_price = money_field(allow_null=True)
    mtm = money_field(allow_null=True)


class PositionTotalsSerializer(serializers.Serializer[Any]):
    long_qty = tonnes_field(max_digits=14)
    short_qty = tonnes_field(max_digits=14)
    net_qty = tonnes_field(max_digits=14)
    mtm = money_field()
    unpriced_buckets = serializers.IntegerField(
        help_text="Buckets without a market price by as_of; their MTM is not in the total"
    )


class PositionReportSerializer(serializers.Serializer[Any]):
    as_of = serializers.DateField()
    rows = PositionRowSerializer(many=True)
    totals = PositionTotalsSerializer()


class HistoryQuerySerializer(serializers.Serializer[None]):
    commodity = serializers.SlugRelatedField(slug_field="code", queryset=Commodity.objects.all())
    date_from = serializers.DateField()
    date_to = serializers.DateField()
    book = serializers.IntegerField(required=False, min_value=1)

    def validate(self, attrs: dict[str, Any]) -> dict[str, Any]:
        if attrs["date_to"] < attrs["date_from"]:
            raise serializers.ValidationError({"date_to": "Must not be before date_from."})
        if attrs["date_to"] - attrs["date_from"] > MAX_HISTORY:
            raise serializers.ValidationError({"date_to": "At most 400 days per request."})
        return attrs


class HistoryPointSerializer(serializers.Serializer[Any]):
    as_of = serializers.DateField()
    net_qty = tonnes_field(max_digits=14)
    mtm = money_field(allow_null=True)


class ExposureSerializer(serializers.ModelSerializer[Counterparty]):
    open_notional = money_field(read_only=True)
    utilisation_pct = serializers.DecimalField(
        max_digits=7, decimal_places=1, read_only=True, allow_null=True
    )

    class Meta:
        model = Counterparty
        fields = ["id", "name", "country", "credit_limit", "open_notional", "utilisation_pct"]
        read_only_fields = fields
