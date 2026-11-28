from typing import Any

from rest_framework import serializers


def money_field(**kwargs: Any) -> serializers.DecimalField:
    """USD amounts and prices, numeric(19, 2) in the database."""
    return serializers.DecimalField(max_digits=19, decimal_places=2, **kwargs)


def tonnes_field(max_digits: int = 12, **kwargs: Any) -> serializers.DecimalField:
    """Metric tonnes to the kilogram. Totals over many contracts need more digits."""
    return serializers.DecimalField(max_digits=max_digits, decimal_places=3, **kwargs)
