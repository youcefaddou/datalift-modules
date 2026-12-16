"""Bronze to silver conversion (DL-54). Database tests skipped without DATALIFT_TEST_DATABASE_URL."""

import os
import secrets
import uuid
from datetime import UTC, datetime
from decimal import Decimal

import pytest
from fastapi.testclient import TestClient

from connectors.yooz.connector import SUPPLIER_INVOICE, YoozConnector
from contracts.v1 import Employee, InvoiceLine, SupplierInvoice
from mocks.yooz.app import APPLICATION_ID, SEED, USERNAME, create_app
from pipelines.bronze import BronzeRow, ingest
from pipelines.quality import detect_all
from pipelines.silver import Resolver, convert, load, lucca_employee, yooz_invoice

DATABASE_URL = os.environ.get("DATALIFT_TEST_DATABASE_URL")
EXTRACTED_AT = datetime(2026, 12, 16, 9, 0, tzinfo=UTC)
YOOZ_ROWS = next(iter(SEED["data"].values()))
TEST_YOOZ_PASSWORD = secrets.token_urlsafe(32)
TEST_ODOO_API_KEY = secrets.token_urlsafe(32)
# Lucca employee, field names of mocks/specs/lucca/real_openapi_specs.json (schema employee).
LUCCA = {
    "id": "416",
    "remoteId": None,
    "employeeNumber": "EMP-0001",
    "givenName": "Camille",
    "familyName": "Exemple",
    "email": "camille.exemple.0001@exemple.invalid",
    "phoneNumber": "0639980001",
    "status": "active",
}


def bronze(payload: dict, source_id: str) -> BronzeRow:
    return BronzeRow(source_id, EXTRACTED_AT, payload)


def yooz_rows() -> list[BronzeRow]:
    return [bronze(r, str(r["yoozNumber"])) for r in YOOZ_ROWS]


# --- Pure conversion ---------------------------------------------------------------------


def test_yooz_row_becomes_invoice_with_lines_and_lineage():
    objects = yooz_invoice(yooz_rows()[0], Resolver())
    invoice, *lines = objects
    assert isinstance(invoice, SupplierInvoice) and all(isinstance(x, InvoiceLine) for x in lines)
    assert (invoice.source_system, invoice.source_id, invoice.extracted_at) == (
        "yooz",
        "50001",
        EXTRACTED_AT,
    )
    assert (invoice.invoice_no, invoice.identity, str(invoice.invoice_date)) == (
        "FAC-FICT-0101",
        "SUP-0001",
        "2026-10-01",
    )
    assert invoice.gross_curr_amount == Decimal("1200.0")
    assert invoice.net_curr_amount == sum(line.net_curr_amount for line in lines)
    assert {line.supplier_invoice_datalift_id for line in lines} == {invoice.datalift_id}
    assert all(line.source_id.startswith("50001-") for line in lines)


def test_same_supplier_gets_one_id_whatever_the_source():
    resolver = Resolver()
    invoice = yooz_invoice(yooz_rows()[0], resolver)[0]
    from_ifs = resolver.resolve("supplier", "ifs", "SUP-0001", shared_key="SUP-0001")
    assert invoice.supplier_datalift_id == from_ifs
    rows = {
        (r.source_system, r.source_id) for r in resolver.new_rows if r.object_type == "supplier"
    }
    assert rows == {("yooz", "SUP-0001"), ("ifs", "SUP-0001")}


def test_same_employee_gets_one_id_in_lucca_and_ifs():
    resolver = Resolver()
    [employee] = lucca_employee(bronze(LUCCA, "416"), resolver)
    assert isinstance(employee, Employee)
    assert (employee.emp_no, employee.lucca_id, employee.source_id) == ("EMP-0001", "416", "416")
    assert resolver.resolve("employee", "ifs", "EMP-0001", shared_key="EMP-0001") == (
        employee.datalift_id
    )


def test_existing_mapping_wins_over_the_shared_key():
    resolver = Resolver()
    first = resolver.resolve("employee", "lucca", "416", shared_key="EMP-0001")
    # Employee number changed in Lucca: same Lucca record, same datalift_id.
    assert resolver.resolve("employee", "lucca", "416", shared_key="EMP-0999") == first


def test_rejected_record_is_set_aside_without_identity():
    broken = {**YOOZ_ROWS[1], "YZ_INVOICE_NUMBER_YZ_INVOICE": None}
    rows = [yooz_rows()[0], bronze(broken, "50002")]
    resolver = Resolver()
    result = convert(rows, yooz_invoice, resolver)
    assert set(result.rejected) == {"50002"} and "invoice_no" in result.rejected["50002"]
    assert {o.source_id for o in result.objects if isinstance(o, SupplierInvoice)} == {"50001"}
    assert not any(r.source_id == "50002" for r in resolver.new_rows)


def test_silver_output_feeds_the_quality_rules():
    objects = convert(yooz_rows(), yooz_invoice, Resolver()).objects
    dataset = {
        "supplier_invoices": [
            o.model_dump(mode="json") for o in objects if isinstance(o, SupplierInvoice)
        ],
        "purchase_orders": [],  # not read yet: every order is unknown
    }
    no_po = {a.record_id for a in detect_all(dataset) if a.rule == "Q-NO-PO"}
    assert len(no_po) == 3
    assert not [a for a in detect_all(dataset) if a.rule != "Q-NO-PO"]


