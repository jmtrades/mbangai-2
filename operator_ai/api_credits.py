"""Credits (W6). /api/credits*: the signed-in workspace's own balance, ledger and top-ups (clients included; top-ups need the workspace
owner role). /api/owner/credits*: the platform owner's controls (plan allowances, pack prices, rates, per-workspace plan and
adjustments). These are owner workspace only, and /api/owner/credits is not on the client allowlist."""
from fastapi import APIRouter, Depends, HTTPException, Body, Request
from . import auth, tenancy, credits, db, price_book, workspace_kind
from .api_usage import _owner_only
from .workspace_scan import bounded

router = APIRouter()
R = auth.require

def _client():
    if not credits._charged(): raise HTTPException(400, "This workspace isn't charged credits.")

PAID_SOON = "Paid plans open soon. Your free credits keep working in the meantime."

def _paid_open():
    """Launch FINAL A-3: member top-ups and subscriptions stay closed for the closed beta until the owner opens them
    (OPERATOR_PAID_PLANS_OPEN=1, after the Stripe TEST bootstrap and the paid-credit webhook are proven)."""
    return credits.paid_open()   # CM d2: same rule as credits.paid_open (switch on AND trader details + legal review complete)

@router.post("/api/credits/orders/{oid}/reconcile")
def order_reconcile(oid: str, u=Depends(R("usage"))):
    """F-003: the member is back from Stripe Checkout (?order=...&paid=1). Ask Stripe about this order now and credit it once."""
    _client()
    try: r = credits.reconcile_order(oid[:40])
    except KeyError: raise HTTPException(404, "No such order in this workspace.")
    except RuntimeError: r = {"order": oid, "status": "pending", "credited": 0}   # Stripe slow or unreachable: the sweep tries again
    if r["status"] == "paid":
        b = credits.balance()
        n = credits.db.q("SELECT credits FROM credit_orders WHERE id=?", (oid[:40],), one=True)["credits"]
        return {**r, "message": f"Payment received: {int(n):,} credits added.", "balance": b.get("balance")}
    if r["status"] == "pending":
        return {**r, "message": "We're confirming your payment with Stripe. This usually takes a few seconds."}
    return {**r, "message": "This order wasn't paid, so nothing was charged."}

@router.get("/api/credits/resume/{token}")
def resume_get(token: str, u=Depends(R("usage"))):
    """F-002: what the member had typed when a build stopped at 0 credits (this workspace only), so the screen can carry on."""
    r = credits.get_resume(token)
    if not r: raise HTTPException(404, "Nothing saved under that link.")
    return {**r, "out": credits.empty()}

@router.post("/api/credits/resume/{token}/done")
def resume_done(token: str, u=Depends(R("usage"))):
    if not credits.get_resume(token): raise HTTPException(404, "Nothing saved under that link.")
    credits.mark_resumed(token); return {"ok": True}

def _paid_gate():
    if tenancy.is_client() and not _paid_open(): raise HTTPException(403, PAID_SOON)

def _public_host(request):
    host = (request.headers.get("host") or "").split(":")[0].strip().lower()
    return host.endswith("mbangai.com") or host.endswith("onrender.com")

@router.get("/api/credits/chat-quote")
def chat_quote_get(text: str = "", u=Depends(R("support"))):
    """C-02 / B-2: the price shown before a chat message is sent; the turn is never charged more (free turns quote 0)."""
    from . import chat_quote
    return chat_quote.quote(text[:2000])

