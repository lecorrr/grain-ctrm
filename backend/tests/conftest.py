import os
from collections.abc import Callable

import pytest
from django.conf import settings
from redis import Redis, RedisError
from rest_framework.test import APIClient

from grain_ctrm.accounts.models import User
from grain_ctrm.accounts.roles import RISK_MANAGERS, TRADERS
from grain_ctrm.refdata.models import Book, Commodity, Counterparty
from tests.factories import BookFactory, CommodityFactory, CounterpartyFactory, UserFactory

ClientFor = Callable[[User | None], APIClient]


@pytest.fixture
def trader(db: None) -> User:
    return UserFactory.create(username="trader", roles=[TRADERS])


@pytest.fixture
def other_trader(db: None) -> User:
    return UserFactory.create(username="other-trader", roles=[TRADERS])


@pytest.fixture
def risk_manager(db: None) -> User:
    return UserFactory.create(username="risk", roles=[RISK_MANAGERS])


@pytest.fixture
def book(trader: User) -> Book:
    return BookFactory.create(name="Export wheat", traders=[trader])


@pytest.fixture
def other_book(other_trader: User) -> Book:
    return BookFactory.create(name="Oilseeds", traders=[other_trader])


@pytest.fixture
def wheat(db: None) -> Commodity:
    return CommodityFactory.create(code="WHEAT", name="Milling wheat")


@pytest.fixture
def counterparty(db: None) -> Counterparty:
    return CounterpartyFactory.create(name="Steppe Harvest Farm")


@pytest.fixture
def client_for() -> ClientFor:
    def login(user: User | None) -> APIClient:
        client = APIClient()
        if user is not None:
            client.force_login(user)
        return client

    return login


@pytest.fixture
def trader_client(client_for: ClientFor, trader: User) -> APIClient:
    return client_for(trader)


@pytest.fixture
def risk_client(client_for: ClientFor, risk_manager: User) -> APIClient:
    return client_for(risk_manager)


@pytest.fixture
def live_redis() -> None:
    client = Redis.from_url(settings.REDIS_URL, socket_connect_timeout=1)
    try:
        client.ping()
    except RedisError:
        if os.environ.get("CI"):
            pytest.fail(f"Redis at {settings.REDIS_URL} is not reachable in the pipeline")
        pytest.skip("Redis is not running; start it to run this test")
    finally:
        client.close()