# --- Loading in PostgreSQL ---------------------------------------------------------------


@pytest.fixture
def conn():
    if not DATABASE_URL:
        pytest.skip("DATALIFT_TEST_DATABASE_URL not set")
    psycopg = pytest.importorskip("psycopg")
    schema = f"test_{uuid.uuid4().hex[:12]}"
    with psycopg.connect(DATABASE_URL, autocommit=True) as connection:
        connection.execute(f"CREATE SCHEMA {schema}")
        connection.execute(f"SET search_path TO {schema}")
        try:
            yield connection
        finally:
            connection.execute(f"DROP SCHEMA {schema} CASCADE")


def yooz() -> YoozConnector:
    client = TestClient(create_app(password=TEST_YOOZ_PASSWORD))
    return YoozConnector(
        "http://testserver",
        USERNAME,
        TEST_YOOZ_PASSWORD,
        APPLICATION_ID,
        client=client,
    )


def scalar(conn, query: str):
    return conn.execute(query).fetchone()[0]


def test_bronze_run_is_loaded_in_silver_with_lineage(conn):
    ingest(conn, yooz(), SUPPLIER_INVOICE, id_field="yoozNumber", extracted_at=EXTRACTED_AT)
    result = load(conn, "yooz", SUPPLIER_INVOICE)
    lines = sum(len(r["YZ_INVOICE_LINE"]) for r in YOOZ_ROWS)
    assert (result.loaded, result.rejected) == (len(YOOZ_ROWS) + lines, {})
    assert scalar(conn, "SELECT count(*) FROM silver_supplier_invoice") == len(YOOZ_ROWS)
    assert scalar(conn, "SELECT count(*) FROM silver_invoice_line") == lines
    missing_lineage = (
        "SELECT count(*) FROM silver_supplier_invoice "
        "WHERE source_system IS NULL OR source_id IS NULL OR extracted_at IS NULL"
    )
    assert scalar(conn, missing_lineage) == 0
    gross = scalar(
        conn, "SELECT gross_curr_amount FROM silver_supplier_invoice WHERE source_id='50001'"
    )
    assert gross == Decimal("1200.0")


def test_loading_twice_creates_no_duplicate(conn):
    ingest(conn, yooz(), SUPPLIER_INVOICE, id_field="yoozNumber")
    first = load(conn, "yooz", SUPPLIER_INVOICE)
    second = load(conn, "yooz", SUPPLIER_INVOICE)
    assert second.new_identities == 0 and first.new_identities > 0
    assert scalar(conn, "SELECT count(*) FROM silver_supplier_invoice") == len(YOOZ_ROWS)
    assert scalar(conn, "SELECT count(*) FROM silver_identity_map") == first.new_identities


def test_identity_map_links_yooz_supplier_codes(conn):
    ingest(conn, yooz(), SUPPLIER_INVOICE, id_field="yoozNumber")
    load(conn, "yooz", SUPPLIER_INVOICE)
    suppliers = conn.execute(
        "SELECT source_id, datalift_id FROM silver_identity_map "
        "WHERE object_type = 'supplier' ORDER BY source_id"
    ).fetchall()
    assert [s[0] for s in suppliers] == ["SUP-0001", "SUP-0002"]
    invoices_of_sup1 = scalar(
        conn,
        "SELECT count(*) FROM silver_supplier_invoice i JOIN silver_identity_map m "
        "ON m.datalift_id = i.supplier_datalift_id WHERE m.source_id = 'SUP-0001'",
    )
    assert invoices_of_sup1 == 2


# --- Odoo (ADR-014) ----------------------------------------------------------------------


def test_odoo_bill_becomes_invoice_with_the_same_supplier_id_as_ifs():
    from connectors.odoo.connector import OdooConnector
    from mocks.odoo.app import build_store
    from mocks.odoo.app import create_app as create_odoo
    from pipelines.silver import odoo_invoice

    odoo = OdooConnector(
        "http://testserver",
        TEST_ODOO_API_KEY,
        client=TestClient(create_odoo(build_store(), api_key=TEST_ODOO_API_KEY)),
    )
    bill = next(odoo.read("supplier_invoice"))
    resolver = Resolver()
    invoice, *lines = odoo_invoice(bronze(bill, str(bill["id"])), resolver)
    assert isinstance(invoice, SupplierInvoice) and invoice.source_system == "odoo"
    assert (invoice.invoice_no, invoice.identity, invoice.currency) == (
        bill["ref"],
        bill["partner_ref"],
        "EUR",
    )
    assert invoice.net_curr_amount == sum(line.net_curr_amount for line in lines)
    from_ifs = resolver.resolve(
        "supplier", "ifs", bill["partner_ref"], shared_key=bill["partner_ref"]
    )
    assert invoice.supplier_datalift_id == from_ifs
    po_from_ifs = resolver.resolve(
        "purchase_order", "ifs", bill["invoice_origin"], shared_key=bill["invoice_origin"]
    )
    assert invoice.purchase_order_datalift_id == po_from_ifs
