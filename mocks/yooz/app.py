"""Yooz Rising Public API mock (read side of flow 1: validated supplier invoices).

What is verified vs reconstructed: mocks/specs/yooz/SOURCE.md.
"""

import copy
import json
import os
import secrets
import time
from datetime import UTC, datetime
from pathlib import Path
from typing import Annotated, Any
from urllib.parse import parse_qs

from fastapi import FastAPI, Header
from fastapi.responses import JSONResponse
from starlette.requests import Request

PREFIX = "/yooz/v2/api"
TOKEN_PATH = "/auth/realms/yooz/protocol/openid-connect/token"
TOKEN_TTL_SECONDS = 300
MAX_PAGE_SIZE = 1000  # Spec: "Pages are limited to 1000 elements", also the default.
CLIENT_ID = "yooz-public-api"  # Public Keycloak client named in the Postman collection.
# Mock username and application id are identifiers; the password is injected at runtime.
USERNAME = os.environ.get("YOOZ_MOCK_USERNAME", "datalift-mock")
APPLICATION_ID = os.environ.get("YOOZ_MOCK_APPLICATION_ID", "datalift-mock-application")

SEED: dict[str, Any] = json.loads((Path(__file__).parent / "seed.json").read_text())


class YoozError(Exception):
    """Error body of the Yooz API: {code, message, technicalDetails}."""

    def __init__(self, status: int, code: str, message: str) -> None:
        self.status, self.code, self.message = status, code, message


class KeycloakError(Exception):
    """OAuth2 error body of Keycloak: {error, error_description}, at the top level."""

    def __init__(self, status: int, error: str, description: str) -> None:
        self.status, self.error, self.description = status, error, description


def parse_utc(value: str) -> datetime:
    """ISO 8601 date-time; without an offset it is read as UTC."""
    parsed = datetime.fromisoformat(value)
    return parsed if parsed.tzinfo else parsed.replace(tzinfo=UTC)


def create_app(*, password: str | None = None) -> FastAPI:
    store = copy.deepcopy(SEED)
    tokens: dict[str, float] = {}
    app = FastAPI(title="Yooz Rising Public API mock (reconstructed)")

    @app.exception_handler(YoozError)
    def yooz_error(_: Request, exc: YoozError) -> JSONResponse:
        body = {"code": exc.code, "message": exc.message, "technicalDetails": {}}
        return JSONResponse(status_code=exc.status, content=body)

    @app.exception_handler(KeycloakError)
    def keycloak_error(_: Request, exc: KeycloakError) -> JSONResponse:
        body = {"error": exc.error, "error_description": exc.description}
        return JSONResponse(status_code=exc.status, content=body)

    def context(authorization: str | None, application_id: str | None) -> None:
        """Bearer token first (401), then the applicationId user context (409, as in the spec)."""
        scheme, _, value = (authorization or "").partition(" ")
        if scheme.lower() != "bearer" or tokens.get(value, 0) < time.time():
            raise YoozError(401, "UNAUTHORIZED", "Missing or expired access token")
        if application_id != APPLICATION_ID:
            raise YoozError(409, "USER_CONTEXT", "applicationId missing or unknown")

    @app.post(TOKEN_PATH)
    async def issue_token(request: Request) -> dict[str, Any]:
        form = {k: v[0] for k, v in parse_qs((await request.body()).decode()).items()}
        if form.get("grant_type") != "password":
            raise KeycloakError(400, "unsupported_grant_type", "Unsupported grant type")
        if form.get("client_id") != CLIENT_ID:
            raise KeycloakError(401, "invalid_client", "Invalid client credentials")
        configured_password = password or os.environ.get("YOOZ_MOCK_PASSWORD")
        if not configured_password:
            raise KeycloakError(503, "server_error", "Mock credentials are not configured")
        if (form.get("username"), form.get("password")) != (USERNAME, configured_password):
            raise KeycloakError(401, "invalid_grant", "Invalid user credentials")
        access_token = secrets.token_urlsafe(32)
        tokens[access_token] = time.time() + TOKEN_TTL_SECONDS
        return {
            "access_token": access_token,
            "expires_in": TOKEN_TTL_SECONDS,
            "refresh_expires_in": 0,
            "refresh_token": "",
            "token_type": "Bearer",
            "id_token": "",
            "not-before-policy": 0,
            "session_state": secrets.token_hex(8),
            "scope": "openid",
        }

    @app.get(PREFIX + "/dataReports")
    def list_data_reports(
        authorization: Annotated[str | None, Header()] = None,
        application_id: Annotated[str | None, Header(alias="applicationId")] = None,
    ) -> list[dict[str, Any]]:
        context(authorization, application_id)
        return store["dataReports"]

    @app.get(PREFIX + "/dataReports/data/{data_report_id}")
    def data_report_rows(
        data_report_id: str,
        pageOffset: int = 0,
        pageSize: int = MAX_PAGE_SIZE,
        lastExecutionDatetime: str | None = None,
        language: str | None = None,  # Accepted for compatibility, data is in French only.
        authorization: Annotated[str | None, Header()] = None,
        application_id: Annotated[str | None, Header(alias="applicationId")] = None,
    ) -> list[dict[str, Any]]:
        context(authorization, application_id)
        if data_report_id not in store["data"]:
            raise YoozError(404, "DATA_REPORT_NOT_FOUND", "No or wrong data report ID")
        if pageOffset < 0:
            raise YoozError(500, "NEGATIVE_PAGE_OFFSET", "Negative page offset")
        if not 1 <= pageSize <= MAX_PAGE_SIZE:
            raise YoozError(404, "INVALID_PAGINATION", "You must specify a valid pagination")
        rows = store["data"][data_report_id]
        if lastExecutionDatetime:
            try:
                since = parse_utc(lastExecutionDatetime)
            except ValueError:
                raise YoozError(
                    400, "INVALID_DATETIME", "lastExecutionDatetime is not ISO 8601"
                ) from None
            rows = [r for r in rows if parse_utc(r["creationDate"]) > since]
        page = rows[pageOffset * pageSize : (pageOffset + 1) * pageSize]
        if not page and pageOffset > 0:
            raise YoozError(404, "PAGE_NOT_FOUND", "You must specify an existing pagination")
        return page

    return app


app = create_app()
