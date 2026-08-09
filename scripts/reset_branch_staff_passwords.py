import os
from pathlib import Path

from sqlalchemy import select
from stockhub.core.config import get_settings
from stockhub.core.database import SessionFactory
from stockhub.core.security import hash_password
from stockhub.modules.access.models import Role, UserRole
from stockhub.modules.identity.models import User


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


async def main() -> None:
    load_env()
    manager_password = os.environ.get("STOCKHUB_SEED_MANAGER_PASSWORD")
    employee_password = os.environ.get("STOCKHUB_SEED_EMPLOYEE_PASSWORD")
    if not manager_password or not employee_password:
        raise RuntimeError("STOCKHUB_SEED_MANAGER_PASSWORD and STOCKHUB_SEED_EMPLOYEE_PASSWORD are required.")

    settings = get_settings()
    async with SessionFactory() as db:
        role_rows = await db.execute(select(Role).where(Role.code.in_(["branch_manager", "employee"])))
        roles = {role.code: role for role in role_rows.scalars().all()}
        if "branch_manager" not in roles or "employee" not in roles:
            raise RuntimeError("Missing branch_manager or employee role in tenant.")

        manager_role_id = roles["branch_manager"].id
        employee_role_id = roles["employee"].id

        manager_rows = await db.execute(
            select(User)
            .join(UserRole, User.id == UserRole.user_id)
            .where(UserRole.role_id == manager_role_id)
        )
        managers = manager_rows.scalars().unique().all()

        employee_rows = await db.execute(
            select(User)
            .join(UserRole, User.id == UserRole.user_id)
            .where(UserRole.role_id == employee_role_id)
        )
        employees = employee_rows.scalars().unique().all()

        print(f"Resetting password for {len(managers)} branch managers and {len(employees)} employees.")
        for user in managers:
            user.password_hash = hash_password(manager_password)
        for user in employees:
            user.password_hash = hash_password(employee_password)
        await db.commit()
        print("Password reset complete.")


if __name__ == "__main__":
    import asyncio

    asyncio.run(main())
