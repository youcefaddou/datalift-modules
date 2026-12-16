"""Bronze layer (DL-52): raw records as read from a source, timestamped, never modified.

One table per source and object, `bronze_<source>_<object>` (CONVENTIONS.md). Every read is
appended as a run; a run can be replayed later without calling the source again.

    with psycopg.connect(os.environ["DATABASE_URL"]) as conn:
        result = ingest(conn, YoozConnector.from_env(), "supplier_invoice", id_field="yoozNumber")
        records = list(replay(conn, "yooz", "supplier_invoice"))
"""

from __future__ import annotations

import re
import uuid
from collections.abc import Iterator
from dataclasses import dataclass
from datetime import UTC, datetime

import psycopg
from psycopg import sql
from psycopg.types.json import Jsonb

from contracts.connector import Connector, Record

IDENTIFIER = re.compile(r"[a-z][a-z0-9_]*")


@dataclass(frozen=True)
class IngestResult:
    table: str
    run_id: uuid.UUID
    extracted_at: datetime
    read: int
    inserted: int


def table_name(source_system: str, object_type: str) -> str:
    name = f"bronze_{source_system}_{object_type}"
    if not IDENTIFIER.fullmatch(name):
        raise ValueError(f"invalid bronze table name: {name!r}")
    return name


def ensure_table(conn: psycopg.Connection, table: str) -> None:
    """Payload kept as read (jsonb). (run_id, source_id) is unique: retrying a run adds nothing."""
    conn.execute(
        sql.SQL(
            """
            CREATE TABLE IF NOT EXISTS {table} (
                bronze_id    bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
                run_id       uuid        NOT NULL,
                source_id    text        NOT NULL,
                extracted_at timestamptz NOT NULL,
                payload      jsonb       NOT NULL,
                UNIQUE (run_id, source_id)
            )
            """
        ).format(table=sql.Identifier(table))
    )


def ingest(
    conn: psycopg.Connection,
    connector: Connector,
    object_type: str,
    *,
    id_field: str,
    page_size: int = 100,
    run_id: uuid.UUID | None = None,
    extracted_at: datetime | None = None,
) -> IngestResult:
    """Read every record of `object_type` and append it to bronze, in one transaction.

    Pass the `run_id` of a failed run to retry it: records already stored are skipped.
    """
    table = table_name(connector.source_system, object_type)
    run_id = run_id or uuid.uuid4()
    extracted_at = extracted_at or datetime.now(UTC)
    insert = sql.SQL(
        "INSERT INTO {table} (run_id, source_id, extracted_at, payload) VALUES (%s, %s, %s, %s) "
        "ON CONFLICT (run_id, source_id) DO NOTHING"
    ).format(table=sql.Identifier(table))
    read = inserted = 0
    with conn.transaction():
        ensure_table(conn, table)
        with conn.cursor() as cur:
            for record in connector.read(object_type, page_size=page_size):
                cur.execute(insert, (run_id, str(record[id_field]), extracted_at, Jsonb(record)))
                read += 1
                inserted += cur.rowcount
    return IngestResult(table, run_id, extracted_at, read, inserted)


@dataclass(frozen=True)
class BronzeRow:
    source_id: str
    extracted_at: datetime
    payload: Record


def replay_rows(
    conn: psycopg.Connection,
    source_system: str,
    object_type: str,
    run_id: uuid.UUID | None = None,
) -> Iterator[BronzeRow]:
    """Rows of one run (the latest by default), in the order they were read, with lineage."""
    table = sql.Identifier(table_name(source_system, object_type))
    if run_id is None:
        latest = sql.SQL(
            "SELECT run_id FROM {table} ORDER BY extracted_at DESC, bronze_id DESC LIMIT 1"
        ).format(table=table)
        row = conn.execute(latest).fetchone()
        if row is None:
            return
        run_id = row[0]
    query = sql.SQL(
        "SELECT source_id, extracted_at, payload FROM {table} WHERE run_id = %s ORDER BY bronze_id"
    ).format(table=table)
    for source_id, extracted_at, payload in conn.execute(query, (run_id,)):
        yield BronzeRow(source_id, extracted_at, payload)


def replay(
    conn: psycopg.Connection,
    source_system: str,
    object_type: str,
    run_id: uuid.UUID | None = None,
) -> Iterator[Record]:
    """Records of one run (the latest by default), in the order they were read."""
    for row in replay_rows(conn, source_system, object_type, run_id):
        yield row.payload
