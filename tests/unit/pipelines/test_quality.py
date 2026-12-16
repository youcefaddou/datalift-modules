"""Detection measured on the ground truth (docs/QUALITY_RULES.md, DL-55, DL-57)."""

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
    detect_missing,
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
    assert len(hits) / len(expected) >= THRESHOLD, (defect_type, len(hits), len(expected))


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
