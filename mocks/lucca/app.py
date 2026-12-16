"""Lucca API mock, read only, built from mocks/specs/lucca/real_openapi_specs.json (2024-11-01).

Served: employees, employments, departments, job-positions (list + by id), OAuth token.
Fictitious data in seed.json, reset at each start.
"""

import base64
import json
import os
import re
import secrets
import time
from collections.abc import Callable
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import Annotated, Any
from urllib.parse import parse_qs, urlencode

from fastapi import FastAPI, Header, Request
from fastapi.responses import JSONResponse

API_VERSION = "2024-11-01"
PREFIX = "/lucca-api"
TOKEN_PATH = "/connect/token"
TOKEN_TTL_SECONDS = 3600
DEFAULT_LIMIT = 25
STATUSES = ("active", "upcoming", "deactivated")
CLIENT_ID = os.environ.get("LUCCA_MOCK_CLIENT_ID", "datalift-mock")
SEED: dict[str, list[dict[str, Any]]] = json.loads(
    (Path(__file__).parent / "seed.json").read_text()
)
if os.environ.get("DATALIFT_MOCK_DATA") == "v2":  # DL-49: dataset v2 instead of seed.json
    from synthetic_data.mock_data import dataset, lucca_seed

    SEED = lucca_seed(dataset(), SEED)

Row = dict[str, Any]


class ProblemError(Exception):
    """Error rendered as application/problem+json, like the real API."""

    def __init__(self, status: int, detail: str) -> None:
        self.status, self.detail = status, detail


def _ref(base: str, kind: str, collection: str, ident: str | None) -> dict[str, str] | None:
    if ident is None:
        return None
    return {"id": ident, "type": kind, "url": f"{base}{PREFIX}/{collection}/{ident}"}


def _href(base: str, path_and_query: str) -> dict[str, str]:
    return {"href": f"{base}{PREFIX}/{path_and_query}"}


def _employee(base: str, raw: Row) -> Row:
    emp_id = raw["id"]
    return {
        "id": emp_id,
        "type": "employee",
        "url": f"{base}{PREFIX}/employees/{emp_id}",
        "remoteId": raw["remoteId"],
        "portrait": None,
        "givenName": raw["givenName"],
        "familyName": raw["familyName"],
        "employeeNumber": raw["employeeNumber"],
        "status": raw["status"],
        "email": raw["email"],
        "birthDay": raw["birthDay"],
        "phoneNumber": raw["phoneNumber"],
        "applicableEmployment": _ref(
            base, "employment", "employments", raw["applicableEmploymentId"]
        ),
        "applicableJobPosition": _ref(
            base, "job-position", "job-positions", raw["applicableJobPositionId"]
        ),
        "createdAt": raw["createdAt"],
        "lastUpdatedAt": raw["lastUpdatedAt"],
        "links": {
            "employments": _href(base, f"employments?employee.id={emp_id}"),
            "jobPositions": _href(base, f"job-positions?employment.employee.id={emp_id}"),
            "personalRecord": _href(base, f"employee-personal-records?employee.id={emp_id}"),
        },
        "embedded": None,
    }


def _employment(base: str, raw: Row) -> Row:
    emp_id = raw["id"]
    return {
        "id": emp_id,
        "type": "employment",
        "url": f"{base}{PREFIX}/employments/{emp_id}",
        "remoteId": raw["remoteId"],
        "employee": _ref(base, "employee", "employees", raw["employeeId"]),
        "legalEntity": _ref(base, "legal-entity", "legal-entities", raw["legalEntityId"]),
        "status": raw["status"],
        "start": {"date": raw["startDate"]},
        "end": {"date": raw["endDate"]} if raw["endDate"] else None,
        "document": None,
        "template": _ref(base, "employment-template", "employment-templates", raw["templateId"]),
        "createdAt": raw["createdAt"],
        "lastUpdatedAt": raw["lastUpdatedAt"],
        "links": {"jobPositions": _href(base, f"job-positions?employment.id={emp_id}")},
        "embedded": None,
    }


