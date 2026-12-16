"""Contract test: every Lucca mock response validates against the official OpenAPI spec."""

import json
import secrets
from functools import cache
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient
from jsonschema import Draft202012Validator
from referencing import Registry, Resource
from referencing.jsonschema import DRAFT202012

from mocks.lucca.app import (
    API_VERSION,
    CLIENT_ID,
    COLLECTIONS,
    SEED,
    TOKEN_PATH,
    create_app,
)

SPEC_PATH = Path(__file__).parents[2] / "mocks/specs/lucca/real_openapi_specs.json"
SPEC_URI = "urn:lucca-openapi"
RESOURCES = list(COLLECTIONS)
TEST_SECRET = secrets.token_urlsafe(32)


@cache
def spec() -> dict[str, Any]:
    return json.loads(SPEC_PATH.read_text())


def _pointer(token: str) -> str:
    return token.replace("~", "~0").replace("/", "~1")


@cache
def validator(path: str, status: str) -> Draft202012Validator:
    """Validator for the response body of GET `path` with HTTP `status`, as declared in the spec."""
    response = spec()["paths"][path]["get"]["responses"][status]
    if "$ref" in response:  # shared responses (400, 401...) live in components/responses
        location = f"{SPEC_URI}{response['$ref']}"
        response = spec()["components"]["responses"][response["$ref"].rsplit("/", 1)[1]]
    else:
        location = f"{SPEC_URI}#/paths/{_pointer(path)}/get/responses/{status}"
    (media,) = response["content"]
    registry = Registry().with_resource(
        SPEC_URI, Resource.from_contents(spec(), default_specification=DRAFT202012)
    )
    return Draft202012Validator(
        {"$ref": f"{location}/content/{_pointer(media)}/schema"},
        registry=registry,
        format_checker=Draft202012Validator.FORMAT_CHECKER,
    )


def assert_matches(path: str, status: str, body: Any) -> None:
    errors = [
        f"{list(e.absolute_path)}: {e.message}" for e in validator(path, status).iter_errors(body)
    ]
    assert not errors, "\n".join(errors)


@pytest.fixture
def client(monkeypatch: pytest.MonkeyPatch) -> TestClient:
    monkeypatch.setenv("LUCCA_MOCK_CLIENT_SECRET", TEST_SECRET)
    c = TestClient(create_app())
    token = c.post(
        TOKEN_PATH,
        data={
            "grant_type": "client_credentials",
            "client_id": CLIENT_ID,
            "client_secret": TEST_SECRET,
        },
    ).json()["access_token"]
    c.headers["Authorization"] = f"Bearer {token}"
    return c


def test_mock_serves_the_spec_api_version() -> None:
    assert spec()["components"]["headers"]["api-version"]["schema"]["const"] == API_VERSION


@pytest.mark.parametrize("resource", RESOURCES)
def test_served_routes_exist_in_spec(resource: str) -> None:
    assert "get" in spec()["paths"][f"/lucca-api/{resource}"]
    assert "get" in spec()["paths"][f"/lucca-api/{resource}/{{id}}"]


@pytest.mark.parametrize("resource", RESOURCES)
@pytest.mark.parametrize("params", [{}, {"limit": "2"}])
def test_lists_match_spec(client: TestClient, resource: str, params: dict[str, str]) -> None:
    r = client.get(f"/lucca-api/{resource}", params=params)
    assert r.status_code == 200
    assert_matches(f"/lucca-api/{resource}", "200", r.json())


@pytest.mark.parametrize(
    ("resource", "item_id"),
    [
        (resource, row["id"])
        for resource in RESOURCES
        for row in SEED[COLLECTIONS[resource].seed_key or resource]
    ],
)
def test_every_seed_item_matches_spec(client: TestClient, resource: str, item_id: str) -> None:
    r = client.get(f"/lucca-api/{resource}/{item_id}")
    assert r.status_code == 200
    assert_matches(f"/lucca-api/{resource}/{{id}}", "200", r.json())


@pytest.mark.parametrize("resource", RESOURCES)
def test_errors_match_spec(client: TestClient, resource: str) -> None:
    unauthorized = TestClient(create_app()).get(f"/lucca-api/{resource}")
    assert unauthorized.status_code == 401
    assert_matches(f"/lucca-api/{resource}", "401", unauthorized.json())

    bad = client.get(f"/lucca-api/{resource}", params={"limit": "5000"})
    assert bad.status_code == 400
    assert_matches(f"/lucca-api/{resource}", "400", bad.json())


def test_validator_rejects_a_broken_employee(client: TestClient) -> None:
    """Guard: the contract test really checks something."""
    body = client.get("/lucca-api/employees/1001").json()
    body["status"] = "retired"
    assert not validator("/lucca-api/employees/{id}", "200").is_valid(body)
