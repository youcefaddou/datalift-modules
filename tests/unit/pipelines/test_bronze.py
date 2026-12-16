"""Bronze layer on a real PostgreSQL (DL-52). Skipped without DATALIFT_TEST_DATABASE_URL.

Local: a PostgreSQL 17 container, then
    DATALIFT_TEST_DATABASE_URL=postgresql://datalift:...@localhost:5433/datalift uv run pytest
"""

import os
import secrets
import uuid
from collections.abc import Sequence
from datetime import UTC, datetime

import pytest
from fastapi.testclient import TestClient

from connectors.yooz.connector import SUPPLIER_INVOICE, YoozConnector
from contracts.connector import (
    Connector,
    HealthStatus,
    Page,
    Record,
    SourceUnavailableError,
    WriteResult,
)
from mocks.yooz.app import APPLICATION_ID, SEED, USERNAME, create_app
from pipelines.bronze import ingest, replay, table_name

DATABASE_URL = os.environ.get("DATALIFT_TEST_DATABASE_URL")
ROWS = next(iter(SEED["data"].values()))
EXTRACTED_AT = datetime(2026, 12, 16, 9, 0, tzinfo=UTC)
TEST_YOOZ_PASSWORD = secrets.token_urlsafe(32)


class ListConnector(Connector):
    """Source returning a fixed list, optionally failing after `fail_after` records."""

    source_system = "test"

    def __init__(self, records: list[Record], fail_after: int | None = None) -> None:
        self.records, self.fail_after = records, fail_after

    def read_page(self, object_type: str, cursor: str | None = None, page_size: int = 100) -> Page:
        start = int(cursor or 0)
        if self.fail_after is not None and start >= self.fail_after:
            raise SourceUnavailableError("source down")
        end = start + page_size
        return Page(self.records[start:end], str(end) if end < len(self.records) else None)

    def write(self, object_type: str, records: Sequence[Record]) -> WriteResult:
        return WriteResult()

    def describe_schema(self, object_type: str) -> dict:
        return {"type": "object", "properties": {"id": {}}}

    def health_check(self) -> HealthStatus:
        return HealthStatus(True)


@pytest.fixture
def conn():
    if not DATABASE_URL:
        pytest.skip("DATALIFT_TEST_DATABASE_URL not set")
    psycopg = pytest.importorskip("psycopg")
    schema = f"test_{uuid.uuid4().hex[:12]}"
    with psycopg.connect(DATABASE_URL, autocommit=True) as connection:
        connection.execute(f"CREATE SCHEMA {schema}")
        connection.execute(f"SET search_path TO {schema}")
        try:
            yield connection
        finally:
            connection.execute(f"DROP SCHEMA {schema} CASCADE")


def yooz() -> YoozConnector:
    client = TestClient(create_app(password=TEST_YOOZ_PASSWORD))
    return YoozConnector(
        "http://testserver",
        USERNAME,
        TEST_YOOZ_PASSWORD,
        APPLICATION_ID,
        client=client,
    )


def count(conn, table: str) -> int:
    return conn.execute(f"SELECT count(*) FROM {table}").fetchone()[0]


def test_table_name_follows_conventions():
    assert table_name("yooz", "supplier_invoice") == "bronze_yooz_supplier_invoice"
    with pytest.raises(ValueError):
        table_name("yooz", "x; DROP TABLE y")


def test_ingest_stores_raw_records_identical_to_the_source(conn):
    result = ingest(
        conn,
        yooz(),
        SUPPLIER_INVOICE,
        id_field="yoozNumber",
        page_size=2,
        extracted_at=EXTRACTED_AT,
    )
    assert (result.table, result.read, result.inserted) == ("bronze_yooz_supplier_invoice", 3, 3)
    rows = conn.execute(
        "SELECT source_id, extracted_at, payload FROM bronze_yooz_supplier_invoice "
        "ORDER BY bronze_id"
    ).fetchall()
    assert [r[0] for r in rows] == [str(r["yoozNumber"]) for r in ROWS]
    assert all(r[1] == EXTRACTED_AT for r in rows)
    assert [r[2] for r in rows] == ROWS


def test_retrying_a_run_adds_nothing(conn):
    first = ingest(conn, yooz(), SUPPLIER_INVOICE, id_field="yoozNumber")
    retry = ingest(conn, yooz(), SUPPLIER_INVOICE, id_field="yoozNumber", run_id=first.run_id)
    assert (retry.read, retry.inserted) == (3, 0)
    assert count(conn, first.table) == 3


def test_replay_returns_a_run_without_calling_the_source(conn):
    records = [{"id": "1", "v": 1}, {"id": "2", "v": 1}]
    first = ingest(
        conn,
        ListConnector(records),
        "obj",
        id_field="id",
        extracted_at=datetime(2026, 12, 1, tzinfo=UTC),
    )
    changed = [{"id": "1", "v": 2}, {"id": "2", "v": 1}, {"id": "3", "v": 1}]
    ingest(
        conn,
        ListConnector(changed),
        "obj",
        id_field="id",
        extracted_at=datetime(2026, 12, 2, tzinfo=UTC),
    )
    assert list(replay(conn, "test", "obj")) == changed  # latest run by default
    assert list(replay(conn, "test", "obj", first.run_id)) == records  # never modified
    assert count(conn, "bronze_test_obj") == 5


def test_failed_read_leaves_no_partial_run(conn):
    records = [{"id": str(n)} for n in range(5)]
    with pytest.raises(SourceUnavailableError):
        ingest(conn, ListConnector(records, fail_after=2), "obj", id_field="id", page_size=2)
    table_exists = conn.execute("SELECT to_regclass('bronze_test_obj')").fetchone()[0]
    assert table_exists is None or count(conn, "bronze_test_obj") == 0


def test_replay_of_an_empty_table_yields_nothing(conn):
    ingest(conn, ListConnector([]), "obj", id_field="id")
    assert list(replay(conn, "test", "obj")) == []
