"""Detection measured on the ground truth (docs/QUALITY_RULES.md, DL-55, DL-56, DL-57)."""

from collections import defaultdict
from decimal import Decimal

import pytest

from pipelines.quality import (
    BLOCKING,
    WARNING,
    detect_all,
    detect_amounts,
    detect_duplicates,
    detect_hours,
    detect_invoices_without_po,
    detect_missing,
    detect_orphans,
    detect_po_gaps,
)
from synthetic_data.build_defects import inject
from synthetic_data.defects import DefectType
from synthetic_data.generator import Volumes, generate

SEED = 42
THRESHOLD = 0.90
RULE_OF = {
    DefectType.DUPLICATE: "Q-DUP",
    DefectType.AMOUNT_MISMATCH: "Q-AMOUNT",
    DefectType.MISSING_FIELD: "Q-MISSING",
    DefectType.HOURS_OUT_OF_RANGE: "Q-HOURS",
    DefectType.UNKNOWN_SUPPLIER: "Q-ORPHAN",
    DefectType.UNKNOWN_EMPLOYEE: "Q-ORPHAN",
    DefectType.INVOICE_WITHOUT_PO: "Q-NO-PO",
}
# DL-56 asks for every injected orphan reference, not 90 %.
ALL_REQUIRED = {
    DefectType.UNKNOWN_SUPPLIER,
    DefectType.UNKNOWN_EMPLOYEE,
    DefectType.INVOICE_WITHOUT_PO,
}


def _as_dicts(data: dict[str, list]) -> dict[str, list[dict]]:
    return {name: [o.model_dump(mode="json") for o in objs] for name, objs in data.items()}


@pytest.fixture(scope="module")
def clean() -> dict[str, list[dict]]:
    return _as_dicts(generate(SEED, supplier_names=[]))


@pytest.fixture(scope="module")
def defective(clean):
    dataset = {name: list(rows) for name, rows in clean.items()}
    injector = inject(dataset, SEED)
    return dataset, injector.ground_truth()["defects"]


@pytest.mark.parametrize("defect_type", RULE_OF)
def test_detection_rate_reaches_threshold(defective, defect_type):
    dataset, defects = defective
    found = defaultdict(set)
    for a in detect_all(dataset):
        found[a.rule].add(a.record_id)
    expected = [d for d in defects if d["defect_type"] == defect_type]
    assert expected, defect_type
    rule = RULE_OF[defect_type]
    # A duplicate counts as found when either the copy or its original is flagged.
    hits = [
        d for d in expected if d["record_id"] in found[rule] or d["original_value"] in found[rule]
    ]
    threshold = 1.0 if defect_type in ALL_REQUIRED else THRESHOLD
    assert len(hits) / len(expected) >= threshold, (defect_type, len(hits), len(expected))


def test_no_false_positive_on_clean_data(clean):
    assert detect_all(clean) == []


def test_bigger_clean_dataset_stays_clean():
    data = _as_dicts(
        generate(
            7,
            Volumes(suppliers=50, purchase_orders=200, invoices=150, employees=120, clients=10),
            supplier_names=[],
        )
    )
    assert detect_all(data) == []


def test_duplicate_keeps_first_and_flags_copy():
    rows = [
        {
            "datalift_id": "a",
            "source_system": "yooz",
            "source_id": "1",
            "identity": "S1",
            "invoice_no": "F1",
        },
        {
            "datalift_id": "b",
            "source_system": "yooz",
            "source_id": "2",
            "identity": "S1",
            "invoice_no": "F1",
        },
        {
            "datalift_id": "c",
            "source_system": "yooz",
            "source_id": "3",
            "identity": "S1",
            "invoice_no": None,
        },
    ]
    [anomaly] = detect_duplicates({"supplier_invoices": rows})
    assert (anomaly.record_id, anomaly.field) == ("b", "invoice_no")
    assert "a" in anomaly.detail


def test_duplicate_by_source_id_even_if_business_key_differs():
    rows = [
        {"datalift_id": "a", "source_system": "lucca", "source_id": "7", "emp_no": "EMP-1"},
        {"datalift_id": "b", "source_system": "lucca", "source_id": "7", "emp_no": "EMP-2"},
    ]
    [anomaly] = detect_duplicates({"employees": rows})
    assert anomaly.record_id == "b" and anomaly.field == "source_id"


