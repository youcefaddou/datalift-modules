"""Tests for the synthetic data sources (DL-49): SIRENE filter and sample, AdventureWorks extract."""

import csv
import io
import zipfile

from synthetic_data.sources import (
    build_aw_order_lines,
    build_sirene_suppliers,
    is_supplier_candidate,
    load_aw_orders,
    load_sirene_names,
    sample_sirene,
)

SIRENE_COLUMNS = [
    "siren",
    "statutDiffusionUniteLegale",
    "unitePurgeeUniteLegale",
    "etatAdministratifUniteLegale",
    "denominationUniteLegale",
    "categorieJuridiqueUniteLegale",
    "activitePrincipaleUniteLegale",
]


def _row(siren="000000001", diffusion="O", purged="", state="A", name="ALPHA", cat="5710"):
    return dict(zip(SIRENE_COLUMNS, [siren, diffusion, purged, state, name, cat, "62.01Z"]))


def test_only_active_released_companies_are_kept():
    assert is_supplier_candidate(_row())
    assert not is_supplier_candidate(_row(state="C"))  # closed
    assert not is_supplier_candidate(_row(diffusion="P"))  # partial release
    assert not is_supplier_candidate(_row(purged="true"))
    assert not is_supplier_candidate(_row(name=""))
    assert not is_supplier_candidate(_row(name="[ND]"))
    assert not is_supplier_candidate(_row(cat="1000"))  # sole proprietor: a person's name
    assert not is_supplier_candidate(_row(cat="9220"))  # association


def test_sample_is_reproducible_bounded_and_sorted():
    rows = [_row(siren=f"{n:09d}", name=f"SOC {n}") for n in range(100, 0, -1)]
    rows.append(_row(siren="999999999", cat="1000"))
    sample = sample_sirene(rows, k=10, seed=1)
    assert sample == sample_sirene(rows, k=10, seed=1)
    assert sample != sample_sirene(rows, k=10, seed=2)
    assert len(sample) == 10
    assert [r["siren"] for r in sample] == sorted(r["siren"] for r in sample)
    assert "999999999" not in {r["siren"] for r in sample}


def test_sirene_zip_is_streamed_into_the_extract(tmp_path):
    buf = io.StringIO()
    writer = csv.DictWriter(buf, fieldnames=SIRENE_COLUMNS)
    writer.writeheader()
    writer.writerows([_row(siren="000000001", name="ALPHA"), _row(siren="000000002", cat="1000")])
    stock = tmp_path / "stock.zip"
    with zipfile.ZipFile(stock, "w") as z:
        z.writestr("StockUniteLegale_utf8.csv", buf.getvalue())
    out = tmp_path / "sirene.csv"
    assert build_sirene_suppliers(stock, out) == 1
    assert load_sirene_names(out) == ["ALPHA"]


def test_missing_sirene_extract_gives_none(tmp_path):
    assert load_sirene_names(tmp_path / "absent.csv") is None


def test_aw_extract_groups_lines_by_order(tmp_path):
    detail = tmp_path / "detail.tsv"
    detail.write_text(
        "1\t1\t2022-04-29\t4\t1\t50.26\t201.0400\n"
        "2\t2\t2022-04-29\t3\t359\t45.12\t135.3600\n"
        "2\t3\t2022-04-29\t3\t360\t45.5805\t136.7415\n",
        encoding="utf-8",
    )
    out = tmp_path / "aw.csv"
    assert build_aw_order_lines(detail, out) == 3
    orders = load_aw_orders(out)
    assert [[str(a) for a in lines] for lines in orders] == [["201.04"], ["135.36", "136.74"]]


def test_committed_aw_extract_is_complete():
    orders = load_aw_orders()
    assert len(orders) == 4012
    assert sum(len(lines) for lines in orders) == 8845
