from rest_framework import serializers

from grain_ctrm.accounts.models import User


class LoginSerializer(serializers.Serializer[None]):
    username = serializers.CharField(max_length=150)
    password = serializers.CharField(max_length=4096, trim_whitespace=False)


class MeSerializer(serializers.ModelSerializer[User]):
    full_name = serializers.CharField(source="get_full_name")
    roles = serializers.SerializerMethodField()
    can_trade = serializers.SerializerMethodField()
    can_view_all_books = serializers.SerializerMethodField()
    can_view_exposure = serializers.SerializerMethodField()

    class Meta:
        model = User
        fields = [
            "id",
            "username",
            "full_name",
            "roles",
            "can_trade",
            "can_view_all_books",
            "can_view_exposure",
        ]

    def get_roles(self, user: User) -> list[str]:
        return sorted(group.name for group in user.groups.all())

    def get_can_trade(self, user: User) -> bool:
        return user.has_perm("trading.add_contract")

    def get_can_view_all_books(self, user: User) -> bool:
        return user.has_perm("refdata.view_all_books")

    def get_can_view_exposure(self, user: User) -> bool:
        return user.has_perm("risk.view_exposure")
