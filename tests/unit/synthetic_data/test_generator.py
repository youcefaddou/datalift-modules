"""Tests for the synthetic dataset generator (DL-37, v2 sources DL-49)."""

import json
from collections import Counter
from datetime import datetime
from decimal import Decimal

import pytest

from contracts.v1 import (
    Employee,
    Project,
    PurchaseOrder,
    PurchaseOrderLine,
    Supplier,
    SupplierInvoice,
    TimeEntry,
)
from synthetic_data.generator import (
    EMAIL_DOMAIN,
    EXTRACTED_AT,
    FICTION_PHONE_PREFIX,
    PROFILES,
    Volumes,
    generate,
    to_json,
    write,
)
from synthetic_data.sources import load_aw_orders

MODELS = {
    "suppliers": Supplier,
    "purchase_orders": PurchaseOrder,
    "purchase_order_lines": PurchaseOrderLine,
    "supplier_invoices": SupplierInvoice,
    "employees": Employee,
    "projects": Project,
    "time_entries": TimeEntry,
}


@pytest.fixture(scope="module")
def dataset():
    # [] = Faker suppliers: the test does not depend on a local SIRENE extract.
    return generate(supplier_names=[])


def _dump(data):
    return {name: to_json(objects) for name, objects in data.items()}


def test_same_seed_gives_identical_output(dataset):
    assert _dump(generate(supplier_names=[])) == _dump(dataset)


def test_other_seed_gives_different_output(dataset):
    assert _dump(generate(seed=7, supplier_names=[])) != _dump(dataset)


def test_default_volumes(dataset):
    v = Volumes()
    assert len(dataset["suppliers"]) == v.suppliers
    assert len(dataset["purchase_orders"]) == v.purchase_orders
    assert len(dataset["supplier_invoices"]) == v.invoices
    assert len(dataset["employees"]) == v.employees
    assert len(dataset["projects"]) == 2 * v.clients
    working_days = v.timesheet_weeks * 5
    assert len(dataset["time_entries"]) == v.employees * working_days


def test_custom_volumes():
    data = generate(volumes=Volumes(suppliers=2, purchase_orders=3, invoices=3, employees=1))
    assert len(data["supplier_invoices"]) == 3
    assert len(data["time_entries"]) == 20


def test_more_invoices_than_orders_is_rejected():
    with pytest.raises(ValueError):
        generate(volumes=Volumes(purchase_orders=2, invoices=3))


@pytest.mark.parametrize("name", MODELS)
def test_json_round_trips_through_contracts(dataset, name):
    for record in json.loads(to_json(dataset[name])):
        MODELS[name].model_validate(record)


@pytest.mark.parametrize("name", MODELS)
def test_identities_are_unique(dataset, name):
    objects = dataset[name]
    assert len({o.datalift_id for o in objects}) == len(objects)
    assert len({o.source_id for o in objects}) == len(objects)


def test_purchase_orders_reference_existing_suppliers(dataset):
    suppliers = {s.datalift_id: s for s in dataset["suppliers"]}
    for order in dataset["purchase_orders"]:
        assert suppliers[order.supplier_datalift_id].supplier_id == order.vendor_no


def test_each_invoice_matches_its_own_order_and_supplier(dataset):
    orders = {o.datalift_id: o for o in dataset["purchase_orders"]}
    invoices = dataset["supplier_invoices"]
    assert all(c == 1 for c in Counter(i.purchase_order_datalift_id for i in invoices).values())
    for invoice in invoices:
        order = orders[invoice.purchase_order_datalift_id]
        assert invoice.supplier_datalift_id == order.supplier_datalift_id
        assert invoice.identity == order.vendor_no
        assert invoice.invoice_date > order.order_date


def test_invoice_lines_come_from_adventureworks_orders(dataset):
    aw = {tuple(lines) for lines in load_aw_orders()}
    for invoice in dataset["supplier_invoices"]:
        assert tuple(line.net_curr_amount for line in invoice.lines) in aw


