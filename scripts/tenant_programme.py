"""Owner switch: mark a member workspace as a programme member (MBang AI voice, programme lessons applied and cited by lesson name), as
neutral, or clear the mark so the sign-up path decides again (community code = programme member). Same as POST
/api/owner/workspaces/{tid}/programme. Run in the Render shell as the app user so no root-owned files are made:

    setpriv --reuid=10001 --regid=10001 --clear-groups /app/.venv/bin/python scripts/tenant_programme.py <workspace id> on|off|clear
    setpriv --reuid=10001 --regid=10001 --clear-groups /app/.venv/bin/python scripts/tenant_programme.py --list
"""
import argparse, sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))


def main(argv=None):
    ap = argparse.ArgumentParser(); ap.add_argument("tid", nargs="?"); ap.add_argument("state", nargs="?", choices=["on", "off", "clear"])
    ap.add_argument("--list", action="store_true"); ap.add_argument("--by", default="owner-shell")
    a = ap.parse_args(argv)
    from operator_ai import tenancy
    if a.list or not a.tid:
        for t in tenancy.all_tenants():
            if t.get("kind") != "client": continue
            sg = tenancy.reg_exec("SELECT via FROM signups WHERE tid=?", (t["id"],)) or []
            print(f"{t['id']:<28} {str(t.get('name'))[:30]:<30} joined via={','.join(sorted({str(s['via']) for s in sg})) or '-':<10} "
                  f"mark={tenancy.programme_mark(t['id'])!s:<5} programme member={tenancy._effective_programme(t)}")
        return 0
    if not a.state: ap.error("give on, off or clear")
    try: r = tenancy.set_programme(a.tid, {"on": True, "off": False, "clear": None}[a.state], by=a.by)
    except tenancy.TenantError as e: print("error:", e); return 1
    print(f"{r['id']}: mark={r['programme']} -> programme member now: {r['effective']}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
