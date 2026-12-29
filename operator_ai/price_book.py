"""Versioned price book for billing v2 (CLAUDE_BILLING_CREDITS_PROMPT.md B1; strategy approved by Junior, 11 Nov 2026).

One credit is the only currency members see. Every action has a FIXED credit price (value-based, not cost-plus); metered work with
no action price falls back to ceil(provider_cost_usd x fallback_multiplier / fallback_credit_usd). Plans, packs, add-ons, founding
prices, rollover, the free allowance, auto-refill defaults and the revenue-share terms all live here as configuration.

Versions are immutable: publish() writes a NEW version (owner only, audited) into the owner database (price_book_history) and makes
it current (DATA_DIR/price_book.json). An existing version id can never be overwritten. Ledger rows record the version they used.

The provider cost basis below is a worst-case ESTIMATE per unit, used only by floor_check() (no action may sell below FLOOR_MULTIPLE = 4.5x its cost at
the cheapest credit price). The prices are list prices checked 11 Nov 2026 (sources in ai_pricing.json); they are not verified
invoices.
"""
import copy, json, math, time
import threading
import uuid
from pathlib import Path
from . import db

FALLBACK_MULTIPLIER = 9   # pb-2026-11-11c: 9 x 0.003323 / 0.006 = 4.98x at the cheapest credit price (8 gave 4.43x)
FALLBACK_CREDIT_USD = 0.006
FLOOR_MULTIPLE = 4.5   # no action may sell below 4.5x its worst-case provider cost at the CHEAPEST credit price (Junior, 11 Nov 2026)
UNLIMITED = None

_PLAN = lambda label, credits, usd, gbp, fusd, fgbp, ausd, agbp: {
    "label": label, "monthly_credits": credits,
    "prices": {"usd": {"m": usd, "y": ausd, "founding_m": fusd, "founding_y": fusd * 10},
               "gbp": {"m": gbp, "y": agbp, "founding_m": fgbp, "founding_y": fgbp * 10}}}

