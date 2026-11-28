import django_filters

from grain_ctrm.refdata.models import Counterparty


class CounterpartyFilter(django_filters.FilterSet):  # type: ignore[misc]  # django-filter is untyped
    name = django_filters.CharFilter(lookup_expr="icontains")

    class Meta:
        model = Counterparty
        fields = ["name", "country", "is_active"]
