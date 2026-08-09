import asyncio
import os
import httpx

def get_api_url() -> str:
    public_web_url = os.environ.get("STOCKHUB_PUBLIC_WEB_URL", "").strip()
    if public_web_url:
        return public_web_url.rstrip("/") + "/api/v1"
    return "http://127.0.0.1:8000/api/v1"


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
    api_url = get_api_url()
    print(f"Using API URL: {api_url}")
    client = httpx.Client(base_url=api_url, timeout=30.0)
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


async def main():
    load_env()
    admin_email = os.environ.get("STOCKHUB_SEED_ADMIN_EMAIL")
    admin_password = os.environ.get("STOCKHUB_SEED_ADMIN_PASSWORD")
    if not admin_email or not admin_password:
        raise RuntimeError("Missing admin credentials in .env")

    admin = await login(admin_email, admin_password)
    try:
        branches_resp = admin.get("/branches")
        print("branches status", branches_resp.status_code)
        print(branches_resp.text[:2000])

        products_resp = admin.get("/products", params={"limit": 100})
        print("products status", products_resp.status_code)
        print(products_resp.text[:2000])

        employees_resp = admin.get("/workforce/employees", params={"limit": 100})
        print("employees status", employees_resp.status_code)
        print(employees_resp.text[:2000])
    finally:
        admin.post("/auth/logout")
        admin.close()


if __name__ == "__main__":
    asyncio.run(main())
