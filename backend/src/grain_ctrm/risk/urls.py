from django.urls import path

from grain_ctrm.risk import views

urlpatterns = [
    path("positions/", views.PositionsView.as_view(), name="positions"),
    path("positions/history/", views.PositionHistoryView.as_view(), name="position-history"),
    path("exposure/", views.ExposureView.as_view(), name="exposure"),
]
