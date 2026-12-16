"""Odoo connector (DL-125): reads posted vendor bills, flow 1 source (ADR-014).

Odoo 19 External JSON-2 API (mocks/specs/odoo/SOURCE.md): `POST /json/2/<model>/<method>`,
`Authorization: bearer <API key>`, `X-Odoo-Database`, named arguments in a JSON body.

One raw record = one vendor bill (`account.move`) as Odoo returns it, plus two keys added by
the connector so that a bill can be converted on its own:
- `lines`: its product lines (`account.move.line`, `display_type = product`);
- `partner_ref`: internal reference of the vendor (`res.partner.ref`, the IFS SupplierId).
The IFS purchase order number is the bill's source document (`invoice_origin`).
"""

from __future__ import annotations

import os
from collections.abc import Sequence
from datetime import UTC, datetime
from typing import Any

import httpx

from connectors.config import required_secret
from contracts.connector import (
    AuthenticationError,
    Connector,
    ConnectorError,
    HealthStatus,
    Page,
    RateLimitError,
    Record,
    SourceUnavailableError,
    UnknownObjectTypeError,
    WriteResult,
)

SUPPLIER_INVOICE = "supplier_invoice"
VENDOR_BILLS = [("move_type", "=", "in_invoice"), ("state", "=", "posted")]
BILL_FIELDS = [
    "id",
    "name",
    "ref",
    "move_type",
    "state",
    "partner_id",
    "invoice_date",
    "invoice_date_due",
    "invoice_origin",
    "currency_id",
    "amount_untaxed",
    "amount_tax",
    "amount_total",
    "company_id",
    "write_date",
]
LINE_FIELDS = [
    "id",
    "move_id",
    "sequence",
    "name",
    "quantity",
    "price_unit",
    "price_subtotal",
    "price_total",
    "tax_ids",
]
MAX_PAGE_SIZE = 1000

BILL_SCHEMA: dict[str, Any] = {
    "type": "object",
    "description": "Posted vendor bill (account.move) with its product lines and vendor ref.",
    "properties": {
        "id": {"type": "integer"},
        "name": {"type": "string", "description": "Odoo bill number"},
        "ref": {"type": ["string", "boolean"], "description": "Vendor invoice number"},
        "partner_id": {"type": "array", "description": "[id, display name]"},
        "partner_ref": {"type": ["string", "boolean"], "description": "Vendor internal ref"},
        "invoice_date": {"type": ["string", "boolean"], "format": "date"},
        "invoice_date_due": {"type": ["string", "boolean"], "format": "date"},
        "invoice_origin": {"type": ["string", "boolean"], "description": "IFS order number"},
        "currency_id": {"type": "array"},
        "amount_untaxed": {"type": "number"},
        "amount_tax": {"type": "number"},
        "amount_total": {"type": "number"},
        "write_date": {"type": "string"},
        "lines": {"type": "array", "items": {"type": "object"}},
    },
    # Every field the silver conversion reads (DL-60): a missing one breaks the contract test.
    "required": [
        "id",
        "ref",
        "partner_id",
        "partner_ref",
        "invoice_date",
        "invoice_date_due",
        "invoice_origin",
        "currency_id",
        "amount_untaxed",
        "amount_tax",
        "amount_total",
        "lines",
    ],
    "additionalProperties": True,
}


