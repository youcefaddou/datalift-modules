"""Odoo 19 External JSON-2 API mock: posted vendor bills (flow 1 source, DL-124, ADR-014).

Only what the Odoo connector reads: `res.partner`, `account.move`, `account.move.line`, with
`search_read`, `search`, `search_count` and `read`. Formats and errors copied from a real
Odoo 19 (see mocks/specs/odoo/SOURCE.md). Data: synthetic dataset v2, regenerated at startup
(DATALIFT_MOCK_* variables, see synthetic_data/mock_data.py).
Domains: list of [field, operator, value] joined by AND (no '|', '&', '!').
"""

from __future__ import annotations

import os
from collections import defaultdict
from decimal import Decimal
from typing import Any

from fastapi import FastAPI, Header, Request
from fastapi.responses import JSONResponse

from synthetic_data.generator import EXTRACTED_AT
from synthetic_data.mock_data import dataset

COMPANY = [1, "DataLift Fictif"]
EUR = [1, "EUR"]
TAX = 1
WRITE_DATE = EXTRACTED_AT.strftime("%Y-%m-%d %H:%M:%S")
METHODS = {"search_read", "search", "search_count", "read"}
OPERATORS = {
    "=": lambda a, b: a == b,
    "!=": lambda a, b: a != b,
    "in": lambda a, b: a in b,
    "not in": lambda a, b: a not in b,
    ">": lambda a, b: a is not False and a > b,
    ">=": lambda a, b: a is not False and a >= b,
    "<": lambda a, b: a is not False and a < b,
    "<=": lambda a, b: a is not False and a <= b,
}


class OdooError(Exception):
    def __init__(self, status: int, name: str, message: str) -> None:
        self.status, self.name, self.message = status, name, message


def _money(value: Any) -> float:
    return float(value or 0)


def build_store(seed: int = 42, profile: str = "small", defects: bool = False) -> dict[str, list]:
    """Dataset v2 (with injected defects on request) in Odoo record format."""
    data = dataset(seed, profile, defects)
    partners, partner_of = [], {}
    for n, supplier in enumerate(data["suppliers"], start=10):
        partners.append({"id": n, "name": supplier["name"], "ref": supplier["supplier_id"]})
        partner_of[supplier["supplier_id"]] = [n, supplier["name"]]
    supplier_ids = {s["datalift_id"] for s in data["suppliers"]}
    orders = {o["datalift_id"]: o["order_no"] for o in data["purchase_orders"]}
    moves, lines, per_month = [], [], defaultdict(int)
    invoices = sorted(
        data["supplier_invoices"], key=lambda i: (i["invoice_date"], i["datalift_id"])
    )
    for move_id, invoice in enumerate(invoices, start=1):
        identity = invoice["identity"]
        if invoice["supplier_datalift_id"] not in supplier_ids:  # UNKNOWN_SUPPLIER defect
            identity = invoice["supplier_datalift_id"]
            partner_of.setdefault(identity, [len(partners) + 10, f"Fournisseur {identity}"])
            if partner_of[identity][0] not in {p["id"] for p in partners}:
                partners.append(
                    {
                        "id": partner_of[identity][0],
                        "name": partner_of[identity][1],
                        "ref": identity,
                    }
                )
        month = invoice["invoice_date"][:7].replace("-", "/")
        per_month[month] += 1
        name = f"BILL/{month}/{per_month[month]:04d}"
        moves.append(
            {
                "id": move_id,
                "name": name,
                "ref": invoice["invoice_no"] or False,
                "move_type": "in_invoice",
                "state": "posted",
                "partner_id": partner_of[identity],
                "invoice_date": invoice["invoice_date"],
                "invoice_date_due": invoice["due_date"] or False,
                "invoice_origin": orders.get(invoice["purchase_order_datalift_id"]) or False,
                "currency_id": EUR,
                "amount_untaxed": _money(invoice["net_curr_amount"]),
                "amount_tax": _money(invoice["vat_curr_amount"]),
                "amount_total": _money(invoice["gross_curr_amount"]),
                "company_id": COMPANY,
                "write_date": WRITE_DATE,
            }
        )
        for n, line in enumerate(invoice["lines"]):
            net = Decimal(str(line["net_curr_amount"] or 0))
            lines.append(
                {
                    "id": len(lines) + 1,
                    "move_id": [move_id, f"{name} ({invoice['invoice_no']})"],
                    "sequence": 100 + n,
                    "name": line["description"] or False,
                    "quantity": 1.0,
                    "price_unit": float(net),
                    "price_subtotal": float(net),
                    "price_total": float(net + (net * Decimal("0.2")).quantize(Decimal("0.01"))),
                    "tax_ids": [TAX],
                    "display_type": "product",
                }
            )
    return {"res.partner": partners, "account.move": moves, "account.move.line": lines}


