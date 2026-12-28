from pathlib import Path

import pymysql

env = {}
for line in Path(__file__).resolve().parents[1].joinpath(".env").read_text(encoding="utf-8").splitlines():
    if "=" in line and not line.strip().startswith("#"):
        key, value = line.split("=", 1)
        env[key.strip()] = value.strip()

conn = pymysql.connect(
    host=env["MYSQL_HOST"],
    port=int(env["MYSQL_PORT"]),
    user=env["MYSQL_USER"],
    password=env["MYSQL_PASSWORD"],
    database=env["MYSQL_DATABASE"],
    cursorclass=pymysql.cursors.DictCursor,
)
cur = conn.cursor()
cur.execute("SHOW TABLES LIKE %s", ("%whatsapp%",))
print("tables", [list(row.values())[0] for row in cur.fetchall()])
try:
    cur.execute(
        """
        SELECT t.slug, c.contact_name, c.phone, LEFT(c.last_message, 40) AS last_message
        FROM whatsapp_conversations c
        JOIN tenants t ON t.id = c.tenant_id
        ORDER BY c.last_message_at DESC
        LIMIT 20
        """
    )
    rows = cur.fetchall()
    print("conversations", len(rows))
    for row in rows:
        print(row)
except Exception as exc:
    print("conv_err", type(exc).__name__, str(exc)[:200])

cur.execute("SELECT slug, name FROM tenants")
print("tenants", cur.fetchall())
cur.execute("SELECT email, name, is_superadmin FROM users ORDER BY email")
print("users", cur.fetchall())
conn.close()
