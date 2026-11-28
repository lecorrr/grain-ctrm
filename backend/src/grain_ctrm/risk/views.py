from datetime import date
from decimal import Decimal
from typing import Any

from django.db.models import F, QuerySet, Sum
from django.utils import timezone
from drf_spectacular.utils import extend_schema
from rest_framework.permissions import IsAuthenticated
from rest_framework.request import Request
from rest_framework.response import Response
from rest_framework.views import APIView

from grain_ctrm.accounts.access import authenticated_user
from grain_ctrm.accounts.models import User
from grain_ctrm.core.permissions import ModelPermissions
from grain_ctrm.refdata.models import Book, Commodity
from grain_ctrm.risk.exposure import counterparty_exposure
from grain_ctrm.risk.models import PositionSnapshot
from grain_ctrm.risk.permissions import CanViewExposure
from grain_ctrm.risk.positions import position_buckets
from grain_ctrm.risk.serializers import (
    ExposureSerializer,
    HistoryPointSerializer,
    HistoryQuerySerializer,
    PositionQuerySerializer,
    PositionReportSerializer,
)


class PositionsView(APIView):
    """Live open positions, valued at the latest prices published by `as_of`."""

    permission_classes = [IsAuthenticated, ModelPermissions]
    queryset = PositionSnapshot.objects.none()

    @extend_schema(parameters=[PositionQuerySerializer], responses=PositionReportSerializer)
    def get(self, request: Request) -> Response:
        query = PositionQuerySerializer(data=request.query_params)
        query.is_valid(raise_exception=True)
        params = query.validated_data
        commodity = params.get("commodity")
        as_of: date = params.get("as_of") or timezone.localdate()
        buckets = position_buckets(
            as_of=as_of,
            books=books_in_scope(authenticated_user(request), params.get("book")),
            commodity_id=commodity.pk if commodity else None,
        )
        codes = dict(Commodity.objects.values_list("id", "code"))
        rows = [_report_row(bucket, codes) for bucket in buckets]
        report = {"as_of": as_of, "rows": rows, "totals": _totals(rows)}
        return Response(PositionReportSerializer(report).data)


class PositionHistoryView(APIView):
    """Net position and MTM per day from the end-of-day snapshots."""

    permission_classes = [IsAuthenticated, ModelPermissions]
    queryset = PositionSnapshot.objects.none()

    @extend_schema(parameters=[HistoryQuerySerializer], responses=HistoryPointSerializer(many=True))
    def get(self, request: Request) -> Response:
        query = HistoryQuerySerializer(data=request.query_params)
        query.is_valid(raise_exception=True)
        params = query.validated_data
        snapshots = PositionSnapshot.objects.filter(
            commodity=params["commodity"], as_of__range=(params["date_from"], params["date_to"])
        )
        books = books_in_scope(authenticated_user(request), params.get("book"))
        if books is not None:
            snapshots = snapshots.filter(book__in=books)
        points = (
            snapshots.values("as_of")
            .annotate(net_qty=Sum(F("long_qty") - F("short_qty")), mtm=Sum("mtm"))
            .order_by("as_of")
        )
        return Response(HistoryPointSerializer(points, many=True).data)


class ExposureView(APIView):
    permission_classes = [IsAuthenticated, CanViewExposure]

    @extend_schema(responses=ExposureSerializer(many=True))
    def get(self, request: Request) -> Response:
        return Response(ExposureSerializer(counterparty_exposure(), many=True).data)


def books_in_scope(user: User, book_id: int | None) -> QuerySet[Book] | None:
    """Books a report covers; None means every book, without a filter."""
    if book_id is not None:
        return Book.objects.visible_to(user).filter(pk=book_id)
    if user.has_perm("refdata.view_all_books"):
        return None
    return Book.objects.visible_to(user)


def _report_row(bucket: dict[str, Any], codes: dict[int, str]) -> dict[str, Any]:
    return {
        "commodity": codes[bucket["commodity_id"]],
        "delivery_month": bucket["delivery_month"],
        "long_qty": bucket["long_qty"],
        "short_qty": bucket["short_qty"],
        "net_qty": bucket["long_qty"] - bucket["short_qty"],
        "avg_buy_price": bucket["avg_buy_price"],
        "avg_sell_price": bucket["avg_sell_price"],
        "market_price": bucket["market_price"],
        "mtm": bucket["mtm"],
    }


def _totals(rows: list[dict[str, Any]]) -> dict[str, Any]:
    priced = [row["mtm"] for row in rows if row["mtm"] is not None]
    return {
        "long_qty": sum((row["long_qty"] for row in rows), Decimal(0)),
        "short_qty": sum((row["short_qty"] for row in rows), Decimal(0)),
        "net_qty": sum((row["net_qty"] for row in rows), Decimal(0)),
        "mtm": sum(priced, Decimal(0)),
        "unpriced_buckets": len(rows) - len(priced),
    }