@router.get("/api/credits")
def my_credits(u=Depends(R("support"))):   # c87 U-04: every signed-in role reads the balance and prices (the credits pill)
    b = credits.balance()
    if not b.get("charged"): return b
    # LP2-07 (N17): branch on an EXPLICIT team role (setter / closer / student): balance and prices only; no history, orders or buying.
    # Real requests always carry a role (R("support")); an internal call with no role gets the workspace view, as the owner pages do.
    if u.get("role") and u.get("role") not in auth.ACCESS["usage"]:
        return {**b, "team_view": True, "currency": credits.currency(), "actions": credits.action_costs(), "estimates": estimates()}
    _client()
    if _whop_claim(): b = credits.balance()   # a Whop purchase made from the public pricing page with this login's email
    lg = _launch_grant(b)
    if lg.get("given"): b = credits.balance()   # a grant just landed: show the new balance
    orders = db.q("SELECT id, pack, credits, price_minor, currency, status, created, paid FROM credit_orders ORDER BY created DESC LIMIT 20")
    # F-004: no payments/TEST mode for members (the owner console shows it); one flag says whether buying is open, one currency
    from . import price_book as _pbm   # launch-push: the one membership price, shown beside the balance (same numbers as /pricing)
    _m = _pbm.MEMBERSHIP
    return {**b, "history": credits.history(50), "orders": orders, "paid_open": _paid_open(), "currency": credits.currency(),
            "membership": {"label": _m["label"], "monthly": _m["monthly"], "yearly": _m["yearly"], "symbol": _m["symbol"],
                           "included_credits": _pbm.membership_included_credits(_m), "credits_line": _pbm.membership_credits_line(_m),
                           "line": _pbm.membership_price_line(_m), "checkout": _whop_view()},
            "rates": {k: round(v, 4) for k, v in credits.public_config()["rate_credits"].items()},
            # retest 29b01706 item 8 (A21): the live price list and the script-only webinar estimate, so every page that shows a cost
            # (Webinar ops, Webinars, the chat intake card) can show "You need N more" against this same balance
            "actions": credits.action_costs(), "estimates": estimates(),
            "launch_grant": lg.get("view"), "build_needs": _build_needs(b),
            "whop_credit_packs": _whop_packs(), "studio_video": _studio_video()}



def _studio_video():
    try:
        from . import studio_video as SV, whop_billing
        t = tenancy.current()
        if not t or not tenancy.is_client(): return None
        offer = whop_billing.video_offer(t["id"])
        view = SV.public_view(t["id"], offer.get("checkout_url"))
        view["packs"] = offer.get("packs") or []
        return view
    except Exception:
        return None


def _whop_packs():
    """Whop credit packs for the Credits page. [] until WHOP_CREDIT_PACKS is set (dormant)."""
    try:
        from . import whop_billing
        t = tenancy.current()
        return whop_billing.pack_view(t["id"] if t and tenancy.is_client() else None)
    except Exception:
        return []

def _whop_view():
    """Checkout links for the selected provider. A failed lookup must not switch stores."""
    provider = "commas"
    try:
        from . import whop_billing
        provider = whop_billing.provider()
        t = tenancy.current()
        view = whop_billing.view(t["id"] if t and tenancy.is_client() else None)
        if view["provider"] == "commas" and t and tenancy.is_client():
            from . import commas_billing
            view["pending"] = {k: link for k in ("credits", "video")
                               if (link := commas_billing.recent_order(t["id"], k))}
        return view
    except Exception: return {"provider": provider, "open": False, "monthly_url": None, "yearly_url": None, "yearly_open": False}


def _whop_claim():
    try:
        from . import whop_billing
        r = whop_billing.claim_for(tenancy.current())
        return bool(r and r.get("changed"))
    except Exception: return False


def _launch_grant(b):
    """L-41: a member gets any launch grant they're eligible for when they read their credits (and at sign-up)."""
    out = {"given": 0, "view": None}
    t = tenancy.current()
    if not t or not tenancy.is_client(): return out
    try:
        from . import credit_grants as G
        out["given"] = G.apply_for(t["id"]); out["view"] = G.member_view(t["id"])
    except Exception: pass
    return out


def _build_needs(b):
    """L-41: "This build needs N credits; you have M. Paid plans open soon." for each fixed-price build the balance can't cover."""
    from . import credit_grants as G, price_book
    if b.get("unlimited"):
        return {}
    bal = float(b.get("available", b.get("balance")) or 0)
    out = {}
    for k in ("funnel_build", "webinar_build"):
        try:
            line = G.needs_line(k, price_book.action_credits(k), bal)
            if line: out[k] = line
        except Exception: pass
    return out


# ---------------- L-41: owner-set launch credit grants (platform owner only; data, never env) ----------------
def _grants_owner(u):
    _owner_only()
    if (u or {}).get("role") != "owner": raise HTTPException(403, "Only the platform owner can set launch credits.")


