import psycopg2

for db in ['fel_sekka', 'skyline_new_system']:
    print('DB:', db)
    try:
        conn = psycopg2.connect(dbname=db, user='postgres', password='', host='127.0.0.1', port=5432)
        conn.autocommit = True
        cur = conn.cursor()
        cur.execute("SELECT table_name FROM information_schema.tables WHERE table_schema='public' ORDER BY table_name")
        tables = [row[0] for row in cur.fetchall()]
        print('tables count:', len(tables))
        match = [t for t in tables if t.lower() in ('users', 'user', 'users_profile', 'profile', 'core_currency', 'currency', 'transactions', 'transaction', 'reservation', 'reservations')]
        print('key table matches:', match)
        cur.close()
        conn.close()
    except Exception as exc:
        print('error:', exc)
    print()