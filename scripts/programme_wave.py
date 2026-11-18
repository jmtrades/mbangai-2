"""P9 #5 owner command: turn programme access on for one invite wave, from an email list (one address per line, or a CSV with an
email column). DRY RUN by default: prints who would change and changes nothing. Same as POST /api/owner/programme-wave.

Render shell, as the app user (dry run first):
    setpriv --reuid=10001 --regid=10001 --clear-groups /app/.venv/bin/python /app/scripts/programme_wave.py --emails /data/wave1.txt
    setpriv --reuid=10001 --regid=10001 --clear-groups /app/.venv/bin/python /app/scripts/programme_wave.py --emails /data/wave1.txt --apply --ok-from-junior

New self sign-ups follow PROGRAMME_DEFAULT_FOR_NEW_MEMBERS (env, default off). This script never changes that setting."""
import argparse, re, sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
EMAIL = re.compile(r"[\w.+'-]+@[\w-]+(?:\.[\w-]+)+")


def read_emails(text): return sorted({m.group(0).lower() for m in EMAIL.finditer(text or "")})


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--emails", required=True); ap.add_argument("--apply", action="store_true"); ap.add_argument("--ok-from-junior", action="store_true")
    ap.add_argument("--by", default="owner-shell")
    a = ap.parse_args(argv)
    if a.apply and not a.ok_from_junior: print("--apply needs --ok-from-junior (Junior decides programme access)."); return 2
    emails = read_emails(Path(a.emails).read_text(encoding="utf-8"))
    from operator_ai import tenancy
    res = tenancy.programme_wave(emails, apply=a.apply, by=a.by)
    print(f"PROGRAMME_DEFAULT_FOR_NEW_MEMBERS = {'on' if tenancy.programme_default_for_new() else 'off'} (unchanged)")
    for r in res["rows"]: print(f"{r['email']:<40} {str(r['workspace']):<30} {r['action']}")
    print(("DRY RUN: nothing changed. " if res["dry_run"] else "APPLIED. ") + f"{res['changed']} workspace(s) {'would change' if res['dry_run'] else 'changed'}.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
