"""Unlock/activate Jami Hemanth's user account (set status='active')."""
import asyncio
import os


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
    from sqlalchemy import select
    from stockhub.core.database import SessionFactory
    from stockhub.modules.identity.models import User

    async with SessionFactory() as db:
        user = await db.scalar(select(User).where(User.email.ilike('%jami%') | User.display_name.ilike('%jami%')))
        if not user:
            print('No user matching jami')
            return
        print('Before:', user.id, user.email, 'status=', user.status)
        user.status = 'active'
        user.token_version = (getattr(user,'token_version',1) or 1) + 1
        await db.flush()
        await db.commit()
        print('Updated to active')

if __name__=='__main__':
    asyncio.run(main())
