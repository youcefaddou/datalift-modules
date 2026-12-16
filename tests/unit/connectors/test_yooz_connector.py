"""Yooz connector against the Yooz mock, in memory (DL-50)."""

import secrets
from datetime import UTC, datetime

import httpx
import pytest
from fastapi.testclient import TestClient

from connectors.yooz.connector import SUPPLIER_INVOICE, YoozConnector
from contracts.connector import (
    AuthenticationError,
    Page,
    RateLimitError,
    SourceUnavailableError,
    UnknownObjectTypeError,
)
from contracts.connector_contract import assert_read_contract
from mocks.yooz.app import APPLICATION_ID, SEED, USERNAME, create_app

ROWS = next(iter(SEED["data"].values()))
TEST_PASSWORD = secrets.token_urlsafe(32)


def connector(**kwargs) -> YoozConnector:
    options = {
        "username": USERNAME,
        "password": TEST_PASSWORD,
        "application_id": APPLICATION_ID,
    }
    options |= kwargs
    return YoozConnector(
        "http://testserver", client=TestClient(create_app(password=TEST_PASSWORD)), **options
    )


def test_passes_the_read_contract():
    assert_read_contract(connector(), SUPPLIER_INVOICE, "yoozNumber")


def test_reads_every_invoice_with_its_order_number():
    rows = list(connector().read(SUPPLIER_INVOICE))
    assert [r["yoozNumber"] for r in rows] == [r["yoozNumber"] for r in ROWS]
    assert [r["YZ_ORDER_NUMBER_YZ_INVOICE"] for r in rows] == ["PO-0001", "PO-0002", "PO-9999"]


@pytest.mark.parametrize("page_size", [1, 2, 3, 1000])
def test_pagination_gives_same_rows_whatever_the_page_size(page_size):
    rows = list(connector().read(SUPPLIER_INVOICE, page_size=page_size))
    assert len(rows) == len(ROWS)
    assert len({r["yoozNumber"] for r in rows}) == len(ROWS)


def test_read_page_cursor_is_the_page_number():
    c = connector()
    first = c.read_page(SUPPLIER_INVOICE, page_size=2)
    assert first.next_cursor == "1" and len(first.records) == 2
    last = c.read_page(SUPPLIER_INVOICE, first.next_cursor, page_size=2)
    assert last.next_cursor is None and len(last.records) == 1


def test_exactly_full_last_page_ends_cleanly():
    c = connector()
    assert c.read_page(SUPPLIER_INVOICE, "1", page_size=3) == Page([])


def test_incremental_read_since_last_execution():
    c = connector(last_execution=datetime(2026, 10, 5, tzinfo=UTC))
    assert [r["yoozNumber"] for r in c.read(SUPPLIER_INVOICE)] == [50002, 50003]


def test_expired_token_is_renewed():
    c = connector()
    c.read_page(SUPPLIER_INVOICE)
    first_token = c._token
    c._token_expires_at = 0
    assert c.read_page(SUPPLIER_INVOICE).records
    assert c._token != first_token


def test_rejected_token_is_renewed_once():
    c = connector()
    c.read_page(SUPPLIER_INVOICE)
    c._token = "revoked"  # the mock answers 401, the connector authenticates again
    assert c.read_page(SUPPLIER_INVOICE).records


def test_wrong_password_raises_authentication_error():
    with pytest.raises(AuthenticationError):
        list(connector(password="wrong").read(SUPPLIER_INVOICE))


def test_wrong_application_id_raises_authentication_error():
    with pytest.raises(AuthenticationError, match="409"):
        list(connector(application_id="other").read(SUPPLIER_INVOICE))


def test_health_check():
    assert connector().health_check().ok
    status = connector(password="wrong").health_check()
    assert not status.ok and "AuthenticationError" in status.detail


def test_describe_schema_and_unknown_object():
    c = connector()
    schema = c.describe_schema(SUPPLIER_INVOICE)
    assert schema["type"] == "object"
    assert set(ROWS[0]) >= set(schema["required"])
    assert set(schema["properties"]) <= set(ROWS[0])
    with pytest.raises(UnknownObjectTypeError):
        c.read_page("purchase_order")


def test_write_is_rejected_read_only_source():
    result = connector().write(SUPPLIER_INVOICE, ROWS)
    assert not result.written
    assert set(result.rejected) == {str(r["yoozNumber"]) for r in ROWS}


def _failing(status: int) -> YoozConnector:
    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path.endswith("/token"):
            return httpx.Response(200, json={"access_token": "t", "expires_in": 300})
        return httpx.Response(status, json={"code": "X", "message": "boom"})

    client = httpx.Client(base_url="http://yooz", transport=httpx.MockTransport(handler))
    return YoozConnector("http://yooz", "u", "p", "a", report_id="r", client=client)


@pytest.mark.parametrize(
    ("status", "error"), [(429, RateLimitError), (503, SourceUnavailableError)]
)
def test_http_errors_map_to_retryable_connector_errors(status, error):
    with pytest.raises(error) as raised:
        _failing(status).read_page(SUPPLIER_INVOICE)
    assert raised.value.retryable


def test_network_error_is_source_unavailable():
    def handler(request: httpx.Request) -> httpx.Response:
        raise httpx.ConnectError("refused", request=request)

    client = httpx.Client(base_url="http://yooz", transport=httpx.MockTransport(handler))
    c = YoozConnector("http://yooz", "u", "p", "a", report_id="r", client=client)
    with pytest.raises(SourceUnavailableError):
        c.read_page(SUPPLIER_INVOICE)


def test_from_env(monkeypatch):
    monkeypatch.delenv("YOOZ_BASE_URL", raising=False)
    with pytest.raises(AuthenticationError, match="YOOZ_BASE_URL"):
        YoozConnector.from_env()
    for name in ("YOOZ_BASE_URL", "YOOZ_USERNAME", "YOOZ_PASSWORD", "YOOZ_APPLICATION_ID"):
        monkeypatch.setenv(name, "http://x" if name == "YOOZ_BASE_URL" else "v")
    monkeypatch.setenv("YOOZ_PASSWORD", "")
    with pytest.raises(AuthenticationError, match="YOOZ_PASSWORD"):
        YoozConnector.from_env()
    monkeypatch.setenv("YOOZ_PASSWORD", TEST_PASSWORD)
    assert YoozConnector.from_env().source_system == "yooz"