_BOOK_20261111 = {
    "version": "pb-2026-11-11c",   # 11 Nov 2026: every action AND metered fallback >= 4.5x worst-case cost at the cheapest credit price (Junior)
    "currency_books": {"usd": {"symbol": "$"}, "gbp": {"symbol": "£"}},
    "default_currency": "usd",
    "actions": {   # credits per unit
        "chat_quick": {"credits": 12, "unit": "reply"},
        "coach_answer": {"credits": 45, "unit": "answer"},
        "vsl_script": {"credits": 175, "unit": "script"},
        "ad_review": {"credits": 100, "unit": "review"},
        "funnel_review": {"credits": 150, "unit": "page audit"},
        "video_review": {"credits": 45, "unit": "minute of video"},
        "footage_ad": {"credits": 40, "unit": "ad"},   # Phase 1B: one finished ad cut from the member's own footage (reading it and finding hooks is free)
        "funnel_build": {"credits": 1100, "unit": "build"},
        "webinar_build": {"credits": 1650, "unit": "build"},
        "image": {"credits": 140, "unit": "image"},
        "video_1080p": {"credits": 100, "unit": "second"},
        "video_4k": {"credits": 450, "unit": "second"},
        "voice_minute": {"credits": 45, "unit": "minute"},
        "voice_realtime_minute": {"credits": 110, "unit": "minute"},
        "browser_minute": {"credits": 70, "unit": "minute"},
        "followup_message": {"credits": 10, "unit": "message"},
        "report_weekly": {"credits": 70, "unit": "report"},
        "board_pack": {"credits": 45, "unit": "pack"},
        "human_call_participant_minute": {"credits": 1, "unit": "participant-minute"},
        "deep_research": {"credits": 490, "unit": "research brief"},   # deep-research (t877u): live web + site/social reads + cited course-lens brief
    },
    # Worst-case provider cost per unit (USD), ESTIMATES for the 4.5x floor check only. Token figures use grok-4.20 list prices
    # ($1.25/M in, $2.50/M out); media and voice use the list prices in ai_pricing.json (checked 11 Nov 2026, unverified).
    "cost_basis": {
        "chat_quick": {"usd": 0.008, "basis": "6k in + 0.5k out tokens"},
        "coach_answer": {"usd": 0.03, "basis": "20k in (sources) + 2k out tokens"},
        "vsl_script": {"usd": 0.12, "basis": "60k in + 12k out tokens, 2 passes"},
        "ad_review": {"usd": 0.06, "basis": "vision + 30k in + 4k out tokens"},
        "funnel_review": {"usd": 0.10, "basis": "page capture + vision + 50k in + 6k out"},
        "video_review": {"usd": 0.03, "basis": "per minute: STT $0.0033 + frames + tokens"},
        "footage_ad": {"usd": 0.025, "basis": "ffmpeg render of one 15-60 s ad (cut, captions, cards, music, reframe) CPU + storage, upper estimate"},
        "funnel_build": {"usd": 0.80, "basis": "research + 3 variants + gate, ~400k tokens + 2 images"},
        "webinar_build": {"usd": 1.20, "basis": "deck + script + pages + emails, ~700k tokens"},
        "image": {"usd": 0.10, "basis": "Higgsfield 4K image upper estimate (4K rate not published)"},
        "video_1080p": {"usd": 0.0714, "basis": "Kling 3.0 std per second"},
        "video_4k": {"usd": 0.3151, "basis": "Kling 3.0 4K per second"},
        "voice_minute": {"usd": 0.03, "basis": "STT $0.0033 + TTS ~1k chars $0.015 + tokens"},
        "voice_realtime_minute": {"usd": 0.08, "basis": "Grok Voice per minute"},
        "browser_minute": {"usd": 0.05, "basis": "agent tokens per minute + sandbox"},
        "followup_message": {"usd": 0.006, "basis": "4k in + 0.4k out tokens"},
        "report_weekly": {"usd": 0.05, "basis": "30k in + 3k out tokens"},
        "board_pack": {"usd": 0.03, "basis": "15k in + 1k out tokens"},
        "human_call_participant_minute": {"usd": 0.0005, "basis": "LiveKit WebRTC participant-minute"},
        "deep_research": {"usd": 0.35, "basis": "live web search (<=20 searches + X posts, ~100k page tokens) + synthesis 60k in / 2.2k out + plan calls"},
    },
    "plans": {
        "free": {"label": "Free (programme)", "monthly_credits": 500, "prices": {}},
        "starter": _PLAN("Starter", 12000, 97, 79, 67, 55, 970, 790),
        "growth": _PLAN("Growth", 40000, 297, 239, 197, 159, 2970, 2390),
        "scale": _PLAN("Scale", 90000, 597, 479, 397, 319, 5970, 4790),
        "agency": _PLAN("Agency", 250000, 1497, 1199, 997, 799, 14970, 11990),
    },
    "highlight_plan": "growth",
    "plan_features": {
        "free": {"seats": 1, "client_subaccounts": 0, "live_funnels": 1, "custom_domains": 0, "video_4k": False, "voice_realtime": False,
                 "voice_minutes_cap": 10, "browser_hours_cap": 0.25, "adlibrary_models_per_month": 0, "followup_contacts": 100,
                 "api_webhooks": False, "concurrent_agents": 1, "white_label_pooled_credits": False, "rollover_pct": 0,
                 "images_per_month": 10, "welcome_video_seconds_1080p": 5, "subdomain_only": True},
        "starter": {"seats": 1, "client_subaccounts": 0, "live_funnels": 3, "custom_domains": 1, "video_4k": False, "voice_realtime": False,
                    "voice_minutes_cap": 120, "browser_hours_cap": 2, "adlibrary_models_per_month": 1, "followup_contacts": 1000,
                    "api_webhooks": False, "concurrent_agents": 1, "white_label_pooled_credits": False, "rollover_pct": 50},
        "growth": {"seats": 3, "client_subaccounts": 0, "live_funnels": UNLIMITED, "custom_domains": 5, "video_4k": True, "voice_realtime": True,
                   "voice_minutes_cap": UNLIMITED, "browser_hours_cap": 15, "adlibrary_models_per_month": UNLIMITED, "followup_contacts": 10000,
                   "api_webhooks": False, "concurrent_agents": 1, "white_label_pooled_credits": False, "rollover_pct": 50},
        "scale": {"seats": 10, "client_subaccounts": 0, "live_funnels": UNLIMITED, "custom_domains": 20, "video_4k": True, "voice_realtime": True,
                  "voice_minutes_cap": UNLIMITED, "browser_hours_cap": 50, "adlibrary_models_per_month": UNLIMITED, "followup_contacts": 50000,
                  "api_webhooks": True, "concurrent_agents": 3, "white_label_pooled_credits": False, "rollover_pct": 50},
        "agency": {"seats": 25, "client_subaccounts": 10, "live_funnels": UNLIMITED, "custom_domains": 50, "video_4k": True, "voice_realtime": True,
                   "voice_minutes_cap": UNLIMITED, "browser_hours_cap": 150, "adlibrary_models_per_month": UNLIMITED, "followup_contacts": 250000,
                   "api_webhooks": True, "concurrent_agents": 10, "white_label_pooled_credits": True, "rollover_pct": 50},
    },
    "packs": {
        "pack_1k": {"credits": 1000, "prices": {"usd": 19, "gbp": 15}, "free_ok": True},
        "pack_5k": {"credits": 5000, "prices": {"usd": 85, "gbp": 65}, "free_ok": True},
        "pack_20k": {"credits": 20000, "prices": {"usd": 310, "gbp": 240}, "free_ok": False},
        "pack_50k": {"credits": 50000, "prices": {"usd": 720, "gbp": 560}, "free_ok": False},
    },
    # Plan members get 15% off packs through an automatically applied Stripe coupon (one coupon, works for both currencies,
    # and list Prices stay the single source; see docs/billing/README.md).
    "pack_member_discount": {"pct": 15, "method": "coupon", "coupon": "PLAN_MEMBER_15"},
    "topup_expiry_days": 365,
    "addons": {
        "seat_extra": {"prices": {"usd": 29, "gbp": 24}, "min_plan": "growth"},
        "subaccount_extra": {"prices": {"usd": 49, "gbp": 39}, "min_plan": "agency"},
        "pause": {"prices": {"usd": 9, "gbp": 7}, "allowance": 0},
    },
    "founding": {"window_start": None, "window_days": 14},
    "rollover": {"pct": 50, "once": True, "annual_accumulates": True},
    "free": {"monthly_credits": 500, "welcome_credits": 2000, "welcome_days": 30, "open_signup_monthly": 200, "rollover": False},
    "auto_refill": {"threshold_pct": 15, "free_threshold": 1000, "monthly_cap": 3, "max_cap": 10},
    "low_balance_pcts": [25, 10],
    "revshare": {"mbang_pct_of_net": 30, "platform_pct": 70, "dfy_mbang_pct": 80, "dfy_platform_pct": 20},
    "fallback_multiplier": FALLBACK_MULTIPLIER,
    "fallback_credit_usd": FALLBACK_CREDIT_USD,
    "free_actions": [],          # actions the owner explicitly configured as free (0 credits); empty by default
    # MASTER_f630 LB-12 (F-18): tools that are always 0 credits, stated in the book so every page says the same (lead search finds public profiles)
    "free_tools": {"lead_search": {"credits": 0, "label": "Lead search (finding public profiles)"}},
    "plan_prices": {},           # Stripe lookup_key / price id -> plan or pack (filled by scripts/stripe_bootstrap.py)
    "notice_days": {"price_change": 30, "action_rate_change": 14},
    "per_run_caps": {"browser_minutes": 60},
    # J1 (A21): metered builds with no fixed action price are quoted from here before they start ("about N credits").
    "estimates": {"webinar_script": {"credits": 80, "unit": "build", "basis": "measured live builds (70 to 82 credits)"},
                  # G18: a work review (ad, page, VSL, Loom) is metered by the AI work; live reviews measured 18 to 20 credits
                  "work_review": {"credits": 20, "unit": "review", "basis": "measured live reviews (18 to 20 credits)"}},
    # J1: what a TYPICAL first week looks like, for the owner's "credits per typical first week" view. An assumption, not member data.
    "first_week": {"coach_answer": 15, "chat_quick": 20, "webinar_script": 1, "ad_review": 2, "funnel_review": 1, "vsl_script": 1,
                   "followup_message": 10, "report_weekly": 1},
}