def _grant_args(p):
    p = p or {}
    return dict(name=str(p.get("name") or "Launch credits")[:80], amount=p.get("amount"), applies_to=str(p.get("applies_to") or "new_members"),
                members=p.get("members") if isinstance(p.get("members"), list) else [], starts_at=p.get("starts_at"),
                expires_at=p.get("expires_at"), expires_days=p.get("expires_days"), reason=str(p.get("reason") or "")[:300],
                recurrence=str(p.get("recurrence") or "none"))


@router.get("/api/owner/credit-grants")
def grants_list(u=Depends(R("settings"))):
    _grants_owner(u)
    from . import credit_grants as G
    return {"grants": G.listing()}


@router.post("/api/owner/credit-grants/preview")
def grants_preview(p: dict = Body(default={}), u=Depends(R("settings"))):
    _grants_owner(u)
    from . import credit_grants as G
    a = _grant_args(p)
    try: amount = float(a["amount"])
    except (TypeError, ValueError): raise HTTPException(400, "Enter the credits per member")
    import time as _t
    g = {"active": True, "amount": amount, "applies_to": a["applies_to"], "members": [str(m) for m in a["members"]],
         "starts_at": float(a["starts_at"] or _t.time()), "expires_at": None, "recurrence": a["recurrence"]}
    return {"exposure": G.exposure(g)}


@router.get("/api/owner/credit-grants/health")
def grants_health(u=Depends(R("settings"))):
    """C-01: one line: can a brand-new member afford one funnel and one webinar build today? (Owner only; read-only.)"""
    _grants_owner(u)
    from . import credit_grants as G
    return G.health()


@router.get("/api/owner/credit-grants/templates")
def grants_templates(u=Depends(R("settings"))):
    """MASTER_FINAL 4.2: ready-made grants the owner can create (never created by default)."""
    _grants_owner(u)
    from . import credit_grants as G
    return {"templates": G.TEMPLATES}


@router.post("/api/owner/credit-grants")
def grants_create(p: dict = Body(default={}), u=Depends(R("settings"))):
    _grants_owner(u)
    from . import credit_grants as G
    try: g = G.create(by=u["username"], **_grant_args(p))
    except (TypeError, ValueError) as e: raise HTTPException(400, str(e))
    return {"grant": {**g, "exposure": G.exposure(g)}}


def _grant_set(gid, active, u):
    _grants_owner(u)
    from . import credit_grants as G
    try: return {"grant": G.set_active(gid, active, by=u["username"])}
    except LookupError: raise HTTPException(404, "No such grant")


@router.patch("/api/owner/credit-grants/{gid}")
def grants_patch(gid: int, p: dict = Body(default={}), u=Depends(R("settings"))):
    return _grant_set(gid, bool((p or {}).get("active")), u)


@router.post("/api/owner/credit-grants/{gid}/pause")
def grants_pause(gid: int, u=Depends(R("settings"))): return _grant_set(gid, False, u)


@router.post("/api/owner/credit-grants/{gid}/resume")
def grants_resume(gid: int, u=Depends(R("settings"))): return _grant_set(gid, True, u)

# A21: the "script and slides only" webinar build is metered by the AI work it takes, not a fixed price-book action. Live builds measured
# 70-82 credits (CLAUDE_MASTER_FINAL A21), so pages quote "about 80" before it starts. The hosted webinar uses the price book (webinar_build).
# J1: the figure lives in the price book (estimates.webinar_script), so the owner changes it by publishing a version, no deploy.
def estimates():
    from . import price_book
    return {"webinar_script": price_book.estimate("webinar_script"), "work_review": price_book.estimate("work_review")}   # G18
ESTIMATES = estimates()   # import-time snapshot kept for older imports; the route reads the live book

@router.get("/api/owner/credits/first-week")
def owner_first_week(u=Depends(R("usage_admin"))):
    """J1: "credits per typical first week" at the current price book (owner workspace only). The mix is an assumption, labelled."""
    _owner_only()
    from . import price_book
    try: costs = credits.action_costs()
    except Exception: costs = None
    return price_book.first_week(costs=costs)

