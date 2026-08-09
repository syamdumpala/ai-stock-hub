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


def get_api_url() -> str:
    public_web_url = os.environ.get("STOCKHUB_PUBLIC_WEB_URL", "").strip()
    if public_web_url:
        return public_web_url.rstrip("/") + "/api/v1"
    return "http://127.0.0.1:8000/api/v1"


def csrf_headers(client: httpx.Client) -> dict[str, str]:
    csrf = client.cookies.get("stockhub_csrf")
    if not csrf:
        raise RuntimeError("Authenticated session did not receive a CSRF cookie.")
    return {"X-CSRF-Token": csrf}


if __name__ == "__main__":
    load_env()
    api_url = get_api_url()
    print("Using API URL:", api_url)
    admin_email = os.environ.get("STOCKHUB_SEED_ADMIN_EMAIL")
    admin_password = os.environ.get("STOCKHUB_SEED_ADMIN_PASSWORD")
    if not admin_email or not admin_password:
        raise RuntimeError("Missing admin credentials")

    with httpx.Client(base_url=api_url, timeout=30.0) as client:
        login = client.post(
            "/auth/login",
            json={
                "tenant": "stockhub",
                "email": admin_email,
                "password": admin_password,
                "device_id": "employee-list",
            },
        )
        print("admin login", login.status_code)
        print(login.text)
        login.raise_for_status()
        branches = client.get("/branches")
        branches.raise_for_status()
        branches_data = branches.json()
        print("Branches:")
        for branch in branches_data:
            print("-", branch["code"], branch["id"], branch["name"])
        print()
        for branch in branches_data:
            resp = client.get("/workforce/employees", params={"branch_id": branch["id"]})
            resp.raise_for_status()
            print(f"Employees for {branch['code']} ({len(resp.json())}):")
            for emp in resp.json():
                print("  -", emp["email"], emp["display_name"], emp.get("employee_number"), emp.get("job_title"))
            print()