def _department(base: str, raw: Row) -> Row:
    dep_id = raw["id"]
    return {
        "id": dep_id,
        "type": "department",
        "url": f"{base}{PREFIX}/departments/{dep_id}",
        "remoteId": raw["remoteId"],
        "isArchived": raw["isArchived"],
        "name": raw["name"],
        "parent": _ref(base, "department", "departments", raw["parentId"]),
        "level": raw["level"],
        "manager": _ref(base, "employee", "employees", raw["managerId"]),
        "sortOrder": raw["sortOrder"],
        "owningApplication": None,
        "links": {
            "activeEmployees": _href(
                base, f"employees?applicableJobPosition.department.id={dep_id}&status=active"
            )
        },
        "embedded": None,
    }


def _job_position(base: str, raw: Row) -> Row:
    pos_id = raw["id"]
    return {
        "id": pos_id,
        "type": "job-position",
        "url": f"{base}{PREFIX}/job-positions/{pos_id}",
        "remoteId": raw["remoteId"],
        "employment": _ref(base, "employment", "employments", raw["employmentId"]),
        "employee": _ref(base, "employee", "employees", raw["employeeId"]),
        "status": raw["status"],
        "startsOn": raw["startsOn"],
        "endsOn": raw["endsOn"],
        "businessEstablishment": _ref(
            base,
            "business-establishment",
            "business-establishments",
            raw["businessEstablishmentId"],
        ),
        "jobTitle": raw["jobTitle"],
        "jobQualification": None,
        "manager": _ref(base, "employee", "employees", raw["managerId"]),
        "occupationCategory": None,
        "workingTimeArrangement": None,
        "department": _ref(base, "department", "departments", raw["departmentId"]),
        "document": None,
        "notes": None,
        "updatedAttributes": [],
        "createdAt": raw["createdAt"],
        "lastUpdatedAt": raw["lastUpdatedAt"],
        "links": {},
        "embedded": None,
    }


def _csv(value: str) -> list[str]:
    return [v for v in value.split(",") if v]


def _in(seed_field: str) -> Callable[[Row, str], bool]:
    """Filter matching a comma-separated list of values ("null" matches a missing value)."""
    return lambda row, value: (row[seed_field] or "null") in _csv(value)


def _status(row: Row, value: str) -> bool:
    wanted = _csv(value)
    if any(s not in STATUSES for s in wanted):
        raise ProblemError(400, f"status must be one of {', '.join(STATUSES)}")
    return row["status"] in wanted


def _current_department(row: Row, value: str) -> bool:
    """Employees whose applicable job position belongs to one of the given departments."""
    position = next(
        (p for p in SEED["jobPositions"] if p["id"] == row["applicableJobPositionId"]), None
    )
    return position is not None and position["departmentId"] in _csv(value)


DATETIME_OFFSET = re.compile(
    r"^(?P<base>\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2})(?:\.(?P<frac>\d{1,7}))?"
    r"(?P<offset>Z|[+-]\d{2}:\d{2})$"
)


def _datetime(text: str) -> datetime:
    """Parse a date-time-offset as the spec writes it (seconds and offset required)."""
    match = DATETIME_OFFSET.match(text)
    if match is None:
        raise ValueError(text)
    frac = (match["frac"] or "")[:6]  # Python keeps microseconds, the API 100 ns
    offset = "+00:00" if match["offset"] == "Z" else match["offset"]
    return datetime.fromisoformat(f"{match['base']}{'.' + frac if frac else ''}{offset}")


def _updated_between(row: Row, value: str) -> bool:
    """`start--end` range on lastUpdatedAt, end excluded; `..` leaves a bound open."""
    start, sep, end = value.partition("--")
    try:
        if not sep or start == end == "..":
            raise ValueError(value)
        low = None if start == ".." else _datetime(start)
        high = None if end == ".." else _datetime(end)
    except ValueError as exc:
        raise ProblemError(
            400, "lastUpdatedAt must be a range start--end, each bound a date-time-offset or .."
        ) from exc
    updated = _datetime(row["lastUpdatedAt"])
    return (low is None or updated >= low) and (high is None or updated < high)


