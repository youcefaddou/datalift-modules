"""Silver layer (DL-54): bronze records converted to the common model (contracts/v1).

- Identity (ADR-005): a supplier or an employee gets ONE datalift_id whatever the source. The id
  is derived from the key shared by the software (supplier code, employee number); each
  (source_system, source_id) pair is recorded in silver_identity_map. An existing mapping wins.
- Tables `silver_<object>` are typed from the contracts; loading is an upsert on datalift_id,
  so converting the same bronze run twice changes nothing (rule 5).
- A record the contracts reject is set aside with its error; the others are loaded.
"""

from __future__ import annotations

import types
import typing
import uuid
from collections.abc import Callable, Iterable
from dataclasses import dataclass, field
from datetime import date, datetime
from decimal import Decimal
from typing import Any

import psycopg
from psycopg import sql
from pydantic import ValidationError

from contracts.v1 import CommonModel, Employee, InvoiceLine, SupplierInvoice
from contracts.v1.ontology import SILVER_IDENTITY_MAP_DDL, IdentityMap, IdentityMapRow
from pipelines.bronze import BronzeRow, replay_rows

# Same namespace as the synthetic data generator: ids stay comparable.
DATALIFT_NAMESPACE = uuid.UUID("5d1f3c0e-7a52-4c1b-9a0e-6f2b8d4e1a37")

TABLES: dict[type[CommonModel], str] = {
    SupplierInvoice: "silver_supplier_invoice",
    InvoiceLine: "silver_invoice_line",
    Employee: "silver_employee",
}
SQL_TYPES = {str: "text", Decimal: "numeric", date: "date", datetime: "timestamptz", int: "bigint"}


# --- Identity ---------------------------------------------------------------------------


class Resolver:
    """Gives datalift ids and remembers the identity map rows to store."""

    def __init__(self, identity_map: IdentityMap | None = None) -> None:
        self.identity_map = identity_map or IdentityMap()
        self.new_rows: list[IdentityMapRow] = []

    def resolve(
        self, object_type: str, source_system: str, source_id: str, shared_key: str | None = None
    ) -> str:
        """`shared_key`: business key common to every software (e.g. supplier code)."""
        known = self.identity_map.resolve(object_type, source_system, source_id)
        if known:
            return known
        key = shared_key if shared_key else f"{source_system}:{source_id}"
        datalift_id = str(uuid.uuid5(DATALIFT_NAMESPACE, f"{object_type}:{key}"))
        row = IdentityMapRow(
            object_type=object_type,
            datalift_id=datalift_id,
            source_system=source_system,
            source_id=source_id,
        )
        self.identity_map.add(row)
        self.new_rows.append(row)
        return datalift_id


# --- Conversions (pure) -----------------------------------------------------------------


def _decimal(value: Any) -> Decimal | None:
    return None if value is None else Decimal(str(value))


def _lineage(object_id: str, source_system: str, source_id: str, extracted_at: datetime) -> dict:
    return {
        "datalift_id": object_id,
        "source_system": source_system,
        "source_id": source_id,
        "extracted_at": extracted_at,
    }


def yooz_invoice(row: BronzeRow, resolver: Resolver) -> list[CommonModel]:
    """One Yooz data report row -> SupplierInvoice and its InvoiceLine objects."""
    raw = row.payload
    source_id = row.source_id
    invoice_id = resolver.resolve("supplier_invoice", "yooz", source_id)
    supplier_code = raw.get("thirdPartyCode")
    order_no = raw.get("YZ_ORDER_NUMBER_YZ_INVOICE")
    lines = [
        InvoiceLine(
            **_lineage(
                resolver.resolve("invoice_line", "yooz", f"{source_id}-{line['lineNumber']}"),
                "yooz",
                f"{source_id}-{line['lineNumber']}",
                row.extracted_at,
            ),
            item_id=line["lineNumber"],
            description=line.get("description"),
            net_curr_amount=_decimal(line.get("amount")),
            vat_code=line.get("taxCode"),
            supplier_invoice_datalift_id=invoice_id,
        )
        for line in raw.get("YZ_INVOICE_LINE") or []
    ]
    invoice = SupplierInvoice(
        **_lineage(invoice_id, "yooz", source_id, row.extracted_at),
        company=raw.get("orgUnitCode"),
        invoice_id=raw.get("yoozNumber"),
        identity=supplier_code,
        invoice_no=raw.get("YZ_INVOICE_NUMBER_YZ_INVOICE"),
        invoice_date=raw.get("YZ_INVOICE_DATE_YZ_INVOICE"),
        currency=raw.get("currency"),
        due_date=raw.get("YZ_DUE_DATE_YZ_INVOICE"),
        net_curr_amount=_decimal(raw.get("amount")),
        vat_curr_amount=_decimal(raw.get("taxAmount")),
        gross_curr_amount=_decimal(raw.get("totalAmount")),
        supplier_datalift_id=resolver.resolve(
            "supplier", "yooz", str(supplier_code), shared_key=supplier_code
        ),
        purchase_order_datalift_id=(
            resolver.resolve("purchase_order", "yooz", order_no, shared_key=order_no)
            if order_no
            else None
        ),
        lines=lines,
    )
    return [invoice, *lines]


