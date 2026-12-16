import pytest

from connectors.config import lucca_credentials, progessi_credentials, yooz_credentials


@pytest.mark.parametrize(
    ("variable", "loader"),
    [
        ("YOOZ_API_KEY", yooz_credentials),
        ("LUCCA_API_KEY", lucca_credentials),
        ("PROGESSI_API_KEY", progessi_credentials),
    ],
)
def test_connector_credentials_are_loaded_from_environment(
    monkeypatch: pytest.MonkeyPatch, variable: str, loader
) -> None:
    monkeypatch.setenv(variable, "injected-test-value")
    assert loader().api_key == "injected-test-value"


def test_missing_connector_credential_fails_without_exposing_a_value(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.delenv("YOOZ_API_KEY", raising=False)
    with pytest.raises(ValueError, match="YOOZ_API_KEY"):
        yooz_credentials()
