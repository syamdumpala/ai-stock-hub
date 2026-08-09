import os
from pathlib import Path

from sqlalchemy import select
from stockhub.core.config import get_settings
from stockhub.core.database import SessionFactory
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
    settings = get_settings()
    async with SessionFactory() as db:
        rows = await db.scalars(select(User).order_by(User.email))
        users = rows.all()
        print(f"{len(users)} users")
        for user in users:
            print(user.email, user.status, user.last_login_at, user.token_version)


if __name__ == "__main__":
    import asyncio
    asyncio.run(main())