# NEW-01 (F-06): the ONE sentence about prices. Metered actions show "up to N", so never claim every price is fixed.
PRICE_SENTENCE = "Every action shows its price, or the most it can cost, before you start it, and nothing is charged without you."


# launch-push (Junior, 3 Dec 2026, widget t884s5461: "$497 a month"; t887u 12:10 UK: "$4000 as yearly"): the ONE public membership
# price, in US dollars (now $297 a month or $2,497 a year, see below). The versioned books above keep
# their own credit plans for the ledger; this is what the public site and the terms quote. Card checkout opens only when Stripe live
# mode is switched on (OPERATOR_PAID_PLANS_OPEN / plan_prices), never from here.
# Whop (Junior t900u-t902u, then t908s5688: drop yearly to $2,497 so it fits under Whop's $2,500 cap). $297 a month or
# $2,497 a year, sold through Whop's embedded checkout (whop_billing.py); 50,000 credits a month included on both.
MEMBERSHIP = {"label": "MBang AI membership", "currency": "usd", "symbol": "$", "monthly": 297, "yearly": 2497,
              "yearly_confirmed": True, "included_credits": 50000}   # Junior t890s5547, 3 Dec 2026: 50,000 a month, and the same each month on yearly

# Master prompt 3 Dec 2026 item 5: credit packs are sold in US dollars, like the membership, and Junior sets the prices. Fill in
# dollars per pack id, e.g. {"pack_1k": 19, "pack_5k": 79} (suggested, NOT confirmed). While a pack has no entry here, members see
# "Price coming soon" for it (never a pound price next to the dollar membership). Once filled, credits.packs() charges these.
PACK_PRICES_USD: dict = {}

