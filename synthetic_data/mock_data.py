"""Synthetic dataset v2 in the format of each API mock (DL-49).

The mocks keep their small seed.json by default. With `DATALIFT_MOCK_DATA=v2` they load the
dataset v2 instead (`DATALIFT_MOCK_PROFILE` = small | full, `DATALIFT_MOCK_SEED`). With
`DATALIFT_MOCK_DEFECTS=1`, sources (Odoo, Lucca) get the injected defects of DEFECTS.md.

IFS (the target) only gets its reference data: suppliers, purchase orders and their lines,
projects. Employees, supplier invoices and time cards reach IFS through flows 2, 1 and 3.
"""

from __future__ import annotations

import os
from datetime import date
from typing import Any

from synthetic_data.build_defects import inject
from synthetic_data.generator import DEFAULT_SEED, EXTRACTED_AT, PROFILES, generate

Rows = list[dict[str, Any]]
STAMP = EXTRACTED_AT.strftime("%Y-%m-%dT%H:%M:%SZ")


def enabled() -> bool:
    return os.environ.get("DATALIFT_MOCK_DATA") == "v2"


def dataset(
    seed: int | None = None, profile: str | None = None, defects: bool | None = None
) -> dict[str, Rows]:
    """Dataset v2 as silver JSON dicts, with injected defects on request."""
    seed = seed if seed is not None else int(os.environ.get("DATALIFT_MOCK_SEED", DEFAULT_SEED))
    profile = profile or os.environ.get("DATALIFT_MOCK_PROFILE", "small")
    if defects is None:
        defects = os.environ.get("DATALIFT_MOCK_DEFECTS") == "1"
    data = {
        name: [o.model_dump(mode="json") for o in objects]
        for name, objects in generate(seed, PROFILES[profile]).items()
    }
    if defects:
        inject(data, seed)
    return data


def _money(value: Any) -> float | None:
    return None if value is None else float(value)


def ifs_seed(data: dict[str, Rows], base: dict[tuple[str, str], Rows]) -> dict[tuple, Rows]:
    """IFS reference data from dataset v2; other sets from `base` (customers) or empty."""
    lines = [
        {
            "OrderNo": line["order_no"],
            "LineNo": line["line_no"],
            "ReleaseNo": line["release_no"],
            "Description": line["description"],
            "BuyQtyDue": _money(line["buy_qty_due"]),
            "BuyUnitMeas": "pcs",
            "BuyUnitPrice": _money(line["buy_unit_price"]),
            "NetAmtCurr": _money(line["net_amt_curr"]),
            "GrossAmtCurr": _money(line["gross_amt_curr"]),
            "CurrencyCode": line["currency_code"],
            "Objstate": "Received",
            "Contract": "DL01",
        }
        for line in data["purchase_order_lines"]
    ]
    vendor = {o["order_no"]: o["vendor_no"] for o in data["purchase_orders"]}
    for line in lines:
        line["VendorNo"] = vendor[line["OrderNo"]]
    seed = {key: [] for key in base}
    seed[("CustomerHandling", "CustomerInfoSet")] = base[("CustomerHandling", "CustomerInfoSet")]
    seed[("SuppliersHandling", "SupplierInfoGeneralSet")] = [
        {
            "SupplierId": s["supplier_id"],
            "Name": s["name"],
            "Country": s["country"],
            "DefaultLanguage": s["default_language"],
        }
        for s in data["suppliers"]
    ]
    seed[("PurchaseOrderHandling", "PurchaseOrderSet")] = [
        {
            "OrderNo": o["order_no"],
            "VendorNo": o["vendor_no"],
            "OrderDate": o["order_date"],
            "Objstate": o["objstate"],
            "Contract": o["contract"],
            "BuyerCode": o["buyer_code"],
            "AuthorizeCode": o["authorize_code"],
            "CurrencyCode": o["currency_code"],
            "Company": o["company"],
        }
        for o in data["purchase_orders"]
    ]
    seed[("PurchaseOrderHandling", "PurchaseOrderLineNopartSet")] = lines
    # Progessi WorkEffort.reference = IFS Project.ProjectId (ontology link "project").
    seed[("ProjectManagementHandling", "ProjectSet")] = [
        {
            "ProjectId": p["reference"],
            "Company": "DL01",
            "Name": p["work_effort_name"],
            "State": "Active",
        }
        for p in data["projects"]
    ]
    return seed


def lucca_seed(data: dict[str, Rows], base: dict[str, Rows]) -> dict[str, Rows]:
    """Lucca employees with one active employment and job position each; departments kept."""
    department = base["departments"][0]["id"]
    employees, employments, positions, used = [], [], [], set()
    for n, e in enumerate(data["employees"], start=1):
        # An injected duplicate is the same person under a new Lucca id, as in real life.
        lucca_id = str(e["lucca_id"]) if str(e["lucca_id"]) not in used else str(100000 + n)
        used.add(lucca_id)
        hired = e["date_of_employment"] or date(2025, 1, 6).isoformat()
        created = f"{hired}T08:00:00Z"
        employees.append(
            {
                "id": lucca_id,
                "remoteId": e["remote_id"],
                "givenName": e["given_name"],
                "familyName": e["family_name"],
                "employeeNumber": e["employee_number"],
                "status": e["status"],
                "email": e["email"],
                "birthDay": {"day": n % 28 + 1, "month": n % 12 + 1},
                "phoneNumber": e["phone_number"],
                "applicableEmploymentId": str(200000 + n),
                "applicableJobPositionId": str(300000 + n),
                "createdAt": created,
                "lastUpdatedAt": STAMP,
            }
        )
        employments.append(
            {
                "id": str(200000 + n),
                "remoteId": None,
                "employeeId": lucca_id,
                "legalEntityId": "10",
                "templateId": "1",
                "status": "active",
                "startDate": hired,
                "endDate": None,
                "createdAt": created,
                "lastUpdatedAt": STAMP,
            }
        )
        positions.append(
            {
                "id": str(300000 + n),
                "remoteId": None,
                "employmentId": str(200000 + n),
                "employeeId": lucca_id,
                "status": "active",
                "startsOn": hired,
                "endsOn": None,
                "businessEstablishmentId": "20",
                "jobTitle": "Consultant",
                "departmentId": department,
                "managerId": None,
                "createdAt": created,
                "lastUpdatedAt": STAMP,
            }
        )
    return {
        "departments": base["departments"],
        "employees": employees,
        "employments": employments,
        "jobPositions": positions,
    }
