"""Create (or reset the password of) the REAL owner account that can open the 'Live (owner)' workspace (users.demo=0).
The password comes from OPERATOR_LIVE_OWNER_PASSWORD, or is generated and written to data/live_owner_password.txt (mode 600).
It is NEVER printed. Usage: PYTHONPATH=. .venv/bin/python scripts/create_live_owner.py [username]"""
import os, secrets, sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from operator_ai import auth, config, db
user = (sys.argv[1] if len(sys.argv) > 1 else "owner-live").strip()
pw = os.environ.get("OPERATOR_LIVE_OWNER_PASSWORD") or secrets.token_urlsafe(18)
db.init(); auth.init()
if db.q("SELECT id FROM users WHERE username=?", (user,), one=True):
    db.x("UPDATE users SET pw=?, role='owner', demo=0 WHERE username=?", (auth.hashpw(pw), user)); act = "password reset"
else:
    auth.create_user(user, "owner", "Owner (live)", pw=pw, demo=False); act = "created"
if not os.environ.get("OPERATOR_LIVE_OWNER_PASSWORD"):
    f = Path(config.DATA_DIR) / "live_owner_password.txt"
    fd = os.open(f, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(fd, "w") as h: h.write(pw + "\n")
    print(f"{act}: user '{user}'; password written to {f} (mode 600, not printed)")
else: print(f"{act}: user '{user}'; password from OPERATOR_LIVE_OWNER_PASSWORD (not printed)")
db.audit("setup", "live_owner_" + act.split()[0], f"user:{user}", "non-demo owner")
