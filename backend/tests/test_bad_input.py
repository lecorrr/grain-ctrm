"""Input the API cannot use is answered with a client error, never a server error."""

from base64 import b64encode
from urllib.parse import urlencode

import pytest
from hypothesis import HealthCheck, given, settings
from hypothesis import strategies as st
from rest_framework.test import APIClient

from grain_ctrm.refdata.models import Book, Commodity
from tests.factories import ContractFactory

pytestmark = pytest.mark.django_db

NUL = "\x00"


def cursor(position: str) -> str:
    """A cursor in DRF's format that points at `position`."""
    return b64encode(urlencode({"p": position}).encode()).decode()


@pytest.mark.parametrize(
    ("path", "query"),
    [
        ("/api/v1/positions/", {}),
        ("/api/v1/positions/history/", {"date_from": "2026-11-02", "date_to": "2026-11-27"}),
        ("/api/v1/prices/curve/", {}),
    ],
)
def test_commodity_code_with_a_nul_character_is_unknown(
    risk_client: APIClient, wheat: Commodity, path: str, query: dict[str, str]
) -> None:
    response = risk_client.get(path, {"commodity": f"WH{NUL}EAT"} | query)

    assert response.status_code == 400
    assert "commodity" in response.json()


@pytest.mark.parametrize(
    ("path", "position"),
    [
        ("/api/v1/contracts/", "abc"),
        ("/api/v1/contracts/", NUL),
        ("/api/v1/contracts/{contract}/deliveries/", "abc"),
        ("/api/v1/counterparties/", NUL),
    ],
)
def test_cursor_pointing_where_the_list_cannot_go_is_refused(
    trader_client: APIClient, book: Book, path: str, position: str
) -> None:
    contract = ContractFactory.create(book=book, confirmed=True)

    response = trader_client.get(path.format(contract=contract.pk), {"cursor": cursor(position)})

    assert response.status_code == 404
    assert response.json() == {"detail": "Invalid cursor"}


FILTERS = {
    "/api/v1/contracts/": [
        "side",
        "status",
        "book",
        "counterparty",
        "commodity",
        "delivery_month",
        "delivery_month_from",
        "delivery_month_to",
        "page_size",
        "cursor",
    ],
    "/api/v1/counterparties/": ["name", "country", "is_active", "page_size", "cursor"],
    "/api/v1/positions/": ["as_of", "book", "commodity"],
    "/api/v1/positions/history/": ["commodity", "date_from", "date_to", "book"],
    "/api/v1/prices/curve/": ["commodity", "as_of"],
}
# Any text, control characters included; whole numbers, the 64-bit limit and past it among
# them; and cursors that point at text.
text = st.text(st.characters(codec="utf-8"), max_size=12)
numbers = st.one_of(st.integers(), st.integers(min_value=2**63 - 1, max_value=2**64))
values = st.one_of(text, numbers.map(str), text.map(cursor))


@pytest.mark.parametrize(("path", "names"), FILTERS.items())
@settings(
    max_examples=50,
    deadline=None,
    # Fixtures are shared by all examples, and the requests only read.
    suppress_health_check=[HealthCheck.function_scoped_fixture],
)
@given(data=st.data())
def test_no_query_string_causes_a_server_error(
    risk_client: APIClient, path: str, names: list[str], data: st.DataObject
) -> None:
    query = data.draw(st.dictionaries(st.sampled_from(names), values))

    assert risk_client.get(path, query).status_code < 500