def _odoo(value: Any) -> Any:
    """Odoo returns False for an empty field."""
    return None if value is False else value


def odoo_invoice(row: BronzeRow, resolver: Resolver) -> list[CommonModel]:
    """One posted Odoo vendor bill (ADR-014) -> SupplierInvoice and its InvoiceLine objects.

    Vendor = `partner_ref` (IFS SupplierId); purchase order = `invoice_origin` (IFS OrderNo).
    """
    raw = row.payload
    source_id = row.source_id
    invoice_id = resolver.resolve("supplier_invoice", "odoo", source_id)
    supplier_code = _odoo(raw.get("partner_ref"))
    order_no = _odoo(raw.get("invoice_origin"))
    lines = []
    for item, line in enumerate(raw.get("lines") or [], start=1):
        line_source_id = f"{source_id}-{line['id']}"
        lines.append(
            InvoiceLine(
                **_lineage(
                    resolver.resolve("invoice_line", "odoo", line_source_id),
                    "odoo",
                    line_source_id,
                    row.extracted_at,
                ),
                item_id=item,
                description=_odoo(line.get("name")),
                net_curr_amount=_decimal(line.get("price_subtotal")),
                supplier_invoice_datalift_id=invoice_id,
            )
        )
    invoice = SupplierInvoice(
        **_lineage(invoice_id, "odoo", source_id, row.extracted_at),
        company=(_odoo(raw.get("company_id")) or [None, None])[1],
        invoice_id=raw.get("id"),
        identity=supplier_code,
        invoice_no=_odoo(raw.get("ref")),
        invoice_date=_odoo(raw.get("invoice_date")),
        currency=(_odoo(raw.get("currency_id")) or [None, None])[1],
        due_date=_odoo(raw.get("invoice_date_due")),
        net_curr_amount=_decimal(raw.get("amount_untaxed")),
        vat_curr_amount=_decimal(raw.get("amount_tax")),
        gross_curr_amount=_decimal(raw.get("amount_total")),
        objstate=_odoo(raw.get("state")),
        supplier_datalift_id=resolver.resolve(
            "supplier", "odoo", str(supplier_code), shared_key=supplier_code
        ),
        purchase_order_datalift_id=(
            resolver.resolve("purchase_order", "odoo", order_no, shared_key=order_no)
            if order_no
            else None
        ),
        lines=lines,
    )
    return [invoice, *lines]


def lucca_employee(row: BronzeRow, resolver: Resolver) -> list[CommonModel]:
    """One Lucca employee -> Employee. The employee number is the IFS EmpNo (matricule)."""
    raw = row.payload
    number = raw.get("employeeNumber")
    employee_id = resolver.resolve("employee", "lucca", row.source_id, shared_key=number)
    return [
        Employee(
            **_lineage(employee_id, "lucca", row.source_id, row.extracted_at),
            lucca_id=raw.get("id"),
            remote_id=raw.get("remoteId"),
            employee_number=number,
            given_name=raw.get("givenName"),
            family_name=raw.get("familyName"),
            email=raw.get("email"),
            phone_number=raw.get("phoneNumber"),
            status=raw.get("status"),
            emp_no=number,
        )
    ]


Converter = Callable[[BronzeRow, Resolver], list[CommonModel]]
CONVERTERS: dict[tuple[str, str], Converter] = {
    ("yooz", "supplier_invoice"): yooz_invoice,
    ("odoo", "supplier_invoice"): odoo_invoice,
    ("lucca", "employee"): lucca_employee,
}


@dataclass
class Conversion:
    objects: list[CommonModel] = field(default_factory=list)
    rejected: dict[str, str] = field(default_factory=dict)  # source_id -> contract error


