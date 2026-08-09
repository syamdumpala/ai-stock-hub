import pytest
from pydantic import SecretStr
from stockhub.core.config import Settings


def settings(**overrides: object) -> Settings:
    defaults: dict[str, object] = {
        "environment": "development",
        "jwt_secret": "test-secret-that-is-at-least-thirty-two-bytes",
    }
    defaults.update(overrides)
    return Settings(_env_file=None, **defaults)


@pytest.mark.parametrize("api_key", [None, SecretStr("  ")])
def test_explicit_openai_provider_requires_api_key(api_key: SecretStr | None) -> None:
    configured = settings(ai_provider="openai", openai_api_key=api_key)

    with pytest.raises(ValueError, match="OPENAI_API_KEY"):
        configured.validate_production()


def test_explicit_openai_provider_accepts_api_key() -> None:
    configured = settings(
        ai_provider="openai",
        openai_api_key=SecretStr("test-openai-key"),
    )

    configured.validate_production()


@pytest.mark.parametrize(
    ("username", "password"),
    [
        ("mailer@example.com", None),
        (None, SecretStr("smtp-app-password")),
    ],
)
def test_smtp_credentials_must_be_configured_as_a_pair(
    username: str | None,
    password: SecretStr | None,
) -> None:
    configured = settings(smtp_username=username, smtp_password=password)

    with pytest.raises(ValueError, match="configured together"):
        configured.validate_production()
