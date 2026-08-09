import asyncio
import os
import httpx

API_URL = "http://127.0.0.1:8000/api/v1"


def load_env():
    env_path = os.path.join(os.getcwd(), ".env")
    if not os.path.exists(env_path):
        return
    with open(env_path, "r", encoding="utf-8") as fh:
        for line in fh:
            line = line.strip()
            if not line or line.startswith("#"):
                continue
            if "=" not in line:
                continue
            name, value = line.split("=", 1)
            os.environ.setdefault(name.strip(), value.strip())


async def login(email: str, password: str) -> httpx.Client:
    client = httpx.Client(base_url=API_URL, timeout=30.0)
    response = client.post(
        "/auth/login",
        json={
            "tenant": "stockhub",
            "email": email,
            "password": password,
            "device_id": f"debug-{email}",
        },
    )
    print(f"login {email} -> {response.status_code}")
    print(response.text)
    response.raise_for_status()
    return client


def csrf_headers(client: httpx.Client) -> dict[str, str]:
    csrf = client.cookies.get("stockhub_csrf")
    if not csrf:
        raise RuntimeError("Authenticated session did not receive a CSRF cookie.")
    return {"X-CSRF-Token": csrf}


async def main():
    load_env()
    admin_email = os.environ.get("STOCKHUB_SEED_ADMIN_EMAIL")
    admin_password = os.environ.get("STOCKHUB_SEED_ADMIN_PASSWORD")
    if not admin_email or not admin_password:
        raise RuntimeError("Missing admin credentials in .env")
    admin = await login(admin_email, admin_password)
    try:
        resp = admin.get("/branches")
        print("branches:", resp.status_code, resp.text[:1000])
        resp = admin.get("/products", params={"limit": 100})
        print("products:", resp.status_code, resp.text[:1000])
        resp = admin.get("/workforce/employees", params={"limit": 100})
        print("employees:", resp.status_code, resp.text[:1000])
    finally:
        admin.post("/auth/logout", headers=csrf_headers(admin))
        admin.close()


if __name__ == "__main__":
    asyncio.run(main())
