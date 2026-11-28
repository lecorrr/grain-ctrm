"""Groups and the permissions each one grants.

`sync_roles` makes the database match this module. It runs after every `migrate`.
"""

from django.contrib.auth.models import Group, Permission
from django.core.exceptions import ImproperlyConfigured
from django.db import transaction

TRADERS = "Traders"
RISK_MANAGERS = "Risk managers"

_READ_REFERENCE_DATA = frozenset(
    {
        "refdata.view_commodity",
        "refdata.view_counterparty",
        "refdata.view_book",
        "market.view_marketprice",
        "risk.view_positionsnapshot",
    }
)

ROLE_PERMISSIONS: dict[str, frozenset[str]] = {
    TRADERS: _READ_REFERENCE_DATA
    | {
        "trading.view_contract",
        "trading.add_contract",
        "trading.change_contract",
        "trading.view_delivery",
        "trading.add_delivery",
    },
    RISK_MANAGERS: _READ_REFERENCE_DATA
    | {
        "refdata.change_counterparty",
        "refdata.view_all_books",
        "trading.view_contract",
        "trading.view_delivery",
        "risk.view_exposure",
    },
}


def sync_roles(using: str = "default") -> None:
    with transaction.atomic(using=using):
        for group_name, names in ROLE_PERMISSIONS.items():
            group, _ = Group.objects.using(using).get_or_create(name=group_name)
            group.permissions.set(_find_permissions(names, using))


def _find_permissions(names: frozenset[str], using: str) -> list[Permission]:
    wanted = {tuple(name.split(".", 1)) for name in names}
    candidates = (
        Permission.objects.using(using)
        .select_related("content_type")
        .filter(codename__in={codename for _, codename in wanted})
    )
    found = [p for p in candidates if (p.content_type.app_label, p.codename) in wanted]
    missing = wanted - {(p.content_type.app_label, p.codename) for p in found}
    if missing:
        names_missing = sorted(".".join(m) for m in missing)
        raise ImproperlyConfigured(f"roles refer to unknown permissions: {names_missing}")
    return found
