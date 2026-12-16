"""Helpers for loading connector credentials from injected environment configuration."""

import os
from dataclasses import dataclass


def required_secret(name: str) -> str:
    """Return a configured secret, raising a useful error when it is absent."""
    value = os.environ.get(name)
    if not value:
        raise ValueError(f"Required secret {name} is not configured")
    return value


@dataclass(frozen=True)
class ApiCredentials:
    """Credentials for an API connector, sourced from environment or an injected vault."""

    api_key: str

    @classmethod
    def from_environment(cls, variable: str) -> "ApiCredentials":
        return cls(api_key=required_secret(variable))


def yooz_credentials() -> ApiCredentials:
    return ApiCredentials.from_environment("YOOZ_API_KEY")


def lucca_credentials() -> ApiCredentials:
    return ApiCredentials.from_environment("LUCCA_API_KEY")


def progessi_credentials() -> ApiCredentials:
    return ApiCredentials.from_environment("PROGESSI_API_KEY")