# One-off workspace credits, in USD cents. They never grant access or renew.
# Keep these separate from the legacy single-ad tokens and other payment systems.
COMMAS_WORKSPACE_PACKS = {
    "workspace_2500": (2500, 1200),
    "workspace_12500": (12500, 4900),
    "workspace_37500": (37500, 13500),
}


def pack_display(pack_id):
    """What a member sees for a pack's price: {"currency": "usd", "price_minor": cents or None, "price_pending": bool}."""
    usd = PACK_PRICES_USD.get(pack_id)
    return {"currency": "usd", "price_minor": int(round(float(usd) * 100)) if usd else None, "price_pending": not usd}


def membership_price_line(m=None):
    """'$297 a month, or $2,497 a year (save $1,067)'. The saving is worked out, never typed, so it can't drift from the prices."""
    m = m or MEMBERSHIP
    return f"{m['symbol']}{m['monthly']:,} a month, or {m['symbol']}{m['yearly']:,} a year ({membership_saving_text(m)})"


def membership_yearly_saving(m=None):
    m = m or MEMBERSHIP
    return max(0, 12 * int(m["monthly"]) - int(m["yearly"]))


def membership_saving_text(m=None):
    m = m or MEMBERSHIP
    return f"save {m['symbol']}{membership_yearly_saving(m):,}"


def membership_included_credits(m=None):
    m = m or MEMBERSHIP
    if m is MEMBERSHIP and v2_enabled():
        return int(view().get("membership_monthly_credits", m["included_credits"]))
    try: return int(m.get("included_credits") or 0)
    except (TypeError, ValueError): return 0


def membership_credits_line(m=None):
    """'50,000 credits a month included (the same each month on yearly)'. Empty until a number is set."""
    n = membership_included_credits(m)
    if n <= 0: return ""
    return f"{n:,} credits a month included (the same each month on yearly)"


# MASTER_FINAL PART 4 (Junior, 23 Nov 2026): the next price-book version, shipped as a DRAFT. Junior or the verifier publishes it from the
# owner screen (price_book.publish); code never publishes it and DEFAULT_BOOK stays as it is, so old ledger rows keep their version.
_PAID_INCLUDED = {"coach_answer": 300, "chat_quick": 600}
PRICE_BOOK_DRAFT_20261123 = copy.deepcopy(_BOOK_20261111)
PRICE_BOOK_DRAFT_20261123.update({
    "version": "pb-2026-11-23a",
    "free": {**_BOOK_20261111["free"], "open_signup_monthly": 1500},          # 4.2: open sign-ups 200 -> 1,500 a month
    "low_balance_pcts": [30, 10],                                            # 4.3: warnings at 70% and 90% used
    # 4.2: included coaching per plan per month (0 credits under the cap, fair use); the normal price over it
    "included_actions": {"free": {"coach_answer": 150, "chat_quick": 300}, "free_open": {"coach_answer": 30, "chat_quick": 60},
                         **{k: dict(_PAID_INCLUDED) for k in ("starter", "growth", "scale", "agency")}},
    # 4.5: the assumptions behind the worst-case margin table, kept in the book so the owner can see them
    "margin_assumptions": {"stripe_pct": 2.9, "stripe_fixed_usd": 0.30, "autopilot_usd_per_member": 1.08,
                           "note": "worst case: every credit spent on the costliest action (cost_basis), full included coaching and Autopilot; "
                                   "Stripe at the US card rate; MBang revenue share on all revenue; annual spread over 12 months"},
})
PRICE_BOOK_DRAFT_20261123["plan_features"] = copy.deepcopy(_BOOK_20261111["plan_features"])
PRICE_BOOK_DRAFT_20261123["plan_features"]["free"]["live_funnels"] = 2       # 4.2: both included funnel builds can go live
_DEFAULT_MARGIN = PRICE_BOOK_DRAFT_20261123["margin_assumptions"]


FREE_MONTHLY = 30_000
_FREE_REVISION = "free30-"


def _new_allowances(source):
    """Derive a new version without editing any book already referenced by the ledger."""
    book = copy.deepcopy(source)
    book["version"] = _FREE_REVISION + source["version"]
    book["allowance_revision"] = 1
    free = book.setdefault("free", {})
    plan = book["plans"]["free"]
    monthly = max(FREE_MONTHLY, plan.get("monthly_credits", 0))
    plan.update(label="Free", monthly_credits=monthly)
    free.update(monthly_credits=monthly, open_signup_monthly=max(FREE_MONTHLY, free.get("open_signup_monthly", 0)))
    return book


