import os
from pathlib import Path

import httpx


def load_env() -> None:
    env_path = Path(".env")
    if not env_path.exists():
        return
    with env_path.open("r", encoding="utf-8") as fh:
        for line in fh:
            line = line.strip()
            if not line or line.startswith("#") or "=" not in line:
                continue
            name, value = line.split("=", 1)
            os.environ.setdefault(name.strip(), value.strip())


if __name__ == "__main__":
    load_env()
    public_url = os.environ.get("STOCKHUB_PUBLIC_WEB_URL")
    if not public_url:
        raise RuntimeError("STOCKHUB_PUBLIC_WEB_URL is required")
    api_url = public_url.rstrip("/") + "/api/v1"
    creds = [
        ("ananya.rao@stockhub.example.com", os.environ.get("STOCKHUB_SEED_MANAGER_PASSWORD")),
        ("arjun.reddy@stockhub.example.com", os.environ.get("STOCKHUB_SEED_MANAGER_PASSWORD")),
        ("meera.krishnan@stockhub.example.com", os.environ.get("STOCKHUB_SEED_MANAGER_PASSWORD")),
        ("rohan.mehta@stockhub.example.com", os.environ.get("STOCKHUB_SEED_EMPLOYEE_PASSWORD")),
    ]
    for email, pwd in creds:
        print("---", email)
        if not pwd:
            print("Missing password for", email)
            continue
        with httpx.Client(base_url=api_url, timeout=30.0) as client:
            response = client.post(
                "/auth/login",
                json={
                    "tenant": "stockhub",
                    "email": email,
                    "password": pwd,
                    "device_id": "credential-check",
                },
            )
            print("status", response.status_code)
            print(response.text)
            if response.is_success:
                print("cookies", [str(cookie) for cookie in client.cookies.jar])
                me = client.get("/auth/me")
                print("me", me.status_code, me.text)
