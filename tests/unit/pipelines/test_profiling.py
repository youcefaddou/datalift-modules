"""Tests for the read-only Bronze profiler."""

import csv
import os
import uuid

import psycopg
import pytest

from pipelines.profiling import (
    discover_bronze_tables,
    export_profiles_csv,
    profile_bronze_tables,
    profile_table,
)

DATABASE_URL = os.environ.get("DATALIFT_TEST_DATABASE_URL")


@pytest.fixture
def conn():
    if not DATABASE_URL:
        pytest.skip("DATALIFT_TEST_DATABASE_URL not set")

    schema = f"test_profiling_{uuid.uuid4().hex[:12]}"

    with psycopg.connect(DATABASE_URL, autocommit=True) as connection:
        connection.execute(f'CREATE SCHEMA "{schema}"')
        connection.execute(f'SET search_path TO "{schema}"')

        try:
            yield connection
        finally:
            connection.execute(f'DROP SCHEMA "{schema}" CASCADE')


def create_sample_table(conn):
    """Create a synthetic Bronze table for profiling tests."""
    conn.execute(
        """
        CREATE TABLE bronze_test_supplier (
            bronze_id BIGINT PRIMARY KEY,
            source_id TEXT,
            amount NUMERIC,
            payload JSONB
        )
        """
    )

    conn.execute(
        """
        INSERT INTO bronze_test_supplier
            (bronze_id, source_id, amount, payload)
        VALUES
            (1, 'A', 100, '{"status": "new"}'),
            (2, 'B', NULL, '{"status": "new"}'),
            (3, 'B', 200, '{"status": "paid"}')
        """
    )


def test_discover_bronze_tables_only(conn):
    create_sample_table(conn)
    conn.execute("CREATE TABLE silver_test_supplier (id INTEGER)")

    assert discover_bronze_tables(conn) == ["bronze_test_supplier"]


def test_profile_table_counts_rows_nulls_and_distinct_values(conn):
    create_sample_table(conn)

    profiles = profile_table(conn, "bronze_test_supplier")
    by_column = {profile.column_name: profile for profile in profiles}

    assert by_column["source_id"].row_count == 3
    assert by_column["source_id"].null_count == 0
    assert by_column["source_id"].distinct_count == 2

    assert by_column["amount"].null_count == 1
    assert by_column["amount"].null_percentage == pytest.approx(33.33)
    assert by_column["amount"].distinct_count == 2

    assert by_column["payload"].data_type == "jsonb"
    assert by_column["payload"].distinct_count == 2


def test_profile_empty_table(conn):
    conn.execute(
        """
        CREATE TABLE bronze_test_empty (
            id INTEGER,
            description TEXT
        )
        """
    )

    profiles = profile_table(conn, "bronze_test_empty")

    assert len(profiles) == 2
    assert all(profile.row_count == 0 for profile in profiles)
    assert all(profile.null_percentage == 0 for profile in profiles)
    assert all(profile.distinct_count == 0 for profile in profiles)


def test_profile_all_bronze_tables(conn):
    create_sample_table(conn)
    conn.execute("CREATE TABLE bronze_test_empty (id INTEGER)")

    profiles = profile_bronze_tables(conn)

    assert {profile.table_name for profile in profiles} == {
        "bronze_test_supplier",
        "bronze_test_empty",
    }


def test_invalid_or_missing_table_is_rejected(conn):
    with pytest.raises(ValueError):
        profile_table(conn, "silver_test_supplier")

    with pytest.raises(ValueError):
        profile_table(conn, "bronze_test; DROP TABLE users")


def test_export_profiles_to_csv(conn, tmp_path):
    create_sample_table(conn)
    profiles = profile_bronze_tables(conn)

    output = export_profiles_csv(profiles, tmp_path / "bronze_profile.csv")

    assert output.exists()

    with output.open(encoding="utf-8-sig", newline="") as file:
        rows = list(csv.DictReader(file, delimiter=";"))

    assert len(rows) == len(profiles)
    assert rows[0]["table_name"] == "bronze_test_supplier"
    assert "null_percentage" in rows[0]
