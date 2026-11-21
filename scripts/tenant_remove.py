"""Remove test client workspaces from the Render shell (same rules as POST /api/owner/workspaces/{id}/remove).

D3 / J4 (CLAUDE_MASTER_FINAL): with no arguments this is a DRY RUN. It lists every test workspace (tenancy.is_test: the owner's
"test" mark, or an id/name such as qa-..., test-..., "TEST ... DELETE ME", "QA LIVETEST", "(test 2)") and what removing it would
take away. Nothing is changed.

  (no arguments) / --dry-run  list the test workspaces that WOULD go, with users, sign-ins and data size. Changes nothing.
  --tests --apply --confirm "remove N test workspaces" --by "<name>"
                              really remove them: each one is suspended (approvals cancelled, everyone signed out), then removed
                              (registry rows out, folder MOVED to tenants/.removed/, not deleted). N must be the number the dry
                              run printed; without --confirm it asks you to type that sentence.
  --list                      every client workspace with its status and whether it counts as a test workspace
  --suspend <id>              one workspace, step 1: suspend
  --remove <id> --confirm <id> --by "<name>"   one workspace, step 2: remove (after --suspend)

Run as the app user:  setpriv --reuid=10001 --regid=10001 --clear-groups /app/.venv/bin/python /app/scripts/tenant_remove.py"""
import argparse, json, sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))


def _size(p):
    try: return sum(f.stat().st_size for f in Path(p).rglob("*") if f.is_file())
    except OSError: return 0


def candidates():
    """Read-only: the test client workspaces and what removing each would take away."""
    from operator_ai import tenancy
    out = []
    for t in tenancy.all_tenants():
        if t.get("kind") != "client" or t.get("legacy") or not tenancy.is_test(t): continue
        logins = tenancy.reg_exec("SELECT username FROM logins WHERE tid=?", (t["id"],)) or []
        out.append({"id": t["id"], "name": t.get("name") or "", "status": t.get("status"), "created": t.get("created"),
                    "test_mark": tenancy.test_mark(t["id"]), "sign_ins": sorted(r["username"] for r in logins),
                    "data_bytes": _size(tenancy.tenant_dir(t["id"]))})
    return out


def phrase(n): return f"remove {n} test workspaces"


def remove_tests(confirm, by, ask=input):
    """The real run. Refuses unless `confirm` is exactly phrase(<number of test workspaces right now>)."""
    from operator_ai import tenancy, db, exec_hub
    rows = candidates()
    want = phrase(len(rows))
    if confirm is None and sys.stdin.isatty(): confirm = ask(f'Type "{want}" to go ahead: ').strip()
    if (confirm or "").strip() != want: return {"removed": [], "refused": f'confirmation must be exactly "{want}"'}
    done = []
    for r in rows:
        t = tenancy.get(r["id"])
        if not t: continue
        if t.get("status") != "suspended":
            with tenancy.use(t):
                n = exec_hub.cancel_awaiting("cancelled")
                try: db.x("DELETE FROM sessions")
                except Exception: pass
                db.audit(by, "workspace_suspended", f"tenant:{r['id']}", f"cancelled approvals={n} (shell, test workspace removal)")
            tenancy.suspend(r["id"], by)
        done.append(tenancy.remove(r["id"], r["id"], by=by))
    return {"removed": done}


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--list", action="store_true"); ap.add_argument("--dry-run", action="store_true")
    ap.add_argument("--tests", action="store_true"); ap.add_argument("--apply", action="store_true")
    ap.add_argument("--suspend"); ap.add_argument("--remove")
    ap.add_argument("--confirm", default=None); ap.add_argument("--by", default="owner (shell)")
    a = ap.parse_args(argv)
    from operator_ai import tenancy, db, exec_hub
    if a.list:
        for t in tenancy.all_tenants():
            if t.get("kind") == "client": print(t["id"], t.get("status"), "TEST" if tenancy.is_test(t) else "real", t.get("name") or "")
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
        try: print(json.dumps(tenancy.remove(a.remove, a.confirm or "", by=a.by))); return 0
        except tenancy.TenantError as e: print("refused:", e); return 2
    if a.tests and a.apply:
        r = remove_tests(a.confirm, a.by)
        print(json.dumps(r, indent=1))
        return 0 if not r.get("refused") else 2
    # default: dry run (also --dry-run, and --tests without --apply)
    rows = candidates()
    print(f"DRY RUN: nothing is changed. {len(rows)} test workspace(s) would be suspended and removed "
          f"(folders moved to tenants/.removed/, not deleted):")
    for r in rows:
        print(f"  {r['id']:<28} {r['status'] or '-':<10} {r['name'][:40]:<40} sign-ins={len(r['sign_ins'])} data={r['data_bytes'] // 1024} KB"
              f"{' (owner marked test)' if r['test_mark'] else ''}")
    if rows: print(f'To really remove them: --tests --apply --confirm "{phrase(len(rows))}" --by "<your name>"')
    return 0


if __name__ == "__main__":
    sys.exit(main())
