from django.utils import timezone
from drf_spectacular.utils import extend_schema
from rest_framework.permissions import IsAuthenticated
from rest_framework.request import Request
from rest_framework.response import Response
from rest_framework.views import APIView

from grain_ctrm.core.permissions import ModelPermissions
from grain_ctrm.market.models import MarketPrice
from grain_ctrm.market.queries import forward_curve
from grain_ctrm.market.serializers import (
    CurvePointSerializer,
    CurveQuerySerializer,
    CurveSerializer,
)


class ForwardCurveView(APIView):
    permission_classes = [IsAuthenticated, ModelPermissions]
    # Tells ModelPermissions which model's permissions apply.
    queryset = MarketPrice.objects.none()

    @extend_schema(parameters=[CurveQuerySerializer], responses=CurveSerializer)
    def get(self, request: Request) -> Response:
        query = CurveQuerySerializer(data=request.query_params)
        query.is_valid(raise_exception=True)
        commodity = query.validated_data["commodity"]
        as_of = query.validated_data.get("as_of") or timezone.localdate()
        points = forward_curve(commodity, as_of)
        return Response(
            {
                "commodity": commodity.code,
                "as_of": as_of,
                "points": CurvePointSerializer(points, many=True).data,
            }
        )