DEFAULT_BOOK = _new_allowances(_BOOK_20261111)


def worst_credit_usd(book=None):
    """The highest provider cost of one credit, whatever it is spent on (cost_basis / credits, over every priced action)."""
    b = book or current(); cb = b.get("cost_basis") or {}
    return max(float(cb[k]["usd"]) / float(a["credits"]) for k, a in b["actions"].items() if (cb.get(k) or {}).get("usd") and a.get("credits"))


def margin_table(book=None):
    """MASTER_FINAL 4.5: worst-case monthly margin (USD) for every plan x billing period and every pack (list and member price).
    Platform keeps = (revenue - Stripe fee) x (1 - MBang share); worst AI cost = allowance x worst credit cost + included coaching at
    its per-answer cost + Autopilot per member (plans only). Annual and founding-annual are spread over 12 months."""
    b = book or current(); a = {**_DEFAULT_MARGIN, **(b.get("margin_assumptions") or {})}
    share = float((b.get("revshare") or {}).get("mbang_pct_of_net", 30)) / 100
    wc = worst_credit_usd(b); cb = b.get("cost_basis") or {}; inc = b.get("included_actions") or {}
    fee = lambda amt: amt * float(a["stripe_pct"]) / 100 + float(a["stripe_fixed_usd"])
    rows = []
    for pid, p in (b.get("plans") or {}).items():
        usd = (p.get("prices") or {}).get("usd") or {}
        if not usd: continue
        coach = sum(float((cb.get(k) or {}).get("usd") or 0) * n for k, n in (inc.get(pid) or {}).items())
        ai = float(p["monthly_credits"]) * wc + coach + float(a["autopilot_usd_per_member"])
        for per, amt in usd.items():
            months = 12 if per.endswith("y") else 1
            rev = float(amt) / months; f = fee(float(amt)) / months; keeps = (rev - f) * (1 - share)
            rows.append({"key": f"plan:{pid}:{per}", "revenue_usd": round(rev, 2), "stripe_usd": round(f, 2), "mbang_usd": round((rev - f) * share, 2),
                         "keeps_usd": round(keeps, 2), "ai_usd": round(ai, 2), "margin_usd": round(keeps - ai, 2),
                         "margin_pct": round(100 * (keeps - ai) / rev, 1) if rev else 0.0})
    for pid in b.get("packs") or {}:
        for who in ("list", "member"):
            amt, cr = pack_price(pid, "usd", who == "member", b)
            f = fee(amt); keeps = (amt - f) * (1 - share); ai = cr * wc
            rows.append({"key": f"pack:{pid}:{who}", "revenue_usd": round(amt, 2), "stripe_usd": round(f, 2), "mbang_usd": round((amt - f) * share, 2),
                         "keeps_usd": round(keeps, 2), "ai_usd": round(ai, 2), "margin_usd": round(keeps - ai, 2),
                         "margin_pct": round(100 * (keeps - ai) / amt, 1) if amt else 0.0})
    low = min(rows, key=lambda r: r["margin_usd"]) if rows else None
    plans = [r for r in rows if r["key"].startswith("plan:")]
    return {"version": b.get("version"), "worst_credit_usd": round(wc, 6), "assumptions": a, "rows": rows, "lowest": low,
            "lowest_plan": min(plans, key=lambda r: r["margin_usd"]) if plans else None}


def rollover_text(paid=True, book=None):
    """next-da246 F-07: the ONE rollover sentence Credits, Billing and /pricing all show (paid and free worded once, here)."""
    if not paid: return "Free credits don't roll over."
    b = book or current()
    try: pct = int((b.get("rollover") or {}).get("pct", 50) or 0)
    except Exception: pct = 50
    if pct <= 0: return "Unused plan credits don't roll over."
    share = "all of them" if pct >= 100 else "half" if pct == 50 else f"{pct}%"
    return f"Unused plan credits roll over once, up to {share}."


def estimate(key, book=None):
    """{credits, unit, basis} for a metered build quoted before it starts (J1). A book published before `estimates` existed uses the default."""
    b = book or current()
    return dict((b.get("estimates") or {}).get(key) or DEFAULT_BOOK["estimates"][key])


