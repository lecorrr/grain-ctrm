from typing import Any

from django.apps import AppConfig, apps
from django.db.models.signals import post_migrate


class AccountsConfig(AppConfig):
    name = "grain_ctrm.accounts"
    label = "accounts"

    def ready(self) -> None:
        from grain_ctrm.accounts import schema  # noqa: F401 (registers the OpenAPI extension)

        post_migrate.connect(_sync_roles_after_migrate, sender=self)


def _sync_roles_after_migrate(sender: AppConfig, using: str, **kwargs: Any) -> None:
    from django.contrib.auth.management import create_permissions

    from grain_ctrm.accounts.roles import sync_roles

    # post_migrate runs app by app, so the permissions of apps listed after this one
    # may not exist yet.
    for app_config in apps.get_app_configs():
        create_permissions(app_config, verbosity=0, using=using)
    sync_roles(using=using)
