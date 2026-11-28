from django.contrib import admin

from grain_ctrm.risk.models import PositionSnapshot


@admin.register(PositionSnapshot)
class PositionSnapshotAdmin(admin.ModelAdmin[PositionSnapshot]):
    list_display = ["as_of", "book", "commodity", "delivery_month", "long_qty", "short_qty", "mtm"]
    list_filter = ["commodity", "book"]
    date_hierarchy = "as_of"
    show_full_result_count = False