def first_week(book=None, costs=None):
    """J1 owner view: credits a typical first week uses at the CURRENT price book, against the free allowance and the welcome credits.
    costs: per-action overrides (credits.action_costs, e.g. the measured coach-answer average). Labelled as an assumption."""
    b = book or current(); acts = {**(b.get("actions") or {}), **(costs or {})}
    mix = b.get("first_week") or DEFAULT_BOOK["first_week"]
    rows = []
    for k, n in mix.items():
        per = (acts.get(k) or {}).get("credits")
        if per is None: per = estimate(k, b)["credits"] if k in (b.get("estimates") or DEFAULT_BOOK["estimates"]) else None
        if per is None: continue
        if k in (b.get("free_actions") or []): per = 0
        rows.append({"action": k, "count": int(n), "credits_each": float(per), "credits": int(math.ceil(float(per) * int(n) - 1e-9))})
    total = sum(r["credits"] for r in rows)
    free = b.get("free") or {}
    monthly = int(free.get("monthly_credits", (b.get("plans", {}).get("free") or {}).get("monthly_credits", 0)) or 0)
    welcome = int(free.get("welcome_credits", 0) or 0)
    return {"version": b.get("version"), "rows": rows, "total": total, "free_monthly": monthly, "welcome": welcome,
            "weeks_on_free_monthly": round(monthly / total, 2) if total else None,
            "weeks_on_welcome": round((monthly + welcome) / total, 2) if total else None,
            "label": "assumption, not your data: a typical first week's mix of actions at the current prices"}


# ---------------------------------------------------------------- storage
def _path():
    from . import config
    return Path(config.DATA_DIR) / "price_book.json"

_cache = {"m": None, "v": None}

def current():
    """The published price book (a deep copy). Falls back to DEFAULT_BOOK until the owner publishes one."""
    try: m = _path().stat().st_mtime_ns
    except OSError: m = 0
    if _cache["m"] == m and _cache["v"] is not None: return copy.deepcopy(_cache["v"])
    try: b = json.loads(_path().read_text())
    except (OSError, ValueError): b = copy.deepcopy(DEFAULT_BOOK)
    if not b.get("allowance_revision") and "free" in b.get("plans", {}):
        b = _new_allowances(b)
    for k, v in DEFAULT_BOOK["free_tools"].items(): b.setdefault("free_tools", {}).setdefault(k, dict(v))   # older published books
    _cache.update(m=m, v=b); return copy.deepcopy(b)

def view():
    """The published price book WITHOUT the copy, for callers that only read it (a price, a cap, the version). Never change what this
    returns. 8 Dec: one chat charge read the book nine times and each read deep-copied all of it, about 40% of the time a charge took
    (test_L04_charge_le_shown: 4,000 charges, over the gate's 300 s on a busy machine)."""
    try: m = _path().stat().st_mtime_ns
    except OSError: m = 0
    if _cache["m"] == m and _cache["v"] is not None: return _cache["v"]
    current(); return _cache["v"]

def _hist_init():
    with db.use(db.DB):
        db.x("CREATE TABLE IF NOT EXISTS price_book_history(version TEXT PRIMARY KEY, published REAL, by TEXT, book TEXT, note TEXT)")

def history():
    _hist_init()
    with db.use(db.DB):
        return [dict(r) for r in db.q("SELECT version, published, by, note FROM price_book_history ORDER BY published DESC") or []]

def get(version):
    if version == current()["version"]: return current()
    if version == _BOOK_20261111["version"]: return copy.deepcopy(_BOOK_20261111)
    if version == DEFAULT_BOOK["version"]: return copy.deepcopy(DEFAULT_BOOK)
    _hist_init()
    with db.use(db.DB): r = db.q("SELECT book FROM price_book_history WHERE version=?", (version,), one=True)
    if r: return json.loads(r["book"])
    # A derived version is reserved only if its legacy base exists.
    # Published descendants (e.g. payment price mappings) have their own rows.
    if version.startswith(_FREE_REVISION):
        base = get(version[len(_FREE_REVISION):])
        if not base.get("allowance_revision"):
            return _new_allowances(base)
    raise KeyError(version)

def _num(v, name, lo=0.0):
    try: f = float(v)
    except (TypeError, ValueError): raise ValueError(f"{name} must be a number")
    if math.isnan(f) or f < lo: raise ValueError(f"{name} must be at least {lo:g}")
    return f

