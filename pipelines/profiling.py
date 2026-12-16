"""Read-only profiling of Bronze tables."""

from __future__ import annotations

import csv
import logging
import os
import re
from dataclasses import asdict, dataclass
from pathlib import Path

import psycopg
from psycopg import sql

logger = logging.getLogger(__name__)

TABLE_PATTERN = re.compile(r"bronze_[a-z][a-z0-9_]*")

CSV_FIELDS = [
    "table_name",
    "row_count",
    "column_name",
    "data_type",
    "null_count",
    "null_percentage",
    "distinct_count",
]


@dataclass(frozen=True)
class ColumnProfile:
    """Statistics for one column in a Bronze table."""

    table_name: str
    row_count: int
    column_name: str
    data_type: str
    null_count: int
    null_percentage: float
    distinct_count: int


def discover_bronze_tables(conn: psycopg.Connection) -> list[str]:
    """Return Bronze tables in the current PostgreSQL schema."""
    rows = conn.execute(
        """
        SELECT table_name
        FROM information_schema.tables
        WHERE table_schema = current_schema()
          AND table_type = 'BASE TABLE'
          AND table_name LIKE 'bronze\\_%' ESCAPE '\\'
        ORDER BY table_name
        """
    ).fetchall()

    return [row[0] for row in rows]


def profile_table(
    conn: psycopg.Connection,
    table_name: str,
) -> list[ColumnProfile]:
    """Calculate row, null and distinct counts for every column."""
    if not TABLE_PATTERN.fullmatch(table_name):
        raise ValueError(f"Invalid Bronze table name: {table_name!r}")

    columns = conn.execute(
        """
        SELECT column_name, data_type
        FROM information_schema.columns
        WHERE table_schema = current_schema()
          AND table_name = %s
        ORDER BY ordinal_position
        """,
        (table_name,),
    ).fetchall()

    if not columns:
        raise ValueError(f"Bronze table not found: {table_name!r}")

    identifier = sql.Identifier(table_name)
    row_count = conn.execute(sql.SQL("SELECT COUNT(*) FROM {}").format(identifier)).fetchone()[0]

    profiles = []

    for column_name, data_type in columns:
        column = sql.Identifier(column_name)

        stats = conn.execute(
            sql.SQL(
                """
                SELECT
                    COUNT(*) FILTER (WHERE {column} IS NULL),
                    COUNT(DISTINCT {column})
                FROM {table}
                """
            ).format(column=column, table=identifier)
        ).fetchone()

        null_count, distinct_count = stats
        null_percentage = round(null_count * 100 / row_count, 2) if row_count else 0.0

        profiles.append(
            ColumnProfile(
                table_name=table_name,
                row_count=row_count,
                column_name=column_name,
                data_type=data_type,
                null_count=null_count,
                null_percentage=null_percentage,
                distinct_count=distinct_count,
            )
        )

    return profiles


def profile_bronze_tables(conn: psycopg.Connection) -> list[ColumnProfile]:
    """Profile every Bronze table in the current schema."""
    profiles = []

    for table_name in discover_bronze_tables(conn):
        profiles.extend(profile_table(conn, table_name))

    return profiles


def export_profiles_csv(
    profiles: list[ColumnProfile],
    output_path: str | Path,
) -> Path:
    """Export column profiles to a UTF-8 CSV file."""
    path = Path(output_path)
    path.parent.mkdir(parents=True, exist_ok=True)

    with path.open("w", newline="", encoding="utf-8-sig") as file:
        writer = csv.DictWriter(file, fieldnames=CSV_FIELDS, delimiter=";")
        writer.writeheader()

        for profile in profiles:
            writer.writerow(asdict(profile))

    return path


def main() -> None:
    """Profile all Bronze tables and export the results to CSV."""
    logging.basicConfig(level=logging.INFO, format="%(levelname)s: %(message)s")

    database_url = os.environ.get("DATABASE_URL")
    if not database_url:
        raise RuntimeError("DATABASE_URL environment variable is not set")

    output_path = Path("reports/profiling/bronze_profile.csv")

    with psycopg.connect(database_url) as conn:
        profiles = profile_bronze_tables(conn)

    export_profiles_csv(profiles, output_path)

    logger.info(
        "Bronze profiling completed: %d columns exported to %s",
        len(profiles),
        output_path,
    )


if __name__ == "__main__":
    main()
