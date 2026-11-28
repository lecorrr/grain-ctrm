from rest_framework.routers import SimpleRouter

from grain_ctrm.refdata import views

router = SimpleRouter(use_regex_path=False)
router.register("commodities", views.CommodityViewSet)
router.register("books", views.BookViewSet, basename="book")
router.register("counterparties", views.CounterpartyViewSet)

urlpatterns = router.urls