class OdooConnector(Connector):
    source_system = "odoo"

    def __init__(
        self,
        base_url: str,
        api_key: str,
        database: str | None = None,
        *,
        last_execution: datetime | None = None,
        client: httpx.Client | None = None,
        timeout: float = 30.0,
    ) -> None:
        """`last_execution`: read only bills changed after it (incremental read)."""
        self.last_execution = last_execution
        headers = {"Authorization": f"bearer {api_key}"}
        if database:
            headers["X-Odoo-Database"] = database
        self._client = client or httpx.Client(
            base_url=base_url, timeout=timeout, transport=httpx.HTTPTransport(retries=2)
        )
        self._headers = headers

    @classmethod
    def from_env(cls, **kwargs: Any) -> OdooConnector:
        """ODOO_BASE_URL, ODOO_API_KEY and ODOO_DATABASE (optional), from .env."""
        try:
            url, key = os.environ["ODOO_BASE_URL"], required_secret("ODOO_API_KEY")
        except KeyError as missing:
            raise AuthenticationError(f"missing environment variable {missing}") from None
        return cls(url, key, os.environ.get("ODOO_DATABASE") or None, **kwargs)

    # --- Connector interface ------------------------------------------------------------

    def read_page(self, object_type: str, cursor: str | None = None, page_size: int = 100) -> Page:
        """`cursor` is the offset of the next bill, as a string."""
        self._check(object_type)
        page_size = max(1, min(page_size, MAX_PAGE_SIZE))
        offset = int(cursor or 0)
        bills = self.call(
            "account.move",
            "search_read",
            domain=self._domain(),
            fields=BILL_FIELDS,
            offset=offset,
            limit=page_size,
            order="id",
        )
        self._attach_lines_and_partner_refs(bills)
        next_cursor = str(offset + page_size) if len(bills) == page_size else None
        return Page(bills, next_cursor)

    def write(self, object_type: str, records: Sequence[Record]) -> WriteResult:
        self._check(object_type)
        reason = "Odoo is a read-only source of flow 1"
        return WriteResult(rejected={str(r.get("id")): reason for r in records})

    def describe_schema(self, object_type: str) -> dict[str, Any]:
        self._check(object_type)
        return BILL_SCHEMA

    def health_check(self) -> HealthStatus:
        try:
            count = self.call("account.move", "search_count", domain=VENDOR_BILLS)
            return HealthStatus(True, f"{count} posted vendor bills")
        except ConnectorError as error:
            return HealthStatus(False, f"{type(error).__name__}: {error}")

    # --- JSON-2 -------------------------------------------------------------------------

    def call(self, model: str, method: str, **params: Any) -> Any:
        """One JSON-2 call: named arguments in the body, return value in the response."""
        try:
            response = self._client.post(
                f"/json/2/{model}/{method}", json=params, headers=self._headers
            )
        except httpx.TransportError as error:
            raise SourceUnavailableError(f"Odoo unreachable: {error}") from error
        _raise_for_status(response)
        return response.json()

    def _check(self, object_type: str) -> None:
        if object_type != SUPPLIER_INVOICE:
            raise UnknownObjectTypeError(object_type)

    def _domain(self) -> list:
        if not self.last_execution:
            return list(VENDOR_BILLS)
        since = self.last_execution.astimezone(UTC).strftime("%Y-%m-%d %H:%M:%S")
        return [*VENDOR_BILLS, ("write_date", ">", since)]

    def _attach_lines_and_partner_refs(self, bills: list[Record]) -> None:
        if not bills:
            return
        lines = self.call(
            "account.move.line",
            "search_read",
            domain=[("move_id", "in", [b["id"] for b in bills]), ("display_type", "=", "product")],
            fields=LINE_FIELDS,
            order="move_id, sequence, id",
        )
        partner_ids = sorted({b["partner_id"][0] for b in bills if b.get("partner_id")})
        partners = self.call("res.partner", "read", ids=partner_ids, fields=["ref"])
        refs = {p["id"]: p["ref"] for p in partners}
        by_bill: dict[int, list[Record]] = {}
        for line in lines:
            by_bill.setdefault(line["move_id"][0], []).append(line)
        for bill in bills:
            bill["lines"] = by_bill.get(bill["id"], [])
            partner = bill.get("partner_id")
            bill["partner_ref"] = refs.get(partner[0], False) if partner else False


def _raise_for_status(response: httpx.Response) -> None:
    status = response.status_code
    if status < 400:
        return
    try:
        message = response.json().get("message") or response.text
    except ValueError:
        message = response.text
    detail = f"Odoo {status}: {message}"
    if status in (401, 403):
        raise AuthenticationError(detail)
    if status == 429:
        raise RateLimitError(detail)
    if status >= 500:
        raise SourceUnavailableError(detail)
    raise ConnectorError(detail)
