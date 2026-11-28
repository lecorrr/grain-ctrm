from django.apps import AppConfig


class CoreConfig(AppConfig):
    name = "grain_ctrm.core"
    label = "core"

    def ready(self) -> None:
        import django_stubs_ext
        from rest_framework import generics, serializers

        # Lets `ModelSerializer[Contract]` and friends, which the type checker needs, be
        # written at runtime too.
        django_stubs_ext.monkeypatch(
            extra_classes=[serializers.BaseSerializer, generics.GenericAPIView]
        )
