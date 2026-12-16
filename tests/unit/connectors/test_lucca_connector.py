"""Lucca connector (DL-51) against the Lucca mock (DL-47) and a fake transport for errors."""

import secrets
from collections.abc import Callable
from datetime import UTC, datetime

import httpx
import pytest
from fastapi.testclient import TestClient

import mocks.lucca.app as lucca_mock
from connectors.lucca.connector import API_VERSION, EMPLOYEE, LuccaConnector
from contracts.connector import (
    AuthenticationError,
    ConnectorError,
    RateLimitError,
    SourceUnavailableError,
    UnknownObjectTypeError,
)
from contracts.connector_contract import assert_read_contract
from synthetic_data.mock_data import dataset, lucca_seed

BASE_SEED = lucca_mock.SEED
TEST_SECRET = secrets.token_urlsafe(32)


def connector(secret: str = TEST_SECRET, **kwargs) -> LuccaConnector:
    client = TestClient(lucca_mock.create_app(client_secret=TEST_SECRET))
    return LuccaConnector(
        "http://testserver", lucca_mock.CLIENT_ID, secret, client=client, **kwargs
    )


def fake(handler: Callable[[httpx.Request], httpx.Response], **kwargs) -> LuccaConnector:
    """Connector on a fake Lucca: the token endpoint always answers, `handler` the rest."""

    def route(request: httpx.Request) -> httpx.Response:
        if request.url.path == "/connect/token":
            return httpx.Response(200, json={"access_token": "t", "expires_in": 3600})
        return handler(request)

    client = httpx.Client(base_url="https://lucca.test", transport=httpx.MockTransport(route))
    return LuccaConnector("https://lucca.test", "id", "secret", client=client, **kwargs)


# Contract and full read


def test_passes_the_read_contract():
    assert_read_contract(connector(), EMPLOYEE, "id")


def test_reads_every_seed_employee_with_departures():
    records = list(connector().read(EMPLOYEE, page_size=2))
    assert [r["id"] for r in records] == ["1001", "1002", "1003", "1004", "1005"]
    assert {r["employeeNumber"]: r["status"] for r in records} == {
        "EMP-0001": "active",
        "EMP-0002": "active",
        "EMP-0003": "active",
        "EMP-0004": "upcoming",
        "EMP-0005": "deactivated",  # departure
    }
    assert all({"createdAt", "lastUpdatedAt"} <= r.keys() for r in records)


@pytest.mark.parametrize("defects", [False, True])
def test_reads_every_employee_of_the_test_dataset(monkeypatch, defects: bool):
    """Mock serving the synthetic dataset v2 (DATALIFT_MOCK_DATA=v2), with or without defects."""
    data = dataset(seed=42, profile="small", defects=defects)
    monkeypatch.setattr(lucca_mock, "SEED", lucca_seed(data, BASE_SEED))
    records = list(connector().read(EMPLOYEE, page_size=7))
    assert len(records) == len(data["employees"])
    assert len({r["id"] for r in records}) == len(records)
    assert sorted(r["employeeNumber"] or "" for r in records) == sorted(
        e["employee_number"] or "" for e in data["employees"]
    )


def test_health_check_counts_employees():
    status = connector().health_check()
    assert status.ok and status.detail == "5 employees"


# Incremental read


@pytest.mark.parametrize(
    ("since", "expected"),
    [
        (datetime(2026, 10, 1, tzinfo=UTC), ["1001", "1003", "1004"]),
        (datetime(2026, 10, 1), ["1001", "1003", "1004"]),  # naive = UTC
        (datetime(2026, 10, 1, 8, 0, 0, 500000, tzinfo=UTC), ["1001", "1003", "1004"]),
        (datetime(2027, 1, 1, tzinfo=UTC), []),
    ],
)
def test_incremental_read_uses_last_updated_at(since: datetime, expected: list[str]):
    assert [r["id"] for r in connector(last_execution=since).read(EMPLOYEE)] == expected


def test_incremental_filter_format():
    seen: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        seen.append(request)
        return httpx.Response(200, json={"items": [], "links": {"prev": None, "next": None}})

    since = datetime(2026, 10, 1, 9, 30, tzinfo=UTC)
    list(fake(handler, last_execution=since).read(EMPLOYEE))
    assert seen[0].url.params["lastUpdatedAt"] == "2026-10-01T09:30:00Z--.."
    assert seen[0].headers["Api-Version"] == API_VERSION


# Pagination


def test_page_size_is_clamped_and_cursor_comes_from_next_link():
    c = connector()
    first = c.read_page(EMPLOYEE, page_size=2)
    assert [r["id"] for r in first.records] == ["1001", "1002"] and first.next_cursor
    second = c.read_page(EMPLOYEE, first.next_cursor, page_size=2)
    assert [r["id"] for r in second.records] == ["1003", "1004"]
    assert c.read_page(EMPLOYEE, page_size=5000).next_cursor is None
    assert len(c.read_page(EMPLOYEE, page_size=0).records) == 1


