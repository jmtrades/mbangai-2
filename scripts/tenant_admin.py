"""Box-only tenant administration. The ONLY place live switches and the Meta ad-account allowlist can change: they are refused
over HTTP (main app /api/settings -> 403; tenant connections API rejects unknown fields). Every change is audited in the tenant DB.

Turning a switch ON needs --juniors-yes "<when/where Junior said yes, verbatim>"; turning OFF never needs anything.

  status   <tenant>
  switch   <tenant> meta|calendar on|off [--juniors-yes "..."]
  allow    <tenant> act_123 [--juniors-yes "..."]      add an ad account to the allowlist
  disallow <tenant> act_123
  scope    <tenant> empty|own|course                   (course: owner tenant only)
  suspend  <tenant>
  list
  billing-flag <flag> on|off [--juniors-yes "..."]     owner-database billing flag (settings.BILLING_FLAGS)
  platform-send on|off [--juniors-yes "..."]
  autodial-calls on|off [--juniors-yes "..."]          Auto-dial platform calling switch (owner database; calls still need each CRM ready)           d1 platform sending MASTER switch (owner database, settings.SEND_FLAGS)
  signoff  <name> "<note>" --juniors-yes "..."          record a launch sign-off (settings.SIGNOFF_FLAGS): legal review,
                                                       accountant VAT, Stripe Tax, Stripe account. A human records these; never an agent."""
import argparse, json, sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
KEYS = {"meta": "live_meta_enabled", "calendar": "live_calendar_enabled", "phone": "live_phone_enabled", "sms": "live_sms_enabled",
        "telegram": "live_telegram_enabled", "slack": "live_slack_enabled", "whatsapp": "live_whatsapp_enabled", "ghl": "live_ghl_enabled",
        "voice": "live_voice_enabled", "voice_clone": "live_voice_clone_enabled", "web_read": "live_web_read_enabled"}

def status(tid):
    from operator_ai import tenancy, settings, connections
    from operator_ai.live import meta, gcal
    with tenancy.use(tid) as t:
        return {"tenant": t["id"], "kind": t["kind"], "kb_scope": t["kb_scope"], "status": t["status"],
                "live_meta_enabled": settings.get("live_meta_enabled", False), "live_calendar_enabled": settings.get("live_calendar_enabled", False),
                "meta_allowlist": settings.get("meta_allowlist", []) or [], **{k: settings.get(k, False) for k in settings.LIVE_SWITCHES}, "meta_gates": meta.gates(), "calendar_gates": gcal.gates(),
                "connections": {c: [f["id"] for f in connections.status(c)[0]["fields"] if f.get("set")] for c in ("meta_ads", "google_calendar")}}

