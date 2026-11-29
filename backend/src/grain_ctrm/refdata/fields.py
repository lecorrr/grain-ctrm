from typing import Any

from rest_framework import serializers

from grain_ctrm.refdata.models import Commodity


class CommodityField(serializers.SlugRelatedField[Commodity]):
    """A commodity given by its code, such as WHEAT."""

    def __init__(self, **kwargs: Any) -> None:
        super().__init__(slug_field="code", queryset=Commodity.objects.all(), **kwargs)

    def to_internal_value(self, data: Any) -> Commodity:
        # PostgreSQL refuses text with a NUL character outright, so looking such a code up
        # would fail with a server error instead of finding nothing.
        if isinstance(data, str) and "\x00" in data:
            self.fail("does_not_exist", slug_name=self.slug_field, value=data)
        return super().to_internal_value(data)
