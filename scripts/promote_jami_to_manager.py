"""Promote an existing employee (matching 'jami' or 'hemanth') to branch_manager.

Reads .env for DB settings and admin email. Adds UserRole and AccessAssignment similar to seed.py.
"""
import os
import asyncio
from datetime import datetime, timezone

# load .env if present
def load_env(path='.env'):
    if not os.path.exists(path):
        return
    with open(path, 'r', encoding='utf-8') as f:
        for line in f:
            line=line.strip()
            if not line or line.startswith('#'):
                continue
            if '=' not in line:
                continue
            k,v=line.split('=',1)
            v=v.strip().strip('"').strip("'")
            if k not in os.environ:
                os.environ[k]=v

load_env()

async def main():
    from stockhub.core.database import SessionFactory
    from sqlalchemy import select
    from stockhub.modules.identity.models import User
    from stockhub.modules.workforce.models import EmployeeProfile
    from stockhub.modules.access.models import Role, UserRole, AccessAssignment
    from stockhub.modules.organization.models import Branch
    from stockhub.modules.identity.models import UserBranch

    async with SessionFactory() as db:
        # find users matching jami/hemanth
        rows = (await db.execute(select(User).where(User.deleted_at.is_(None)))).scalars().all()
        matches = [u for u in rows if 'jami' in u.email.lower() or 'hemanth' in u.email.lower() or 'jami' in u.display_name.lower() or 'hemanth' in u.display_name.lower()]
        if not matches:
            print('No users matching jami/hemanth found')
            return
        user = matches[0]
        print('Found user:', user.email, user.display_name, user.id)

        # find employee profile
        profile = await db.scalar(select(EmployeeProfile).where(EmployeeProfile.user_id == user.id))
        if profile is None:
            print('No employee profile for user; cannot promote')
            return
        # find branch
        branch = await db.scalar(select(Branch).where(Branch.id == profile.branch_id))
        print('User branch:', branch.code if branch else profile.branch_id)

        # find tenant admin to assign as manager_user_id
        admin_email = os.environ.get('STOCKHUB_SEED_ADMIN_EMAIL')
        admin_user = None
        if admin_email:
            admin_user = await db.scalar(select(User).where(User.email == admin_email))
        if admin_user is None:
            # fallback: pick any user with super_admin role via AccessAssignment
            print('Admin email not found or not set; falling back to first super-admin assignment (if any)')
            from stockhub.modules.access.models import AccessAssignment, Role as AccessRole
            aa = await db.execute(
                select(AccessAssignment, AccessRole, User)
                .join(AccessRole, AccessRole.id == AccessAssignment.role_id)
                .join(User, User.id == AccessAssignment.user_id)
                .where(AccessRole.code == 'super_admin', AccessAssignment.status == 'active')
            )
            row = aa.first()
            if row:
                _, _, admin_user = row
        if admin_user:
            print('Using admin:', admin_user.email)
        else:
            print('No admin user found; manager_user_id will be left null')

        # find branch_manager role id
        role = await db.scalar(select(Role).where(Role.code=='branch_manager', Role.tenant_id == user.tenant_id))
        if role is None:
            print('No branch_manager role configured for tenant')
            return
        # check existing UserRole
        existing = await db.scalar(select(UserRole).where(UserRole.user_id==user.id, UserRole.role_id==role.id, UserRole.branch_id==profile.branch_id))
        if existing:
            print('User already has UserRole branch_manager for branch')
        else:
            ur = UserRole(tenant_id=user.tenant_id, user_id=user.id, role_id=role.id, branch_id=profile.branch_id)
            db.add(ur)
            print('Added UserRole')

        # check existing AccessAssignment
        existing_aa = await db.scalar(select(AccessAssignment).where(AccessAssignment.user_id==user.id, AccessAssignment.role_id==role.id, AccessAssignment.branch_id==profile.branch_id, AccessAssignment.status=='active', AccessAssignment.valid_until.is_(None)))
        if existing_aa:
            print('User already has active AccessAssignment for branch_manager')
        else:
            now = datetime.now(timezone.utc)
            aa = AccessAssignment(
                tenant_id=user.tenant_id,
                user_id=user.id,
                role_id=role.id,
                branch_id=profile.branch_id,
                manager_user_id=admin_user.id if admin_user is not None else None,
                is_primary=True,
                status='active',
                valid_from=now,
                valid_until=None,
                assigned_by=admin_user.id if admin_user is not None else None,
            )
            db.add(aa)
            print('Added AccessAssignment')

        await db.commit()
        print('Promotion committed')

if __name__ == '__main__':
    asyncio.run(main())
