import os
import httpx

public_url = os.environ.get("STOCKHUB_PUBLIC_WEB_URL")
if not public_url:
    print("Missing STOCKHUB_PUBLIC_WEB_URL")
    raise SystemExit(1)

api_url = public_url.rstrip("/") + "/api/v1"
print("API URL:", api_url)

admin_email = os.environ.get("STOCKHUB_SEED_ADMIN_EMAIL")
admin_password = os.environ.get("STOCKHUB_SEED_ADMIN_PASSWORD")
print("Admin email:", admin_email)

with httpx.Client(base_url=api_url, timeout=30.0) as client:
    response = client.post(
        "/auth/login",
        json={
            "tenant": "stockhub",
            "email": admin_email,
            "password": admin_password,
            "device_id": "debug-auth-cookie",
        },
    )
    print("login status", response.status_code)
    print("login text", response.text)
    print("cookies", client.cookies)
    for cookie in client.cookies.jar:
        print("cookie", cookie)
    branch_resp = client.get("/branches")
    print("branches status", branch_resp.status_code)
    print(branch_resp.text[:1000])