def main(argv=None):
    ap = argparse.ArgumentParser(description="Box-only tenant admin (live switches, allowlist)")
    ap.add_argument("cmd", choices=("status", "switch", "allow", "disallow", "scope", "suspend", "list", "billing-flag", "signoff", "platform-send", "autodial-calls"))
    ap.add_argument("args", nargs="*"); ap.add_argument("--juniors-yes", default="")
    a = ap.parse_args(argv)
    from operator_ai import tenancy, settings, db
    if a.cmd == "list":
        for t in tenancy.all_tenants(): print(f"{t['id']:<20} {t['kind']:<7} kb={t['kb_scope']:<6} {t['status']}")
        return 0
    yes = a.juniors_yes.strip()
    if a.cmd == "autodial-calls":   # Auto-dial: box-only platform switch for AI setter calls through members' CRMs (owner database)
        if len(a.args) != 1 or a.args[0] not in ("on", "off"): print("usage: autodial-calls on|off"); return 2
        on = a.args[0] == "on"
        if on and len(yes) < 8: print("refused: turning Auto-dial calling on needs --juniors-yes \"<when/where Junior said yes>\""); return 2
        with db.use(db.DB):
            settings.put("autodial_calls_enabled", on, by="cli:tenant_admin")
            db.audit("cli:tenant_admin", f"autodial_calls_{a.args[0]}", "setting:autodial_calls_enabled", json.dumps({"juniors_yes": yes} if on else {}))
        print(f"owner: autodial_calls_enabled = {on}"); return 0
    if a.cmd == "platform-send":   # d1: box-only master kill switch for platform sending (owner database)
        if len(a.args) != 1 or a.args[0] not in ("on", "off"): print("usage: platform-send on|off"); return 2
        on = a.args[0] == "on"
        if on and len(yes) < 8: print("refused: turning platform sending on needs --juniors-yes \"<when/where Junior said yes>\""); return 2
        with db.use(db.DB):
            settings.put(settings.SEND_FLAGS[0], on, by="cli:tenant_admin")
            db.audit("cli:tenant_admin", f"platform_send_master_{a.args[0]}", f"setting:{settings.SEND_FLAGS[0]}", json.dumps({"juniors_yes": yes} if on else {}))
        print(f"owner: {settings.SEND_FLAGS[0]} = {on}"); return 0
    if a.cmd in ("billing-flag", "signoff"):   # owner database, no tenant
        import time
        if a.cmd == "billing-flag":
            if len(a.args) != 2 or a.args[0] not in settings.BILLING_FLAGS or a.args[1] not in ("on", "off"):
                print("usage: billing-flag " + "|".join(settings.BILLING_FLAGS) + " on|off"); return 2
            on = a.args[1] == "on"
            if on and len(yes) < 8: print("refused: turning a billing flag on needs --juniors-yes \"<when/where Junior said yes>\""); return 2
            with db.use(db.DB):
                settings.put(a.args[0], on, by="cli:tenant_admin")
                db.audit("cli:tenant_admin", f"billing_flag_{a.args[1]}", f"setting:{a.args[0]}", json.dumps({"juniors_yes": yes} if on else {}))
            print(f"owner: {a.args[0]} = {on}"); return 0
        keys = [k for k in settings.SIGNOFF_FLAGS if k.endswith("_at")]
        if len(a.args) != 2 or a.args[0] not in keys or len(a.args[1].strip()) < 4: print("usage: signoff " + "|".join(keys) + ' "<who signed off, and where it is recorded>"'); return 2
        if len(yes) < 8: print("refused: a sign-off needs --juniors-yes \"<when/where Junior confirmed it>\""); return 2
        with db.use(db.DB):
            settings.put(a.args[0], time.time(), by="cli:tenant_admin")
            if a.args[0] == "legal_reviewed_at": settings.put("legal_reviewer_note", a.args[1].strip()[:300], by="cli:tenant_admin")
            db.audit("cli:tenant_admin", "launch_signoff", f"setting:{a.args[0]}", json.dumps({"note": a.args[1].strip()[:300], "juniors_yes": yes}))
        print(f"owner: {a.args[0]} recorded"); return 0
    if not a.args: print("refused: tenant id required"); return 2
    tid, rest = a.args[0], a.args[1:]
    if not tenancy.get(tid): print(f"refused: unknown tenant {tid}"); return 2
    def need_yes():
        if len(yes) < 8: print("refused: turning anything live needs --juniors-yes \"<when/where Junior said yes>\""); return False
        return True
    if a.cmd == "status": print(json.dumps(status(tid), indent=2)); return 0
    if a.cmd == "suspend": tenancy.suspend(tid, by="cli:tenant_admin"); print(f"{tid} suspended"); return 0
    if a.cmd == "scope":
        try: tenancy.set_kb_scope(tid, rest[0], by="cli:tenant_admin"); print(f"{tid} kb_scope={rest[0]}"); return 0
        except (tenancy.TenantError, IndexError) as e: print(f"refused: {e}"); return 2
    with tenancy.use(tid):
        if a.cmd == "switch":
            if len(rest) != 2 or rest[0] not in KEYS or rest[1] not in ("on", "off"): print("usage: switch <tenant> " + "|".join(KEYS) + " on|off"); return 2
            on = rest[1] == "on"
            if on and not need_yes(): return 2
            settings.put(KEYS[rest[0]], on, by="cli:tenant_admin")
            db.audit("cli:tenant_admin", f"live_switch_{'on' if on else 'off'}", f"setting:{KEYS[rest[0]]}", json.dumps({"juniors_yes": yes} if on else {}))
            print(f"{tid}: {KEYS[rest[0]]} = {on}"); return 0
        if a.cmd in ("allow", "disallow"):
            if len(rest) != 1 or not rest[0].startswith("act_") or not rest[0][4:].isdigit(): print("usage: allow|disallow <tenant> act_<digits>"); return 2
            if a.cmd == "allow" and not need_yes(): return 2
            al = set(settings.get("meta_allowlist", []) or [])
            al = al | {rest[0]} if a.cmd == "allow" else al - {rest[0]}
            settings.put("meta_allowlist", sorted(al), by="cli:tenant_admin")
            db.audit("cli:tenant_admin", f"meta_allowlist_{a.cmd}", f"ad_account:{rest[0]}", json.dumps({"juniors_yes": yes} if a.cmd == "allow" else {}))
            print(f"{tid}: allowlist = {sorted(al)}"); return 0
    return 2

if __name__ == "__main__": sys.exit(main())
