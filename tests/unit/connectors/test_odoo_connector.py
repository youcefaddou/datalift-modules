"""Odoo connector (DL-125) against the JSON-2 mock; against a real Odoo when configured.

Real Odoo: ODOO_TEST_URL, ODOO_TEST_API_KEY, ODOO_TEST_DATABASE (see connectors/odoo/README.md).
"""

import os
import secrets
from datetime import UTC, datetime
from decimal import Decimal

import httpx
import pytest
from fastapi.testclient import TestClient

from connectors.odoo.connector import SUPPLIER_INVOICE, OdooConnector
from contracts.connector import (
    AuthenticationError,
    ConnectorError,
    RateLimitError,
    SourceUnavailableError,
    UnknownObjectTypeError,
)
from contracts.connector_contract import assert_read_contract
from mocks.odoo.app import build_store, create_app
from synthetic_data.generator import generate

STORE = build_store()
TEST_API_KEY = secrets.token_urlsafe(32)


def connector(**kwargs) -> OdooConnector:
    client = TestClient(create_app(STORE, api_key=TEST_API_KEY))
    return OdooConnector(
        "http://testserver", kwargs.pop("key", TEST_API_KEY), client=client, **kwargs
    )


def test_passes_the_read_contract():
    assert_read_contract(connector(), SUPPLIER_INVOICE, "id")


def test_reads_every_bill_with_vendor_order_and_lines():
    invoices = {i.invoice_no: i for i in generate(42)["supplier_invoices"]}
    orders = {o.datalift_id: o.order_no for o in generate(42)["purchase_orders"]}
    bills = list(connector().read(SUPPLIER_INVOICE, page_size=7))
    assert {b["ref"] for b in bills} == set(invoices)
    for bill in bills:
        invoice = invoices[bill["ref"]]
        assert bill["partner_ref"] == invoice.identity
        assert bill["invoice_origin"] == orders[invoice.purchase_order_datalift_id]
        assert Decimal(str(bill["amount_total"])) == invoice.gross_curr_amount
        assert len(bill["lines"]) == len(invoice.lines)


def test_incremental_read_uses_write_date():
    assert (
        list(connector(last_execution=datetime(2027, 1, 1, tzinfo=UTC)).read(SUPPLIER_INVOICE))
        == []
    )
    since = datetime(2026, 11, 1, tzinfo=UTC)
    assert len(list(connector(last_execution=since).read(SUPPLIER_INVOICE))) == len(
        STORE["account.move"]
    )


def test_wrong_key_and_health_check():
    assert connector().health_check().ok
    status = connector(key="wrong").health_check()
    assert not status.ok and "Invalid apikey" in status.detail
    with pytest.raises(AuthenticationError):
        connector(key="wrong").read_page(SUPPLIER_INVOICE)


def test_unknown_object_and_read_only():
    with pytest.raises(UnknownObjectTypeError):
        connector().read_page("employee")
    result = connector().write(SUPPLIER_INVOICE, [{"id": 1}])
    assert not result.written and "1" in result.rejected


@pytest.mark.parametrize(
    ("status", "error"),
    [
        (429, RateLimitError),
        (503, SourceUnavailableError),
        (500, SourceUnavailableError),
        (404, ConnectorError),
    ],
)
def test_http_errors_map_to_connector_errors(status, error):
    transport = httpx.MockTransport(lambda r: httpx.Response(status, json={"message": "boom"}))
    client = httpx.Client(base_url="http://odoo", transport=transport)
    with pytest.raises(error):
        OdooConnector("http://odoo", "k", client=client).read_page(SUPPLIER_INVOICE)


def test_network_error_is_source_unavailable():
    def refuse(request):
        raise httpx.ConnectError("refused", request=request)

    client = httpx.Client(base_url="http://odoo", transport=httpx.MockTransport(refuse))
    with pytest.raises(SourceUnavailableError):
        OdooConnector("http://odoo", "k", client=client).read_page(SUPPLIER_INVOICE)


def test_from_env(monkeypatch):
    monkeypatch.delenv("ODOO_API_KEY", raising=False)
    with pytest.raises(AuthenticationError, match="ODOO"):
        OdooConnector.from_env()
    monkeypatch.setenv("ODOO_BASE_URL", "http://odoo")
    monkeypatch.setenv("ODOO_API_KEY", "")
    with pytest.raises(AuthenticationError, match="ODOO_API_KEY"):
        OdooConnector.from_env()
    monkeypatch.setenv("ODOO_API_KEY", TEST_API_KEY)
    assert OdooConnector.from_env().source_system == "odoo"


@pytest.mark.skipif(not os.environ.get("ODOO_TEST_URL"), reason="ODOO_TEST_URL not set")
def test_real_odoo_passes_the_read_contract():
    real = OdooConnector(
        os.environ["ODOO_TEST_URL"],
        os.environ["ODOO_TEST_API_KEY"],
        os.environ.get("ODOO_TEST_DATABASE"),
    )
    assert_read_contract(real, SUPPLIER_INVOICE, "id")
    bill = next(real.read(SUPPLIER_INVOICE))
    assert bill["partner_ref"] and bill["invoice_origin"] and bill["lines"]
