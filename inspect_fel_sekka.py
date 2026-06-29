import psycopg2

cfg = {'dbname': 'fel_sekka', 'user': 'postgres', 'password': '', 'host': '127.0.0.1', 'port': 5432}
conn = psycopg2.connect(**cfg)
cur = conn.cursor()
cur.execute("SELECT DISTINCT table_schema FROM information_schema.tables ORDER BY table_schema")
schemas = [row[0] for row in cur.fetchall()]
print('schemas:', schemas)
patterns = ['user', 'users', 'profile', 'currency', 'core_', 'reservation', 'transactions', 'transaction', 'bill', 'invoice', 'payment']
for patt in patterns:
    cur.execute("SELECT table_schema, table_name FROM information_schema.tables WHERE table_name ILIKE %s ORDER BY table_schema, table_name", ('%' + patt + '%',))
    rows = cur.fetchall()
    print(patt, len(rows), rows[:100])
conn.close()
