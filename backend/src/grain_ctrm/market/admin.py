from django.contrib import admin

from grain_ctrm.market.models import MarketPrice


@admin.register(MarketPrice)
class MarketPriceAdmin(admin.ModelAdmin[MarketPrice]):
    list_display = ["commodity", "delivery_month", "as_of", "price", "source"]
    list_filter = ["commodity", "source"]
    date_hierarchy = "as_of"
    show_full_result_count = False