def _value(record: dict[str, Any], field: str) -> Any:
    """Many2one fields compare on their id, like Odoo."""
    value = record[field]
    return (
        value[0] if isinstance(value, list) and len(value) == 2 and field.endswith("_id") else value
    )


def _matches(record: dict[str, Any], domain: list, model: str) -> bool:
    for term in domain:
        if not isinstance(term, list) or len(term) != 3:
            raise OdooError(500, "builtins.ValueError", f"Unsupported domain term in mock: {term}")
        field, operator, expected = term
        if field not in record:
            raise OdooError(
                500,
                "builtins.ValueError",
                f"Invalid field {model}.{field} in condition {tuple(term)}",
            )
        if operator not in OPERATORS:
            raise OdooError(500, "builtins.ValueError", f"Invalid operator {operator!r}")
        if not OPERATORS[operator](_value(record, field), expected):
            return False
    return True


def _sorted(records: list[dict[str, Any]], order: str | None) -> list[dict[str, Any]]:
    keys = [part.split()[0] for part in (order or "id").split(",") if part.strip()]
    return sorted(records, key=lambda r: tuple(_value(r, k) for k in keys))


def _project(record: dict[str, Any], fields: list[str] | None) -> dict[str, Any]:
    if not fields:
        return dict(record)
    return {"id": record["id"], **{f: record[f] for f in fields if f in record}}


def create_app(
    store: dict[str, list[dict[str, Any]]] | None = None, *, api_key: str | None = None
) -> FastAPI:
    app = FastAPI(title="Odoo 19 JSON-2 API mock (vendor bills)")
    data = (
        store
        if store is not None
        else build_store(
            int(os.environ.get("DATALIFT_MOCK_SEED", "42")),
            os.environ.get("DATALIFT_MOCK_PROFILE", "small"),
            os.environ.get("DATALIFT_MOCK_DEFECTS") == "1",
        )
    )

    @app.exception_handler(OdooError)
    def odoo_error(_: Request, exc: OdooError) -> JSONResponse:
        arguments = [exc.message, exc.status] if exc.status in (401, 404) else [exc.message]
        body = {"name": exc.name, "message": exc.message, "arguments": arguments, "context": {}}
        return JSONResponse(status_code=exc.status, content={**body, "debug": ""})

    @app.post("/json/2/{model}/{method}")
    async def call(
        model: str, method: str, request: Request, authorization: str | None = Header(None)
    ) -> Any:
        scheme, _, key = (authorization or "").partition(" ")
        if scheme.lower() != "bearer":
            raise OdooError(
                401,
                "werkzeug.exceptions.Unauthorized",
                "User not authenticated, use an API Key with a Bearer Authorization header.",
            )
        configured_key = api_key or os.environ.get("ODOO_MOCK_API_KEY")
        if not configured_key:
            raise OdooError(
                503, "werkzeug.exceptions.ServiceUnavailable", "Mock API key is not configured"
            )
        if key != configured_key:
            raise OdooError(401, "werkzeug.exceptions.Unauthorized", "Invalid apikey")
        if model not in data:
            raise OdooError(
                404, "werkzeug.exceptions.NotFound", f"the model '{model}' does not exist"
            )
        if method not in METHODS:
            raise OdooError(
                404, "werkzeug.exceptions.NotFound", f"the method '{method}' does not exist"
            )
        params = await request.json() if await request.body() else {}
        records = data[model]
        if method == "read":
            ids = set(params.get("ids") or [])
            return [_project(r, params.get("fields")) for r in records if r["id"] in ids]
        found = [r for r in records if _matches(r, params.get("domain") or [], model)]
        if method == "search_count":
            return len(found)
        found = _sorted(found, params.get("order"))
        offset = params.get("offset") or 0
        limit = params.get("limit")
        found = found[offset : offset + limit if limit else None]
        if method == "search":
            return [r["id"] for r in found]
        return [_project(r, params.get("fields")) for r in found]

    return app


app = create_app()
