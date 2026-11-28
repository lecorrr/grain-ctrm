from django.contrib import admin

from grain_ctrm.trading.models import Contract, Delivery


@admin.register(Contract)
class ContractAdmin(admin.ModelAdmin[Contract]):
    """Read-only: changes go through the API, where the trading rules are enforced."""

    list_display = ["id", "side", "status", "book", "counterparty", "commodity", "quantity"]
    list_filter = ["status", "side", "commodity", "book"]
    list_select_related = ["book", "counterparty", "commodity"]
    show_full_result_count = False

    def has_add_permission(self, request: object) -> bool:
        return False

    def has_change_permission(self, request: object, obj: object = None) -> bool:
        return False

    def has_delete_permission(self, request: object, obj: object = None) -> bool:
        return False


@admin.register(Delivery)
class DeliveryAdmin(admin.ModelAdmin[Delivery]):
    list_display = ["ticket_number", "contract", "delivered_on", "quantity"]
    raw_id_fields = ["contract"]
    show_full_result_count = False

    def has_add_permission(self, request: object) -> bool:
        return False

    def has_change_permission(self, request: object, obj: object = None) -> bool:
        return False

    def has_delete_permission(self, request: object, obj: object = None) -> bool:
        return False
