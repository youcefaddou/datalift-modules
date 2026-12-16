"""Dataset v2 loaded into the API mocks (DL-49)."""

import json
import os
import subprocess
import sys

from mocks.ifs.app import ENTITY_SETS
from mocks.ifs.app import SEED as IFS_SEED
from mocks.lucca.app import SEED as LUCCA_SEED
from mocks.odoo.app import build_store
from synthetic_data.mock_data import dataset, ifs_seed, lucca_seed

CLEAN = dataset(42, "small", defects=False)
DEFECTS = dataset(42, "small", defects=True)


def test_ifs_gets_reference_data_only():
    seed = ifs_seed(CLEAN, IFS_SEED)
    assert set(seed) == set(ENTITY_SETS)
    count = {key[1]: len(rows) for key, rows in seed.items()}
    assert count["SupplierInfoGeneralSet"] == len(CLEAN["suppliers"])
    assert count["PurchaseOrderSet"] == len(CLEAN["purchase_orders"])
    assert count["PurchaseOrderLineNopartSet"] == len(CLEAN["purchase_order_lines"])
    assert {p["ProjectId"] for p in seed[("ProjectManagementHandling", "ProjectSet")]} == {
        p["reference"] for p in CLEAN["projects"]
    }
    # Targets of the flows start empty: employees (2), invoices (1), time cards (3).
    for target in ("CompanyPersonSet", "PersonInfoSet", "ManSuppInvoiceSet", "TimeCardDaySet"):
        assert count[target] == 0


def test_ifs_order_lines_carry_their_vendor():
    seed = ifs_seed(CLEAN, IFS_SEED)
    vendors = {
        o["OrderNo"]: o["VendorNo"] for o in seed[("PurchaseOrderHandling", "PurchaseOrderSet")]
    }
    for line in seed[("PurchaseOrderHandling", "PurchaseOrderLineNopartSet")]:
        assert line["VendorNo"] == vendors[line["OrderNo"]]


def test_lucca_employees_are_complete_and_duplicates_get_a_new_id():
    seed = lucca_seed(DEFECTS, LUCCA_SEED)
    employees = seed["employees"]
    assert len(employees) == len(DEFECTS["employees"])
    assert len({e["id"] for e in employees}) == len(employees)
    numbers = [e["employeeNumber"] for e in employees]
    assert len(set(numbers)) < len(numbers)  # the injected duplicates are still there
    employments = {e["id"] for e in seed["employments"]}
    positions = {p["id"] for p in seed["jobPositions"]}
    for e in employees:
        assert e["applicableEmploymentId"] in employments
        assert e["applicableJobPositionId"] in positions


def test_odoo_store_with_defects():
    store = build_store(defects=True)
    moves = store["account.move"]
    assert len(moves) == len(DEFECTS["supplier_invoices"])
    assert sum(1 for m in moves if m["ref"] is False) == 2  # MISSING_FIELD invoice_no
    assert sum(1 for m in moves if m["invoice_origin"] is False) == 2  # INVOICE_WITHOUT_PO
    unknown = [p for p in store["res.partner"] if p["ref"].startswith("UNKNOWN-SUPPLIER")]
    assert len(unknown) == 2


def test_mocks_load_v2_when_asked():
    code = (
        "import json; from mocks.ifs.app import SEED as I; from mocks.lucca.app import SEED as L;"
        "print(json.dumps([len(I[('SuppliersHandling','SupplierInfoGeneralSet')]), len(L['employees'])]))"
    )
    env = {**os.environ, "DATALIFT_MOCK_DATA": "v2"}
    out = subprocess.run(
        [sys.executable, "-c", code], env=env, capture_output=True, text=True, check=True
    )
    assert json.loads(out.stdout.strip().splitlines()[-1]) == [
        len(CLEAN["suppliers"]),
        len(CLEAN["employees"]),
    ]