def validate(book):
    """Shape and sanity checks; raises ValueError with a plain message."""
    if not isinstance(book, dict): raise ValueError("price book must be an object")
    v = str(book.get("version") or "")
    if not v or len(v) > 60 or not v.replace("-", "").replace("_", "").replace(".", "").isalnum(): raise ValueError("version must be letters, digits, - _ .")
    for k, a in (book.get("actions") or {}).items():
        _num(a.get("credits"), f"actions.{k}.credits")
    for k, p in (book.get("plans") or {}).items():
        _num(p.get("monthly_credits"), f"plans.{k}.monthly_credits")
    for k, p in (book.get("packs") or {}).items():
        _num(p.get("credits"), f"packs.{k}.credits", 1)
        for cur, amt in (p.get("prices") or {}).items(): _num(amt, f"packs.{k}.prices.{cur}", 0.5)
    _num(book.get("fallback_multiplier", FALLBACK_MULTIPLIER), "fallback_multiplier", 1)
    _num(book.get("fallback_credit_usd", FALLBACK_CREDIT_USD), "fallback_credit_usd", 0.0001)
    missing = [k for k in DEFAULT_BOOK["actions"] if k not in (book.get("actions") or {})]
    if missing: raise ValueError("every action needs a price: missing " + ", ".join(missing))
    below = floor_check(book=book)["below"]
    if below: raise ValueError(f"these actions would sell below {FLOOR_MULTIPLE:g}x their worst-case cost at the cheapest credit price: " + ", ".join(below))
    return True

def publish(draft, by, note=""):
    """Publish a new immutable version (owner only; the API checks the role). Unknown top-level keys are kept; the version id must be new."""
    validate(draft); _hist_init(); ver = str(draft["version"])
    try:
        get(ver)
    except KeyError:
        pass
    else:
        raise ValueError(f"version {ver} already exists; published versions can't be changed (use a new version id)")
    with db.use(db.DB):
        db.x("INSERT INTO price_book_history(version, published, by, book, note) VALUES(?,?,?,?,?)",
             (ver, time.time(), str(by), json.dumps(draft, sort_keys=True), str(note)[:300]))
        db.audit(str(by), "price_book_published", ver, str(note)[:200])
    tmp = _path().with_suffix(f".{uuid.uuid4().hex}.tmp"); tmp.write_text(json.dumps(draft, indent=1, sort_keys=True)); tmp.replace(_path())
    _cache["m"] = None
    return current()

_publish_lock = threading.Lock()


def publish_allowances(patch, by):
    """Publish whole-credit limits only. No price, pack or payment changes."""
    if not isinstance(patch, dict):
        raise ValueError("Expected monthly allowances")
    with _publish_lock:
        book = current()
        if patch.get("expected_version", book["version"]) != book["version"]:
            raise ValueError("The allowances changed. Refresh before saving.")
        amounts = {k: v for k, v in patch.items() if k != "expected_version"}
        plans = {name + "_monthly_credits": name for name in book["plans"]}
        if not amounts or amounts.keys() - plans.keys() - {"membership_monthly_credits", "open_signup_monthly"}:
            raise ValueError("Choose a valid plan allowance")
        for field, value in amounts.items():
            if type(value) is not int or not 1 <= value <= 10_000_000:
                raise ValueError("Allowances must be whole credits from 1 to 10,000,000")
            if field == "membership_monthly_credits":
                book[field] = value
            elif field == "open_signup_monthly":
                book["free"][field] = value
            else:
                book["plans"][plans[field]]["monthly_credits"] = value
                if plans[field] == "free":
                    book["free"]["monthly_credits"] = value
        book["version"] = time.strftime("pb-%Y%m%d-%H%M%S-", time.gmtime()) + uuid.uuid4().hex[:12]
        book["allowance_revision"] = 1
        return publish(book, by, "Monthly allowances: " + ", ".join(sorted(amounts)))


def draft_from_current(new_version, **changes):
    """A copy of the current book with a new version id and top-level changes applied (helper for the owner page and scripts)."""
    b = current(); b.update(copy.deepcopy(changes)); b["version"] = new_version; return b


# ---------------------------------------------------------------- maths
def action_credits(action, qty=1, book=None):
    """Credits for qty units of an action (video per second, voice/browser per started minute: the caller passes whole units).
    Rounded UP to a whole credit."""
    b = book or current(); a = (b.get("actions") or {}).get(action)
    if a is None and book is None: a = DEFAULT_BOOK["actions"].get(action)   # a book published before this action existed: the default price, never free
    if a is None: raise KeyError(f"unknown action {action}")
    if action in (b.get("free_actions") or []): return 0
    return int(math.ceil(float(a["credits"]) * float(qty) - 1e-9))

def fallback_credits(cost_usd, book=None):
    """Metered work with no action price: ceil(cost x 9 / 0.006). Never 0 for a paid call (a positive cost is at least 1 credit)."""
    b = book or current(); cost = float(cost_usd or 0)
    if cost <= 0: return 0
    return max(1, int(math.ceil(cost * float(b.get("fallback_multiplier", FALLBACK_MULTIPLIER)) / float(b.get("fallback_credit_usd", FALLBACK_CREDIT_USD)) - 1e-9)))

def plan(plan_id, book=None):
    b = book or current(); p = (b.get("plans") or {}).get(plan_id)
    if p is None: raise KeyError(f"unknown plan {plan_id}")
    return p

