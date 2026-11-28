from django.contrib import admin

from grain_ctrm.refdata.models import Book, Commodity, Counterparty


@admin.register(Commodity)
class CommodityAdmin(admin.ModelAdmin[Commodity]):
    list_display = ["code", "name"]


@admin.register(Counterparty)
class CounterpartyAdmin(admin.ModelAdmin[Counterparty]):
    list_display = ["name", "country", "credit_limit", "is_active"]
    list_filter = ["is_active", "country"]
    search_fields = ["name"]


@admin.register(Book)
class BookAdmin(admin.ModelAdmin[Book]):
    list_display = ["name"]
    filter_horizontal = ["traders"]
