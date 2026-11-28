from django.contrib import admin
from django.urls import URLPattern, URLResolver, include, path
from drf_spectacular.views import SpectacularAPIView, SpectacularSwaggerView

from grain_ctrm.core import views as core_views

api_v1: list[URLPattern | URLResolver] = [
    path("", include("grain_ctrm.accounts.urls")),
    path("", include("grain_ctrm.refdata.urls")),
    path("", include("grain_ctrm.trading.urls")),
    path("", include("grain_ctrm.market.urls")),
    path("", include("grain_ctrm.risk.urls")),
    path("schema/", SpectacularAPIView.as_view(), name="schema"),
    path("docs/", SpectacularSwaggerView.as_view(url_name="schema"), name="docs"),
]

urlpatterns = [
    path("api/v1/", include(api_v1)),
    path("admin/", admin.site.urls),
    path("healthz", core_views.healthz, name="healthz"),
    path("readyz", core_views.readyz, name="readyz"),
    # nginx does not route /metrics, so only Prometheus inside the Compose network reaches it.
    path("metrics", core_views.metrics, name="metrics"),
]
