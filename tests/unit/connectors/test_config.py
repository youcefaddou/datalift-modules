import pytest

from connectors.config import required_secret
from contracts.connector import AuthenticationError


def test_required_secret_reads_a_non_empty_environment_value(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("TEST_API_SECRET", "injected-test-value")
    assert required_secret("TEST_API_SECRET") == "injected-test-value"


@pytest.mark.parametrize("value", [None, ""])
def test_required_secret_rejects_missing_or_empty_values(
    monkeypatch: pytest.MonkeyPatch, value: str | None
) -> None:
    if value is None:
        monkeypatch.delenv("TEST_API_SECRET", raising=False)
    else:
        monkeypatch.setenv("TEST_API_SECRET", value)

    with pytest.raises(AuthenticationError, match="TEST_API_SECRET"):
        required_secret("TEST_API_SECRET")
