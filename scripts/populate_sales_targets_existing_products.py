"""Populate employee targets and sales using existing seeded products only."""

import asyncio
import os
import random
from dataclasses import dataclass
from datetime import date, datetime, timedelta

import httpx

def get_api_url() -> str:
    public_web_url = os.environ.get("STOCKHUB_PUBLIC_WEB_URL", "").strip()
    if public_web_url:
        return public_web_url.rstrip("/") + "/api/v1"
    return "http://127.0.0.1:8000/api/v1"


@dataclass(frozen=True)
class TargetPlan:
    revenue: int
    units: int
    transactions: int
    sales_count: int


def load_env() -> None:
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


def csrf_headers(client: httpx.AsyncClient) -> dict[str, str]:
    csrf = client.cookies.get("stockhub_csrf")
    if not csrf:
        raise RuntimeError("Authenticated session did not receive a CSRF cookie.")
    return {"X-CSRF-Token": csrf}


async def login(email: str, password: str) -> httpx.AsyncClient:
    api_url = get_api_url()
    print(f"Using API URL: {api_url}")
    client = httpx.AsyncClient(base_url=api_url, timeout=30.0)
    response = await client.post(
        "/auth/login",
        json={
            "tenant": "stockhub",
            "email": email,
            "password": password,
            "device_id": f"populate-sales-{email}",
        },
    )
    response.raise_for_status()
    return client


async def logout(client: httpx.AsyncClient) -> None:
    await client.post("/auth/logout", headers=csrf_headers(client))
    await client.aclose()


async def get_branch_id(session: httpx.AsyncClient) -> str:
    response = await session.get("/auth/me")
    response.raise_for_status()
    payload = response.json()
    branch_ids = payload.get("branch_ids")
    if not branch_ids:
        raise RuntimeError("Authenticated account has no branch_id.")
    return branch_ids[0]


async def find_branch_manager(branch_employees: list[dict]) -> dict | None:
    for employee in branch_employees:
        if employee.get("job_title") == "Branch Manager":
            return employee
    for employee in branch_employees:
        employee_number = employee.get("employee_number", "")
        if isinstance(employee_number, str) and employee_number.startswith("MGR-"):
            return employee
    return None


async def set_employee_targets(
    manager_session: httpx.AsyncClient,
    branch_id: str,
    employees: list[dict],
    plan_by_email: dict[str, TargetPlan],
) -> None:
    for employee in employees:
        email = employee["email"].lower()
        plan = plan_by_email.get(email)
        if plan is None:
            continue
        first_of_next_month = (date.today().replace(day=28) + timedelta(days=4)).replace(day=1)
        period_start = date.today().replace(day=1).isoformat()
        period_end = (first_of_next_month - timedelta(days=1)).isoformat()

        target_response = await manager_session.put(
            "/workforce/targets",
            headers=csrf_headers(manager_session),
            json={
                "user_id": employee["user_id"],
                "period_start": period_start,
                "period_end": period_end,
                "revenue_target": str(plan.revenue),
                "units_target": str(plan.units),
                "transactions_target": plan.transactions,
            },
        )
        target_response.raise_for_status()


def build_branch_plans(branch_code: str, employee_emails: list[str]) -> dict[str, TargetPlan]:
    plan_map: dict[str, TargetPlan] = {}
    levels = [
        (580_000, 24, 12, 8),
        (420_000, 18, 8, 5),
        (320_000, 15, 6, 3),
        (260_000, 12, 4, 2),
    ]
    randomizer = random.Random(branch_code)
    for index, email in enumerate(employee_emails):
        high, units, tx, count = levels[index % len(levels)]
        revenue = high + randomizer.randrange(-40_000, 40_001, 5_000)
        units = units + randomizer.randrange(-3, 4)
        transactions = max(1, tx + randomizer.randrange(-2, 3))
        sales_count = max(1, count + randomizer.randrange(-1, 2))
        plan_map[email] = TargetPlan(
            revenue=revenue,
            units=max(1, units),
            transactions=transactions,
            sales_count=sales_count,
        )
    return plan_map


async def create_employee_sales(
    employee_email: str,
    employee_password: str,
    branch_id: str,
    branch_code: str,
    plan: TargetPlan,
    products: list[dict],
    inventory: dict[str, dict],
) -> dict[str, int]:
    try:
        employee = await login(employee_email, employee_password)
    except Exception as exc:
        print(f"Warning: employee login failed for {employee_email} ({exc}); skipping sales for this employee")
        return {"sales_count": 0, "sales_revenue": 0}

    try:
        # create a customer for this employee once
        customer_resp = await employee.post(
            "/billing/customers",
            headers=csrf_headers(employee),
            json={
                "branch_id": branch_id,
                "name": f"{branch_code} Sales Customer {employee_email.split('@')[0]}",
                "email": f"cust.{employee_email.split('@')[0]}@example.com",
                "phone": "+919800000000",
                "address": f"{branch_code} customer address",
            },
        )
        customer_resp.raise_for_status()

        sale_revenue = 0
        sale_count = 0
        line_products = [p for p in products if p["id"] in inventory]
        if not line_products:
            print(f"No available products for branch {branch_code}; skipping employee {employee_email}")
            return {"sales_count": 0, "sales_revenue": 0}
        line_products.sort(key=lambda item: item["sku"])
        for sale_index in range(plan.sales_count):
            product = line_products[sale_index % len(line_products)]
            line_qty = 1 if sale_index % 3 else 2
            location_id = inventory[product["id"]]["location_id"]
            sale_resp = await employee.post(
                "/sales",
                headers=csrf_headers(employee),
                json={
                    "branch_id": branch_id,
                    "lines": [
                        {
                            "product_id": product["id"],
                            "location_id": location_id,
                            "quantity": str(line_qty),
                        }
                    ],
                },
            )
            sale_resp.raise_for_status()
            sale = sale_resp.json()
            complete_resp = await employee.post(
                f"/sales/{sale['id']}/complete",
                headers={**csrf_headers(employee), "Idempotency-Key": f"complete-{sale['id']}"},
                json={"payment_reference": f"EMP-{branch_code}-{sale_index+1}"},
            )
            complete_resp.raise_for_status()
            sale_count += 1
            sale_revenue += float(product["selling_price"]) * line_qty

            _ = await employee.get(
                "/billing/invoices",
                params={"branch_id": branch_id, "employee_id": employee_email},
            )

        return {"sales_count": sale_count, "sales_revenue": int(sale_revenue)}
    finally:
        await logout(employee)