@router.post("/api/credits/paid-plan-list")
def paid_plan_list(p: dict = Body(default={}), u=Depends(R("usage"))):
    _client()
    return credits.join_paid_list(u["username"], str((p or {}).get("pack") or "")[:40])

@router.post("/api/credits/topup")
def topup(request: Request, p: dict = Body(...), u=Depends(R("usage_admin"))):
    _client(); _paid_gate()
    from . import oauth_connect
    try: base = oauth_connect.public_base(request)
    except Exception: base = ""
    try: return credits.checkout(str(p.get("pack") or ""), u["username"], base or "http://127.0.0.1")
    except ValueError as e: raise HTTPException(400, str(e))
    except RuntimeError as e: raise HTTPException(502, str(e))

@router.post("/api/credits/orders/{oid}/test-complete")
def test_complete(oid: str, request: Request, u=Depends(R("usage_admin"))):
    """SETUP/TEST mode only: mark an order paid with no charge (labelled TEST in the ledger). It's refused in live mode.
    Launch FINAL A-2: never for a member, and never on the public host (mbangai.com / onrender) even for the owner."""
    if tenancy.is_client() or _public_host(request): raise HTTPException(403, "Test payments can't be completed here.")
    _client()
    try: return credits.simulate_paid(oid, u["username"])
    except KeyError: raise HTTPException(404, "no such order")
    except PermissionError as e: raise HTTPException(403, str(e))

@router.post("/api/credits/subscribe")
def subscribe(request: Request, p: dict = Body(...), u=Depends(R("usage_admin"))):
    """Billing v2: start a plan subscription (Stripe Checkout, TEST mode while the live switch is off)."""
    _client(); _paid_gate()
    from . import oauth_connect
    try: base = oauth_connect.public_base(request)
    except Exception: base = ""
    try: return credits.subscribe(str(p.get("plan") or ""), str(p.get("interval") or "m"), str(p.get("currency") or credits.currency()),
                                  bool(p.get("founding")), u["username"], base or "http://127.0.0.1")
    except PermissionError as e: raise HTTPException(403, str(e))
    except ValueError as e: raise HTTPException(400, str(e))
    except RuntimeError as e: raise HTTPException(502, str(e))

@router.post("/api/credits/portal")
def billing_portal(request: Request, u=Depends(R("usage_admin"))):
    _client(); _paid_gate()   # Launch ONE A-3 / NR-91: the billing portal is closed with the paid plans
    from . import oauth_connect
    try: base = oauth_connect.public_base(request)
    except Exception: base = ""
    try: return credits.portal(f"{base or 'http://127.0.0.1'}/preview/#/credits")
    except ValueError as e: raise HTTPException(400, str(e))
    except RuntimeError as e: raise HTTPException(502, str(e))

@router.post("/api/billing/stripe/webhook", include_in_schema=False)
async def stripe_webhook(request: Request):
    """Platform Stripe webhook for credits billing: raw body verified first (5-minute tolerance), each event id claimed once, 2xx fast.
    Secret: the vault (connections stripe/webhook_secret) or env OPERATOR_STRIPE_PLATFORM_WEBHOOK_SECRET."""
    import json as _json
    from . import console, connections, oauth_connect
    body = await request.body()
    try: sec = connections.get("stripe", "webhook_secret")
    except Exception: sec = None
    sec = sec or oauth_connect.env("OPERATOR_STRIPE_PLATFORM_WEBHOOK_SECRET")
    if not sec: raise HTTPException(503, "Stripe webhook isn't configured")
    try: console.verify_stripe(body, request.headers.get("stripe-signature", ""), sec)
    except PermissionError: raise HTTPException(400, "bad signature")
    try: ev = _json.loads(body)
    except ValueError: raise HTTPException(400, "bad body")
    res = credits.on_stripe_event(ev)
    return {"received": True, **({"ignored": ev.get("type")} if res is None else {"result": res})}

@router.post("/api/credits/redeem")
def redeem_code(p: dict = Body(...), u=Depends(R("usage_admin"))):
    _client()
    from . import billing_ops
    try: return billing_ops.redeem(str(p.get("code") or ""), u["username"])
    except ValueError as e: raise HTTPException(400, str(e))

