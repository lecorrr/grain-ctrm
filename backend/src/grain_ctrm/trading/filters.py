import django_filters

from grain_ctrm.trading.models import Contract


class ContractFilter(django_filters.FilterSet):  # type: ignore[misc]  # django-filter is untyped
    # Plain ids: a choice filter would reveal which ids exist in books the user cannot see.
    book = django_filters.NumberFilter(field_name="book_id")
    counterparty = django_filters.NumberFilter(field_name="counterparty_id")
    commodity = django_filters.CharFilter(field_name="commodity__code")
    # A generated column, which django-filter cannot map on its own.
    delivery_month = django_filters.DateFilter(field_name="delivery_month")
    delivery_month_from = django_filters.DateFilter(field_name="delivery_month", lookup_expr="gte")
    delivery_month_to = django_filters.DateFilter(field_name="delivery_month", lookup_expr="lte")

    class Meta:
        model = Contract
        fields = ["side", "status", "book", "counterparty", "commodity", "delivery_month"]
