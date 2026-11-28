from django.db.models import QuerySet
from django.shortcuts import get_object_or_404
from django.utils import timezone
from drf_spectacular.utils import extend_schema
from rest_framework import mixins, status, viewsets
from rest_framework.decorators import action
from rest_framework.permissions import IsAuthenticated
from rest_framework.request import Request
from rest_framework.response import Response

from grain_ctrm.accounts.access import authenticated_user
from grain_ctrm.core.permissions import ModelPermissions
from grain_ctrm.trading import services
from grain_ctrm.trading.filters import ContractFilter
from grain_ctrm.trading.models import Contract, Delivery
from grain_ctrm.trading.serializers import (
    ContractCreateSerializer,
    ContractSerializer,
    ContractUpdateSerializer,
    DeliveryCreateSerializer,
    DeliverySerializer,
)


class ContractViewSet(
    mixins.ListModelMixin, mixins.RetrieveModelMixin, viewsets.GenericViewSet[Contract]
):
    serializer_class = ContractSerializer
    permission_classes = [IsAuthenticated, ModelPermissions]
    filterset_class = ContractFilter
    lookup_value_converter = "int"

    def get_queryset(self) -> QuerySet[Contract]:
        if getattr(self, "swagger_fake_view", False):
            return Contract.objects.none()
        user = authenticated_user(self.request)
        return Contract.objects.visible_to(user).select_related("book", "counterparty", "commodity")

    @extend_schema(request=ContractCreateSerializer, responses={201: ContractSerializer})
    def create(self, request: Request) -> Response:
        user = authenticated_user(request)
        serializer = ContractCreateSerializer(data=request.data, context={"user": user})
        serializer.is_valid(raise_exception=True)
        contract = services.create_contract(
            user=user, terms=services.ContractTerms(**serializer.validated_data)
        )
        return Response(ContractSerializer(contract).data, status=status.HTTP_201_CREATED)

    @extend_schema(request=ContractUpdateSerializer, responses=ContractSerializer)
    def partial_update(self, request: Request, pk: str) -> Response:
        contract = self.get_object()
        serializer = ContractUpdateSerializer(contract, data=request.data, partial=True)
        serializer.is_valid(raise_exception=True)
        updated = services.update_draft(
            user=authenticated_user(request),
            contract_id=contract.pk,
            changes=dict(serializer.validated_data),
        )
        return Response(ContractSerializer(updated).data)

    @extend_schema(request=None, responses=ContractSerializer)
    @action(detail=True, methods=["post"])
    def confirm(self, request: Request, pk: str) -> Response:
        contract = services.confirm_contract(
            user=authenticated_user(request), contract_id=self.get_object().pk, now=timezone.now()
        )
        return Response(ContractSerializer(contract).data)

    @extend_schema(request=None, responses=ContractSerializer)
    @action(detail=True, methods=["post"])
    def cancel(self, request: Request, pk: str) -> Response:
        contract = services.cancel_contract(
            user=authenticated_user(request), contract_id=self.get_object().pk, now=timezone.now()
        )
        return Response(ContractSerializer(contract).data)

    @extend_schema(request=None, responses=ContractSerializer)
    @action(detail=True, methods=["post"])
    def complete(self, request: Request, pk: str) -> Response:
        contract = services.complete_contract(
            user=authenticated_user(request), contract_id=self.get_object().pk, now=timezone.now()
        )
        return Response(ContractSerializer(contract).data)


class DeliveryViewSet(mixins.ListModelMixin, viewsets.GenericViewSet[Delivery]):
    """Deliveries of one contract: /contracts/{contract_pk}/deliveries/."""

    serializer_class = DeliverySerializer
    permission_classes = [IsAuthenticated, ModelPermissions]

    def get_contract(self) -> Contract:
        visible = Contract.objects.visible_to(authenticated_user(self.request))
        return get_object_or_404(visible, pk=self.kwargs["contract_pk"])

    def get_queryset(self) -> QuerySet[Delivery]:
        if getattr(self, "swagger_fake_view", False):
            return Delivery.objects.none()
        return self.get_contract().deliveries.select_related("created_by")

    @extend_schema(request=DeliveryCreateSerializer, responses={201: DeliverySerializer})
    def create(self, request: Request, contract_pk: str) -> Response:
        contract = self.get_contract()
        serializer = DeliveryCreateSerializer(
            data=request.data, context={"today": timezone.localdate()}
        )
        serializer.is_valid(raise_exception=True)
        delivery = services.record_delivery(
            user=authenticated_user(request), contract_id=contract.pk, **serializer.validated_data
        )
        return Response(DeliverySerializer(delivery).data, status=status.HTTP_201_CREATED)
