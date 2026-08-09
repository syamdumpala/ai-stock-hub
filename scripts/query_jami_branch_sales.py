"""Query for employee (jami hemanth) and branch sales (Bangalore/BLR).

Logs in as admin using env seed credentials and prints branches, matching employees, and latest sales.
"""
import os
import asyncio
import httpx

from datetime import datetime, timedelta


def get_api_url():
    public = os.environ.get('STOCKHUB_PUBLIC_WEB_URL','').strip()
    if public:
        return public.rstrip('/') + '/api/v1'
    return 'http://127.0.0.1:8000/api/v1'


async def login(email, password):
    api = get_api_url()
    client = httpx.AsyncClient(base_url=api, timeout=30.0)
    resp = await client.post('/auth/login', json={'tenant':'stockhub','email':email,'password':password,'device_id':'query-script'})
    resp.raise_for_status()
    return client


async def main():
    admin_email = os.environ.get('STOCKHUB_SEED_ADMIN_EMAIL')
    admin_password = os.environ.get('STOCKHUB_SEED_ADMIN_PASSWORD')
    if not admin_email or not admin_password:
        print('Admin credentials missing in env')
        return
    admin = await login(admin_email, admin_password)
    try:
        # list branches
        br = await admin.get('/branches')
        br.raise_for_status()
        branches = br.json()
        print('Branches:')
        for b in branches:
            print('-', b.get('code'), b.get('name'), b.get('id'))

        # find branches with BLR or Bangalore
        print('\nMatching branches (BLR or Bangalore):')
        matches = [b for b in branches if ('blr' in (b.get('code') or '').lower()) or ('bangalore' in (b.get('name') or '').lower())]
        for b in matches:
            print('-', b.get('code'), b.get('name'), b.get('id'))

        # search employees endpoint: get all employees and filter
        emp_resp = await admin.get('/workforce/employees', params={'limit':500})
        emp_resp.raise_for_status()
        employees = emp_resp.json()
        print('\nEmployees matching jami/hemanth:')
        jami = [e for e in employees if 'jami' in (e.get('email') or '').lower() or 'hemanth' in (e.get('email') or '').lower() or 'jami' in (e.get('display_name') or '').lower() or 'hemanth' in (e.get('display_name') or '').lower()]
        for e in jami:
            print('-', e.get('display_name'), e.get('email'), e.get('id'), 'branch_id=', e.get('branch_id'))

        # if we have a BLR branch, list recent sales
        if matches:
            branch_id = matches[0]['id']
            print(f"\nRecent sales for branch {matches[0]['code']}:")
            sales_resp = await admin.get('/sales', params={'branch_id': branch_id, 'limit': 50})
            if sales_resp.status_code == 200:
                sales = sales_resp.json().get('items', [])
                for s in sales[:20]:
                    print('-', s.get('sale_number'), s.get('created_at'), s.get('total'), s.get('created_by'))
            else:
                print('sales endpoint returned', sales_resp.status_code, sales_resp.text)

        # if we have jami employees, list their recent receipts
        for e in jami:
            print(f"\nRecent sales created by {e.get('email')}:")
            sresp = await admin.get('/sales', params={'employee_id': e.get('user_id') or e.get('id'), 'limit': 50})
            if sresp.status_code == 200:
                items = sresp.json().get('items', [])
                for it in items[:20]:
                    print('-', it.get('sale_number'), it.get('created_at'), it.get('total'), it.get('branch_id'))
            else:
                print('sales query returned', sresp.status_code, sresp.text)

    finally:
        await admin.post('/auth/logout', headers={'X-CSRF-Token': admin.cookies.get('stockhub_csrf')})
        await admin.aclose()


if __name__ == '__main__':
    asyncio.run(main())
