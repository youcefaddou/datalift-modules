import secrets

import pytest
from fastapi.testclient import TestClient

from mocks.lucca.app import API_VERSION, CLIENT_ID, TOKEN_PATH, create_app

TEST_SECRET = secrets.token_urlsafe(32)

BASE = "/lucca-api"
RESOURCES = ["employees", "employments", "departments", "job-positions"]
CREDENTIALS = {
    "grant_type": "client_credentials",
    "client_id": CLIENT_ID,
    "client_secret": TEST_SECRET,
}


@pytest.fixture(autouse=True)
def configured_secret(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("LUCCA_MOCK_CLIENT_SECRET", TEST_SECRET)


@pytest.fixture
def client() -> TestClient:
    c = TestClient(create_app())
    token = c.post(TOKEN_PATH, data=CREDENTIALS).json()["access_token"]
    c.headers["Authorization"] = f"Bearer {token}"
    return c


def ids(client: TestClient, resource: str, **params: str) -> list[str]:
    response = client.get(f"{BASE}/{resource}", params=params)
    assert response.status_code == 200, response.text
    return [item["id"] for item in response.json()["items"]]


# Token and authentication


def test_token_rejects_bad_secret_and_grant() -> None:
    c = TestClient(create_app())
    assert c.post(TOKEN_PATH, data={**CREDENTIALS, "client_secret": "x"}).status_code == 401
    assert c.post(TOKEN_PATH, data={**CREDENTIALS, "grant_type": "password"}).status_code == 400


def test_token_endpoint_requires_an_injected_secret(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("LUCCA_MOCK_CLIENT_SECRET", raising=False)
    response = TestClient(create_app()).post(TOKEN_PATH, data=CREDENTIALS)
    assert response.status_code == 503


@pytest.mark.parametrize("resource", RESOURCES)
def test_every_resource_requires_a_token(resource: str) -> None:
    c = TestClient(create_app())
    r = c.get(f"{BASE}/{resource}")
    assert r.status_code == 401
    assert r.headers["content-type"] == "application/problem+json"
    bad = c.get(f"{BASE}/{resource}", headers={"Authorization": "Bearer unknown"})
    assert bad.status_code == 401


def test_responses_carry_api_version(client: TestClient) -> None:
    assert client.get(f"{BASE}/employees").headers["Api-Version"] == API_VERSION


# Employees


def test_employees_default_order_and_references(client: TestClient) -> None:
    assert ids(client, "employees") == ["1001", "1002", "1003", "1004", "1005"]
    alice = client.get(f"{BASE}/employees/1001").json()
    assert (alice["employeeNumber"], alice["applicableEmployment"]["id"]) == ("EMP-0001", "2001")
    assert alice["applicableEmployment"]["url"].endswith("/lucca-api/employments/2001")


def test_employees_filters(client: TestClient) -> None:
    assert ids(client, "employees", status="upcoming,deactivated") == ["1004", "1005"]
    assert ids(client, "employees", id="1003,1001") == ["1001", "1003"]
    assert ids(client, "employees", email="bruno.exemple@exemple.invalid") == ["1002"]
    assert ids(client, "employees", email="null") == ["1005"]


def test_employees_filtered_by_last_update(client: TestClient) -> None:
    # Seed lastUpdatedAt: 1001 2026-10-01T08, 1002 2026-09-15, 1003 2026-10-20,
    # 1004 2026-11-02, 1005 2026-06-30.
    def updated(value: str) -> list[str]:
        return ids(client, "employees", lastUpdatedAt=value)

    assert updated("2026-10-01T00:00:00Z--..") == ["1001", "1003", "1004"]
    assert updated("..--2026-09-15T08:00:00Z") == ["1005"]  # end excluded
    assert updated("2026-09-15T08:00:00Z--2026-10-20T08:00:00Z") == ["1001", "1002"]
    assert updated("2026-10-01T09:00:00+01:00--..") == ["1001", "1003", "1004"]
    assert updated("2026-10-01T08:00:00.000001Z--..") == ["1003", "1004"]
    assert updated("2027-01-01T00:00:00Z--..") == []


def test_employees_sort(client: TestClient) -> None:
    assert ids(client, "employees", sort="-id") == ["1005", "1004", "1003", "1002", "1001"]
    assert ids(client, "employees", sort="familyName,-id") == [
        "1005",
        "1002",
        "1004",
        "1001",
        "1003",
    ]


# Employments


def test_employments_filters(client: TestClient) -> None:
    assert ids(client, "employments", **{"employee.id": "1001"}) == ["2000", "2001"]
    assert ids(client, "employments", status="deactivated") == ["2000", "2005"]
    assert ids(client, "employments", **{"legalEntity.id": "99"}) == []
    assert len(ids(client, "employments", **{"legalEntity.id": "10"})) == 6


def test_employments_sort_puts_open_ended_last(client: TestClient) -> None:
    assert ids(client, "employments", sort="end.date")[:2] == ["2000", "2005"]
    assert ids(client, "employments", sort="-start.date")[0] == "2004"


def test_employment_end_is_null_or_date(client: TestClient) -> None:
    assert client.get(f"{BASE}/employments/2001").json()["end"] is None
    assert client.get(f"{BASE}/employments/2000").json()["end"] == {"date": "2024-12-31"}


# Departments


def test_departments_filters_and_sort(client: TestClient) -> None:
    assert ids(client, "departments", isArchived="true") == ["303"]
    assert ids(client, "departments", search="SUPP") == ["302"]
    assert ids(client, "departments", isArchived="false", sort="-name") == ["302", "301", "300"]
    assert ids(client, "departments", sort="+name")[0] == "303"


def test_department_hierarchy(client: TestClient) -> None:
    root = client.get(f"{BASE}/departments/300").json()
    child = client.get(f"{BASE}/departments/301").json()
    assert (root["parent"], root["level"]) == (None, 1)
    assert (child["parent"]["id"], child["level"], child["manager"]["id"]) == ("300", 2, "1002")


# Job positions


def test_job_positions_filters(client: TestClient) -> None:
    assert ids(client, "job-positions", **{"department.id": "302"}) == ["3000", "3003", "3005"]
    assert ids(client, "job-positions", **{"employment.id": "2000,2001"}) == ["3000", "3001"]
    assert ids(client, "job-positions", **{"manager.id": "1001"}) == ["3002", "3003"]
    assert ids(client, "job-positions", **{"manager.id": "null"}) == ["3000", "3001"]
    assert ids(client, "job-positions", status="upcoming") == ["3004"]


def test_job_positions_sort(client: TestClient) -> None:
    assert ids(client, "job-positions", sort="-startsOn")[0] == "3004"
    assert ids(client, "job-positions", sort="endsOn")[:2] == ["3000", "3005"]


def test_job_position_references(client: TestClient) -> None:
    pos = client.get(f"{BASE}/job-positions/3002").json()
    assert pos["jobTitle"] == "Responsable infogérance"
    assert (pos["employment"]["id"], pos["employee"]["id"]) == ("2002", "1002")
    assert (pos["department"]["id"], pos["manager"]["id"]) == ("301", "1001")
    assert pos["department"]["url"].endswith("/lucca-api/departments/301")


def test_every_employee_points_to_an_existing_position_of_their_own(client: TestClient) -> None:
    for employee in client.get(f"{BASE}/employees").json()["items"]:
        ref = employee["applicableJobPosition"]
        position = client.get(f"{BASE}/job-positions/{ref['id']}").json()
        assert position["employee"]["id"] == employee["id"]
        assert position["employment"]["id"] == employee["applicableEmployment"]["id"]


def test_employees_filtered_by_current_department(client: TestClient) -> None:
    dep = "applicableJobPosition.department.id"
    assert ids(client, "employees", **{dep: "301"}) == ["1002", "1004"]
    assert ids(client, "employees", **{dep: "301"}, status="active") == ["1002"]
    # Alice's former position was in Support (302): only her current one counts.
    assert ids(client, "employees", **{dep: "302"}) == ["1003", "1005"]
    assert ids(client, "employees", **{dep: "300,301"}) == ["1001", "1002", "1004"]


# Pagination


@pytest.mark.parametrize("resource", RESOURCES)
def test_cursor_pagination_walks_every_item_once(client: TestClient, resource: str) -> None:
    expected = ids(client, resource)
    seen, url = [], f"{BASE}/{resource}?limit=2"
    while url:
        body = client.get(url).json()
        assert body["totalCount"] == len(expected)
        seen += [item["id"] for item in body["items"]]
        nxt = body["links"]["next"]
        url = nxt["href"].removeprefix("http://testserver") if nxt else None
    assert seen == expected


def test_prev_link_on_second_page(client: TestClient) -> None:
    first = client.get(f"{BASE}/employees", params={"limit": 2}).json()
    second = client.get(first["links"]["next"]["href"]).json()
    assert [e["id"] for e in second["items"]] == ["1003", "1004"]
    back = client.get(second["links"]["prev"]["href"]).json()
    assert [e["id"] for e in back["items"]] == ["1001", "1002"]


# Errors


@pytest.mark.parametrize(
    ("resource", "params"),
    [
        ("employees", {"page": "not-a-cursor"}),
        ("employees", {"status": "retired"}),
        ("employees", {"sort": "email"}),
        ("employees", {"limit": "1001"}),
        ("employees", {"limit": "abc"}),
        ("employees", {"lastUpdatedAt": "2026-10-01T00:00:00Z"}),
        ("employees", {"lastUpdatedAt": "2026-10-01--.."}),
        ("employees", {"lastUpdatedAt": "2026-10-01T00:00Z--.."}),
        ("employees", {"lastUpdatedAt": "..--.."}),
        ("employments", {"sort": "employee.id"}),
        ("departments", {"limit": "101"}),
        ("departments", {"isArchived": "yes"}),
        ("departments", {"sort": "id,name"}),
        ("job-positions", {"sort": "jobTitle"}),
        ("job-positions", {"status": "retired"}),
    ],
)
def test_invalid_parameters_return_400(
    client: TestClient, resource: str, params: dict[str, str]
) -> None:
    r = client.get(f"{BASE}/{resource}", params=params)
    assert r.status_code == 400
    assert r.json()["status"] == 400


@pytest.mark.parametrize("path", [*(f"{r}/9999" for r in RESOURCES), "foo"])
def test_unknown_items_return_404(client: TestClient, path: str) -> None:
    assert client.get(f"{BASE}/{path}").status_code == 404