# ------------------------------------------------------------------ member Billing view (billing v2 B12)
@router.get("/api/credits/billing")
def billing_summary(u=Depends(R("usage"))):
    if not credits._charged(): return {"charged": False, "message": "This workspace isn't charged credits."}
    from . import billing_view, price_book as _pbm
    _m = _pbm.MEMBERSHIP
    checkout = _whop_view()
    term = None
    if checkout["provider"] == "commas" and tenancy.is_client():
        from . import commas_billing
        term = commas_billing.sync(tenancy.current()["id"])
    summary = billing_view.summary()
    if term:
        # A Commas buyer has no card-processor subscription ID. Without this
        # state the UI mistakes paid accounts for complimentary access.
        summary["state"] = "canceled_pending" if term["closed"] else "active"
        summary["subscription"] = {"linked": True, "status": summary["state"], "renews": term["expires"]}
        if term.get("trial"):
            import time
            ends = time.strftime("%d %b %Y", time.gmtime(term["expires"]))
            summary["trial"] = {"ends": term["expires"], "monthly": _m["monthly"],
                                "line": f"Free trial, ends {ends}, then {_m['symbol']}{_m['monthly']:,}/month"}
    return {**summary, "paid_open": _paid_open(), "currency": credits.currency(),  # C3 / F-004
            "membership": {"label": _m["label"], "monthly": _m["monthly"], "yearly": _m["yearly"], "symbol": _m["symbol"],
                           "included_credits": _pbm.membership_included_credits(_m), "credits_line": _pbm.membership_credits_line(_m),
                           "line": _pbm.membership_price_line(_m), "checkout": checkout}}

@router.get("/api/credits/auto-refill/consent")
def auto_refill_consent(pack: str = "pack_1k", u=Depends(R("usage_admin"))):
    """The exact consent wording for these settings (defaults: 15% of the allowance, 3 a month)."""
    _client()
    from . import auto_refill, price_book
    b = price_book.current().get("auto_refill") or {}; w = credits._wallet()
    thr = max(1.0, float(w.get("allowance") or 0) * float(b.get("threshold_pct", 15)) / 100)
    cap = int(b.get("monthly_cap", 3))
    try: return {"text": auto_refill.consent_text(pack, int(thr), cap), "threshold": int(thr), "cap": cap, "pack": pack}
    except KeyError: raise HTTPException(400, "no such pack")

def _saved_card():
    """The workspace customer's saved card (read-only Stripe call, TEST mode). Setup mode has no card: a labelled placeholder that
    auto_refill.run never charges (it only charges in TEST mode)."""
    m = credits.stripe_mode(); cus = credits._wallet().get("sub_customer")
    if m == "setup": return "pm_setup_no_charge"
    if m != "test" or not cus: return ""
    try:
        j = credits._stripe("GET", f"/customers/{cus}/payment_methods?type=card&limit=1")
        return ((j.get("data") or [{}])[0] or {}).get("id") or ""
    except RuntimeError:
        return ""

@router.post("/api/credits/auto-refill")
def auto_refill_set(request: Request, p: dict = Body(...), u=Depends(R("usage_admin"))):
    """On only with the exact consent text shown; off is one call and immediate."""
    _client()
    from . import auto_refill, buyer
    if not p.get("enabled"): return auto_refill.disable(u["username"]) or {"enabled": 0}
    c = auto_refill_consent(str(p.get("pack") or "pack_1k"), u)
    pm = _saved_card()
    if not pm: raise HTTPException(409, "Add a card in Manage billing first, then turn on automatic top-up.")
    try: return dict(auto_refill.enable(c["pack"], c["threshold"], c["cap"], str(p.get("consent_text") or ""), buyer.client_ip(request), pm, u["username"]))
    except PermissionError as e: raise HTTPException(409, str(e))
    except ValueError as e: raise HTTPException(400, str(e))

