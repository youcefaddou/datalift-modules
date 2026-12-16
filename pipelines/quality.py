"""Quality rules on silver records (docs/QUALITY_RULES.md).

Q-DUP (DL-55), Q-AMOUNT, Q-MISSING, Q-HOURS (DL-57), Q-ORPHAN, Q-NO-PO (DL-56), Q-PO-GAP (DL-58). Input: silver records as dicts (JSON
form, before contract validation), keyed by object name like the synthetic dataset.
"""

from __future__ import annotations

from collections.abc import Iterator
from dataclasses import dataclass
from datetime import datetime
from decimal import Decimal, InvalidOperation
from typing import Any

Record = dict[str, Any]
Dataset = dict[str, list[Record]]

ID = "datalift_id"
TOLERANCE = Decimal("0.01")
BLOCKING, WARNING = "blocking", "warning"
FLOWS = {"suppliers": 1, "purchase_orders": 1, "supplier_invoices": 1, "employees": 2}
FLOWS |= {"projects": 3, "time_entries": 3}

# Q-DUP business keys. Employees: emp_no, else email (each is a key on its own).
BUSINESS_KEYS: dict[str, list[tuple[str, ...]]] = {
    "supplier_invoices": [("identity", "invoice_no")],
    "employees": [("emp_no",), ("email",)],
    "time_entries": [("employee_datalift_id", "work_effort_id", "from_date")],
}
# Q-ORPHAN: (object, reference field, referenced object).
REFERENCES = (
    ("supplier_invoices", "supplier_datalift_id", "suppliers"),
    ("purchase_orders", "supplier_datalift_id", "suppliers"),
    ("time_entries", "employee_datalift_id", "employees"),
    ("time_entries", "project_datalift_id", "projects"),
)
REQUIRED: dict[str, tuple[str, ...]] = {
    "supplier_invoices": (
        "invoice_no",
        "identity",
        "invoice_date",
        "currency",
        "net_curr_amount",
        "gross_curr_amount",
        "supplier_datalift_id",
    ),
    "employees": ("emp_no", "given_name", "family_name", "email"),
    "time_entries": (
        "time_entry_id",
        "employee_datalift_id",
        "work_effort_id",
        "from_date",
        "hours",
    ),
}


@dataclass(frozen=True)
class Anomaly:
    rule: str
    flow: int
    object: str
    record_id: str
    field: str
    severity: str
    detail: str


def _empty(value: Any) -> bool:
    return value is None or value == ""


def _decimal(value: Any) -> Decimal | None:
    """Amounts arrive as strings ("130.00"); never go through float."""
    if _empty(value):
        return None
    try:
        return Decimal(str(value))
    except InvalidOperation:
        return None


def _anomaly(rule: str, obj: str, record: Record, field: str, severity: str, detail: str):
    return Anomaly(rule, FLOWS[obj], obj, str(record.get(ID)), field, severity, detail)


def detect_duplicates(dataset: Dataset) -> Iterator[Anomaly]:
    """Q-DUP: same (source_system, source_id) or same business key. First one is kept."""
    for obj, business_keys in BUSINESS_KEYS.items():
        keys = [("source_system", "source_id"), *business_keys]
        seen: dict[tuple, str] = {}
        for record in dataset.get(obj, []):
            values = [(k, tuple(record.get(f) for f in k)) for k in keys]
            values = [(k, v) for k, v in values if not any(_empty(x) for x in v)]
            match = next(((k, seen[(k, v)]) for k, v in values if (k, v) in seen), None)
            if match:
                fields, first_id = match
                detail = f"doublon de {first_id} (même {' + '.join(fields)})"
                yield _anomaly("Q-DUP", obj, record, fields[-1], BLOCKING, detail)
                continue
            for k, v in values:
                seen[(k, v)] = str(record.get(ID))


def detect_amounts(dataset: Dataset) -> Iterator[Anomaly]:
    """Q-AMOUNT: gross = net + vat, net = sum of lines (tolerance 0.01)."""
    obj = "supplier_invoices"
    for record in dataset.get(obj, []):
        net = _decimal(record.get("net_curr_amount"))
        vat = _decimal(record.get("vat_curr_amount"))
        gross = _decimal(record.get("gross_curr_amount"))
        if None not in (net, vat, gross) and abs(gross - (net + vat)) > TOLERANCE:
            detail = f"TTC {gross} au lieu de HT + TVA = {net + vat}"
            yield _anomaly("Q-AMOUNT", obj, record, "gross_curr_amount", BLOCKING, detail)
        lines = [_decimal(line.get("net_curr_amount")) for line in record.get("lines") or []]
        if net is not None and lines and None not in lines:
            total = sum(lines, Decimal(0))
            if abs(net - total) > TOLERANCE:
                detail = f"HT {net} au lieu de la somme des lignes = {total}"
                yield _anomaly("Q-AMOUNT", obj, record, "net_curr_amount", BLOCKING, detail)


