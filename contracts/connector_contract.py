"""Contract checks every connector must pass (DL-36, ADR-012). Call them from each connector's tests.

- `assert_read_contract`: every connector (sources included).
- `assert_connector_contract`: connectors that also write (flow targets), read part included.
"""

from collections.abc import Sequence

from contracts.connector import Connector, HealthStatus, Record, WriteResult


def _assert_health_and_schema(connector: Connector, object_type: str, id_field: str) -> None:
    assert connector.source_system, "source_system must be set"
    health = connector.health_check()
    assert isinstance(health, HealthStatus) and health.ok, health
    schema = connector.describe_schema(object_type)
    assert schema.get("type") == "object" and id_field in schema.get("properties", {}), schema


def assert_read_contract(
    connector: Connector, object_type: str, id_field: str, min_records: int = 3
) -> None:
    """Check the read side on data already in the source (at least `min_records`, unique ids)."""
    _assert_health_and_schema(connector, object_type, id_field)
    small_pages = [str(r[id_field]) for r in connector.read(object_type, page_size=2)]
    assert len(small_pages) >= min_records, f"need at least {min_records} records in the source"
    assert len(small_pages) == len(set(small_pages)), "pagination returned a record twice"
    one_page = {str(r[id_field]) for r in connector.read(object_type, page_size=1000)}
    assert set(small_pages) == one_page, "page size changed the records read"


def assert_connector_contract(
    connector: Connector, object_type: str, records: Sequence[Record], id_field: str
) -> None:
    """Check read and write with `records` (at least 3, unique `id_field`)."""
    assert len(records) >= 3, "need at least 3 records to exercise pagination"
    _assert_health_and_schema(connector, object_type, id_field)

    before = {r[id_field] for r in connector.read(object_type)}
    result = connector.write(object_type, records)
    assert isinstance(result, WriteResult)
    assert set(result.written) == {str(r[id_field]) for r in records}, result

    replay = connector.write(object_type, records)
    assert not replay.rejected, replay
    ids = [r[id_field] for r in connector.read(object_type, page_size=2)]
    assert len(ids) == len(set(ids)), "replaying a write created duplicates (rule 5)"
    assert set(ids) == before | {r[id_field] for r in records}, ids