@router.post("/api/credits/spend-cap")
def spend_cap(p: dict = Body(...), u=Depends(R("usage_admin"))):
    _client()
    from . import billing_view
    try: return billing_view.set_spend_cap(p.get("monthly_cap_minor") or 0, u["username"])
    except (TypeError, ValueError) as e: raise HTTPException(400, str(e))

@router.get("/api/credits/history.csv")
def history_csv(action: str = "", u=Depends(R("usage"))):
    _client()
    from fastapi.responses import PlainTextResponse
    from . import billing_view
    return PlainTextResponse(billing_view.history_csv(action=action[:40]), media_type="text/csv",
                             headers={"Content-Disposition": 'attachment; filename="credits-history.csv"'})

# ------------------------------------------------------------------ welcome credits (billing v2 B10)
@router.post("/api/credits/phone/start")
def phone_start(p: dict = Body(...), u=Depends(R("usage_admin"))):
    _client()
    from . import abuse
    try: return abuse.phone_start(tenancy.current()["id"], u["username"], str(p.get("phone") or ""))
    except ValueError as e: raise HTTPException(400, str(e))

@router.post("/api/credits/phone/check")
def phone_check(p: dict = Body(...), u=Depends(R("usage_admin"))):
    _client()
    from . import abuse
    try: return abuse.phone_check(tenancy.current()["id"], u["username"], str(p.get("code") or ""))
    except ValueError as e: raise HTTPException(400, str(e))

@router.post("/api/credits/welcome")
def claim_welcome(p: dict = Body(...), u=Depends(R("usage_admin"))):
    _client()
    from . import abuse
    un = u["username"]
    return welcome_view(abuse.claim_welcome(tenancy.current()["id"], un, un if "@" in un else "", str(p.get("device") or "")[:200]))

def welcome_view(d):
    """F-007: what the member reads. The checks behind the decision stay in the owner's record (welcome_decisions), not in the reply."""
    dec = (d or {}).get("decision")
    if dec == "grant":
        try:
            from . import price_book
            n = int(float((price_book.current().get("free") or {}).get("welcome_credits", 2000)))
        except Exception: n = 0
        msg = f"Your {n:,} welcome credits are ready." if n else "Your welcome credits are ready."
    elif dec == "review": msg = "We're checking your welcome credits. They'll show here as soon as that's done."
    elif any("already had" in r for r in (d or {}).get("reasons") or []): msg = "This workspace has already had its welcome credits."
    else: msg = "Welcome credits come with an invite, so they aren't available for this workspace."
    return {"decision": dec, "message": msg}

# ------------------------------------------------------------------ platform owner: refunds, comps, codes (billing v2 B9)
@router.post("/api/owner/billing/{tid}/refund")
def owner_refund(tid: str, p: dict = Body(...), u=Depends(R("usage_admin"))):
    _owner_only()
    from . import billing_ops
    try: return billing_ops.refund_order(tid, str(p.get("order") or ""), u["username"], str(p.get("reason") or ""), bool(p.get("override")))
    except KeyError as e: raise HTTPException(404, str(e))
    except billing_ops.PolicyRefused as e: raise HTTPException(409, str(e))
    except PermissionError as e: raise HTTPException(403, str(e))
    except RuntimeError as e: raise HTTPException(502, str(e))

@router.post("/api/owner/billing/{tid}/comp")
def owner_comp(tid: str, p: dict = Body(...), u=Depends(R("usage_admin"))):
    _owner_only()
    from . import billing_ops
    try: return billing_ops.comp(tid, p.get("credits") or 0, str(p.get("reason") or ""), u["username"], int(p.get("expires_days") or 365))
    except KeyError as e: raise HTTPException(404, str(e))
    except ValueError as e: raise HTTPException(400, str(e))

@router.post("/api/owner/billing/codes")
def owner_code(p: dict = Body(...), u=Depends(R("usage_admin"))):
    _owner_only()
    from . import billing_ops
    try: return billing_ops.create_code(p.get("code"), p.get("credits") or 0, u["username"], p.get("expires_at"),
                                        int(p.get("max_redemptions") or 100), int(p.get("per_tenant_limit") or 1), int(p.get("lot_days") or 90))
    except ValueError as e: raise HTTPException(400, str(e))

