#!/usr/bin/env python3
"""Billing v2 migration (B14): convert every client workspace's billing-v1 wallet into credit lots.

  python scripts/migrate_billing_v2.py                 # dry run (the default): report only, nothing changes
  python scripts/migrate_billing_v2.py --apply         # full state backup, per-tenant DB copies, then convert + verify_ledger
  python scripts/migrate_billing_v2.py --rollback DIR  # put back the per-tenant DB copies taken by an --apply run

Per tenant and idempotent (a migrated workspace is skipped). Balances are preserved exactly: allowance left -> an allowance lot
expiring at the cycle end; top-up left -> a top-up lot expiring 12 months from the migration; price_book_version stamped; old
ledger rows are kept as they are (the ledger is append-only) and one 'migrate' row records the conversion; verify_ledger() must
pass afterwards or the tenant is reported as failed. The owner workspace is never charged and is skipped. No network, no Stripe.
Stop the app before --apply / --rollback.
"""
import argparse, json, sqlite3, sys, time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path: sys.path.insert(0, str(ROOT))


def _tenants():
    from operator_ai import tenancy
    return [t for t in tenancy.all_tenants() if t.get("kind") != "owner" and t.get("status") == "active"]


def _plan_for(t, now):
    from operator_ai import tenancy, db, credit_lots as L
    with tenancy.use(t):
        p = Path(tenancy.db_path(t))
        if not p.exists(): return None, "no database"
        c = db.conn()
        try:
            tabs = {r[0] for r in c.execute("SELECT name FROM sqlite_master WHERE type='table'")}
            if "credit_wallet" not in tabs: return None, "no wallet"
            if "credit_lots" not in tabs: return _plan_v1(c, now), None   # never touched by v2: read-only plan, no schema change
            return L.migrate_plan(c, now), None
        finally:
            try: c.close()
            except Exception: pass


def _plan_v1(c, now):
    """The same plan as credit_lots.migrate_plan for a database that has never seen billing v2 (no lots table, no new columns)."""
    from operator_ai import price_book
    w = c.execute("SELECT * FROM credit_wallet WHERE id=1").fetchone()
    if not w: return None
    w = dict(w); b = price_book.current(); days = int(b.get("topup_expiry_days") or 365)
    holds = [dict(h) for h in c.execute("SELECT * FROM credit_holds WHERE status='held'").fetchall()]         if c.execute("SELECT 1 FROM sqlite_master WHERE name='credit_holds'").fetchone() else []
    n = c.execute("SELECT COUNT(*) FROM credit_ledger").fetchone()[0] if c.execute("SELECT 1 FROM sqlite_master WHERE name='credit_ledger'").fetchone() else 0
    return {"plan": w["plan"], "allowance": round(float(w["allowance_left"] or 0), 4), "allowance_expires": w["cycle_end"],
            "topup": round(float(w["topup_left"] or 0), 4), "topup_expires": round(now + days * 86400, 3),
            "legacy_holds": [{"id": h["id"], "amount": h["amount"], "from_allow": h["from_allow"], "from_topup": h["from_topup"]} for h in holds],
            "legacy_ledger_rows": n, "price_book_version": b["version"]}


def _copy_db(src, dest):
    dest.parent.mkdir(parents=True, exist_ok=True)
    s = sqlite3.connect(str(src)); d = sqlite3.connect(str(dest))
    try: s.backup(d)
    finally: d.close(); s.close()


def full_backup(out_dir):
    """The whole-state archive through scripts/state_backup.py (Package 43). Returns its path."""
    sys.path.insert(0, str(ROOT / "scripts"))
    import state_backup
    from operator_ai import config
    arc, _man = state_backup.backup(config.DATA_DIR, out_dir)
    return str(arc)


def run(apply=False, out=None, now=None, backup=full_backup, log=print):
    from operator_ai import tenancy, db, credit_lots as L
    from operator_ai import config
    now = now or time.time()
    out = Path(out or Path(config.DATA_DIR) / "billing_migration" / time.strftime("%Y%m%d_%H%M%S", time.gmtime(now)))
    report = {"mode": "apply" if apply else "dry-run", "at": now, "tenants": [], "backup": None, "copies": str(out / "tenant_dbs")}
    todo = []
    for t in _tenants():
        plan, why = _plan_for(t, now)
        row = {"tenant": t["id"], "plan": plan, "skip": why or (None if plan else "already migrated")}
        report["tenants"].append(row)
        if plan: todo.append((t, row))
    if apply and todo:
        out.mkdir(parents=True, exist_ok=True)
        report["backup"] = backup(out)
        for t, row in todo:
            _copy_db(tenancy.db_path(t), out / "tenant_dbs" / f"{t['id']}.db")
        for t, row in todo:
            with tenancy.use(t):
                L.init()
                before = db.q("SELECT allowance_left, topup_left FROM credit_wallet WHERE id=1", one=True)
                with L.txn() as c: L.migrate_wallet(c, t["id"], now)
                after = db.q("SELECT allowance_left, topup_left FROM credit_wallet WHERE id=1", one=True)
                v = L.verify_ledger()
                same = abs(before["allowance_left"] - after["allowance_left"]) < 1e-6 and abs(before["topup_left"] - after["topup_left"]) < 1e-6
                row.update(applied=True, verify=v, balance_preserved=same, ok=bool(v["ok"] and same))
                db.audit("system", "billing_v2_migrated", "wallet", json.dumps({"ok": row["ok"], "wallet": v["wallet"]}))
    report["ok"] = all(r.get("ok", True) for r in report["tenants"])
    if apply or todo:
        out.mkdir(parents=True, exist_ok=True)
        (out / ("report_apply.json" if apply else "report_dry_run.json")).write_text(json.dumps(report, indent=1, default=str))
    log(f"billing v2 migration ({report['mode']}): {len(report['tenants'])} client workspace(s), {len(todo)} to convert, ok={report['ok']}")
    for r in report["tenants"]:
        p = r["plan"]
        log(f"  {r['tenant']}: " + (f"skip ({r['skip']})" if not p else
            f"allowance {p['allowance']:g} -> lot until {p['allowance_expires']:.0f}; top-up {p['topup']:g} -> lot until {p['topup_expires']:.0f}; "
            f"{len(p['legacy_holds'])} open hold(s)" + (f"; verify ok={r['ok']}" if r.get("applied") else "")))
    return report


def rollback(copies_dir, log=print):
    """Put back the tenant databases copied before --apply (the app must be stopped)."""
    from operator_ai import tenancy
    d = Path(copies_dir); d = d / "tenant_dbs" if (d / "tenant_dbs").is_dir() else d
    done = []
    for f in sorted(d.glob("*.db")):
        t = tenancy.get(f.stem)
        if not t: log(f"  {f.stem}: unknown tenant, skipped"); continue
        _copy_db(f, Path(tenancy.db_path(t)))   # SQLite online backup onto the live file: WAL-safe, replaces every page
        done.append(f.stem); log(f"  {f.stem}: restored")
    return done


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--apply", action="store_true", help="convert (after a full backup); without it this is a dry run")
    ap.add_argument("--dry-run", action="store_true", help="report only (the default)")
    ap.add_argument("--out", help="where the reports and DB copies go (default DATA_DIR/billing_migration/<ts>)")
    ap.add_argument("--rollback", metavar="DIR", help="restore the tenant DB copies from an --apply run")
    a = ap.parse_args(argv)
    if a.rollback: rollback(a.rollback); return 0
    r = run(apply=a.apply and not a.dry_run, out=a.out)
    return 0 if r["ok"] else 1


if __name__ == "__main__":
    sys.exit(main())
