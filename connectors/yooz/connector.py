"""Yooz connector (DL-50): reads validated supplier invoices, flow 1 source.

Spec: mocks/specs/yooz/ (official Yooz Rising Public API collection). Invoices are read from a
data report (`dataReports/data/{id}`), one row per invoice. Each row carries its purchase order
number in `YZ_ORDER_NUMBER_YZ_INVOICE`; the order itself is read from IFS (Yooz cannot export
purchase orders, option A of DL-46). Yooz is a source only in M1: `write` rejects everything.
"""

from __future__ import annotations

import os
import time
from collections.abc import Sequence
from datetime import datetime
from typing import Any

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

API = "/yooz/v2/api"
TOKEN_PATH = "/auth/realms/yooz/protocol/openid-connect/token"
CLIENT_ID = "yooz-public-api"
SUPPLIER_INVOICE = "supplier_invoice"
REPORT_NAME = "DataLift - Factures fournisseurs validées"
MAX_PAGE_SIZE = 1000  # Spec: "Pages are limited to 1000 elements".
TOKEN_MARGIN_SECONDS = 30  # Renew the token a little before it expires.

INVOICE_SCHEMA: dict[str, Any] = {
    "type": "object",
    "description": "One row of the validated invoices data report (raw Yooz fields).",
    "properties": {
        "yoozNumber": {"type": "integer"},
        "creationDate": {"type": "string", "format": "date-time"},
        "orgUnitCode": {"type": "string"},
        "thirdPartyCode": {"type": "string"},
        "thirdPartyName": {"type": "string"},
        "currency": {"type": "string"},
        "amount": {"type": "number"},
        "taxAmount": {"type": "number"},
        "totalAmount": {"type": "number"},
        "YZ_INVOICE_NUMBER_YZ_INVOICE": {"type": "string"},
        "YZ_INVOICE_DATE_YZ_INVOICE": {"type": "string", "format": "date"},
        "YZ_DUE_DATE_YZ_INVOICE": {"type": "string", "format": "date"},
        "YZ_ORDER_NUMBER_YZ_INVOICE": {"type": ["string", "null"]},
        "YZ_INVOICE_LINE": {"type": "array", "items": {"type": "object"}},
    },
    # Every field the silver conversion reads (DL-60): a missing one breaks the contract test.
    "required": [
        "yoozNumber",
        "creationDate",
        "thirdPartyCode",
        "currency",
        "amount",
        "taxAmount",
        "totalAmount",
        "YZ_INVOICE_NUMBER_YZ_INVOICE",
        "YZ_INVOICE_DATE_YZ_INVOICE",
        "YZ_DUE_DATE_YZ_INVOICE",
        "YZ_ORDER_NUMBER_YZ_INVOICE",
    ],
    "additionalProperties": True,
}


