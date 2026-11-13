"""Give back the credits a FAILED render kept (fix prompt 13 Nov, P0 ads item 4). Before that fix an in-house render took its
media_render credits up front and kept them when no file came back. This finds those charges by job id in one member workspace and
returns them to the lots they came from. Dry run unless --apply. Only refunds a job that delivered no file; each charge is refunded at
most once (idempotent ledger key). Run in the Render shell as the app user:

    setpriv --reuid=10001 --regid=10001 --clear-groups /app/.venv/bin/python scripts/refund_render.py --who stress12b-fitness --job hf1794534636924287 --job hf1794534728465625
    ... same command with --apply to do it
"""
import argparse, json, sys, time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))


def _find(who):
    from operator_ai import tenancy
    who = (who or "").lower(); out = []
    for t in tenancy.all_tenants():
        if t.get("kind") != "client": continue
        users = [str(s.get("username") or "") for s in (tenancy.reg_exec("SELECT username FROM signups WHERE tid=?", (t["id"],)) or [])]
        try:
            from operator_ai import db
            with tenancy.use(t["id"]): users += [str(r["username"]) for r in db.q("SELECT username FROM users") or []]
        except Exception: pass
        if who in t["id"].lower() or who in str(t.get("name") or "").lower() or any(who in u.lower() for u in users): out.append(t["id"])
    return out


def refund(tid, jobs, apply=False, by="owner-shell"):
    from operator_ai import tenancy, db, credits, creative_jobs as cj, credit_lots as L
    rows = []
    with tenancy.use(tid):
        if not credits._v2(): return [{"job": j, "result": "skipped: this workspace is not on the v2 ledger; refund by hand"} for j in jobs]
        for jid in jobs:
            j = cj._load().get(jid) or {}
            if j and j.get("tenant") not in (None, tid):
                rows.append({"job": jid, "result": "skipped: that job belongs to another workspace"}); continue
            if j.get("status") == "done" and j.get("file"):
                rows.append({"job": jid, "result": "skipped: that job delivered a file"}); continue
            hs = db.q("SELECT * FROM credit_holds WHERE detail LIKE ? AND kind='media_render' ORDER BY ts", (f"%{jid}%",)) or []
            if not hs: rows.append({"job": jid, "result": "no charge found for this job"}); continue
            for h in hs:
                if h["status"] != "committed":
                    rows.append({"job": jid, "hold": h["id"], "credits": h["amount"], "result": f"nothing to refund (hold is {h['status']})"}); continue
                if not apply:
                    rows.append({"job": jid, "hold": h["id"], "credits": h["amount"], "result": "would refund (dry run)"}); continue
                with credits._lock:
                    with L.txn() as c:
                        back = L.restore(c, json.loads(h["parts"] or "[]"), "refund:" + h["id"], kind="refund", hold_id=h["id"],
                                         detail=f"refund: render {jid} delivered no file", reason="failed render (fix 13 Nov)")
                        c.execute("UPDATE credit_holds SET status='refunded', detail=? WHERE id=? AND status='committed'",
                                  (f"{h['detail']} | refunded {time.strftime('%Y-%m-%d')}: no file delivered"[:200], h["id"]))
                db.audit(by, "credits_refund", f"hold:{h['id']}", f"refunded {back:g} credits for failed render {jid}")
                rows.append({"job": jid, "hold": h["id"], "credits": back, "result": "refunded"})
        bal = credits.balance()
    return rows, {"balance": bal.get("balance"), "reserved": bal.get("reserved")}


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--tenant"); ap.add_argument("--who", help="part of the workspace id, name or a username in it")
    ap.add_argument("--job", action="append", default=[]); ap.add_argument("--apply", action="store_true")
    a = ap.parse_args(argv)
    tids = [a.tenant] if a.tenant else _find(a.who) if a.who else []
    if len(tids) != 1: print("need exactly one workspace; matched:", tids or "none"); return 1
    if not a.job: print("give at least one --job hf..."); return 1
    out = refund(tids[0], a.job, apply=a.apply)
    rows, bal = out if isinstance(out, tuple) else (out, {})
    print(f"workspace {tids[0]}{'' if a.apply else '  (DRY RUN: add --apply to refund)'}")
    for r in rows: print("  ", json.dumps(r))
    if bal: print(f"   balance now {bal['balance']} credits, reserved {bal['reserved']}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
