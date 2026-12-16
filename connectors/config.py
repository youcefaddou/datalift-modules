"""Helpers for loading connector secrets from injected environment configuration."""

import os

from contracts.connector import AuthenticationError


def required_secret(name: str) -> str:
    """Return a non-empty environment secret without exposing its value in errors."""
    value = os.environ.get(name)
    if not value:
        raise AuthenticationError(f"missing environment variable {name}")
    return value