async def main() -> None:
    load_env()
    api_url = get_api_url()
    print(f"Resolved API URL: {api_url}")
    manager_password = os.environ.get("STOCKHUB_SEED_MANAGER_PASSWORD")
    employee_password = os.environ.get("STOCKHUB_SEED_EMPLOYEE_PASSWORD")
    if not manager_password or not employee_password:
        raise RuntimeError(
            "STOCKHUB_SEED_MANAGER_PASSWORD and STOCKHUB_SEED_EMPLOYEE_PASSWORD must be set."
        )

    summary: list[dict[str, str | int]] = []
    admin_email = os.environ.get("STOCKHUB_SEED_ADMIN_EMAIL")
    admin_password = os.environ.get("STOCKHUB_SEED_ADMIN_PASSWORD")
    if not admin_email or not admin_password:
        raise RuntimeError(
            "STOCKHUB_SEED_ADMIN_EMAIL and STOCKHUB_SEED_ADMIN_PASSWORD must be set."
        )

    admin = await login(admin_email, admin_password)
    try:
        branches_response = await admin.get("/branches")
        branches_response.raise_for_status()
        branches = branches_response.json()
        if not branches:
            raise RuntimeError("No branches returned from API.")

        for branch in branches:
            branch_id = branch["id"]
            branch_code = branch["code"]
            branch_managers_resp = await admin.get(
                "/workforce/employees",
                params={"branch_id": branch_id},
            )
            branch_managers_resp.raise_for_status()
            branch_managers = branch_managers_resp.json()
            if not branch_managers:
                raise RuntimeError(f"No branch managers found for branch {branch_code}.")

            manager_record = await find_branch_manager(branch_managers)
            if manager_record is None:
                raise RuntimeError(f"No branch manager found for {branch_code}.")
            manager_email = manager_record["email"].lower()
            print(f"Processing branch {branch_code} with manager {manager_email}")
            manager_is_admin_session = False
            try:
                manager = await login(manager_email, manager_password)
            except Exception as exc:  # fallback to admin session if manager login fails
                print(f"Warning: could not login manager {manager_email} ({exc}), using admin session instead")
                manager = admin
                manager_is_admin_session = True
            try:
                employee_list_resp = await manager.get(
                    "/workforce/employees",
                    params={"branch_id": branch_id},
                )
                employee_list_resp.raise_for_status()
                branch_employees = employee_list_resp.json()
                if not branch_employees:
                    raise RuntimeError(f"No employees found for branch {branch_code}.")

                products_resp = await manager.get(
                    "/products",
                    params={"branch_id": branch_id, "limit": 100},
                )
                products_resp.raise_for_status()
                products = products_resp.json()["items"]

                inventory_resp = await manager.get(
                    "/inventory",
                    params={"branch_id": branch_id, "limit": 100},
                )
                print(f"Requesting inventory for branch_id (type={type(branch_id)}): {branch_id}")
                try:
                    inventory_resp.raise_for_status()
                except Exception:
                    print(
                        "Inventory request failed:",
                        inventory_resp.status_code,
                        inventory_resp.text,
                    )
                    # skip this branch on inventory errors
                    continue
                inventory_items = inventory_resp.json()["items"]
                available_inventory = {
                    item["product_id"]: item
                    for item in inventory_items
                    if float(item.get("available", 0)) >= 1
                }

                employee_emails = [item["email"].lower() for item in branch_employees]
                plans = build_branch_plans(branch_code, employee_emails)
                await set_employee_targets(manager, branch_id, branch_employees, plans)

                for employee_item in branch_employees:
                    email = employee_item["email"].lower()
                    plan = plans[email]
                    result = await create_employee_sales(
                        employee_email=email,
                        employee_password=employee_password,
                        branch_id=branch_id,
                        branch_code=branch_code,
                        plan=plan,
                        products=products,
                        inventory=available_inventory,
                    )
                    summary.append(
                        {
                            "branch": branch_code,
                            "employee": email,
                            "target_revenue": plan.revenue,
                            "target_units": plan.units,
                            "sales_count": result["sales_count"],
                            "sales_revenue": result["sales_revenue"],
                        }
                    )
            finally:
                if not manager_is_admin_session:
                    await logout(manager)

    finally:
        await logout(admin)

    print("\nSales and target summary")
    for row in summary:
        print(
            f"{row['branch']} {row['employee']}: "
            f"target={row['target_revenue']} revenue, "
            f"sales={row['sales_count']} ({row['sales_revenue']} actual revenue), "
            f"units target={row['target_units']}"
        )


if __name__ == "__main__":
    asyncio.run(main())
