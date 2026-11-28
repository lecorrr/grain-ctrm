import pytest
from django.core.cache import cache
from pytest_django import Settings
from rest_framework.test import APIClient

from grain_ctrm.accounts.models import User
from tests.factories import PASSWORD

pytestmark = pytest.mark.django_db


@pytest.fixture(autouse=True)
def _reset_throttle() -> None:
    cache.clear()


def csrf_client() -> APIClient:
    client = APIClient(enforce_csrf_checks=True)
    response = client.get("/api/v1/auth/csrf/")
    assert response.status_code == 204
    client.credentials(HTTP_X_CSRFTOKEN=client.cookies["csrftoken"].value)
    return client


def test_login_starts_a_session_and_returns_the_user(trader: User) -> None:
    client = csrf_client()

    response = client.post("/api/v1/auth/login/", {"username": "trader", "password": PASSWORD})

    assert response.status_code == 200
    assert response.json()["username"] == "trader"
    assert response.json()["roles"] == ["Traders"]
    assert response.json()["can_trade"] is True
    assert client.get("/api/v1/auth/me/").status_code == 200


def test_login_rejects_a_request_without_csrf_token(trader: User) -> None:
    client = APIClient(enforce_csrf_checks=True)

    response = client.post("/api/v1/auth/login/", {"username": "trader", "password": PASSWORD})

    assert response.status_code == 403


def test_forwarded_scheme_counts_only_behind_a_proxy(trader: User, settings: Settings) -> None:
    # Over HTTPS the CSRF check also requires a Referer, so a client able to claim HTTPS
    # would change which checks apply to it.
    login = {"username": "trader", "password": PASSWORD}

    direct = csrf_client().post("/api/v1/auth/login/", login, HTTP_X_FORWARDED_PROTO="https")
    settings.SECURE_PROXY_SSL_HEADER = ("HTTP_X_FORWARDED_PROTO", "https")
    proxied = csrf_client().post("/api/v1/auth/login/", login, HTTP_X_FORWARDED_PROTO="https")

    assert direct.status_code == 200
    assert proxied.status_code == 403


@pytest.mark.parametrize(
    ("username", "password"),
    [("trader", "wrong-password-entirely"), ("nobody", PASSWORD)],
    ids=["wrong password", "unknown user"],
)
def test_bad_credentials_get_the_same_answer(trader: User, username: str, password: str) -> None:
    response = csrf_client().post(
        "/api/v1/auth/login/", {"username": username, "password": password}
    )

    assert response.status_code == 400
    assert response.json() == {
        "detail": "Wrong username or password.",
        "code": "invalid_credentials",
    }


def test_login_is_throttled(trader: User) -> None:
    client = csrf_client()
    statuses = [
        client.post("/api/v1/auth/login/", {"username": "trader", "password": "nope"}).status_code
        for _ in range(11)
    ]

    assert statuses[:10] == [400] * 10
    assert statuses[10] == 429


def test_logout_ends_the_session(trader: User) -> None:
    client = csrf_client()
    client.post("/api/v1/auth/login/", {"username": "trader", "password": PASSWORD})
    client.credentials(HTTP_X_CSRFTOKEN=client.cookies["csrftoken"].value)

    assert client.post("/api/v1/auth/logout/").status_code == 204
    assert client.get("/api/v1/auth/me/").status_code == 401


def test_anonymous_requests_get_401_with_a_scheme() -> None:
    response = APIClient().get("/api/v1/auth/me/")

    assert response.status_code == 401
    assert response["WWW-Authenticate"] == 'Session realm="api"'


def test_risk_manager_flags(risk_client: APIClient) -> None:
    body = risk_client.get("/api/v1/auth/me/").json()

    assert body["roles"] == ["Risk managers"]
    assert body["can_trade"] is False
    assert body["can_view_all_books"] is True
    assert body["can_view_exposure"] is True
