import argparse
import asyncio
import smtplib
import ssl
from dataclasses import dataclass

import httpx
from stockhub.core.config import Settings, get_settings


@dataclass(frozen=True)
class Check:
    name: str
    status: str
    detail: str
    passed: bool


def _secret_present(value: object | None) -> bool:
    if value is None:
        return False
    get_secret_value = getattr(value, "get_secret_value", None)
    return bool(get_secret_value() if callable(get_secret_value) else value)


async def check_openai(settings: Settings) -> Check:
    if not _secret_present(settings.openai_api_key):
        return Check("OPENAI", "NOT_CONFIGURED", "STOCKHUB_OPENAI_API_KEY is missing", False)
    api_key = settings.openai_api_key
    if api_key is None:
        return Check("OPENAI", "NOT_CONFIGURED", "STOCKHUB_OPENAI_API_KEY is missing", False)
    headers = {"Authorization": f"Bearer {api_key.get_secret_value()}"}
    url = f"https://api.openai.com/v1/models/{settings.openai_model}"
    try:
        async with httpx.AsyncClient(timeout=settings.openai_timeout_seconds) as client:
            response = await client.get(url, headers=headers)
            response.raise_for_status()
    except httpx.HTTPError as exc:
        return Check("OPENAI", "FAILED", type(exc).__name__, False)
    return Check("OPENAI", "PASS", f"model={settings.openai_model}", True)


def _check_smtp_sync(settings: Settings) -> None:
    if not settings.smtp_host:
        raise RuntimeError("SMTP host is missing")
    with smtplib.SMTP(
        settings.smtp_host,
        settings.smtp_port,
        timeout=settings.smtp_timeout_seconds,
    ) as client:
        client.ehlo()
        if settings.smtp_use_tls:
            client.starttls(context=ssl.create_default_context())
            client.ehlo()
        if settings.smtp_username:
            if settings.smtp_password is None:
                raise RuntimeError("SMTP password is missing")
            client.login(settings.smtp_username, settings.smtp_password.get_secret_value())
        code, _message = client.noop()
        if code != 250:
            raise RuntimeError(f"SMTP NOOP returned {code}")


async def check_email(settings: Settings) -> Check:
    if not settings.notification_email_enabled:
        return Check("EMAIL", "DISABLED", "STOCKHUB_NOTIFICATION_EMAIL_ENABLED=false", False)
    if not settings.notification_approval_email:
        return Check("EMAIL", "NOT_CONFIGURED", "approval recipient is missing", False)
    try:
        await asyncio.to_thread(_check_smtp_sync, settings)
    except Exception as exc:
        return Check("EMAIL", "FAILED", type(exc).__name__, False)
    return Check("EMAIL", "PASS", "SMTP authentication and NOOP succeeded", True)


async def check_http(name: str, url: str, request_timeout: float = 15) -> Check:
    try:
        async with httpx.AsyncClient(timeout=request_timeout, follow_redirects=True) as client:
            response = await client.get(url)
            response.raise_for_status()
            body = response.json()
            if body.get("status") != "ready":
                raise RuntimeError("health response is not ready")
    except (httpx.HTTPError, TypeError, ValueError, RuntimeError) as exc:
        return Check(name, "FAILED", type(exc).__name__, False)
    return Check(name, "PASS", url, True)


async def main() -> int:
    parser = argparse.ArgumentParser(
        description="Verify StockHub API, public routing, OpenAI, and SMTP without sending mail."
    )
    parser.add_argument("--require-openai", action="store_true")
    parser.add_argument("--require-email", action="store_true")
    parser.add_argument("--require-public", action="store_true")
    args = parser.parse_args()
    settings = get_settings()

    checks = [
        await check_http(
            "LOCAL_API",
            "http://127.0.0.1:8000/health/ready",
            request_timeout=5,
        ),
        await check_http(
            "PUBLIC_API",
            f"{settings.public_web_url.rstrip('/')}/health/ready",
        ),
        await check_openai(settings),
        await check_email(settings),
    ]
    for check in checks:
        print(f"{check.name}={check.status} ({check.detail})")

    required = {"LOCAL_API"}
    if args.require_public:
        required.add("PUBLIC_API")
    if args.require_openai:
        required.add("OPENAI")
    if args.require_email:
        required.add("EMAIL")
    return 0 if all(check.passed for check in checks if check.name in required) else 1


if __name__ == "__main__":
    raise SystemExit(asyncio.run(main()))