@router.post("/api/owner/billing/{tid}/action")
def owner_billing_action(tid: str, p: dict = Body(...), u=Depends(R("usage_admin"))):
    """B13: change plan, extend grace, unfreeze after a dispute, override a welcome review. A reason is always required."""
    _owner_only()
    from . import billing_ops
    try: return billing_ops.admin_action(tid, str(p.get("action") or ""), u["username"], str(p.get("reason") or ""), p.get("plan"),
                                         int(p.get("days") or 7))
    except KeyError as e: raise HTTPException(404, str(e))
    except billing_ops.PolicyRefused as e: raise HTTPException(409, str(e))
    except ValueError as e: raise HTTPException(400, str(e))

# ------------------------------------------------------------------ platform owner: billing metrics + MBang statement (B4/B13)
def _range(frm, to):
    import time as _t
    to = float(to) if to else _t.time(); frm = float(frm) if frm else to - 30 * 86400
    return frm, to

@router.get("/api/owner/billing/metrics")
def owner_billing_metrics(frm: str = "", to: str = "", u=Depends(R("usage_admin"))):
    _owner_only()
    from . import billing_metrics as M
    a, b = _range(frm, to)
    return {"platform": M.platform(a, b), "by_action": M.actions(a, b), "alerts": M.alerts(b, notify=False)}

@router.get("/api/owner/billing/actions")
def owner_billing_actions(frm: str = "", to: str = "", u=Depends(R("usage_admin"))):
    _owner_only()
    from . import billing_metrics as M
    a, b = _range(frm, to); return {"from": a, "to": b, "by_action": M.actions(a, b)}

@router.get("/api/owner/billing/tenants/{tid}")
def owner_billing_tenant(tid: str, frm: str = "", to: str = "", u=Depends(R("usage_admin"))):
    _owner_only()
    from . import billing_metrics as M
    a, b = _range(frm, to); return M.tenant(tid, a, b)

@router.get("/api/owner/billing/revshare")
def owner_revshare(period: str, format: str = "json", u=Depends(R("usage_admin"))):
    """MBang 30% of net member revenue (DFY 80/20). Reporting only: owner approval required, executed=False, nothing is paid or sent."""
    _owner_only()
    import re as _re
    from fastapi.responses import PlainTextResponse
    from . import billing_metrics as M
    if not _re.fullmatch(r"\d{4}-\d{2}", period or ""): raise HTTPException(400, "period must be YYYY-MM")
    if format == "csv": return PlainTextResponse(M.revshare_csv(period), media_type="text/csv",
                                                  headers={"Content-Disposition": f'attachment; filename="mbang-revshare-{period}.csv"'})
    return M.revshare(period)

# ------------------------------------------------------------------ platform owner
_SUMMARIES = {}


def _wallet_stamp(t):
    # The WAL may change without a checkpoint. Include both files to invalidate
    # across workers, including after grants, holds and refunds.
    path = tenancy.db_path(t)
    def stamp(p):
        try:
            st = p.stat()
            return st.st_ino, st.st_mtime_ns, st.st_size
        except FileNotFoundError:
            return None
    return stamp(path), stamp(path.with_name(path.name + "-wal"))


def _credits_row(t):
    import time
    key = (t["id"], str(tenancy.db_path(t)), t.get("name"), t.get("status"), price_book.view()["version"])
    try:
        before = _wallet_stamp(t)
    except OSError:
        return _read_credits_row(t)
    cached = _SUMMARIES.get(key)
    if cached and before[0] and cached[0] == before and time.monotonic() < cached[1]:
        return dict(cached[2])
    row = _read_credits_row(t)
    if before[0] and "balance" in row and (row.get("cycle_end") or 0) > time.time()+15:
        if len(_SUMMARIES) > 4096:
            _SUMMARIES.clear()
        _SUMMARIES[key] = before, time.monotonic()+15, dict(row)
    return row


