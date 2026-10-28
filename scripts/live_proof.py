"""LIVE PROOF: runs the real chain once, for one tenant, against the REAL Meta and Google APIs. NOT RUN YET. It needs Junior's yes.

It REFUSES unless every condition holds:
  * the tenant's live_meta_enabled AND live_calendar_enabled are ON (flipped only on the box: scripts/tenant_admin.py),
  * the ad account is on the tenant's allowlist and the Meta token + app secret are in the tenant's vault,
  * a Google OAuth client + refresh token are in the tenant's vault,
  * --leadgen-id names a real lead (Meta's Lead Ads Testing Tool makes a test lead on your own page),
  * --attendee is a test inbox you own and is not on the never-invite list (Junior's personal addresses are refused),
  * --confirm is exactly "JUNIOR SAID YES".

What it does (read-only on Meta; one approval-gated invite on Google):
  1. Meta: reads the ad account and 7-day ad-set insights (no writes).
  2. Signs the leadgen webhook payload with the tenant's real app secret and feeds it to the SAME ingest path the webhook uses.
  3. Fetches + qualifies the lead (real Graph API), queues the follow-up (approval queue; nothing delivered).
  4. Records a reply, reads real free slots (Google freeBusy), proposes the invite -> APPROVAL QUEUE. It STOPS there.
     Junior taps Approve in /t/<tenant>/queue (owner only); only then is the event created with an invite.
It never approves anything itself, never creates or activates ads, and never prints a secret.

  PYTHONPATH=. .venv/bin/python scripts/live_proof.py --tenant <id> --ad-account act_123 --leadgen-id 123 \
      --attendee test-inbox@yourdomain.example --confirm "JUNIOR SAID YES\""""
import argparse, json, sys, time
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
CONFIRM = "JUNIOR SAID YES"

def preflight(tid, account, attendee, confirm, leadgen_id):
    """Returns a list of refusal reasons (empty = may run). Never makes a network call."""
    from operator_ai import tenancy
    from operator_ai.live import meta, gcal
    r = []
    t = tenancy.get(tid or "")
    if not t: return [f"unknown tenant {tid!r}"]
    if t["status"] != "active": return [f"tenant {tid} is {t['status']}"]
    with tenancy.use(tid):
        r += meta.gates(account)["reasons"]
        if not account: r.append("--ad-account is required")
        r += gcal.gates()["reasons"]
        try: gcal.check_attendee(attendee)
        except gcal.BlockedAttendee as e: r.append(f"attendee refused: {e}")
    if not (leadgen_id or "").isdigit(): r.append("--leadgen-id must be a real Meta lead id (digits)")
    if confirm != CONFIRM: r.append(f'--confirm must be exactly "{CONFIRM}" (only after Junior says yes directly)')
    return r

def run(tid, account, leadgen_id, attendee):
    from operator_ai import tenancy, connections, chain, db
    from operator_ai.live import meta, gcal
    out = {"tenant": tid, "steps": []}
    with tenancy.use(tid):
        c = meta.client_for_tenant(account)
        acc = c.ad_account(account); out["steps"].append({"meta_account": {k: acc.get(k) for k in ("id", "name", "account_status_label", "currency")}})
        ins = c.insights(account, level="adset"); out["steps"].append({"meta_insights_rows": len(ins)})
        page = connections.get("meta_ads", "page_id") or "page"
        raw = json.dumps({"object": "page", "entry": [{"id": page, "time": int(time.time()), "changes": [{"field": "leadgen",
                          "value": {"leadgen_id": str(leadgen_id), "page_id": page}}]}]}).encode()
        out["steps"].append({"webhook": chain.ingest_webhook(raw, meta.sign(raw, connections.get("meta_ads", "app_secret")))})
        out["steps"].append({"processed": chain.process_pending()})
        L = db.q("SELECT id, tier, stage FROM chain_leads WHERE leadgen_id=?", (str(leadgen_id),), one=True)
        if not L: out["stopped"] = "lead was not fetched (see chain_inbox.last_error)"; return out
        out["steps"].append({"lead": dict(L)})
        rep = chain.record_reply(L["id"], "Live proof: test reply recorded on the box", by="cli:live_proof")
        slots = rep.get("slots") or []
        if not slots: out["stopped"] = "no free slots in the next 10 days"; return out
        p = chain.propose_booking(L["id"], slots[0]["start"], attendee, by="cli:live_proof")
        out["steps"].append({"invite_proposed": p})
        out["stopped"] = f"at the approval queue: open /t/{tid}/queue and approve item {p['queue_id']} (owner tap). Nothing was sent."
    return out

def main(argv=None):
    ap = argparse.ArgumentParser(description="Live proof (refuses while switches are off)")
    ap.add_argument("--tenant", required=True); ap.add_argument("--ad-account", default="")
    ap.add_argument("--leadgen-id", default=""); ap.add_argument("--attendee", default=""); ap.add_argument("--confirm", default="")
    a = ap.parse_args(argv)
    reasons = preflight(a.tenant, a.ad_account, a.attendee, a.confirm, a.leadgen_id)
    if reasons:
        print("REFUSED: live proof will not run:"); [print(f"  - {x}") for x in reasons]; return 3
    print(json.dumps(run(a.tenant, a.ad_account, a.leadgen_id, a.attendee), indent=2, default=str)); return 0

if __name__ == "__main__": sys.exit(main())
