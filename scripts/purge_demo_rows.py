#!/usr/bin/env python3
"""Remove fictional sample rows (demo=1) that older builds seeded into REAL databases: the owner's operator.db and every
client tenant.db. The pitch demo database (data/demo.db) is never touched.

Dry run by default: prints counts per database and table. With --apply it first copies each database it will change to
data/backups/purge_demo_<stamp>/ and then deletes only these sample rows:
  ws_files                     demo=1  (DEMO demo_leads.csv / DEMO demo_onboarding.md)
  outreach_practice_prospects  demo=1  (Northside Physio Lab, Summit Sales Academy, ClearPath Coaching: fictional)
  ghl_contacts                 demo=1  (Ava Brooks ... Owen Clarke @example.com: fictional) + their ghl_opps / ghl_notes
  checkins                     demo=1
Queue items flagged demo=1 are listed, never deleted (they may be the owner's own practice-mode drafts; decide in the queue).

Usage:  .venv/bin/python scripts/purge_demo_rows.py [--data DIR] [--apply]"""
import argparse, shutil, sqlite3, sys, time
from pathlib import Path

TABLES = ["ws_files", "outreach_practice_prospects", "ghl_contacts", "checkins"]

def targets(data):
    out = []
    if (data / "operator.db").exists(): out.append(data / "operator.db")
    out += sorted((data / "tenants").glob("*/tenant.db"))
    return [p for p in out if p.name != "demo.db"]

def cols(c, t):
    return {r[1] for r in c.execute(f"PRAGMA table_info({t})")}

def scan(c):
    found = {}
    for t in TABLES + ["queue"]:
        if "demo" in cols(c, t):
            n = c.execute(f"SELECT count(*) FROM {t} WHERE demo=1").fetchone()[0]
            if n: found[t] = n
    if "contact_id" in cols(c, "ghl_opps") and "id" in cols(c, "ghl_contacts"):
        n = c.execute("SELECT count(*) FROM ghl_opps WHERE contact_id IN (SELECT id FROM ghl_contacts WHERE demo=1)").fetchone()[0]
        if n: found["ghl_opps (of sample contacts)"] = n
    return found

def purge(c):
    if "id" in cols(c, "ghl_contacts"):
        for t in ("ghl_opps", "ghl_notes"):
            if "contact_id" in cols(c, t):
                c.execute(f"DELETE FROM {t} WHERE contact_id IN (SELECT id FROM ghl_contacts WHERE demo=1)")
    for t in TABLES:
        if "demo" in cols(c, t): c.execute(f"DELETE FROM {t} WHERE demo=1")
    c.commit()

def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--data", default=str(Path(__file__).resolve().parent.parent / "data"))
    ap.add_argument("--apply", action="store_true")
    a = ap.parse_args(argv)
    data = Path(a.data)
    bdir = data / "backups" / time.strftime("purge_demo_%Y%m%d_%H%M%S")
    total = 0
    for p in targets(data):
        c = sqlite3.connect(p)
        try:
            f = scan(c)
            if not f: continue
            print(f"{p.relative_to(data)}: " + ", ".join(f"{k}={v}" for k, v in f.items()))
            total += sum(v for k, v in f.items() if k != "queue")
            if a.apply:
                dest = bdir / p.relative_to(data); dest.parent.mkdir(parents=True, exist_ok=True)
                src = sqlite3.connect(p); dst = sqlite3.connect(dest); src.backup(dst); dst.close(); src.close()
                purge(c)
        finally:
            c.close()
    print(("Deleted" if a.apply else "Would delete") + f" {total} sample rows" + (f"; backups in {bdir}" if a.apply and total else "")
          + ("" if a.apply else ". Re-run with --apply to delete (backs up first)."))
    return 0

if __name__ == "__main__":
    sys.exit(main())