def test_amounts_compare_decimals_with_tolerance():
    ok = {
        "datalift_id": "ok",
        "net_curr_amount": "0.10",
        "vat_curr_amount": "0.20",
        "gross_curr_amount": "0.30",
        "lines": [{"net_curr_amount": "0.10"}],
    }
    bad = {
        **ok,
        "datalift_id": "bad",
        "gross_curr_amount": "0.32",
        "lines": [{"net_curr_amount": "0.05"}],
    }
    anomalies = list(detect_amounts({"supplier_invoices": [ok, bad]}))
    assert {(a.record_id, a.field) for a in anomalies} == {
        ("bad", "gross_curr_amount"),
        ("bad", "net_curr_amount"),
    }


def test_missing_reports_each_empty_field():
    record = {
        "datalift_id": "e",
        "emp_no": "",
        "given_name": "A",
        "family_name": None,
        "email": "a@exemple.invalid",
    }
    fields = {a.field for a in detect_missing({"employees": [record]})}
    assert fields == {"emp_no", "family_name"}


@pytest.mark.parametrize(
    ("hours", "severities"),
    [("8", set()), ("0", {BLOCKING, WARNING}), ("25.5", {BLOCKING, WARNING}), ("7", {WARNING})],
)
def test_hours_range_is_blocking_and_duration_gap_is_warning(hours, severities):
    record = {
        "datalift_id": "t",
        "hours": hours,
        "from_date": "2026-10-05T09:00:00Z",
        "thru_date": "2026-10-05T17:00:00Z",
    }
    assert {a.severity for a in detect_hours({"time_entries": [record]})} == severities
    assert Decimal(hours) >= 0


def test_orphans_ignore_empty_references_and_unread_objects():
    data = {
        "suppliers": [{"datalift_id": "S1"}],
        "supplier_invoices": [
            {"datalift_id": "ok", "supplier_datalift_id": "S1"},
            {"datalift_id": "orphan", "supplier_datalift_id": "S9"},
            {"datalift_id": "empty", "supplier_datalift_id": None},
        ],
        "time_entries": [{"datalift_id": "t", "employee_datalift_id": "E9"}],  # no employees
    }
    assert [(a.record_id, a.field) for a in detect_orphans(data)] == [
        ("orphan", "supplier_datalift_id")
    ]


def test_invoice_without_or_with_unknown_purchase_order():
    data = {
        "purchase_orders": [{"datalift_id": "PO1"}],
        "supplier_invoices": [
            {"datalift_id": "ok", "purchase_order_datalift_id": "PO1"},
            {"datalift_id": "none", "purchase_order_datalift_id": None},
            {"datalift_id": "unknown", "purchase_order_datalift_id": "PO-9999"},
        ],
    }
    assert [a.record_id for a in detect_invoices_without_po(data)] == ["none", "unknown"]


def test_po_gap_detects_most_amount_mismatches(defective):
    dataset, defects = defective
    flagged = {a.record_id for a in detect_po_gaps(dataset)}
    expected = [d["record_id"] for d in defects if d["defect_type"] == DefectType.AMOUNT_MISMATCH]
    assert sum(r in flagged for r in expected) / len(expected) >= THRESHOLD


def test_po_gap_gives_both_amounts_and_tolerates_per_line_rounding():
    po_lines = [
        {"purchase_order_datalift_id": "PO1", "net_amt_curr": "600.00", "gross_amt_curr": "720.00"},
        {"purchase_order_datalift_id": "PO1", "net_amt_curr": "400.00", "gross_amt_curr": "480.00"},
    ]
    invoice = {
        "datalift_id": "i",
        "purchase_order_datalift_id": "PO1",
        "net_curr_amount": "1000.00",
        "gross_curr_amount": "1200.00",
    }
    rounded = {**invoice, "datalift_id": "r", "gross_curr_amount": "1200.02"}
    shifted = {**invoice, "datalift_id": "s", "gross_curr_amount": "1210.00"}
    no_po = {**invoice, "datalift_id": "n", "purchase_order_datalift_id": None}
    data = {
        "supplier_invoices": [invoice, rounded, shifted, no_po],
        "purchase_order_lines": po_lines,
    }
    [anomaly] = detect_po_gaps(data)
    assert (anomaly.record_id, anomaly.field) == ("s", "gross_curr_amount")
    assert anomaly.detail == "TTC facturé 1210.00, commandé 1200.00, écart +10.00"
