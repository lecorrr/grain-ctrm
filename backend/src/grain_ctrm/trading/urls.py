from django.urls import path
from rest_framework.routers import SimpleRouter

from grain_ctrm.trading import views

router = SimpleRouter(use_regex_path=False)
router.register("contracts", views.ContractViewSet, basename="contract")

urlpatterns = [
    *router.urls,
    path(
        "contracts/<int:contract_pk>/deliveries/",
        views.DeliveryViewSet.as_view({"get": "list", "post": "create"}),
        name="contract-deliveries",
    ),
]
