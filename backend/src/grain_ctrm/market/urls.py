from django.urls import path

from grain_ctrm.market import views

urlpatterns = [
    path("prices/curve/", views.ForwardCurveView.as_view(), name="price-curve"),
]
