"""Owner CLI for the platform ad kill switch + caps (the only non-UI way to change live ad_safety.json).

  python scripts/ad_safety_cli.py status
  python scripts/ad_safety_cli.py freeze   --by <owner-name>
  python scripts/ad_safety_cli.py unfreeze --by <owner-name> --yes-i-am-the-owner

Every change goes through spend_guard.set_config(via="owner_cli"), which writes an ad_safety_audit.jsonl entry.
Refused (live_guard) when run from a test/smoke/eval context. Unfreezing needs the explicit flag and an interactive TTY."""
import argparse, json, os, sys
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from operator_ai import spend_guard as SG

def main(argv=None):
    ap = argparse.ArgumentParser(); ap.add_argument("cmd", choices=["status", "freeze", "unfreeze"])
    ap.add_argument("--by", default=""); ap.add_argument("--yes-i-am-the-owner", action="store_true")
    a = ap.parse_args(argv)
    if a.cmd == "status":
        c = SG.config_all(); print(json.dumps({"frozen_all": bool(c.get("frozen")), "caps_all": c.get("caps") or {}}, indent=1)); return 0
    if not a.by.strip(): print("--by <owner name> is required (it goes in the audit log)"); return 2
    if a.cmd == "unfreeze" and not (a.yes_i_am_the_owner and sys.stdin.isatty()):
        print("Unfreezing re-enables ad writes platform-wide: needs --yes-i-am-the-owner from an interactive terminal."); return 2
    SG.set_config(f"cli:{a.by.strip()}", via="owner_cli", frozen_all=(a.cmd == "freeze"))
    print(f"ad kill switch {'FROZEN' if a.cmd == 'freeze' else 'unfrozen'} (audited)"); return 0

if __name__ == "__main__": sys.exit(main())
