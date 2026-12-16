import json
import secrets
from pathlib import Path

from fastapi.testclient import TestClient

from mocks.yooz.app import (
    APPLICATION_ID,
    CLIENT_ID,
    MAX_PAGE_SIZE,
    PREFIX,
    SEED,
    TOKEN_PATH,
    USERNAME,
    create_app,
)

ROOT = Path(__file__).resolve().parents[3]
COLLECTION = ROOT / "mocks/specs/yooz/yooz_public_api.postman_collection.json"
IFS_SEED = ROOT / "mocks/ifs/seed.json"
REPORT_ID = SEED["dataReports"][0]["reportId"]
TEST_PASSWORD = secrets.token_urlsafe(32)
DATA = f"{PREFIX}/dataReports/data/{REPORT_ID}"
# Fields added by DataLift on top of the spec (see mocks/specs/yooz/SOURCE.md).
RECONSTRUCTED = {
    "YZ_INVOICE_NUMBER_YZ_INVOICE",
    "YZ_INVOICE_DATE_YZ_INVOICE",
    "YZ_DUE_DATE_YZ_INVOICE",
    "YZ_ORDER_NUMBER_YZ_INVOICE",
}


def token(c: TestClient) -> str:
    form = {
        "grant_type": "password",
        "client_id": CLIENT_ID,
        "username": USERNAME,
        "password": TEST_PASSWORD,
    }
    return c.post(TOKEN_PATH, data=form).json()["access_token"]


def client() -> TestClient:
    c = TestClient(create_app(password=TEST_PASSWORD))
    c.headers.update({"Authorization": f"Bearer {token(c)}", "applicationId": APPLICATION_ID})
    return c


def spec_requests() -> dict[str, dict]:
    """Postman requests indexed by 'METHOD path' (path without {{baseUrl}} nor query)."""

    def walk(items: list[dict]) -> list[dict]:
        return [r for it in items for r in (walk(it["item"]) if "item" in it else [it])]

    out = {}
    for item in walk(json.loads(COLLECTION.read_text())["item"]):
        url = item["request"]["url"]
        raw = url["raw"] if isinstance(url, dict) else url
        path = raw.replace("{{baseUrl}}", "").split("?")[0]
        out[f"{item['request']['method']} {path}"] = item
    return out


# Authentication


def test_token_requires_password_grant_and_valid_user() -> None:
    c = TestClient(create_app(password=TEST_PASSWORD))
    good = {"grant_type": "password", "client_id": CLIENT_ID, "username": USERNAME}
    assert c.post(TOKEN_PATH, data={**good, "password": TEST_PASSWORD}).status_code == 200
    bad = c.post(TOKEN_PATH, data={**good, "password": "wrong"})
    assert bad.status_code == 401
    assert bad.json() == {"error": "invalid_grant", "error_description": "Invalid user credentials"}
    assert c.post(TOKEN_PATH, data={**good, "grant_type": "client_credentials"}).status_code == 400


def test_token_endpoint_requires_an_injected_password(monkeypatch) -> None:
    monkeypatch.delenv("YOOZ_MOCK_PASSWORD", raising=False)
    c = TestClient(create_app())
    response = c.post(
        TOKEN_PATH,
        data={
            "grant_type": "password",
            "client_id": CLIENT_ID,
            "username": USERNAME,
            "password": TEST_PASSWORD,
        },
    )
    assert response.status_code == 503


def test_calls_need_bearer_token_then_application_id() -> None:
    c = TestClient(create_app(password=TEST_PASSWORD))
    assert c.get(f"{PREFIX}/dataReports").status_code == 401
    c.headers["Authorization"] = f"Bearer {token(c)}"
    response = c.get(f"{PREFIX}/dataReports")
    assert response.status_code == 409
    assert set(response.json()) == {"code", "message", "technicalDetails"}


# Data reports


def test_list_data_reports() -> None:
    reports = client().get(f"{PREFIX}/dataReports").json()
    assert reports[0]["reportId"] == REPORT_ID
    assert set(reports[0]) == {"reportId", "name", "isMultiTenant", "creator"}


def test_report_data_pagination_follows_spec() -> None:
    c = client()
    assert len(c.get(DATA).json()) == 3
    page = c.get(DATA, params={"pageOffset": 1, "pageSize": 2}).json()
    assert [r["yoozNumber"] for r in page] == [50003]
    assert c.get(DATA, params={"pageOffset": 5, "pageSize": 2}).status_code == 404
    assert c.get(DATA, params={"pageSize": MAX_PAGE_SIZE + 1}).status_code == 404
    assert c.get(DATA, params={"pageOffset": -1}).status_code == 500
    assert c.get(f"{PREFIX}/dataReports/data/unknown").status_code == 404


def test_last_execution_datetime_returns_newer_documents_only() -> None:
    rows = client().get(DATA, params={"lastExecutionDatetime": "2026-10-05T00:00:00.000Z"})
    assert [r["yoozNumber"] for r in rows.json()] == [50002, 50003]


def test_last_execution_datetime_without_offset_is_utc_and_garbage_is_400() -> None:
    c = client()
    rows = c.get(DATA, params={"lastExecutionDatetime": "2026-10-05T00:00:00"})
    assert [r["yoozNumber"] for r in rows.json()] == [50002, 50003]
    bad = c.get(DATA, params={"lastExecutionDatetime": "pas-une-date"})
    assert bad.status_code == 400
    assert bad.json()["code"] == "INVALID_DATETIME"


# Contract with the Postman collection


def test_mock_endpoints_exist_in_spec() -> None:
    spec = spec_requests()
    for route in (
        f"POST {TOKEN_PATH}",
        f"GET {PREFIX}/dataReports",
        f"GET {PREFIX}/dataReports/data/:dataReportId",
    ):
        assert route in spec, route


def test_invoice_rows_carry_spec_fields_plus_documented_extras() -> None:
    example = json.loads(
        spec_requests()[f"GET {PREFIX}/dataReports/data/:dataReportId"]["response"][0]["body"]
    )[0]
    for row in SEED["data"][REPORT_ID]:
        assert set(row) == set(example) | RECONSTRUCTED


# Consistency with the IFS mock and between amounts


def test_seed_matches_ifs_suppliers_and_orders() -> None:
    ifs = json.loads(IFS_SEED.read_text())
    suppliers = {s["SupplierId"] for s in ifs["SuppliersHandling/SupplierInfoGeneralSet"]}
    orders = {o["OrderNo"] for o in ifs["PurchaseOrderHandling/PurchaseOrderSet"]}
    rows = SEED["data"][REPORT_ID]
    assert {r["thirdPartyCode"] for r in rows} <= suppliers
    # PO-9999 is the orphan case (invoice without a known purchase order).
    assert {r["YZ_ORDER_NUMBER_YZ_INVOICE"] for r in rows} - orders == {"PO-9999"}


def test_seed_amounts_add_up() -> None:
    for row in SEED["data"][REPORT_ID]:
        lines = row["YZ_INVOICE_LINE"]
        assert row["amount"] == sum(line["amount"] for line in lines)
        assert row["taxAmount"] == sum(line["taxAmount"] for line in lines)
        assert row["totalAmount"] == row["amount"] + row["taxAmount"]