def _search(row: Row, value: str) -> bool:
    return value.casefold() in row["name"].casefold()


def _archived(row: Row, value: str) -> bool:
    if value not in ("true", "false"):
        raise ProblemError(400, "isArchived must be true or false")
    return row["isArchived"] is (value == "true")


@dataclass(frozen=True)
class Collection:
    """One served collection: how to render, filter, sort and page it."""

    kind: str
    render: Callable[[str, Row], Row]
    filters: dict[str, Callable[[Row, str], bool]]
    sorts: dict[str, str]  # query sort key -> seed field
    max_limit: int = 1000
    single_sort: bool = False  # departments: one sort key, "+" allowed
    seed_key: str | None = None  # key in seed.json when it differs from the URL segment


COLLECTIONS = {
    "employees": Collection(
        kind="employee",
        render=_employee,
        filters={
            "id": _in("id"),
            "email": _in("email"),
            "status": _status,
            "applicableJobPosition.department.id": _current_department,
            "lastUpdatedAt": _updated_between,
        },
        sorts={"id": "id", "familyName": "familyName", "createdAt": "createdAt"},
    ),
    "employments": Collection(
        kind="employment",
        render=_employment,
        filters={
            "id": _in("id"),
            "employee.id": _in("employeeId"),
            "legalEntity.id": _in("legalEntityId"),
            "status": _status,
        },
        sorts={"id": "id", "start.date": "startDate", "end.date": "endDate"},
    ),
    "departments": Collection(
        kind="department",
        render=_department,
        filters={"search": _search, "isArchived": _archived},
        sorts={"id": "id", "name": "name"},
        max_limit=100,
        single_sort=True,
    ),
    "job-positions": Collection(
        kind="job-position",
        render=_job_position,
        filters={
            "id": _in("id"),
            "employment.id": _in("employmentId"),
            "department.id": _in("departmentId"),
            "manager.id": _in("managerId"),
            "status": _status,
        },
        sorts={"id": "id", "startsOn": "startsOn", "endsOn": "endsOn"},
        seed_key="jobPositions",
    ),
}


def _sort_key(row: Row, seed_field: str) -> tuple[bool, Any]:
    value = row[seed_field]
    if seed_field == "id":
        value = int(value)
    return (value is None, value)  # nulls last


def _sort(rows: list[Row], value: str, coll: Collection) -> list[Row]:
    keys = [value] if coll.single_sort else _csv(value)
    if coll.single_sort and "," in value:
        raise ProblemError(400, "sort accepts a single value")
    for key in reversed(keys):
        name = key.lstrip("+-")
        if name not in coll.sorts:
            raise ProblemError(400, f"sort must be one of {', '.join(coll.sorts)}")
        rows = sorted(rows, key=lambda r: _sort_key(r, coll.sorts[name]), reverse=key[0] == "-")
    return rows


def _encode_cursor(offset: int) -> str:
    return base64.urlsafe_b64encode(f"offset:{offset}".encode()).decode()


def _decode_cursor(page: str | None) -> int:
    if page is None:
        return 0
    try:
        prefix, _, offset = base64.urlsafe_b64decode(page.encode()).decode().partition(":")
        if prefix != "offset" or int(offset) < 0:
            raise ValueError
        return int(offset)
    except ValueError as exc:
        raise ProblemError(400, "Invalid page cursor") from exc


def _limit(value: str | None, coll: Collection) -> int:
    try:
        limit = DEFAULT_LIMIT if value is None else int(value)
    except ValueError as exc:
        raise ProblemError(400, "limit must be an integer") from exc
    if not 0 <= limit <= coll.max_limit:
        raise ProblemError(400, f"limit must be between 0 and {coll.max_limit}")
    return limit


