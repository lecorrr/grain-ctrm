import logging

from celery import shared_task
from django.db.models import DecimalField, F, Sum, Value
from django.db.models.functions import Coalesce

from grain_ctrm.trading.models import Contract

logger = logging.getLogger(__name__)


@shared_task(name="trading.reconcile_delivered_quantities")
def reconcile_delivered_quantities() -> int:
    """Check that every contract's delivered quantity equals the sum of its deliveries.

    `services.record_delivery` keeps them equal under a row lock; anything else writing to
    either table would break that, and positions would quietly drift.
    """
    out_of_step = (
        Contract.objects.annotate(
            deliveries_total=Coalesce(
                Sum("deliveries__quantity"),
                Value(0),
                output_field=DecimalField(max_digits=14, decimal_places=3),
            )
        )
        .exclude(delivered_quantity=F("deliveries_total"))
        .values_list("pk", "delivered_quantity", "deliveries_total")
    )
    count = 0
    for contract_id, delivered, deliveries_total in out_of_step.iterator():
        count += 1
        logger.error(
            "delivered quantity does not match the deliveries",
            extra={
                "contract_id": contract_id,
                "delivered_quantity": delivered,
                "deliveries_total": deliveries_total,
            },
        )
    return count
