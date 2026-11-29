from rest_framework import mixins, viewsets
from rest_framework.permissions import IsAuthenticated

from grain_ctrm.accounts.access import authenticated_user
from grain_ctrm.core.pagination import CheckedCursorPagination
from grain_ctrm.core.permissions import ModelPermissions
from grain_ctrm.refdata.filters import CounterpartyFilter
from grain_ctrm.refdata.models import Book, BookQuerySet, Commodity, Counterparty
from grain_ctrm.refdata.serializers import (
    BookSerializer,
    CommoditySerializer,
    CounterpartySerializer,
)


class CommodityViewSet(viewsets.ReadOnlyModelViewSet[Commodity]):
    queryset = Commodity.objects.all()
    serializer_class = CommoditySerializer
    permission_classes = [IsAuthenticated, ModelPermissions]
    pagination_class = None
    lookup_value_converter = "int"


class BookViewSet(mixins.ListModelMixin, viewsets.GenericViewSet[Book]):
    """Books the user can see, each with whether the user may trade in it."""

    serializer_class = BookSerializer
    permission_classes = [IsAuthenticated, ModelPermissions]
    pagination_class = None

    def get_queryset(self) -> BookQuerySet:
        if getattr(self, "swagger_fake_view", False):
            return Book.objects.none()
        user = authenticated_user(self.request)
        return Book.objects.visible_to(user).with_can_trade(user)


class _ByNamePagination(CheckedCursorPagination):
    ordering = "name"
    page_size = 50
    page_size_query_param = "page_size"
    max_page_size = 200


class CounterpartyViewSet(
    mixins.ListModelMixin,
    mixins.RetrieveModelMixin,
    mixins.UpdateModelMixin,
    viewsets.GenericViewSet[Counterparty],
):
    queryset = Counterparty.objects.all()
    serializer_class = CounterpartySerializer
    permission_classes = [IsAuthenticated, ModelPermissions]
    pagination_class = _ByNamePagination
    filterset_class = CounterpartyFilter
    lookup_value_converter = "int"
    http_method_names = ["get", "patch", "head", "options"]
