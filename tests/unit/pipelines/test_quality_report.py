"""Quality report v1 (DL-59): summary, detail per table, detection rate, exports."""

import csv
import json
from html import escape

import pytest

from pipelines.quality_report import build, load_folder, summarize
from synthetic_data.build_defects import build as build_defects
from synthetic_data.generator import generate

SEED = 42


@pytest.fixture(scope="module")
def defect_folder(tmp_path_factory):
    folder = tmp_path_factory.mktemp("v1_defects")
    build_defects(SEED, folder)
    return folder


@pytest.fixture(scope="module")
def report(defect_folder, tmp_path_factory):
    out = tmp_path_factory.mktemp("report")
    dataset, defects = load_folder(defect_folder)
    return out, build(dataset, out, defects)


def test_summary_counts_every_table(report, defect_folder):
    _, summary = report
    dataset, _ = load_folder(defect_folder)
    assert {t["table"] for t in summary["tables"]} == set(dataset)
    assert summary["records"] == sum(len(rows) for rows in dataset.values())
    for t in summary["tables"]:
        assert t["clean"] + t["blocked"] + t["warned"] == t["records"]


def test_detection_rate_of_every_injected_defect_is_shown(report, defect_folder):
    out, summary = report
    truth = json.loads((defect_folder / "ground_truth.json").read_text())["defects"]
    detection = summary["detection"]
    assert sum(d["injected"] for d in detection.values()) == len(truth)
    assert all(d["detected"] / d["injected"] >= 0.9 for d in detection.values())
    html = (out / "rapport_qualite.html").read_text()
    assert "défauts volontaires retrouvés" in html and "100 %" in html


def test_html_is_readable_and_has_a_detail_per_table(report):
    out, summary = report
    html = (out / "rapport_qualite.html").read_text()
    assert html.startswith("<!doctype html>") and "lang='fr'" in html
    for t in summary["tables"]:
        assert escape(t["label"]) in html
    assert "Facture sans commande" in html and "Q-NO-PO" not in html.split("<body>")[1]


def test_exports_csv_and_json(report):
    out, summary = report
    with (out / "anomalies.csv").open(encoding="utf-8-sig") as f:
        rows = list(csv.DictReader(f, delimiter=";"))
    assert len(rows) == summary["anomalies"]
    assert {r["gravite"] for r in rows} <= {"bloquant", "avertissement"}
    assert json.loads((out / "synthese.json").read_text())["anomalies"] == summary["anomalies"]


def test_clean_data_gives_a_clean_report_without_detection_section(tmp_path):
    dataset = {
        n: [o.model_dump(mode="json") for o in objs]
        for n, objs in generate(SEED, supplier_names=[]).items()
    }
    summary = build(dataset, tmp_path)
    assert summary["anomalies"] == 0 and summary["clean_rate"] == 100.0
    assert summary["detection"] is None
    assert "défauts volontaires" not in (tmp_path / "rapport_qualite.html").read_text()


def test_text_from_the_data_is_escaped(tmp_path):
    rows = [
        {
            "datalift_id": "<script>x</script>",
            "source_system": "yooz",
            "source_id": "1",
            "invoice_no": None,
        }
    ]
    build({"supplier_invoices": rows}, tmp_path)
    html = (tmp_path / "rapport_qualite.html").read_text()
    assert "<script>" not in html and "&lt;script&gt;" in html


def test_summary_without_ground_truth():
    assert summarize({"employees": []}, [])["detection"] is None
