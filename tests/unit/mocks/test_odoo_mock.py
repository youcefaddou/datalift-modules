"""Odoo JSON-2 mock (DL-124): formats and errors copied from a real Odoo 19."""

import secrets

from fastapi.testclient import TestClient

from mocks.odoo.app import build_store, create_app
from synthetic_data.generator import generate

STORE = build_store()
API_KEY = secrets.token_urlsafe(32)
AUTH = {"Authorization": f"bearer {API_KEY}"}


def client() -> TestClient:
    return TestClient(create_app(STORE, api_key=API_KEY))


def test_api_requires_an_injected_key(monkeypatch) -> None:
    monkeypatch.delenv("ODOO_MOCK_API_KEY", raising=False)
    response = TestClient(create_app(STORE)).post(
        "/json/2/account.move/search_read",
        json={"domain": []},
        headers={"Authorization": "bearer supplied-test-value"},
    )
    assert response.status_code == 503


def post(path: str, body: dict, headers: dict | None = None):
    return client().post(path, json=body, headers=AUTH if headers is None else headers)


def test_store_mirrors_the_synthetic_invoices():
    invoices = generate(42)["supplier_invoices"]
    moves = STORE["account.move"]
    assert {m["ref"] for m in moves} == {i.invoice_no for i in invoices}
    assert len(STORE["account.move.line"]) == sum(len(i.lines) for i in invoices)
    assert all(m["name"].startswith("BILL/") and m["state"] == "posted" for m in moves)


def test_search_read_with_domain_fields_order_and_pages():
    body = {"domain": [["move_type", "=", "in_invoice"]], "fields": ["ref"], "order": "id"}
    first = post("/json/2/account.move/search_read", {**body, "limit": 2}).json()
    second = post("/json/2/account.move/search_read", {**body, "limit": 2, "offset": 2}).json()
    assert [r["id"] for r in first + second] == [1, 2, 3, 4]
    assert set(first[0]) == {"id", "ref"}


def test_many2one_compares_on_id():
    lines = post("/json/2/account.move.line/search_read", {"domain": [["move_id", "in", [1]]]})
    assert lines.json() and all(line["move_id"][0] == 1 for line in lines.json())


def test_search_count_and_read():
    count = post("/json/2/account.move/search_count", {"domain": []}).json()
    assert count == len(STORE["account.move"])
    partner = post("/json/2/res.partner/read", {"ids": [10], "fields": ["ref"]}).json()
    assert partner == [{"id": 10, "ref": STORE["res.partner"][0]["ref"]}]


def test_errors_have_the_odoo_format():
    missing = post("/json/2/account.move/search_count", {}, headers={})
    assert missing.status_code == 401 and "Bearer" in missing.json()["message"]
    wrong = post("/json/2/account.move/search_count", {}, headers={"Authorization": "bearer x"})
    assert wrong.status_code == 401 and wrong.json()["message"] == "Invalid apikey"
    model = post("/json/2/nope.model/search_read", {})
    assert model.status_code == 404 and model.json()["arguments"][1] == 404
    field = post("/json/2/account.move/search_read", {"domain": [["bogus", "=", 1]]})
    assert (
        field.status_code == 500 and "Invalid field account.move.bogus" in field.json()["message"]
    )
    assert set(field.json()) == {"name", "message", "arguments", "context", "debug"}
