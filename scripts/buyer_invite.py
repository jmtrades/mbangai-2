"""Owner-only CLI: make a one-time buyer invite code (or list access requests). Nothing is emailed; you hand the code over yourself.
  .venv/bin/python scripts/buyer_invite.py new "note about who it's for" [days]   -> writes the code to data/invites/<stamp>.txt (0600)
  .venv/bin/python scripts/buyer_invite.py requests                               -> access requests waiting for review"""
import os, sys, time
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from operator_ai import buyer, tenancy, config

if __name__ == "__main__":
    cmd = sys.argv[1] if len(sys.argv) > 1 else "help"
    if cmd == "new":
        note = sys.argv[2] if len(sys.argv) > 2 else ""; days = int(sys.argv[3]) if len(sys.argv) > 3 else 30
        code = buyer.new_invite(note, days, "cli")
        d = Path(config.DATA_DIR) / "invites"; d.mkdir(exist_ok=True, mode=0o700)
        f = d / f"invite_{time.strftime('%Y%m%d_%H%M%S')}.txt"; f.write_text(code + "\n"); os.chmod(f, 0o600)
        print(f"invite saved to {f} (valid {days} days, one use). Not printed here; hand it over yourself.")
    elif cmd == "requests":
        for r in tenancy.reg_exec("SELECT id,name,business,created,status FROM access_requests ORDER BY created DESC LIMIT 50"):
            print(r["id"], time.strftime("%Y-%m-%d %H:%M", time.localtime(r["created"])), r["status"], r["business"] or "-", "|", r["name"])
    else: print(__doc__)
