"""Inspect Jami Hemanth workforce/access records for debugging UI listing.
Prints User, EmployeeProfile, UserRole, AccessAssignment, and related Role/Branch info.
"""
import asyncio
import os

from sqlalchemy import select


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
    from stockhub.modules.identity.models import User
    from stockhub.modules.workforce.models import EmployeeProfile
    from stockhub.modules.access.models import UserRole, AccessAssignment, Role
    from stockhub.modules.organization.models import Branch

    async with SessionFactory() as db:
        user = await db.scalar(select(User).where(User.email.ilike('%jami%') | User.display_name.ilike('%jami%')))
        if not user:
            print('No user matching jami')
            return
        print('User:', user.id, user.email, user.display_name, 'status=', user.status)
        profile = await db.scalar(select(EmployeeProfile).where(EmployeeProfile.user_id==user.id))
        print('EmployeeProfile:', getattr(profile,'id',None), 'branch_id=', getattr(profile,'branch_id',None), 'employee_number=', getattr(profile,'employee_number',None))
        branch = None
        if profile:
            branch = await db.scalar(select(Branch).where(Branch.id==profile.branch_id))
            print('Branch:', getattr(branch,'id',None), getattr(branch,'code',None), getattr(branch,'name',None))

        # user roles
        roles = (await db.execute(select(UserRole).where(UserRole.user_id==user.id))).scalars().all()
        if not roles:
            print('No UserRole rows for user')
        else:
            for r in roles:
                role = await db.scalar(select(Role).where(Role.id==r.role_id))
                print('UserRole:', r.id, 'role_id=', r.role_id, 'role_code=', getattr(role,'code',None), 'branch_id=', r.branch_id)

        # access assignments
        aas = (await db.execute(select(AccessAssignment).where(AccessAssignment.user_id==user.id))).scalars().all()
        if not aas:
            print('No AccessAssignment rows for user')
        else:
            for a in aas:
                role = await db.scalar(select(Role).where(Role.id==a.role_id))
                mgr = await db.scalar(select(User).where(User.id==a.manager_user_id)) if a.manager_user_id else None
                print('AccessAssignment:', a.id, 'role_code=', getattr(role,'code',None), 'branch_id=', a.branch_id, 'manager=', getattr(mgr,'email',None), 'status=', a.status, 'is_primary=', a.is_primary, 'valid_from=', a.valid_from, 'valid_until=', a.valid_until)

if __name__=='__main__':
    asyncio.run(main())
