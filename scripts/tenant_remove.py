"""P6 item 9: remove a test client workspace from the Render shell (same rules as POST /api/owner/workspaces/{id}/remove).
  --list                      client workspaces with their status
  --suspend <id>              step 1: suspend (cancels its approvals, signs everyone out)
  --remove <id> --confirm <id> --by "<name>"   step 2: remove (registry rows out, folder moved to tenants/.removed/, not deleted)
Run as the app user:  setpriv --reuid=10001 --regid=10001 --clear-groups /app/.venv/bin/python /app/scripts/tenant_remove.py --list"""
import argparse, json, sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--list", action="store_true"); ap.add_argument("--suspend"); ap.add_argument("--remove")
    ap.add_argument("--confirm", default=""); ap.add_argument("--by", default="owner (shell)")
    a = ap.parse_args(argv)
    from operator_ai import tenancy, db, exec_hub
    if a.list:
        for t in tenancy.all_tenants():
            if t.get("kind") == "client": print(t["id"], t.get("status"), t.get("name") or "")
        return 0
    if a.suspend:
        t = tenancy.get(a.suspend)
        if not t or t.get("kind") != "client": print("no such client workspace"); return 2
        with tenancy.use(t):
            n = exec_hub.cancel_awaiting("cancelled")
            try: db.x("DELETE FROM sessions")
            except Exception: pass
            db.audit(a.by, "workspace_suspended", f"tenant:{a.suspend}", f"cancelled approvals={n} (shell)")
        print(json.dumps(tenancy.suspend(a.suspend, a.by))); return 0
    if a.remove:
        try: print(json.dumps(tenancy.remove(a.remove, a.confirm, by=a.by))); return 0
        except tenancy.TenantError as e: print("refused:", e); return 2
    ap.print_help(); return 1

if __name__ == "__main__":
    sys.exit(main())