def test_invoice_amounts_are_consistent(dataset):
    for invoice in dataset["supplier_invoices"]:
        assert len(invoice.lines) >= 1
        assert all(
            line.supplier_invoice_datalift_id == invoice.datalift_id for line in invoice.lines
        )
        assert invoice.net_curr_amount == sum(line.net_curr_amount for line in invoice.lines)
        assert invoice.vat_curr_amount == (invoice.net_curr_amount * Decimal("0.20")).quantize(
            Decimal("0.01")
        )
        assert invoice.gross_curr_amount == invoice.net_curr_amount + invoice.vat_curr_amount


def test_time_entries_reference_employees_and_sub_projects(dataset):
    employees = {e.datalift_id for e in dataset["employees"]}
    sub_projects = {p.datalift_id: p for p in dataset["projects"] if p.work_effort_parent_id}
    for entry in dataset["time_entries"]:
        assert entry.employee_datalift_id in employees
        assert sub_projects[entry.project_datalift_id].work_effort_id == entry.work_effort_id


def test_time_entries_are_on_working_days_with_coherent_hours(dataset):
    for entry in dataset["time_entries"]:
        assert entry.from_date.weekday() < 5
        assert Decimal(7) <= entry.hours <= Decimal(8)
        duration_h = Decimal((entry.thru_date - entry.from_date).total_seconds()) / 3600
        assert duration_h == entry.hours


def test_project_parents_exist(dataset):
    ids = {p.work_effort_id for p in dataset["projects"]}
    for project in dataset["projects"]:
        assert project.work_effort_parent_id in (None, *ids)


def test_no_date_after_extraction(dataset):
    for invoice in dataset["supplier_invoices"]:
        assert invoice.invoice_date <= EXTRACTED_AT.date()
    for entry in dataset["time_entries"]:
        assert entry.thru_date <= EXTRACTED_AT
    for employee in dataset["employees"]:
        assert employee.date_of_employment <= EXTRACTED_AT.date()


def test_extracted_at_is_fixed_utc(dataset):
    for objects in dataset.values():
        for o in objects:
            assert o.extracted_at == EXTRACTED_AT
            assert isinstance(o.extracted_at, datetime) and o.extracted_at.tzinfo is not None


def test_contact_data_cannot_reach_anyone(dataset):
    for employee in dataset["employees"]:
        assert employee.email.endswith(f"@{EMAIL_DOMAIN}")
        assert employee.email.isascii()
        assert employee.phone_number.startswith(FICTION_PHONE_PREFIX)
    assert len({e.phone_number for e in dataset["employees"]}) == len(dataset["employees"])


def test_supplier_names_come_from_the_given_list_first():
    names = ["ALPHA SAS", "BETA SARL", "GAMMA SA"]
    suppliers = generate(volumes=Volumes(suppliers=5), supplier_names=names)["suppliers"]
    assert {s.name for s in suppliers[:3]} == set(names)
    assert all(s.name for s in suppliers[3:])  # completed with Faker


def test_full_profile_fits_the_phone_range():
    assert PROFILES["full"].employees <= 10_000
    with pytest.raises(ValueError):
        generate(volumes=Volumes(employees=10_001), supplier_names=[])


def test_write_creates_one_file_per_object(dataset, tmp_path):
    paths = write(dataset, tmp_path)
    assert {p.stem for p in paths} == set(MODELS)
    for path in paths:
        assert len(json.loads(path.read_text(encoding="utf-8"))) == len(dataset[path.stem])


def test_each_invoice_bills_exactly_its_order_lines(dataset):
    lines = {}
    for line in dataset["purchase_order_lines"]:
        lines.setdefault(line.purchase_order_datalift_id, []).append(line)
    assert set(lines) == {o.datalift_id for o in dataset["purchase_orders"]}
    for invoice in dataset["supplier_invoices"]:
        order_lines = lines[invoice.purchase_order_datalift_id]
        assert [i.net_curr_amount for i in invoice.lines] == [o.net_amt_curr for o in order_lines]
        # VAT rounded on the invoice total vs per order line: up to 0.01 per line.
        gap = abs(invoice.gross_curr_amount - sum(o.gross_amt_curr for o in order_lines))
        assert gap <= Decimal("0.01") * len(order_lines)
