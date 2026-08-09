import os
from pathlib import Path

from sqlalchemy import select
from stockhub.core.config import get_settings
from stockhub.core.database import SessionFactory
from stockhub.modules.access.models import AccessAssignment, Role, UserRole
from stockhub.modules.identity.models import User


def load_env() -> None:
    env_path = Path('.env')
    if not env_path.exists():
        return
    with env_path.open('r', encoding='utf-8') as fh:
        for line in fh:
            line=line.strip()
            if not line or line.startswith('#') or '=' not in line:
                continue
            name,value=line.split('=',1)
            os.environ.setdefault(name.strip(), value.strip())


async def main() -> None:
    load_env()
    settings = get_settings()
    async with SessionFactory() as db:
        rows = await db.execute(
            select(User.email, Role.code, UserRole.branch_id)
            .join(UserRole, User.id == UserRole.user_id)
            .join(Role, Role.id == UserRole.role_id)
            .order_by(Role.code, User.email)
        )
        for email, role_code, branch_id in rows:
            print(email, role_code, branch_id)


if __name__ == '__main__':
    import asyncio
    asyncio.run(main())
