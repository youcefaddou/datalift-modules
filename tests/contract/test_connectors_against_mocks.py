"""DL-60: each connector against its simulated API; a missing or mistyped field breaks the test."""

import secrets
from collections.abc import Callable
from typing import Any

import httpx
import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from jsonschema import Draft202012Validator

from connectors.odoo.connector import SUPPLIER_INVOICE as ODOO_BILLS
from connectors.odoo.connector import OdooConnector
from connectors.yooz.connector import SUPPLIER_INVOICE as YOOZ_INVOICES
from connectors.yooz.connector import YoozConnector
from contracts.connector import Connector
from contracts.connector_contract import assert_read_contract
from mocks.odoo import app as odoo_mock
from mocks.yooz import app as yooz_mock

# Mock secrets come from the environment (DL-44): generate throwaway ones for the tests.
ODOO_KEY = secrets.token_urlsafe(32)
YOOZ_PASSWORD = secrets.token_urlsafe(32)


def odoo(client: httpx.Client) -> Connector:
    return OdooConnector("http://testserver", ODOO_KEY, client=client)


def yooz(client: httpx.Client) -> Connector:
    return YoozConnector(
        "http://testserver",
        client=client,
        username=yooz_mock.USERNAME,
        password=YOOZ_PASSWORD,
        application_id=yooz_mock.APPLICATION_ID,
    )


# (connector factory, mock app factory, object type, id field, required field to drop)
CASES = {
    "odoo": (odoo, lambda: odoo_mock.create_app(odoo_mock.build_store(), api_key=ODOO_KEY),
             ODOO_BILLS, "id", "amount_total"),
    "yooz": (yooz, lambda: yooz_mock.create_app(password=YOOZ_PASSWORD), YOOZ_INVOICES,
             "yoozNumber", "creationDate"),
}  # fmt: skip


def _strip(body: Any, field: str) -> Any:
    if isinstance(body, dict):
        return {k: _strip(v, field) for k, v in body.items() if k != field}
    if isinstance(body, list):
        return [_strip(v, field) for v in body]
    return body


def dropping(app: FastAPI, field: str) -> httpx.Client:
    """Client to the mock that removes `field` from every JSON response (simulated API drift)."""
    inner = TestClient(app)

    def handler(request: httpx.Request) -> httpx.Response:
        r = inner.request(
            request.method,
            request.url.path,
            params=request.url.params,
            content=request.content,
            headers=request.headers,
        )
        return httpx.Response(r.status_code, json=_strip(r.json(), field))

    return httpx.Client(base_url="http://testserver", transport=httpx.MockTransport(handler))


def assert_records_match_schema(connector: Connector, object_type: str) -> None:
    validator = Draft202012Validator(connector.describe_schema(object_type))
    for record in connector.read(object_type):
        errors = [e.message for e in validator.iter_errors(record)]
        assert not errors, f"{connector.source_system} {object_type}: {errors}"


@pytest.mark.parametrize("name", CASES)
def test_connector_honours_the_contract_against_its_mock(name: str) -> None:
    make: Callable[[httpx.Client], Connector]
    make, app, object_type, id_field, _ = CASES[name]
    connector = make(TestClient(app()))
    assert_read_contract(connector, object_type, id_field)
    assert_records_match_schema(connector, object_type)


@pytest.mark.parametrize("name", CASES)
def test_a_missing_field_breaks_the_contract(name: str) -> None:
    make, app, object_type, _, field = CASES[name]
    with pytest.raises(AssertionError, match=field):
        assert_records_match_schema(make(dropping(app(), field)), object_type)