def features(plan_id, book=None):
    b = book or current()
    return dict((b.get("plan_features") or {}).get(plan_id) or (b.get("plan_features") or {}).get("free") or {})

def outcomes(credits, book=None, costs=None):
    """What a balance buys, for the UI: e.g. 40,000 -> 40 funnels, 1,600 coaching answers, 100 five-second 1080p videos.
    costs (credits.action_costs) overrides per-action credits, so every page uses the member's real average per answer (A20)."""
    b = book or current(); c = max(0.0, float(credits or 0)); a = {**b["actions"], **(costs or {})}
    per = lambda k, q=1: max(1, a[k]["credits"] * q)
    return {"funnels": int(c // per("funnel_build")), "webinars": int(c // per("webinar_build")),
            "coaching_answers": int(c // per("coach_answer")), "quick_replies": int(c // per("chat_quick")),
            "images": int(c // per("image")), "short_videos_1080p": int(c // per("video_1080p", 5)),
            "voice_minutes": int(c // per("voice_minute"))}

def pack_price(pack_id, currency, member=False, book=None):
    """(amount in major units, credits) for a pack; plan members get the member discount."""
    b = book or current(); p = b["packs"][pack_id]; amt = float(p["prices"][currency])
    if member: amt = round(amt * (100 - float(b["pack_member_discount"]["pct"])) / 100, 2)
    return amt, int(p["credits"])

def credit_prices(book=None):
    """Effective USD per credit for every way of buying credits (plans monthly/annual/founding, packs at list and member price)."""
    b = book or current(); out = {}
    for pid, p in (b.get("plans") or {}).items():
        mc = float(p.get("monthly_credits") or 0); usd = (p.get("prices") or {}).get("usd") or {}
        if not mc or not usd: continue
        for k, amt in usd.items():
            out[f"plan:{pid}:{k}"] = (float(amt) / 12 if k.endswith("y") else float(amt)) / mc
    for pid in b.get("packs") or {}:
        for member in (False, True):
            amt, cr = pack_price(pid, "usd", member, b); out[f"pack:{pid}:{'member' if member else 'list'}"] = amt / cr
    return out

def floor_check(min_ratio=None, credit_usd=None, book=None):
    """Every action's price at credit_usd (default: the CHEAPEST way to buy credits) divided by its worst-case provider cost.
    Returns {"credit_usd", "cheapest", "ratios": {action: ratio}, "below": [actions under min_ratio]}."""
    min_ratio = FLOOR_MULTIPLE if min_ratio is None else min_ratio
    b = book or current(); prices = credit_prices(b)
    cheapest = min(prices.items(), key=lambda kv: kv[1]) if prices else ("fallback", b.get("fallback_credit_usd", FALLBACK_CREDIT_USD))
    cu = float(credit_usd if credit_usd is not None else cheapest[1]); raw = {}
    for k, a in b["actions"].items():
        basis = ((b.get("cost_basis") or {}).get(k) or {}).get("usd")
        if basis: raw[k] = float(a["credits"]) * cu / float(basis)
    # metered work with no action price (AI tokens etc.) sells at fallback_multiplier / fallback_credit_usd credits per dollar of cost
    raw["metered_fallback"] = float(b.get("fallback_multiplier", FALLBACK_MULTIPLIER)) * cu / float(b.get("fallback_credit_usd", FALLBACK_CREDIT_USD))
    # "below" uses the unrounded ratio, so 4.496x never passes as 4.50x
    return {"credit_usd": round(cu, 6), "cheapest": cheapest[0], "ratios": {k: round(r, 2) for k, r in raw.items()},
            "below": sorted(k for k, r in raw.items() if r < min_ratio)}


# ---------------------------------------------------------------- feature flags (owner database settings; money flags are box-only)
from .settings import BILLING_FLAGS as FLAGS

def flag(name):
    """Billing flags live in the OWNER database settings and are flipped only on the box (scripts/tenant_admin.py).
    billing_v2_enabled defaults ON outside production and OFF in production; every other flag defaults OFF in production too."""
    if name not in FLAGS: raise KeyError(name)
    from . import settings, live_ops
    try:
        with db.use(db.DB): v = settings.get(name, None)
    except Exception: v = None
    if v is None: return not live_ops.production()
    return v is True or str(v).lower() in ("1", "true", "on", "yes")

def v2_enabled():
    """OPERATOR_BILLING_V2=0 forces billing v2 OFF (safe direction only: there is no env value that turns it on); the legacy
    v1 test files use it so they keep testing the v1 path that production still runs until the box flag is set."""
    import os
    if (os.environ.get("OPERATOR_BILLING_V2") or "").strip() == "0": return False
    return flag("billing_v2_enabled")
