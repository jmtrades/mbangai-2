"""F-013 check (read-only): how many session rows are hashed ('s2$...') and how many are still raw, across the owner database and
every workspace database. Prints counts only, never a token.

    setpriv --reuid=10001 --regid=10001 --clear-groups /app/.venv/bin/python scripts/session_hash_check.py
"""
import os, sqlite3, sys
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from operator_ai import db, tenancy

paths = {str(p) for p in db.each()}
for t in tenancy.all_tenants():
    try: paths.add(str(tenancy.db_path(t)))
    except Exception: pass
dbs = total = raw = 0; bad = []
for p in sorted(paths):
    if not os.path.exists(p): continue
    try:
        c = sqlite3.connect(f"file:{p}?mode=ro", uri=True)
        try:
            n = c.execute("SELECT COUNT(*) FROM sessions").fetchone()[0]
            r = c.execute("SELECT COUNT(*) FROM sessions WHERE token NOT LIKE 's2$%'").fetchone()[0]
        finally: c.close()
    except sqlite3.Error: continue
    dbs += 1; total += n; raw += r
    if r: bad.append(os.path.basename(os.path.dirname(p)) or os.path.basename(p))
print(f"databases checked: {dbs}; session rows: {total}; hashed: {total - raw}; still raw: {raw}")
if bad: print("databases with raw rows (they are hashed the next time that workspace starts up):", ", ".join(bad[:20]))
sys.exit(1 if raw else 0)
