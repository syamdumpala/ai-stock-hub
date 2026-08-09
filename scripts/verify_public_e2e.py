import asyncio
import json
import os
from datetime import date
from pathlib import Path
from urllib.parse import urlparse

import httpx
import websockets
from dotenv import dotenv_values

ROOT = Path(__file__).resolve().parents[1]


async def main() -> None:
    public_url = os.environ.get("STOCKHUB_VERIFY_URL", "http://localhost:8080")
    public_url = public_url.rstrip("/")
    env = dotenv_values(ROOT / ".env")
    email = env.get("STOCKHUB_SEED_ADMIN_EMAIL")
    password = env.get("STOCKHUB_SEED_ADMIN_PASSWORD")
    if not email or not password:
        raise RuntimeError("Seed administrator credentials are missing from .env")

    async with httpx.AsyncClient(
        base_url=f"{public_url}/api/v1",
        follow_redirects=True,
        timeout=60,
    ) as client:
        response = await client.post(
            "/auth/login",
            json={
                "tenant": "stockhub",
                "email": email,
                "password": password,
                "device_id": "public-end-to-end-verification",
            },
        )
        response.raise_for_status()
        print("PUBLIC_LOGIN=PASS")

        cookie_headers = {
            value.split("=", 1)[0]: value
            for value in response.headers.get_list("set-cookie")
        }
        for name in ("stockhub_access", "stockhub_refresh", "stockhub_csrf"):
            header = cookie_headers.get(name)
            if header is None:
                raise RuntimeError(f"Login did not set {name}")
            lowered = header.casefold()
            if "secure" not in lowered or "samesite=lax" not in lowered:
                raise RuntimeError(f"{name} is missing secure cookie attributes")
            if name != "stockhub_csrf" and "httponly" not in lowered:
                raise RuntimeError(f"{name} is not HttpOnly")
        print("SECURE_SESSION_COOKIES=PASS")

        cookie_header = "; ".join(
            f"{cookie.name}={cookie.value}" for cookie in client.cookies.jar
        )
        session_headers = {"Cookie": cookie_header}
        me = await client.get("/auth/me", headers=session_headers)
        me.raise_for_status()
        print("AUTHENTICATED_API=PASS")

        csrf = client.cookies.get("stockhub_csrf")
        if not csrf:
            raise RuntimeError("Login did not set the CSRF cookie")
        today = date.today()
        conversation_id: str | None = None
        try:
            assistant = await client.post(
                "/workforce/copilot",
                headers={**session_headers, "X-CSRF-Token": csrf},
                json={
                    "question": "Summarize company performance for this month.",
                    "period_start": today.replace(day=1).isoformat(),
                    "period_end": today.isoformat(),
                    "language": "en",
                },
            )
            assistant.raise_for_status()
            assistant_body = assistant.json()
            conversation_id = assistant_body.get("conversation_id")
            if not assistant_body.get("answer") or not assistant_body.get("provider"):
                raise RuntimeError("Assistant response is incomplete")
            print(f"ASSISTANT_API=PASS provider={assistant_body['provider']}")
        finally:
            if conversation_id:
                cleanup = await client.delete(
                    f"/workforce/copilot/conversations/{conversation_id}",
                    headers={**session_headers, "X-CSRF-Token": csrf},
                )
                cleanup.raise_for_status()

        parsed = urlparse(public_url)
        websocket_scheme = "wss" if parsed.scheme == "https" else "ws"
        websocket_url = f"{websocket_scheme}://{parsed.netloc}/api/v1/realtime/ws"
        async with websockets.connect(
            websocket_url,
            additional_headers={"Cookie": cookie_header},
            origin=public_url,
            open_timeout=30,
        ) as socket:
            message = json.loads(await asyncio.wait_for(socket.recv(), timeout=30))
            if message.get("type") != "connection.ready":
                raise RuntimeError(f"Unexpected WebSocket response: {message.get('type')}")
            print("AUTHENTICATED_WEBSOCKET=PASS")


if __name__ == "__main__":
    asyncio.run(main())
