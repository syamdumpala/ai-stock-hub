"""Unlock Jami using raw SQL to avoid ORM flush errors."""
import os
import asyncio

from sqlalchemy import text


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
    from stockhub.core.database import engine
    async with engine.connect() as conn:
        row = await conn.execute(text("SELECT id, email, status FROM identity_users WHERE email ILIKE '%jami%' OR display_name ILIKE '%jami%' LIMIT 1"))
        r = row.first()
        if not r:
            print('No user matching jami')
            return
        user_id, email, status = r
        print('Before:', user_id, email, status)
        await conn.execute(text("UPDATE identity_users SET status='active', token_version = COALESCE(token_version,1)+1 WHERE id = :id"), {'id': user_id})
        await conn.commit()
        row2 = await conn.execute(text("SELECT status, token_version FROM identity_users WHERE id = :id"), {'id': user_id})
        s = row2.first()
        print('After:', s)

if __name__=='__main__':
    asyncio.run(main())
