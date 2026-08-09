import os
from pathlib import Path

from sqlalchemy import select
from stockhub.core.config import get_settings
from stockhub.core.database import SessionFactory
from stockhub.modules.identity.models import User
from stockhub.modules.workforce.models import EmployeeProfile
from stockhub.modules.organization.models import Branch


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
            select(EmployeeProfile, User, Branch)
            .join(User, User.id == EmployeeProfile.user_id)
            .join(Branch, Branch.id == EmployeeProfile.branch_id)
            .where(EmployeeProfile.deleted_at.is_(None))
            .order_by(Branch.code, EmployeeProfile.employee_number)
        )
        for profile, user, branch in rows:
            print(branch.code, profile.employee_number, profile.job_title, user.email, user.status)


if __name__ == '__main__':
    import asyncio
    asyncio.run(main())
