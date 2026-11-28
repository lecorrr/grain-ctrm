from typing import Any

from rest_framework import serializers

from grain_ctrm.market.models import MarketPrice
from grain_ctrm.refdata.models import Commodity


class CurveQuerySerializer(serializers.Serializer[None]):
    commodity = serializers.SlugRelatedField(slug_field="code", queryset=Commodity.objects.all())
    as_of = serializers.DateField(required=False)


class CurvePointSerializer(serializers.ModelSerializer[MarketPrice]):
    price_date = serializers.DateField(source="as_of", read_only=True)

    class Meta:
        model = MarketPrice
        fields = ["delivery_month", "price", "price_date"]
        read_only_fields = fields


class CurveSerializer(serializers.Serializer[Any]):
    commodity = serializers.CharField()
    as_of = serializers.DateField()
    points = CurvePointSerializer(many=True)