def _read_credits_row(t):
    if t.get("status") != "active":
        return {"tenant": t["id"], "name": t.get("name") or t["id"], "status": t.get("status")}
    try:
        with tenancy.use(t): b = credits.balance(summary=True)
        return {"tenant": t["id"], "name": t.get("name") or t["id"], "status": "active",
                **{k: b.get(k) for k in ("plan", "plan_label", "unlimited", "allowance", "allowance_left", "topup_left", "balance", "low", "out", "cycle_end")}}
    except Exception as e:
        return {"tenant": t["id"], "error": type(e).__name__}


@router.get("/api/owner/credits")
def all_credits(u=Depends(R("usage_admin")), include_test: bool = False):
    _owner_only()
    tenants, test_total = workspace_kind.owner_clients(include_test)
    out, coverage = bounded(tenants, lambda t: {**_credits_row(t), "test": t["test"]})
    return {**coverage, "workspaces": out, "test_total": test_total, "config": credits.public_config(),
            "payments": credits.stripe_mode(), "clock": "UTC"}


@router.post("/api/owner/credits/price-book/publish")
def publish_allowances(p: dict = Body(...), u=Depends(R("usage_admin"))):
    _owner_only()
    if u["role"] != "owner" or u.get("demo"):
        raise HTTPException(403, "Owner account only")
    if not price_book.v2_enabled():
        raise HTTPException(409, "This workspace uses legacy credit settings")
    try:
        result = price_book.publish_allowances(p, u["username"])
    except ValueError as exc:
        raise HTTPException(400, str(exc))
    from . import buyer
    buyer.invalidate_overview()
    return result


@router.get("/api/owner/credits/config")
def get_config(u=Depends(R("usage_admin"))):
    _owner_only(); return credits.public_config()

@router.post("/api/owner/credits/config")
def set_config(p: dict = Body(...), u=Depends(R("usage_admin"))):
    _owner_only()
    try: return credits.set_config(p, u["username"])
    except ValueError as e: raise HTTPException(400, str(e))

def _in_client(tid):
    t = tenancy.get(tid)
    if not t or t.get("kind") != "client": raise HTTPException(404, "no such client workspace")
    if t.get("status") != "active": raise HTTPException(409, "workspace is suspended")
    return t

@router.post("/api/owner/credits/{tid}/plan")
def set_plan(tid: str, p: dict = Body(...), u=Depends(R("usage_admin"))):
    _owner_only(); t = _in_client(tid)
    from . import buyer
    plan = str(p.get("plan") or "")
    with tenancy.use(t):
        # The one-click member action must still match the reviewed account.
        # Reject a second submission or a plan changed while the dialog was open.
        if "expected_owner" in p:
            if u["role"] != "owner" or u.get("demo", 1):
                raise HTTPException(403, "Owner account only")
            username = str(p.get("expected_owner") or "").strip().lower()
            linked = tenancy.login_tenant(username) if username else None
            signup = tenancy.reg_exec("SELECT username FROM signups WHERE tid=?", (tid,), one=True)
            if (not linked or linked.get("id") != tid or linked.get("status") != "active"
                    or not signup or signup["username"].lower() != username
                    or plan != "membership" or credits.is_vip()):
                raise HTTPException(409, "The account or plan changed. Refresh Members and check it again.")
        try:
            result = credits.set_plan(plan, u["username"], expected_plan="free" if "expected_owner" in p else None)
        except credits.PlanChanged:
            raise HTTPException(409, "The plan changed. Refresh Members and check it again.")
        except ValueError as e:
            raise HTTPException(400, str(e))
    buyer.invalidate_overview()
    return result

@router.post("/api/owner/credits/{tid}/grant")
def grant(tid: str, p: dict = Body(...), u=Depends(R("usage_admin"))):
    _owner_only(); t = _in_client(tid)
    with tenancy.use(t):
        try: result = credits.grant(p.get("amount"), u["username"], str(p.get("why") or "")[:120])
        except (ValueError, TypeError) as e: raise HTTPException(400, str(e) or "amount must be a number")
    from . import buyer
    buyer.invalidate_overview()
    return result


@router.get("/api/owner/launch/readiness")
def owner_launch_readiness(u=Depends(R("usage_admin"))):
    """Launch G2: read-only production readiness (same report as scripts/prod_readiness.py). Names only, changes nothing."""
    _owner_only()
    from . import launch_readiness
    return launch_readiness.report()
