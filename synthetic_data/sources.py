"""Third-party sources of the synthetic dataset v2 (DL-49). Licences and dates: SOURCE.md.

- AdventureWorks (MIT): purchase order lines -> number of lines and line amounts of invoices.
  The derived extract `sources/aw_order_lines.csv` is committed.
- SIRENE stock (Licence Ouverte 2.0): legal entities only -> supplier names.
  The extract `sources/sirene_suppliers.csv` is NOT committed: each workstation builds it with
  `make sources` (downloads ~1 GB). Without it, the generator falls back to Faker company names.

    uv run python -m synthetic_data.sources
"""

from __future__ import annotations

import argparse
import csv
import io
import logging
import random
import urllib.request
import zipfile
from collections import defaultdict
from collections.abc import Iterable
from decimal import Decimal
from pathlib import Path

log = logging.getLogger(__name__)

SOURCES_DIR = Path(__file__).parent / "sources"
RAW_DIR = SOURCES_DIR / "raw"
AW_ORDER_LINES = SOURCES_DIR / "aw_order_lines.csv"
SIRENE_SUPPLIERS = SOURCES_DIR / "sirene_suppliers.csv"

AW_DETAIL_URL = (
    "https://raw.githubusercontent.com/microsoft/sql-server-samples/master/samples/databases/"
    "adventure-works/oltp-install-script/PurchaseOrderDetail.csv"
)
# Stock of 2026-12-01. Update the URL (and SOURCE.md) to take a newer stock.
SIRENE_URL = (
    "https://static.data.gouv.fr/resources/"
    "base-sirene-des-entreprises-et-de-leurs-etablissements-siren-siret/"
    "20261201-074150/stock-stockunitelegale-csv.zip"
)
SIRENE_SAMPLE = 5000
SIRENE_SEED = 42
SIRENE_FIELDS = ["siren", "denomination", "categorie_juridique", "activite_principale"]


def download(url: str, dest: Path) -> Path:
    """Download once: an existing file is kept."""
    if dest.exists():
        log.info("already present: %s", dest)
        return dest
    dest.parent.mkdir(parents=True, exist_ok=True)
    part = dest.with_suffix(dest.suffix + ".part")
    log.info("downloading %s", url)
    urllib.request.urlretrieve(url, part)
    part.rename(dest)
    return dest


# --- AdventureWorks -------------------------------------------------------------------------


def build_aw_order_lines(detail_tsv: Path, out: Path = AW_ORDER_LINES) -> int:
    """Keep only (purchase_order_id, line_total) from PurchaseOrderDetail (tab separated)."""
    with detail_tsv.open(encoding="utf-8") as src, out.open("w", newline="", encoding="utf-8") as f:
        writer = csv.writer(f)
        writer.writerow(["purchase_order_id", "line_total"])
        rows = 0
        for row in csv.reader(src, delimiter="\t"):
            # Columns: PurchaseOrderID, DetailID, DueDate, OrderQty, ProductID, UnitPrice, LineTotal
            writer.writerow([row[0], Decimal(row[6]).quantize(Decimal("0.01"))])
            rows += 1
    return rows


def load_aw_orders(path: Path = AW_ORDER_LINES) -> list[list[Decimal]]:
    """Line amounts grouped by AdventureWorks purchase order, in order id order."""
    orders: dict[int, list[Decimal]] = defaultdict(list)
    with path.open(encoding="utf-8") as f:
        for row in csv.DictReader(f):
            orders[int(row["purchase_order_id"])].append(Decimal(row["line_total"]))
    return [orders[k] for k in sorted(orders)]


# --- SIRENE ---------------------------------------------------------------------------------


def is_supplier_candidate(row: dict[str, str]) -> bool:
    """Active, publicly released commercial companies (legal category 5xxx).

    Category 1xxx (sole proprietors) is excluded: their name is a person's name.
    """
    return (
        row["etatAdministratifUniteLegale"] == "A"
        and row["statutDiffusionUniteLegale"] == "O"
        and row["categorieJuridiqueUniteLegale"].startswith("5")
        and row["denominationUniteLegale"] not in ("", "[ND]")
        and not row["unitePurgeeUniteLegale"]
    )


def sample_sirene(
    rows: Iterable[dict[str, str]], k: int = SIRENE_SAMPLE, seed: int = SIRENE_SEED
) -> list[dict[str, str]]:
    """Reservoir sample (algorithm R) of k candidates, sorted by SIREN. Streams any iterable."""
    rng = random.Random(seed)
    reservoir: list[dict[str, str]] = []
    seen = 0
    for row in rows:
        if not is_supplier_candidate(row):
            continue
        seen += 1
        if len(reservoir) < k:
            reservoir.append(row)
        elif (j := rng.randrange(seen)) < k:
            reservoir[j] = row
    log.info("SIRENE: %d candidates, %d kept", seen, len(reservoir))
    return sorted(
        (
            {
                "siren": r["siren"],
                "denomination": r["denominationUniteLegale"],
                "categorie_juridique": r["categorieJuridiqueUniteLegale"],
                "activite_principale": r["activitePrincipaleUniteLegale"],
            }
            for r in reservoir
        ),
        key=lambda r: r["siren"],
    )


def build_sirene_suppliers(stock_zip: Path, out: Path = SIRENE_SUPPLIERS) -> int:
    """Stream the zipped stock (no extraction on disk) and write the sample."""
    with zipfile.ZipFile(stock_zip) as z:
        (name,) = [n for n in z.namelist() if n.endswith(".csv")]
        with z.open(name) as raw:
            rows = csv.DictReader(io.TextIOWrapper(raw, encoding="utf-8"))
            sample = sample_sirene(rows)
    with out.open("w", newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(f, fieldnames=SIRENE_FIELDS)
        writer.writeheader()
        writer.writerows(sample)
    return len(sample)


def load_sirene_names(path: Path = SIRENE_SUPPLIERS) -> list[str] | None:
    """Supplier names from the SIRENE extract, or None when `make sources` was not run."""
    if not path.exists():
        return None
    with path.open(encoding="utf-8") as f:
        return [row["denomination"] for row in csv.DictReader(f)]


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(description="Download and extract synthetic data sources.")
    parser.add_argument("--skip-sirene", action="store_true", help="AdventureWorks only")
    args = parser.parse_args(argv)
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(name)s %(message)s")

    detail = download(AW_DETAIL_URL, RAW_DIR / "PurchaseOrderDetail.csv")
    log.info("%s: %d lines", AW_ORDER_LINES, build_aw_order_lines(detail))
    if not args.skip_sirene:
        stock = download(SIRENE_URL, RAW_DIR / "stock-stockunitelegale-csv.zip")
        log.info("%s: %d suppliers", SIRENE_SUPPLIERS, build_sirene_suppliers(stock))


if __name__ == "__main__":
    main()