def test_next_link_without_cursor_is_an_error():
    def handler(request: httpx.Request) -> httpx.Response:
        links = {"prev": None, "next": {"href": "https://lucca.test/lucca-api/employees"}}
        return httpx.Response(200, json={"items": [], "links": links})

    with pytest.raises(ConnectorError, match="without page cursor"):
        fake(handler).read_page(EMPLOYEE)


# Authentication


def test_wrong_secret_raises_authentication_error():
    with pytest.raises(AuthenticationError, match="token refused"):
        list(connector(secret="wrong").read(EMPLOYEE))
    assert not connector(secret="wrong").health_check().ok


def test_token_is_reused_across_pages(monkeypatch):
    c = connector()
    calls = []
    original = c._authenticate
    monkeypatch.setattr(c, "_authenticate", lambda: calls.append(1) or original())
    assert len(list(c.read(EMPLOYEE, page_size=1))) == 5
    assert len(calls) == 1


def test_expired_or_revoked_token_is_renewed():
    c = connector()
    c.read_page(EMPLOYEE)
    c._token_expires_at = 0  # expired: renewed before the call
    assert len(c.read_page(EMPLOYEE).records) == 5
    c._token = "revoked"  # unknown to the API: 401, renewed once
    assert len(c.read_page(EMPLOYEE).records) == 5


def test_persistent_401_raises_authentication_error():
    with pytest.raises(AuthenticationError):
        fake(lambda r: httpx.Response(401, json={"detail": "no"})).read_page(EMPLOYEE)


def test_token_url_on_another_host():
    hosts: list[str] = []

    def route(request: httpx.Request) -> httpx.Response:
        hosts.append(request.url.host)
        if request.url.host == "accounts.lucca.test":
            assert request.url.path == "/connect/token"
            return httpx.Response(200, json={"access_token": "t", "expires_in": 3600})
        assert request.headers["Authorization"] == "Bearer t"
        return httpx.Response(200, json={"items": [{"id": "1"}], "links": {"next": None}})

    client = httpx.Client(base_url="https://api.lucca.test", transport=httpx.MockTransport(route))
    c = LuccaConnector(
        "https://api.lucca.test",
        "id",
        "secret",
        token_url="https://accounts.lucca.test/connect/token",
        client=client,
    )
    assert c.read_page(EMPLOYEE).records == [{"id": "1"}]
    assert hosts == ["accounts.lucca.test", "api.lucca.test"]


# Errors


@pytest.mark.parametrize(
    ("status", "error"),
    [
        (403, AuthenticationError),
        (429, RateLimitError),
        (500, SourceUnavailableError),
        (503, SourceUnavailableError),
        (400, ConnectorError),
    ],
)
def test_http_errors_map_to_connector_errors(status: int, error: type[ConnectorError]):
    c = fake(lambda r: httpx.Response(status, json={"status": status, "detail": "boom"}))
    with pytest.raises(error, match=f"Lucca {status}: boom"):
        c.read_page(EMPLOYEE)


def test_retryable_errors_are_flagged():
    assert RateLimitError.retryable and SourceUnavailableError.retryable
    assert not AuthenticationError.retryable


def test_network_failure_is_source_unavailable():
    def handler(request: httpx.Request) -> httpx.Response:
        raise httpx.ConnectError("down", request=request)

    with pytest.raises(SourceUnavailableError, match="unreachable"):
        fake(handler).read_page(EMPLOYEE)
    assert not fake(handler).health_check().ok


# Other operations


def test_write_is_refused():
    result = connector().write(EMPLOYEE, [{"id": "1001"}, {"id": "1002"}])
    assert result.written == [] and set(result.rejected) == {"1001", "1002"}


def test_describe_schema_has_the_id():
    schema = connector().describe_schema(EMPLOYEE)
    assert schema["type"] == "object" and "id" in schema["required"]


@pytest.mark.parametrize("call", ["read_page", "write", "describe_schema"])
def test_unknown_object_type(call: str):
    method = getattr(connector(), call)
    args = ("department", []) if call == "write" else ("department",)
    with pytest.raises(UnknownObjectTypeError):
        method(*args)


def test_from_env(monkeypatch):
    for name in ("LUCCA_BASE_URL", "LUCCA_CLIENT_ID", "LUCCA_CLIENT_SECRET", "LUCCA_TOKEN_URL"):
        monkeypatch.delenv(name, raising=False)
    with pytest.raises(AuthenticationError, match="LUCCA_BASE_URL"):
        LuccaConnector.from_env()
    monkeypatch.setenv("LUCCA_BASE_URL", "http://localhost:8004")
    monkeypatch.setenv("LUCCA_CLIENT_ID", "datalift-mock")
    monkeypatch.setenv("LUCCA_CLIENT_SECRET", "")
    with pytest.raises(AuthenticationError, match="LUCCA_CLIENT_SECRET"):
        LuccaConnector.from_env()
    monkeypatch.setenv("LUCCA_CLIENT_SECRET", TEST_SECRET)
    monkeypatch.setenv("LUCCA_TOKEN_URL", "https://accounts.lucca.test/connect/token")
    c = LuccaConnector.from_env()
    assert c._token_url == "https://accounts.lucca.test/connect/token"
    assert c.source_system == "lucca"
