#!/usr/bin/env python3
"""Migration dry-run inventory. Opens a database READ-ONLY and reports table names and row counts, never row contents. Changes nothing and deletes nothing.

  python scripts/migration_inventory.py data/operator.db --out docs/MIGRATION_DRY_RUN_INVENTORY.md
"""
import argparse, re, sqlite3, sys, time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]

def known_tables():
    names = set()
    for p in list((ROOT / "operator_ai").rglob("*.py")):
        for m in re.finditer(r"CREATE TABLE IF NOT EXISTS\s+([A-Za-z_][A-Za-z0-9_]*)", p.read_text(encoding="utf-8", errors="replace")): names.add(m.group(1))
    return names

def planned_columns():
    t = (ROOT / "docs" / "RELEASE_RUNBOOK.md").read_text(encoding="utf-8", errors="replace")
    return re.findall(r"^\| `([a-z_0-9]+)` \| ADD `([a-z_0-9]+)`", t, re.M)

def inventory(path):
    db = sqlite3.connect(f"file:{Path(path).as_posix()}?mode=ro", uri=True)
    try:
        tables = [r[0] for r in db.execute("SELECT name FROM sqlite_master WHERE type='table' AND name NOT LIKE 'sqlite_%' ORDER BY name")]
        rows = []; known = known_tables()
        for t in tables:
            n = db.execute(f'SELECT COUNT(*) FROM "{t}"').fetchone()[0]
            cols = {r[1] for r in db.execute(f'PRAGMA table_info("{t}")')}
            rows.append({"table": t, "rows": n, "known": t in known, "cols": cols})
        planned = []
        for t, c in planned_columns():
            r = next((x for x in rows if x["table"] == t), None)
            planned.append({"table": t, "column": c, "state": "table absent, created on first use" if not r else ("present" if c in r["cols"] else "would be added")})
        return {"tables": rows, "planned": planned}
    finally: db.close()

def render(inv, name):
    unk = [r for r in inv["tables"] if not r["known"]]
    out = ["# Migration dry-run inventory", "", f"Source: `{name}`, the local Windows database, opened read-only on {time.strftime('%Y-%m-%d', time.gmtime())}. Names and counts only. This is NOT the production database: that one hasn't been seen, so this shows the method and the local shape only.", "",
           f"Tables: {len(inv['tables'])}. Rows: {sum(r['rows'] for r in inv['tables'])}. Tables no code here creates: {len(unk)}. They are never deleted.", "", "## Planned column changes", "", "| Table | Column | State here |", "|---|---|---|"]
    out += [f"| `{p['table']}` | `{p['column']}` | {p['state']} |" for p in inv["planned"]]
    out += ["", "## Tables no code here creates (keep, ask the owner)", ""] + ([f"- `{r['table']}`: {r['rows']} rows" for r in unk] or ["None."])
    out += ["", "## All tables", "", "| Table | Rows |", "|---|---|"] + [f"| `{r['table']}` | {r['rows']} |" for r in inv["tables"]]
    return "\n".join(out) + "\n"

if __name__ == "__main__":
    a = argparse.ArgumentParser(); a.add_argument("db"); a.add_argument("--out"); x = a.parse_args()
    text = render(inventory(x.db), Path(x.db).name)
    if x.out: Path(x.out).write_text(text, encoding="utf-8")
    else: sys.stdout.write(text)
