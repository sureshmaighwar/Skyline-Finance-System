import psycopg2

cfg = {'dbname': 'postgres', 'user': 'postgres', 'password': '', 'host': '127.0.0.1', 'port': 5432}
conn = psycopg2.connect(**cfg)
conn.autocommit = True
cur = conn.cursor()
cur.execute("SELECT datname FROM pg_database WHERE datistemplate = false ORDER BY datname")
dbs = [r[0] for r in cur.fetchall()]
print('databases:', dbs)
for db in dbs:
    if db in ('postgres', 'template0', 'template1'):
        continue
    try:
        c2 = psycopg2.connect(dbname=db, user='postgres', password='', host='127.0.0.1', port=5432)
        c2.autocommit = True
        cur2 = c2.cursor()
        cur2.execute("SELECT tablename FROM pg_tables WHERE schemaname='public' ORDER BY tablename")
        tables = [r[0] for r in cur2.fetchall()]
        print(f'DB {db} tables ({len(tables)}):', tables[:50])
        cur2.close()
        c2.close()
    except Exception as e:
        print(f'DB {db} failed:', e)
cur.close()
conn.close()
