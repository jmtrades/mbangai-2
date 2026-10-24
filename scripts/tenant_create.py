"""Provision one isolated tenant (own SQLite DB, settings, users/RBAC, approval queue, KB folder, encrypted vault).
Every live switch starts OFF; the AI budget for a new client tenant starts at 0. Course KB scope is owner-only ('not for resale').
The owner password is generated and written to data/tenants/<id>/owner_password.txt (mode 600). It is NEVER printed.

  PYTHONPATH=. .venv/bin/python scripts/tenant_create.py <id> "<Name>" [--kind client|owner] [--kb-scope empty|own|course] [--owner boss]"""
import argparse, os, secrets, sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("id"); ap.add_argument("name")
    ap.add_argument("--kind", default="client", choices=("client", "owner"))
    ap.add_argument("--kb-scope", default=None, choices=("empty", "own", "course"))
    ap.add_argument("--owner", default="owner")
    a = ap.parse_args(argv)
    from operator_ai import tenancy
    pw = secrets.token_urlsafe(18)
    try: t = tenancy.provision(a.id, a.name, a.kind, a.kb_scope, owner_username=a.owner, owner_password=pw, by="cli:tenant_create")
    except tenancy.TenantError as e: print(f"refused: {e}"); return 2
    f = tenancy.tenant_dir(t["id"]) / "owner_password.txt"
    fd = os.open(f, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(fd, "w") as h: h.write(pw + "\n")
    print(f"tenant {t['id']} ({t['kind']}, kb_scope={t['kb_scope']}) created; owner '{a.owner}' password in {f} (mode 600, not printed)")
    print(f"workspace: /t/{t['id']}/...   Meta webhook: /t/{t['id']}/webhooks/meta   live switches: OFF")
    return 0

if __name__ == "__main__": sys.exit(main())
