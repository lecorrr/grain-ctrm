import pytest
from django.contrib.auth.models import Group
from django.core.exceptions import ImproperlyConfigured

from grain_ctrm.accounts import roles

pytestmark = pytest.mark.django_db


def test_roles_are_synced_after_migrate() -> None:
    traders = Group.objects.get(name=roles.TRADERS)

    granted = {f"{p.content_type.app_label}.{p.codename}" for p in traders.permissions.all()}

    assert granted == roles.ROLE_PERMISSIONS[roles.TRADERS]


def test_sync_removes_permissions_taken_out_of_a_role(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setitem(roles.ROLE_PERMISSIONS, roles.TRADERS, frozenset({"trading.view_contract"}))

    roles.sync_roles()

    assert Group.objects.get(name=roles.TRADERS).permissions.count() == 1


def test_a_misspelt_permission_stops_the_sync(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setitem(
        roles.ROLE_PERMISSIONS, roles.TRADERS, frozenset({"trading.view_contracts"})
    )

    with pytest.raises(
        ImproperlyConfigured, match=r"unknown permissions: \['trading.view_contracts'\]"
    ):
        roles.sync_roles()
