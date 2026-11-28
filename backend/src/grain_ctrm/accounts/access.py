from rest_framework.exceptions import NotAuthenticated
from rest_framework.request import Request

from grain_ctrm.accounts.models import User


def authenticated_user(request: Request) -> User:
    """The logged-in user of a request that passed IsAuthenticated."""
    user = request.user
    if not isinstance(user, User):
        raise NotAuthenticated
    return user
