"""Lucca connector (DL-51): reads employees, flow 2 source (Lucca is the master of employees).

Lucca API 2024-11-01 (mocks/specs/lucca/real_openapi_specs.json): OAuth client credentials,
`Api-Version` header on every call, cursor pagination through `links.next.href`.

One raw record = one `employee` as Lucca returns it. Creations, updates and departures are
not told apart here (the connector knows nothing about the common model): each record carries
`createdAt`, `lastUpdatedAt` and `status` (`deactivated` = the employee has left).
"""

from __future__ import annotations

import os
import time
from collections.abc import Sequence
from datetime import UTC, datetime
from typing import Any
from urllib.parse import parse_qs, urlparse

import httpx

from connectors.config import required_secret
from contracts.connector import (
    AuthenticationError,
    Connector,
    ConnectorError,
    HealthStatus,
    Page,
    RateLimitError,
    Record,
    SourceUnavailableError,
    UnknownObjectTypeError,
    WriteResult,
)

EMPLOYEE = "employee"
API_VERSION = "2024-11-01"
EMPLOYEES_PATH = "/lucca-api/employees"
TOKEN_PATH = "/connect/token"
MAX_PAGE_SIZE = 1000
TOKEN_MARGIN_SECONDS = 30  # Renew the token a little before it expires.

_REFERENCE = {
    "type": "object",
    "properties": {"id": {"type": "string"}, "type": {"type": "string"}, "url": {"type": "string"}},
}
EMPLOYEE_SCHEMA: dict[str, Any] = {
    "type": "object",
    "description": "Lucca employee, as GET /lucca-api/employees returns it (spec 2024-11-01).",
    "properties": {
        "id": {"type": "string"},
        "type": {"type": "string", "const": "employee"},
        "url": {"type": "string", "format": "uri"},
        "remoteId": {"type": ["string", "null"]},
        "givenName": {"type": "string"},
        "familyName": {"type": "string"},
        "employeeNumber": {"type": ["string", "null"], "description": "IFS EmpNo (matricule)"},
        "status": {
            "type": "string",
            "enum": ["active", "upcoming", "deactivated"],
            "description": "deactivated = the employee has left",
        },
        "email": {"type": ["string", "null"]},
        "birthDay": {"type": ["object", "null"]},
        "phoneNumber": {"type": ["string", "null"]},
        "applicableEmployment": _REFERENCE,
        "applicableJobPosition": _REFERENCE,
        "createdAt": {"type": "string", "format": "date-time"},
        "lastUpdatedAt": {"type": "string", "format": "date-time"},
    },
    "required": ["id", "givenName", "familyName", "status"],
    "additionalProperties": True,
}


