#!/usr/bin/env python3
"""Reviewed migration: existing databases keep `demo INTEGER DEFAULT 1` on students, checkins, leads and clients, so an insert that
omits `demo` labels a real row as fictional. New databases already default to 0 (operator_ai/db.py). This changes the DEFAULT only:
EVERY EXISTING ROW KEEPS ITS demo VALUE. No row is relabelled; reviewing old rows stays a separate owner decision.

Dry run by default: lists what would change per database. With --apply it first copies each database it will change to
<data>/backups/demo_default_<stamp>/, rebuilds each table inside one transaction (indexes kept), and verifies row count and a
hash of every row before committing; any mismatch rolls that database back. The pitch demo database is never touched.
Not run automatically by the app. Stop the server before --apply. Safe to re-run: a migrated table is skipped.

Usage:  .venv/Scripts/python scripts/migrate_demo_default.py [--data DIR] [--apply]"""
import argparse, hashlib, re, shutil, sqlite3, sys, time
from pathlib import Path

TABLES = ("students", "checkins", "leads", "clients")
OLD = re.compile(r"\bdemo\s+INTEGER\s+DEFAULT\s+1\b", re.I)


def targets(data):
    out = [data / "operator.db"] if (data / "operator.db").exists() else []
    return out + sorted((data / "tenants").glob("*/tenant.db"))


def pending(c):
    """{table: its CREATE statement} for the tables still on the old default."""
    out = {}
    for t in TABLES:
        r = c.execute("SELECT sql FROM sqlite_master WHERE type='table' AND name=?", (t,)).fetchone()
        if r and OLD.search(r[0]): out[t] = r[0]
    return out


def fingerprint(c, t):
    """Row count and a hash of every row in rowid order, so a relabelled or lost row cannot pass."""
    h = hashlib.sha256(); n = 0
    for row in c.execute(f'SELECT rowid, * FROM "{t}" ORDER BY rowid'):
        h.update(repr(tuple(row)).encode("utf-8", "surrogatepass")); n += 1
    return n, h.hexdigest()


def rebuild(c, t, create):
    before = fingerprint(c, t)
    indexes = [r[0] for r in c.execute("SELECT sql FROM sqlite_master WHERE type='index' AND tbl_name=? AND sql IS NOT NULL", (t,))]
    triggers = [r[0] for r in c.execute("SELECT sql FROM sqlite_master WHERE type='trigger' AND tbl_name=?", (t,))]
    new = f"_{t}_demo_default"
    ddl = OLD.sub("demo INTEGER DEFAULT 0", create)
    ddl, n = re.subn(rf'^\s*CREATE\s+TABLE\s+(IF\s+NOT\s+EXISTS\s+)?"?{t}"?', f'CREATE TABLE "{new}"', ddl, count=1, flags=re.I)
    if n != 1: raise RuntimeError(f"could not read the definition of {t}")
    c.execute(ddl)
    cols = ", ".join(f'"{r[1]}"' for r in c.execute(f'PRAGMA table_info("{t}")'))
    c.execute(f'INSERT INTO "{new}"(rowid, {cols}) SELECT rowid, {cols} FROM "{t}"')
    c.execute(f'DROP TABLE "{t}"')
    c.execute(f'ALTER TABLE "{new}" RENAME TO "{t}"')
    for sql in indexes + triggers: c.execute(sql)
    after = fingerprint(c, t)
    if before != after: raise RuntimeError(f"{t}: rows changed during the rebuild ({before[0]} -> {after[0]} rows); rolled back")
    return before[0]


def migrate(path, apply, backup_dir=None):
    """-> {table: row count} changed (or that would change)."""
    c = sqlite3.connect(path, timeout=30, isolation_level=None)
    try:
        todo = pending(c)
        if not apply or not todo: return {t: c.execute(f'SELECT count(*) FROM "{t}"').fetchone()[0] for t in todo}
        if backup_dir:
            backup_dir.mkdir(parents=True, exist_ok=True)
            dest = sqlite3.connect(backup_dir / (path.parent.name + "_" + path.name))
            try: c.backup(dest)
            finally: dest.close()
        c.execute("BEGIN IMMEDIATE")
        try:
            done = {t: rebuild(c, t, sql) for t, sql in todo.items()}
            c.execute("COMMIT")
        except Exception:
            c.execute("ROLLBACK"); raise
        return done
    finally: c.close()


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--data", default=str(Path(__file__).resolve().parents[1] / "data")); ap.add_argument("--apply", action="store_true")
    a = ap.parse_args(); data = Path(a.data)
    backup = data / "backups" / time.strftime("demo_default_%Y%m%d_%H%M%S") if a.apply else None
    dbs = targets(data)
    if not dbs: print(f"no databases under {data}"); return 0
    for p in dbs:
        res = migrate(p, a.apply, backup)
        print(f"{p}: " + (("migrated " if a.apply else "would migrate ") + ", ".join(f"{t} ({n} rows, demo values unchanged)" for t, n in res.items()) if res else "already on the new default"))
    if a.apply and backup and backup.exists(): print(f"backups: {backup}")
    if not a.apply: print("dry run: nothing changed. Re-run with --apply after stopping the server.")
    return 0


if __name__ == "__main__": sys.exit(main())