def create_app(*, client_secret: str | None = None) -> FastAPI:
    tokens: dict[str, float] = {}
    app = FastAPI(title="Lucca API mock (read only)")

    @app.exception_handler(ProblemError)
    async def problem(_: Request, exc: ProblemError) -> JSONResponse:
        return JSONResponse(
            {"type": "about:blank", "status": exc.status, "detail": exc.detail},
            status_code=exc.status,
            media_type="application/problem+json",
        )

    @app.middleware("http")
    async def api_version(request: Request, call_next: Any) -> Any:
        response = await call_next(request)
        response.headers["Api-Version"] = API_VERSION
        return response

    def authorize(authorization: str | None) -> None:
        scheme, _, value = (authorization or "").partition(" ")
        if scheme.lower() != "bearer" or tokens.get(value, 0) < time.time():
            raise ProblemError(401, "Missing or expired access token")

    def collection(name: str) -> Collection:
        if name not in COLLECTIONS:
            raise ProblemError(404, f"Unknown resource: {name}")
        return COLLECTIONS[name]

    @app.post(TOKEN_PATH)
    async def issue_token(request: Request) -> Any:
        form = {k: v[0] for k, v in parse_qs((await request.body()).decode()).items()}
        if form.get("grant_type") != "client_credentials":
            return JSONResponse({"error": "unsupported_grant_type"}, status_code=400)
        configured_secret = client_secret or os.environ.get("LUCCA_MOCK_CLIENT_SECRET")
        if not configured_secret:
            return JSONResponse({"error": "mock credentials are not configured"}, status_code=503)
        if (form.get("client_id"), form.get("client_secret")) != (CLIENT_ID, configured_secret):
            return JSONResponse({"error": "invalid_client"}, status_code=401)
        access_token = secrets.token_urlsafe(32)
        tokens[access_token] = time.time() + TOKEN_TTL_SECONDS
        return {
            "access_token": access_token,
            "token_type": "Bearer",
            "expires_in": TOKEN_TTL_SECONDS,
            "scope": " ".join(f"{name}.readonly" for name in COLLECTIONS),
        }

    @app.get(PREFIX + "/{name}")
    def list_items(
        name: str,
        request: Request,
        authorization: Annotated[str | None, Header()] = None,
    ) -> Row:
        authorize(authorization)
        coll = collection(name)
        query = request.query_params
        limit = _limit(query.get("limit"), coll)
        offset = _decode_cursor(query.get("page"))

        rows = SEED[coll.seed_key or name]
        for param, keep in coll.filters.items():
            if param in query:
                rows = [r for r in rows if keep(r, query[param])]
        rows = _sort(rows, query.get("sort", "id"), coll)

        base = str(request.base_url).rstrip("/")
        params = {k: v for k, v in query.items() if k != "page"}

        def link(target: int) -> dict[str, str]:
            return _href(base, f"{name}?{urlencode({**params, 'page': _encode_cursor(target)})}")

        end = offset + limit
        return {
            "type": name,
            "url": str(request.url),
            "totalCount": len(rows),
            "items": [coll.render(base, r) for r in rows[offset:end]],
            "links": {
                "prev": link(max(offset - limit, 0)) if offset > 0 else None,
                "next": link(end) if limit and end < len(rows) else None,
            },
            "embedded": None,
        }

    @app.get(PREFIX + "/{name}/{item_id}")
    def get_item(
        name: str,
        item_id: str,
        request: Request,
        authorization: Annotated[str | None, Header()] = None,
    ) -> Row:
        authorize(authorization)
        coll = collection(name)
        raw = next((r for r in SEED[coll.seed_key or name] if r["id"] == item_id), None)
        if raw is None:
            raise ProblemError(404, f"{coll.kind} {item_id} not found")
        return coll.render(str(request.base_url).rstrip("/"), raw)

    return app


app = create_app()