class YoozConnector(Connector):
    source_system = "yooz"

    def __init__(
        self,
        base_url: str,
        username: str,
        password: str,
        application_id: str,
        *,
        report_id: str | None = None,
        last_execution: datetime | None = None,
        client: httpx.Client | None = None,
        timeout: float = 10.0,
    ) -> None:
        """`last_execution`: read only invoices created after it (incremental read)."""
        self._credentials = {"username": username, "password": password}
        self._application_id = application_id
        self._report_id = report_id
        self.last_execution = last_execution
        self._client = client or httpx.Client(
            base_url=base_url, timeout=timeout, transport=httpx.HTTPTransport(retries=2)
        )
        self._token: str | None = None
        self._token_expires_at = 0.0

    @classmethod
    def from_env(cls, **kwargs: Any) -> YoozConnector:
        """YOOZ_BASE_URL, YOOZ_USERNAME, YOOZ_PASSWORD, YOOZ_APPLICATION_ID (from .env)."""
        try:
            return cls(
                os.environ["YOOZ_BASE_URL"],
                os.environ["YOOZ_USERNAME"],
                required_secret("YOOZ_PASSWORD"),
                os.environ["YOOZ_APPLICATION_ID"],
                **kwargs,
            )
        except KeyError as missing:
            raise AuthenticationError(f"missing environment variable {missing}") from None

    # --- Connector interface ------------------------------------------------------------

    def read_page(self, object_type: str, cursor: str | None = None, page_size: int = 100) -> Page:
        """`cursor` is the Yooz page number (`pageOffset`), as a string."""
        self._check(object_type)
        page_size = max(1, min(page_size, MAX_PAGE_SIZE))
        offset = int(cursor or 0)
        params: dict[str, Any] = {"pageOffset": offset, "pageSize": page_size}
        if self.last_execution:
            params["lastExecutionDatetime"] = self.last_execution.isoformat()
        response = self._get(f"{API}/dataReports/data/{self._report()}", params=params)
        if response.status_code == 404 and offset > 0:
            return Page([])  # The previous page was exactly full: no more data.
        self._raise_for_status(response)
        records = response.json()
        next_cursor = str(offset + 1) if len(records) == page_size else None
        return Page(records, next_cursor)

    def write(self, object_type: str, records: Sequence[Record]) -> WriteResult:
        self._check(object_type)
        reason = "Yooz is a read-only source in M1"
        return WriteResult(rejected={str(r.get("yoozNumber")): reason for r in records})

    def describe_schema(self, object_type: str) -> dict[str, Any]:
        self._check(object_type)
        return INVOICE_SCHEMA

    def health_check(self) -> HealthStatus:
        try:
            return HealthStatus(True, f"report {self._report()}")
        except ConnectorError as error:
            return HealthStatus(False, f"{type(error).__name__}: {error}")

    # --- HTTP ---------------------------------------------------------------------------

    def _check(self, object_type: str) -> None:
        if object_type != SUPPLIER_INVOICE:
            raise UnknownObjectTypeError(object_type)

    def _report(self) -> str:
        """Id of the validated invoices report, found by name once."""
        if self._report_id is None:
            response = self._get(f"{API}/dataReports")
            self._raise_for_status(response)
            ids = [r["reportId"] for r in response.json() if r.get("name") == REPORT_NAME]
            if not ids:
                raise ConnectorError(f"data report {REPORT_NAME!r} not found in Yooz")
            self._report_id = ids[0]
        return self._report_id

    def _authenticate(self) -> None:
        form = {"grant_type": "password", "client_id": CLIENT_ID, **self._credentials}
        response = self._send("POST", TOKEN_PATH, data=form)
        if response.status_code in (400, 401):
            raise AuthenticationError(f"Yooz token refused: {response.text}")
        self._raise_for_status(response)
        body = response.json()
        self._token = body["access_token"]
        self._token_expires_at = time.time() + body["expires_in"] - TOKEN_MARGIN_SECONDS

    def _get(self, path: str, params: dict[str, Any] | None = None) -> httpx.Response:
        """GET with a valid token; a 401 renews the token once."""
        response = self._authorized_get(path, params)
        if response.status_code == 401:
            self._token = None
            response = self._authorized_get(path, params)
        return response

    def _authorized_get(self, path: str, params: dict[str, Any] | None) -> httpx.Response:
        if self._token is None or time.time() >= self._token_expires_at:
            self._authenticate()
        headers = {"Authorization": f"Bearer {self._token}", "applicationId": self._application_id}
        return self._send("GET", path, params=params, headers=headers)

    def _send(self, method: str, path: str, **kwargs: Any) -> httpx.Response:
        try:
            return self._client.request(method, path, **kwargs)
        except httpx.TransportError as error:
            raise SourceUnavailableError(f"Yooz unreachable: {error}") from error

    @staticmethod
    def _raise_for_status(response: httpx.Response) -> None:
        status = response.status_code
        if status < 400:
            return
        try:
            body = response.json()
            message = body.get("message") or body.get("error") or response.text
        except ValueError:
            message = response.text
        detail = f"Yooz {status}: {message}"
        if status in (401, 409):  # 409: user context (applicationId) cannot be created.
            raise AuthenticationError(detail)
        if status == 429:
            raise RateLimitError(detail)
        if status >= 500:
            raise SourceUnavailableError(detail)
        raise ConnectorError(detail)