def detect_missing(dataset: Dataset) -> Iterator[Anomaly]:
    """Q-MISSING: one anomaly per empty required field."""
    for obj, fields in REQUIRED.items():
        for record in dataset.get(obj, []):
            for field in fields:
                if _empty(record.get(field)):
                    yield _anomaly("Q-MISSING", obj, record, field, BLOCKING, "champ vide")


def detect_hours(dataset: Dataset) -> Iterator[Anomaly]:
    """Q-HOURS: 0 < hours <= 24 (blocking); hours = thru_date - from_date (warning)."""
    obj = "time_entries"
    for record in dataset.get(obj, []):
        hours = _decimal(record.get("hours"))
        if hours is None:
            continue  # Q-MISSING
        if not Decimal(0) < hours <= Decimal(24):
            detail = f"{hours} h hors de ]0 ; 24]"
            yield _anomaly("Q-HOURS", obj, record, "hours", BLOCKING, detail)
        start, end = record.get("from_date"), record.get("thru_date")
        if _empty(start) or _empty(end):
            continue
        duration = Decimal(
            (datetime.fromisoformat(end) - datetime.fromisoformat(start)).total_seconds()
        ) / Decimal(3600)
        if abs(duration - hours) > TOLERANCE:
            detail = f"{hours} h saisies pour une durée de {duration:.2f} h"
            yield _anomaly("Q-HOURS", obj, record, "hours", WARNING, detail)


def _ids(dataset: Dataset, obj: str) -> set[str]:
    return {str(r[ID]) for r in dataset.get(obj, []) if not _empty(r.get(ID))}


def detect_orphans(dataset: Dataset) -> Iterator[Anomaly]:
    """Q-ORPHAN: a filled reference that points to no record of the referenced object."""
    for obj, field, target in REFERENCES:
        if obj not in dataset or target not in dataset:
            continue  # Referenced object not read: nothing to compare with.
        known = _ids(dataset, target)
        for record in dataset[obj]:
            value = record.get(field)
            if not _empty(value) and str(value) not in known:
                detail = f"{value} absent de {target}"
                yield _anomaly("Q-ORPHAN", obj, record, field, BLOCKING, detail)


def detect_invoices_without_po(dataset: Dataset) -> Iterator[Anomaly]:
    """Q-NO-PO: invoice with no purchase order, or with an order absent from purchase_orders."""
    obj, field = "supplier_invoices", "purchase_order_datalift_id"
    if obj not in dataset:
        return
    known = _ids(dataset, "purchase_orders")
    for record in dataset[obj]:
        value = record.get(field)
        if _empty(value):
            yield _anomaly("Q-NO-PO", obj, record, field, BLOCKING, "aucune commande d'achat")
        elif "purchase_orders" in dataset and str(value) not in known:
            detail = f"commande {value} absente de purchase_orders"
            yield _anomaly("Q-NO-PO", obj, record, field, BLOCKING, detail)


def detect_po_gaps(dataset: Dataset) -> Iterator[Anomaly]:
    """Q-PO-GAP: invoice totals differ from the lines of its purchase order.

    HT within 0.01; TTC within 0.01 per order line (VAT rounded per line in the order, on the
    total in the invoice). Quantities cannot be compared: Yooz invoice lines carry none.
    """
    obj = "supplier_invoices"
    if obj not in dataset or "purchase_order_lines" not in dataset:
        return
    lines: dict[str, list[Record]] = {}
    for line in dataset["purchase_order_lines"]:
        lines.setdefault(str(line.get("purchase_order_datalift_id")), []).append(line)
    for record in dataset[obj]:
        order_lines = lines.get(str(record.get("purchase_order_datalift_id")))
        if not order_lines:
            continue  # Q-NO-PO
        checks = (
            ("net_curr_amount", "net_amt_curr", "HT", TOLERANCE),
            ("gross_curr_amount", "gross_amt_curr", "TTC", TOLERANCE * len(order_lines)),
        )
        for field, order_field, label, tolerance in checks:
            invoiced = _decimal(record.get(field))
            ordered = [_decimal(line.get(order_field)) for line in order_lines]
            if invoiced is None or None in ordered:
                continue
            total = sum(ordered, Decimal(0))
            gap = invoiced - total
            if abs(gap) > tolerance:
                detail = f"{label} facturé {invoiced}, commandé {total}, écart {gap:+}"
                yield _anomaly("Q-PO-GAP", obj, record, field, BLOCKING, detail)


DETECTORS = (
    detect_duplicates,
    detect_amounts,
    detect_missing,
    detect_hours,
    detect_orphans,
    detect_invoices_without_po,
    detect_po_gaps,
)


def detect_all(dataset: Dataset) -> list[Anomaly]:
    return [anomaly for detector in DETECTORS for anomaly in detector(dataset)]
