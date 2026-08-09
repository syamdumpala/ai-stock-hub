import os
from pathlib import Path

from sqlalchemy import select
from stockhub.core.config import get_settings
from stockhub.core.database import SessionFactory
from stockhub.modules.access.models import AccessAssignment, Role, UserRole
from stockhub.modules.identity.models import User
from stockhub.modules.organization.models import Tenant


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
        user = await db.scalar(select(User).where(User.email == 'sillacharan78@gmail.com'))
        print('user', user and user.id, user and user.email, user and user.status)
        if user:
            rows = await db.execute(
                select(UserRole, Role, AccessAssignment)
                .join(Role, Role.id == UserRole.role_id)
                .join(AccessAssignment, AccessAssignment.user_id == UserRole.user_id)
                .where(UserRole.user_id == user.id)
            )
            for ur, role, aa in rows:
                print('UserRole', role.code, 'branch_id', ur.branch_id)
                print('AccessAssignment', aa.role_id, aa.branch_id, aa.manager_user_id, aa.status)


if __name__ == '__main__':
    import asyncio
    asyncio.run(main())
