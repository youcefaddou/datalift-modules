"""Load the synthetic dataset v2 into a real Odoo 19 as posted vendor bills (DL-124, ADR-014).

Suppliers become companies (`res.partner`, `ref` = IFS SupplierId). Each invoice becomes a posted
vendor bill (`account.move`, `move_type = in_invoice`): `ref` = supplier invoice number,
`invoice_origin` = IFS purchase order number, one line per invoice line with a 20 % purchase tax.
Idempotent: a supplier or a bill already in Odoo (same ref) is not created again.

    ODOO_BASE_URL=http://localhost:8069 ODOO_DATABASE=datalift ODOO_API_KEY=... \\
        uv run python -m synthetic_data.load_odoo --profile small
"""

from __future__ import annotations

import argparse
import logging
from collections.abc import Iterator
from decimal import Decimal
from typing import Any

from connectors.odoo.connector import OdooConnector
from synthetic_data.generator import DEFAULT_SEED, PROFILES, generate

log = logging.getLogger(__name__)
BATCH = 100
TAX_NAME = "TVA déductible 20 % (DataLift)"


def _batches(items: list, size: int = BATCH) -> Iterator[list]:
    for start in range(0, len(items), size):
        yield items[start : start + size]


def prepare_company(odoo: OdooConnector) -> None:
    """Company currency in EUR. Odoo refuses the change once entries exist: run on a new base."""
    [company] = odoo.call("res.company", "search_read", domain=[], fields=["currency_id"], limit=1)
    if company["currency_id"][1] == "EUR":
        return
    eur = odoo.call(
        "res.currency", "search", domain=[("name", "=", "EUR")], context={"active_test": False}
    )
    odoo.call("res.currency", "write", ids=eur, vals={"active": True})
    odoo.call("res.company", "write", ids=[company["id"]], vals={"currency_id": eur[0]})
    log.info("company currency set to EUR")


def purchase_tax(odoo: OdooConnector) -> int:
    """Id of a 20 % purchase tax, created if the chart of accounts has none."""
    domain = [
        ("type_tax_use", "=", "purchase"),
        ("amount_type", "=", "percent"),
        ("amount", "=", 20),
    ]
    found = odoo.call("account.tax", "search", domain=domain, limit=1)
    if found:
        return found[0]
    vals = {"name": TAX_NAME, "type_tax_use": "purchase", "amount_type": "percent", "amount": 20}
    return odoo.call("account.tax", "create", vals_list=[vals])[0]


def load_suppliers(odoo: OdooConnector, suppliers: list[Any]) -> dict[str, int]:
    """Odoo partner id per IFS SupplierId."""
    refs = [s.supplier_id for s in suppliers]
    existing = odoo.call("res.partner", "search_read", domain=[("ref", "in", refs)], fields=["ref"])
    ids = {p["ref"]: p["id"] for p in existing}
    missing = [s for s in suppliers if s.supplier_id not in ids]
    for batch in _batches(missing):
        vals = [
            {"name": s.name, "ref": s.supplier_id, "is_company": True, "supplier_rank": 1}
            for s in batch
        ]
        for supplier, new_id in zip(batch, odoo.call("res.partner", "create", vals_list=vals)):
            ids[supplier.supplier_id] = new_id
    log.info("suppliers: %d in Odoo, %d created", len(ids), len(missing))
    return ids


def load_bills(
    odoo: OdooConnector, dataset: dict[str, list], partner_ids: dict[str, int], tax_id: int
) -> int:
    orders = {o.datalift_id: o.order_no for o in dataset["purchase_orders"]}
    invoices = dataset["supplier_invoices"]
    existing = odoo.call(
        "account.move",
        "search_read",
        domain=[("move_type", "=", "in_invoice"), ("ref", "in", [i.invoice_no for i in invoices])],
        fields=["ref"],
    )
    done = {b["ref"] for b in existing}
    missing = [i for i in invoices if i.invoice_no not in done]
    for batch in _batches(missing):
        vals = [
            {
                "move_type": "in_invoice",
                "partner_id": partner_ids[i.identity],
                "ref": i.invoice_no,
                "invoice_date": i.invoice_date.isoformat(),
                "invoice_date_due": i.due_date.isoformat() if i.due_date else False,
                "invoice_origin": orders.get(i.purchase_order_datalift_id) or False,
                "invoice_line_ids": [
                    [
                        0,
                        0,
                        {
                            "name": line.description or f"Ligne {line.item_id}",
                            "quantity": 1,
                            "price_unit": float(line.net_curr_amount or Decimal(0)),
                            "tax_ids": [[6, 0, [tax_id]]],
                        },
                    ]
                    for line in i.lines
                ],
            }
            for i in batch
        ]
        ids = odoo.call("account.move", "create", vals_list=vals)
        odoo.call("account.move", "action_post", ids=ids)
    log.info("vendor bills: %d already in Odoo, %d created and posted", len(done), len(missing))
    return len(missing)


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(description="Load synthetic vendor bills into Odoo.")
    parser.add_argument("--seed", type=int, default=DEFAULT_SEED)
    parser.add_argument("--profile", choices=PROFILES, default="small")
    args = parser.parse_args(argv)
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(name)s %(message)s")
    odoo = OdooConnector.from_env()
    dataset = generate(args.seed, PROFILES[args.profile])
    prepare_company(odoo)
    partner_ids = load_suppliers(odoo, dataset["suppliers"])
    load_bills(odoo, dataset, partner_ids, purchase_tax(odoo))


if __name__ == "__main__":
    main()
