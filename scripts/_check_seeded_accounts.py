from stockhub.core.database import SessionFactory
from sqlalchemy import text
import asyncio

async def main():
    async with SessionFactory() as session:
        result = await session.execute(
            text(
                """
                SELECT u.email, r.code AS role, b.code AS branch_code
                FROM identity_users u
                JOIN access_assignments a ON u.id = a.user_id
                JOIN roles r ON a.role_id = r.id
                LEFT JOIN branches b ON a.branch_id = b.id
                WHERE u.tenant_id = (
                    SELECT id FROM tenants WHERE slug = 'stockhub'
                )
                AND r.code IN ('branch_manager', 'employee')
                ORDER BY r.code, b.code, u.email
                LIMIT 200
                """
            )
        )
        rows = result.fetchall()
        for email, role, branch_code in rows:
            print(f"{email}\t{role}\t{branch_code}")

if __name__ == '__main__':
    asyncio.run(main())
