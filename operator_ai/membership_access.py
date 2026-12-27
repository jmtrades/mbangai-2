"""Local workspace entitlements. This module never initiates a payment or makes a provider call."""


def set_membership(tid, active, why, mid=None, *, source, period=None):
    """Move one workspace onto the membership plan (active) or back to Free. A no-op when it is already there.
    sweep t981u: ending ONE membership (mid) never downgrades a workspace that still has another active Whop membership (monthly
    cancelled after buying yearly), nor one whose membership plan was last set by the owner (a comped account)."""
    from . import tenancy, credits, db
    t = tenancy.get(tid)
    if not t or t.get("kind") != "client" or t.get("status") != "active": return {"skipped": "unknown workspace"}
    # t972u: back to the workspace's DEFAULT plan. Billing v1 (production's default until the box flag is set) has no "free" plan, so a
    # cancel raised ValueError("no such plan") -> 500, Whop retried forever and the cancelled member kept the membership.
    want = "membership" if active else (credits.config().get("default_plan") or "free")
    with tenancy.use(t):
        wallet = credits._wallet() or {}
        cur = wallet.get("plan")
        if cur == want:
            # Existing members, including payments applied before annual
            # tracking, need metadata repair without a second plan grant.
            if active and period and (wallet.get("interval"), wallet.get("term_end")) != period:
                credits.sync_membership_period(period)
                return {"plan": want, "changed": True}
            return {"plan": want, "changed": False}
        if not active and cur != "membership": return {"plan": cur, "changed": False}   # never downgrade an unrelated plan
        if not active:
            from . import commas_billing
            if commas_billing.active(tid):
                return {"plan": cur, "changed": False, "kept": "active Commas membership"}
            try:
                with db.use(db.DB):
                    other = db.q("SELECT membership_id FROM whop_memberships WHERE tenant=? AND membership_id<>? AND status='active' LIMIT 1", (tid, mid or ""), one=True)
            except Exception: other = None
            if other: return {"plan": cur, "changed": False, "kept": "another active membership"}
            try: last = db.q("SELECT actor FROM audit WHERE action='credits_plan_set' AND detail='membership' ORDER BY id DESC LIMIT 1", one=True)
            except Exception: last = None
            if last and not str(last.get("actor") or "").startswith(("whop (", "commas (")): return {"plan": cur, "changed": False, "kept": "set by the owner"}
        credits.set_plan(want, by=f"{source} ({why})", membership_period=period)
        db.audit(source, "membership_" + ("granted" if active else "revoked"), tid, why[:200])
    return {"plan": want, "changed": True}