def convert(rows: Iterable[BronzeRow], converter: Converter, resolver: Resolver) -> Conversion:
    result = Conversion()
    for row in rows:
        before = len(resolver.new_rows)
        try:
            result.objects += converter(row, resolver)
        except (ValidationError, KeyError, TypeError, ArithmeticError) as error:
            del resolver.new_rows[before:]  # no identity for a rejected record
            result.rejected[row.source_id] = str(error)
    return result


# --- Storage ----------------------------------------------------------------------------


def _sql_type(annotation: Any) -> str | None:
    """Column type of a contract field; None for nested objects (stored in their own table)."""
    args = [a for a in typing.get_args(annotation) if a is not type(None)]
    if isinstance(annotation, types.UnionType) or typing.get_origin(annotation) is typing.Union:
        if len(args) == 1:
            return _sql_type(args[0])
        return "text"  # e.g. int | str
    if typing.get_origin(annotation) is list:
        return None
    return SQL_TYPES.get(annotation, "text")


def _columns(model: type[CommonModel]) -> list[tuple[str, str]]:
    columns = [(name, _sql_type(f.annotation)) for name, f in model.model_fields.items()]
    return [(name, kind) for name, kind in columns if kind]


def ensure_tables(conn: psycopg.Connection) -> None:
    conn.execute(SILVER_IDENTITY_MAP_DDL)
    for model, table in TABLES.items():
        columns = [
            sql.SQL("{} {}{}").format(
                sql.Identifier(name),
                sql.SQL(kind),
                sql.SQL(" PRIMARY KEY" if name == "datalift_id" else ""),
            )
            for name, kind in _columns(model)
        ]
        conn.execute(
            sql.SQL("CREATE TABLE IF NOT EXISTS {} ({})").format(
                sql.Identifier(table), sql.SQL(", ").join(columns)
            )
        )


def load_identity_map(conn: psycopg.Connection) -> IdentityMap:
    identity_map = IdentityMap()
    query = "SELECT object_type, datalift_id, source_system, source_id FROM silver_identity_map"
    for object_type, datalift_id, source_system, source_id in conn.execute(query):
        identity_map.add(
            IdentityMapRow(
                object_type=object_type,
                datalift_id=datalift_id,
                source_system=source_system,
                source_id=source_id,
            )
        )
    return identity_map


def _value(value: Any, kind: str) -> Any:
    """Text columns get str (e.g. `int | str` ids); the others keep the Python type."""
    if value is None or kind != "text":
        return value
    return str(value)


def upsert(conn: psycopg.Connection, objects: Iterable[CommonModel]) -> int:
    count = 0
    for obj in objects:
        columns = _columns(type(obj))
        names = [name for name, _ in columns]
        statement = sql.SQL(
            "INSERT INTO {table} ({cols}) VALUES ({vals}) "
            "ON CONFLICT (datalift_id) DO UPDATE SET {sets}"
        ).format(
            table=sql.Identifier(TABLES[type(obj)]),
            cols=sql.SQL(", ").join(map(sql.Identifier, names)),
            vals=sql.SQL(", ").join(sql.Placeholder() * len(names)),
            sets=sql.SQL(", ").join(
                sql.SQL("{0} = EXCLUDED.{0}").format(sql.Identifier(n))
                for n in names
                if n != "datalift_id"
            ),
        )
        conn.execute(statement, [_value(getattr(obj, n), kind) for n, kind in columns])
        count += 1
    return count


@dataclass(frozen=True)
class SilverResult:
    loaded: int
    rejected: dict[str, str]
    new_identities: int


def load(
    conn: psycopg.Connection,
    source_system: str,
    object_type: str,
    run_id: uuid.UUID | None = None,
) -> SilverResult:
    """Convert one bronze run (the latest by default) and load it in silver, in one transaction."""
    converter = CONVERTERS[(source_system, object_type)]
    with conn.transaction():
        ensure_tables(conn)
        resolver = Resolver(load_identity_map(conn))
        rows = replay_rows(conn, source_system, object_type, run_id)
        result = convert(rows, converter, resolver)
        loaded = upsert(conn, result.objects)
        with conn.cursor() as cur:
            cur.executemany(
                "INSERT INTO silver_identity_map (object_type, datalift_id, source_system, "
                "source_id) VALUES (%s, %s, %s, %s) ON CONFLICT DO NOTHING",
                [
                    (r.object_type, r.datalift_id, r.source_system, r.source_id)
                    for r in resolver.new_rows
                ],
            )
    return SilverResult(loaded, result.rejected, len(resolver.new_rows))