class LuccaConnector(Connector):
    source_system = "lucca"

    def __init__(
        self,
        base_url: str,
        client_id: str,
        client_secret: str,
        *,
        token_url: str | None = None,
        last_execution: datetime | None = None,
        client: httpx.Client | None = None,
        timeout: float = 30.0,
    ) -> None:
        """`token_url`: defaults to `<base_url>/connect/token` (the real Lucca uses
        https://accounts.world.luccasoftware.com/connect/token).
        `last_execution`: read only employees updated since then (incremental read)."""
        self._credentials = {"client_id": client_id, "client_secret": client_secret}
        self._token_url = token_url or TOKEN_PATH
        self.last_execution = last_execution
        self._client = client or httpx.Client(
            base_url=base_url, timeout=timeout, transport=httpx.HTTPTransport(retries=2)
        )
        self._token: str | None = None
        self._token_expires_at = 0.0

    @classmethod
    def from_env(cls, **kwargs: Any) -> LuccaConnector:
        """LUCCA_BASE_URL, LUCCA_CLIENT_ID, LUCCA_CLIENT_SECRET, LUCCA_TOKEN_URL (optional)."""
        try:
            url = os.environ["LUCCA_BASE_URL"]
            client_id = os.environ["LUCCA_CLIENT_ID"]
            secret = required_secret("LUCCA_CLIENT_SECRET")
        except KeyError as missing:
            raise AuthenticationError(f"missing environment variable {missing}") from None
        kwargs.setdefault("token_url", os.environ.get("LUCCA_TOKEN_URL") or None)
        return cls(url, client_id, secret, **kwargs)

    # --- Connector interface ------------------------------------------------------------

    def read_page(self, object_type: str, cursor: str | None = None, page_size: int = 100) -> Page:
        """`cursor` is Lucca's opaque `page` value, taken from `links.next.href`."""
        self._check(object_type)
        params: dict[str, Any] = {"limit": max(1, min(page_size, MAX_PAGE_SIZE)), "sort": "id"}
        if cursor is not None:
            params["page"] = cursor
        if self.last_execution:
            params["lastUpdatedAt"] = f"{_lucca_datetime(self.last_execution)}--.."
        body = self._get(EMPLOYEES_PATH, params)
        return Page(body.get("items", []), _next_cursor(body))

    def write(self, object_type: str, records: Sequence[Record]) -> WriteResult:
        self._check(object_type)
        reason = "Lucca is a read-only source of flow 2"
        return WriteResult(rejected={str(r.get("id")): reason for r in records})

    def describe_schema(self, object_type: str) -> dict[str, Any]:
        self._check(object_type)
        return EMPLOYEE_SCHEMA

    def health_check(self) -> HealthStatus:
        try:
            body = self._get(EMPLOYEES_PATH, {"limit": 0})
            return HealthStatus(True, f"{body.get('totalCount')} employees")
        except ConnectorError as error:
            return HealthStatus(False, f"{type(error).__name__}: {error}")

    # --- HTTP ---------------------------------------------------------------------------

    def _check(self, object_type: str) -> None:
        if object_type != EMPLOYEE:
            raise UnknownObjectTypeError(object_type)

    def _authenticate(self) -> None:
        form = {"grant_type": "client_credentials", **self._credentials}
        response = self._send("POST", self._token_url, data=form)
        if response.status_code in (400, 401):
            raise AuthenticationError(f"Lucca token refused: {response.text}")
        _raise_for_status(response)
        body = response.json()
        self._token = body["access_token"]
        self._token_expires_at = time.time() + body["expires_in"] - TOKEN_MARGIN_SECONDS

    def _get(self, path: str, params: dict[str, Any]) -> dict[str, Any]:
        """GET with a valid token; a 401 renews the token once."""
        response = self._authorized_get(path, params)
        if response.status_code == 401:
            self._token = None
            response = self._authorized_get(path, params)
        _raise_for_status(response)
        return response.json()

    def _authorized_get(self, path: str, params: dict[str, Any]) -> httpx.Response:
        if self._token is None or time.time() >= self._token_expires_at:
            self._authenticate()
        headers = {"Authorization": f"Bearer {self._token}", "Api-Version": API_VERSION}
        return self._send("GET", path, params=params, headers=headers)

    def _send(self, method: str, url: str, **kwargs: Any) -> httpx.Response:
        try:
            return self._client.request(method, url, **kwargs)
        except httpx.TransportError as error:
            raise SourceUnavailableError(f"Lucca unreachable: {error}") from error


def _lucca_datetime(moment: datetime) -> str:
    """UTC bound with seconds and offset, as the lastUpdatedAt filter requires."""
    if moment.tzinfo is None:
        moment = moment.replace(tzinfo=UTC)
    return moment.astimezone(UTC).strftime("%Y-%m-%dT%H:%M:%SZ")


def _next_cursor(body: dict[str, Any]) -> str | None:
    """The `page` value of `links.next.href`, or None on the last page."""
    next_link = (body.get("links") or {}).get("next")
    if not next_link:
        return None
    pages = parse_qs(urlparse(next_link["href"]).query).get("page")
    if not pages:
        raise ConnectorError(f"Lucca next link without page cursor: {next_link['href']}")
    return pages[0]


def _raise_for_status(response: httpx.Response) -> None:
    status = response.status_code
    if status < 400:
        return
    try:
        message = response.json().get("detail") or response.text
    except ValueError:
        message = response.text
    detail = f"Lucca {status}: {message}"
    if status in (401, 403):
        raise AuthenticationError(detail)
    if status == 429:
        raise RateLimitError(detail)
    if status >= 500:
        raise SourceUnavailableError(detail)
    raise ConnectorError(detail)
