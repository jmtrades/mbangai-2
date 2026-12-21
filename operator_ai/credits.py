"""Credits billing on top of usage metering (W6, 31 Oct; model approved by Junior).

How it works:
- Every plan includes a monthly allowance of credits. The allowance refreshes at the start of each billing cycle (one calendar month
  from the workspace's anchor day). Unused allowance does NOT roll over. Top-up credits do roll over and are spent only after the
  allowance is used up.
- Every metered action recorded by usage.record() costs credits:
      credits = units / per * cost_usd * (1 + margin) / credit_usd
  The owner sets each provider cost (cost_usd per `per` units), the margin and the value of one credit (credit_usd), or fixes a
  flat `credits` rate for a kind. The defaults are ESTIMATES and must be checked against real provider invoices before launch.
- Low balance: when the balance falls below low_pct of the plan allowance, the workspace is flagged (balance()["low"], the
  X-Credits header, an in-app notification and an audit entry), once per cycle.
- Out of credits: metered tools, renders, page reads and sends raise OutOfCredits. The API returns HTTP 402 with a plain message
  and a top-up action. AI chat falls back to the labelled rules-only path, and the X-Credits: out header tells the UI to show the
  top-up banner. No metered action ever fails silently.
- Top-ups: Stripe Checkout through the PLATFORM Stripe key (OPERATOR_STRIPE_PLATFORM_SECRET_KEY). With no key the adapter runs in
  SETUP mode: nothing is charged, an order is recorded, and a clearly labelled TEST completion is available. Live keys (sk_live_)
  are refused unless OPERATOR_CREDITS_STRIPE_LIVE=1, so nothing real is charged until the owner switches it on.
  Fulfilment is driven by the checkout.session.completed webhook, signed and verified in console.payment_webhook. Each order is
  credited exactly once.
- Isolation: the wallet, ledger and orders live in each workspace's own DB. The platform config (plans, packs, rates) is one JSON
  file that only the owner can change. The owner's own workspace is never charged.
"""
import calendar, contextlib, json, math, os, re, secrets, time
from .config import brand as _brand
from pathlib import Path
from . import db

DEFAULT_CONFIG = {
    "credit_usd": 0.01,          # 1 credit = $0.01 of provider cost after margin
    "margin": 0.5,               # 50% over provider cost
    "low_pct": 0.1,
    "rollover_months": 0,   # 0 = unused allowance expires at cycle end (default). 1 = it rolls into the next cycle once, then expires
    "default_plan": "starter",
    # ESTIMATED provider costs (USD per `per` units). Replace them with real invoice figures before launch.
    "rates": {"tokens": {"cost_usd": 0.002, "per": 1000}, "browser_page": {"cost_usd": 0.002, "per": 1},
              "media_render": {"cost_usd": 0.04, "per": 1}, "send": {"cost_usd": 0.001, "per": 1},
              "llm_call": {"credits": 0}, "tool_call": {"credits": 0}, "api_action": {"credits": 0}, "app_read": {"credits": 0}},
    "plans": {"starter": {"label": "Starter", "monthly_credits": 5000}, "growth": {"label": "Growth", "monthly_credits": 20000},
              "scale": {"label": "Scale", "monthly_credits": 60000},
              "membership": {"label": _brand() + " membership", "monthly_credits": 50000}},
    "packs": {"pack_1k": {"label": "1,000 credits", "credits": 1000, "price_minor": 1500, "currency": "gbp"},
              "pack_5k": {"label": "5,000 credits", "credits": 5000, "price_minor": 6500, "currency": "gbp"},
              "pack_20k": {"label": "20,000 credits", "credits": 20000, "price_minor": 24000, "currency": "gbp"}},
    # Stripe subscription price id or lookup_key -> plan id. Set this when the subscription products exist in Stripe. A price can
    # also carry metadata.plan, and a subscription metadata.plan; the first match wins.
    "plan_prices": {"opai_membership_m_usd": "membership", "opai_membership_y_usd": "membership"},
}
_lock = db.PathLock(reentrant=True); _ready = set()   # per workspace db (was process-wide)


# ---------------------------------------------------------------- platform config (owner only)
def _cfg_path():
    from . import config
    return Path(config.DATA_DIR) / "credits_config.json"
_cc = {"m": None, "v": None}
def config():
    try: m = _cfg_path().stat().st_mtime_ns
    except OSError: m = 0
    if _cc["m"] == m and _cc["v"]: c = json.loads(json.dumps(_cc["v"]))
    else:
        c = _load(); _cc.update(m=m, v=c); c = json.loads(json.dumps(c))
    return _with_membership(_v2_overlay(c) if _v2() else c)

def _v2():
    """Billing v2 (price book) on? Off in production until the box flag says so; on in dev/test (price_book.flag)."""
    try:
        from . import price_book; return price_book.v2_enabled()
    except Exception: return False

def _v2_overlay(c):
    """Billing v2: plans and packs come from the versioned price book; the legacy config keeps low_pct and plan_prices."""
    from . import price_book
    b = price_book.view(); cur = currency(b)
    c["plans"] = {k: {"label": p["label"], "monthly_credits": p["monthly_credits"]} for k, p in b["plans"].items()}
    c["packs"] = {k: {"label": f"{int(p['credits']):,} credits", "credits": int(p["credits"]), "currency": cur,
                      "price_minor": int(round(float(p["prices"][cur]) * 100)), "free_ok": bool(p.get("free_ok", True))}
                  for k, p in b["packs"].items() if cur in (p.get("prices") or {})}
    c["default_plan"] = "free"; c["plan_prices"] = {**c.get("plan_prices", {}), **(b.get("plan_prices") or {})}
    c["price_book_version"] = b["version"]; c["actions"] = {k: a["credits"] for k, a in b["actions"].items()}
    return c
def _with_membership(c):
    """launch-push (Junior t890s5547): the public membership always grants 50,000 credits a month (yearly too), from price_book.MEMBERSHIP."""
    try:
        from . import price_book
        m = price_book.MEMBERSHIP
        n = int(m.get("included_credits") or 0)
        c.setdefault("plans", {})["membership"] = {"label": m["label"], "monthly_credits": n}
        pp = c.setdefault("plan_prices", {})
        for k in ("opai_membership_m_usd", "opai_membership_y_usd"):
            pp.setdefault(k, "membership")
    except Exception:
        pass
    return c


def currency(book=None):
    """F-004: the currency members see AND pay in. MBang AI is a UK product, so pounds, unless the owner sets this workspace's
    billing_currency to usd (a US-billed member). Chosen in code so a saved price book with default_currency usd can't flip it."""
    try:
        if getattr(db._lock._tl, "s", None):
            # This thread already holds the database lock (a Stripe renewal / fulfil transaction calls config()); settings.get would
            # wait on that same non-reentrant lock forever. Read the one row on a separate connection instead (WAL: never blocked).
            c = db.conn()
            try: r = c.execute("SELECT v FROM settings WHERE k='billing_currency'").fetchone()
            except Exception: r = None
            finally: c.close()
            v = str(json.loads(r["v"]) if r else "").strip().lower()
        else:
            from . import settings
            v = str(settings.get("billing_currency", "") or "").strip().lower()
        if v in ("usd", "gbp"): return v
    except Exception as e:
        from . import ops_alerts; ops_alerts.report("credits.currency", e)   # P2-14: falls back to pounds, but says so
    return "gbp"

PAID_LIST_MSG = "You're on the list. We'll tell you here in the app when paid plans open. Nothing was charged."
def join_paid_list(username, pack=""):
    """F-004 / M-1: 'Join the paid-plan list' while paid plans are closed. Recorded in this workspace only; nothing is sent."""
    db.x("CREATE TABLE IF NOT EXISTS paid_plan_list(username TEXT PRIMARY KEY, ts REAL, pack TEXT)")
    db.x("INSERT OR REPLACE INTO paid_plan_list(username,ts,pack) VALUES(?,?,?)", (str(username)[:80], time.time(), str(pack)[:40]))
    db.audit(username, "paid_plan_list_joined", "credits", str(pack)[:40])
    return {"ok": True, "message": PAID_LIST_MSG}

def _load():
    c = json.loads(json.dumps(DEFAULT_CONFIG))
    try:
        saved = json.loads(_cfg_path().read_text())
        for k in ("credit_usd", "margin", "low_pct", "default_plan", "rollover_months"):
            if k in saved: c[k] = saved[k]
        for k in ("rates", "plans", "packs", "plan_prices"):
            if isinstance(saved.get(k), dict): c[k] = {**c[k], **saved[k]}
    except (OSError, ValueError): pass
    return c

V2_LOCKED = ("credit_usd", "margin", "rates", "plans", "packs", "default_plan")

def set_config(patch, by="owner"):
    """Validate and save the owner's changes. Unknown keys are rejected, and numbers must be non-negative. With billing v2 on,
    prices, plans and packs change only by publishing a new price-book version (versioned, audited, grandfathered)."""
    from .usage import KINDS
    if _v2():
        bad = [k for k in (patch or {}) if k in V2_LOCKED]
        if bad: raise ValueError(f"{', '.join(bad)}: prices, plans and packs live in the versioned price book; publish a new version instead")
    cur = {}
    try: cur = json.loads(_cfg_path().read_text())
    except (OSError, ValueError): pass
    def num(v, name, lo=0.0, hi=1e9):
        try: f = float(v)
        except (TypeError, ValueError): raise ValueError(f"{name} must be a number")
        if not (lo <= f <= hi) or math.isnan(f): raise ValueError(f"{name} must be between {lo:g} and {hi:g}")
        return f
    for k, v in (patch or {}).items():
        if k == "credit_usd": cur[k] = num(v, k, 0.0001, 100)
        elif k == "margin": cur[k] = num(v, k, 0, 20)
        elif k == "low_pct": cur[k] = num(v, k, 0, 1)
        elif k == "rollover_months": cur[k] = int(num(v, k, 0, 1))
        elif k == "default_plan":
            if v not in config()["plans"] and v not in (patch.get("plans") or {}): raise ValueError("default_plan must be an existing plan")
            cur[k] = v
        elif k == "rates":
            r = cur.setdefault("rates", {})
            for kind, spec in (v or {}).items():
                if kind not in KINDS: raise ValueError(f"unknown metered kind: {kind}")
                if "credits" in spec: r[kind] = {"credits": num(spec["credits"], f"{kind}.credits")}
                else: r[kind] = {"cost_usd": num(spec.get("cost_usd"), f"{kind}.cost_usd"), "per": max(1.0, num(spec.get("per", 1), f"{kind}.per", 1))}
        elif k == "plans":
            p = cur.setdefault("plans", {})
            for pid, spec in (v or {}).items():
                if not str(pid).replace("_", "").isalnum(): raise ValueError("plan id must be letters, digits or _")
                p[pid] = {"label": str(spec.get("label") or pid)[:60], "monthly_credits": int(num(spec.get("monthly_credits"), f"{pid}.monthly_credits"))}
        elif k == "packs":
            p = cur.setdefault("packs", {})
            for pid, spec in (v or {}).items():
                if spec is None: p[pid] = None; continue
                if not str(pid).replace("_", "").isalnum(): raise ValueError("pack id must be letters, digits or _")
                cur_ = str(spec.get("currency") or "gbp").lower()
                if cur_ not in ("gbp", "usd", "eur"): raise ValueError("currency must be gbp, usd or eur")
                p[pid] = {"label": str(spec.get("label") or pid)[:60], "credits": int(num(spec.get("credits"), f"{pid}.credits", 1)),
                          "price_minor": int(num(spec.get("price_minor"), f"{pid}.price_minor", 50)), "currency": cur_}
        elif k == "plan_prices":
            pp = cur.setdefault("plan_prices", {}); plans = {**config()["plans"], **(patch.get("plans") or {})}
            for price, plan in (v or {}).items():
                if not str(price).replace("_", "").replace("-", "").isalnum(): raise ValueError("price id must be letters, digits, _ or -")
                if plan is not None and plan not in plans: raise ValueError(f"plan_prices: {plan} isn't a plan")
                pp[str(price)] = plan
        else: raise ValueError(f"unknown setting: {k}")
    with _lock:
        tmp = _cfg_path().with_suffix(".tmp"); tmp.write_text(json.dumps(cur, indent=1)); tmp.replace(_cfg_path()); _cc['m'] = None
    try:
        with db.use(db.DB): db.audit(by, "credits_config_changed", "platform", json.dumps(patch)[:400])
    except Exception as e:
        from . import ops_alerts; ops_alerts.report("credits.config_audit", e)
    return public_config()

def packs():
    """The packs as charged. A pack with a dollar price in price_book.PACK_PRICES_USD is charged in dollars at that price."""
    from . import price_book
    out = {}
    for k, v in config()["packs"].items():
        if not v: continue
        if price_book.PACK_PRICES_USD.get(k): v = {**v, **{f: price_book.pack_display(k)[f] for f in ("currency", "price_minor")}}
        out[k] = v
    return out

def member_packs():
    """The packs as members see them: in dollars, or price_pending (shown as 'Price coming soon') until Junior sets the dollar prices."""
    from . import price_book
    return {k: {**v, **price_book.pack_display(k)} for k, v in packs().items()}

def public_config():
    c = config(); c["packs"] = packs(); c["rate_credits"] = {k: rate(k, c) for k in c["rates"]}
    c["billing_v2"] = _v2(); return c

def rate(kind, c=None):
    """Credits per ONE unit of `kind`. Billing v2: an action key is priced by the price book; a legacy metered kind charges 0 while
    an action covers the work (usage.action context), otherwise the fallback formula on its provider cost (never 0 for paid work)."""
    c = c or config()
    if _v2():
        from . import price_book, usage
        b = price_book.view()
        if kind in b["actions"]: return float(price_book.action_credits(kind, 1, b))
        if usage.action_active(): return 0.0
        r = c["rates"].get(kind)
        if not r: return 0.0
        if "credits" in r: return float(r["credits"])
        return float(r["cost_usd"]) / float(r.get("per") or 1) * float(b["fallback_multiplier"]) / float(b["fallback_credit_usd"])
    r = c["rates"].get(kind)
    if not r: return 0.0
    if "credits" in r: return float(r["credits"])
    return float(r["cost_usd"]) / float(r.get("per") or 1) * (1 + float(c["margin"])) / float(c["credit_usd"])

def _q(qty): return f"{qty:,.0f}" if float(qty) >= 1000 else f"{qty:g}"
def cost(kind, qty=1):
    if _v2():
        from . import price_book, usage
        b = price_book.view()
        if kind in b["actions"]: return float(price_book.action_credits(kind, qty, b))
        if kind in price_book.DEFAULT_BOOK["actions"]: return float(price_book.action_credits(kind, qty))   # added after the published book: default price
        r = config()["rates"].get(kind) or {}
        if "cost_usd" in r and not usage.action_active():   # fallback: whole credits per call, rounded up
            return float(price_book.fallback_credits(float(r["cost_usd"]) / float(r.get("per") or 1) * float(qty), b))
    return round(rate(kind) * float(qty), 4)

# ---------------------------------------------------------------- workspace wallet (tenant DB)
def _charged():
    """Only client workspaces pay. The owner's own workspace (and legacy single-tenant mode) is never charged."""
    from . import tenancy
    t = tenancy.current()
    ok = bool(t) and t.get("kind") == "client"
    if ok: _vip_keep_full(t)
    return ok

# Junior 11 Dec 2026: complimentary unlimited credits for the VIP addresses (vip_access.py). The workspace stays an ordinary charged member
# workspace (every action is still metered and shown on its receipt and in the ledger), but its wallet is put on the membership plan and kept
# topped up with a labelled complimentary grant, so it never runs short, never sees an out-of-credits block and never needs to buy.
VIP_FLOOR, VIP_GRANT = 1_000_000.0, 9_000_000.0
VIP_WHY = "complimentary unlimited access (owner)"
_VIP_NEXT: dict = {}

def is_vip():
    try:
        from . import tenancy, vip_access
        return vip_access.is_vip_tenant(tenancy.current())
    except Exception: return False

def _vip_keep_full(t):
    try:
        from . import vip_access
        if not vip_access.is_vip_tenant(t): return
        k = str(db.path()); now = time.time()
        if _VIP_NEXT.get(k, 0) > now: return
        _VIP_NEXT[k] = now + 30   # first, so the balance() these calls return can't come back here
        with _lock:
            w = _wallet()
            if str(w.get("plan") or "free") == "free" and "membership" in config().get("plans", {}):
                set_plan("membership", by="vip_access"); w = _wallet()
            if float(w.get("allowance_left") or 0) + float(w.get("topup_left") or 0) < VIP_FLOOR:
                grant(VIP_GRANT, by="vip_access", why=VIP_WHY)
    except Exception as e:
        print("vip credits:", type(e).__name__, flush=True)

def _init():
    p = str(db.path())
    if p in _ready: return
    with _lock:
        db.x("""CREATE TABLE IF NOT EXISTS credit_wallet(id INTEGER PRIMARY KEY CHECK(id=1), plan TEXT, anchor_day INTEGER, cycle_start REAL,
                cycle_end REAL, allowance REAL, allowance_left REAL, topup_left REAL, warned_cycle REAL, updated REAL)""")
        db.x("""CREATE TABLE IF NOT EXISTS credit_ledger(id INTEGER PRIMARY KEY, ts REAL, kind TEXT, amount REAL, bucket TEXT, username TEXT,
                ref TEXT, detail TEXT)""")
        db.x("""CREATE TABLE IF NOT EXISTS credit_orders(id TEXT PRIMARY KEY, pack TEXT, credits INTEGER, price_minor INTEGER, currency TEXT,
                mode TEXT, status TEXT, session_id TEXT, username TEXT, created REAL, paid REAL)""")
        db.x("""CREATE TABLE IF NOT EXISTS credit_holds(id TEXT PRIMARY KEY, ts REAL, kind TEXT, qty REAL, amount REAL, from_allow REAL,
                from_topup REAL, cycle_start REAL, status TEXT, username TEXT, detail TEXT)""")
        db.x("CREATE TABLE IF NOT EXISTS credit_events(event_id TEXT PRIMARY KEY, type TEXT, ts REAL, result TEXT)")
        for tbl, col in (("credit_wallet", "sub_id TEXT"), ("credit_wallet", "sub_status TEXT"), ("credit_wallet", "sub_customer TEXT"),
                         ("credit_wallet", "interval TEXT"), ("credit_wallet", "term_end REAL"),
                         ("credit_orders", "payment_intent TEXT"), ("credit_orders", "refunded_minor INTEGER DEFAULT 0"),
                         ("credit_orders", "clawed REAL DEFAULT 0")):
            try: db.x(f"ALTER TABLE {tbl} ADD COLUMN {col}")
            except Exception as e:
                if "duplicate column" not in str(e).lower():   # the column already being there is the normal case
                    from . import ops_alerts; ops_alerts.report("credits.schema", e)
        _ready.add(p)

def _add_month(ts, anchor_day):
    t = time.gmtime(ts); y, m = (t.tm_year + (t.tm_mon // 12), t.tm_mon % 12 + 1)
    d = min(anchor_day, calendar.monthrange(y, m)[1])
    return calendar.timegm((y, m, d, 0, 0, 0))

def _ledger(kind, amount, bucket, ref="", detail="", username=None):
    from . import usage
    db.x("INSERT INTO credit_ledger(ts,kind,amount,bucket,username,ref,detail) VALUES(?,?,?,?,?,?,?)",
         (time.time(), kind, round(amount, 4), bucket, username or usage.user(), ref, str(detail)[:200]))

def _close_cycle(w):
    """End of a cycle: what happens to the unused allowance. Default (rollover_months=0): it all expires. With rollover_months=1
    (owner switch, OFF by default) this cycle's fresh allowance rolls into the next cycle once; credits that already rolled in are
    spent first (FIFO) and whatever is left of them expires now. Returns the credits carried into the next cycle."""
    left = max(0.0, float(w["allowance_left"] or 0))
    if left <= 0: return 0.0
    if int(config().get("rollover_months") or 0) < 1:
        _ledger("expire", -left, "allowance", "cycle", "unused monthly allowance (doesn't roll over)", "system"); return 0.0
    fresh = min(left, max(0.0, float(w["allowance"] or 0))); old = round(left - fresh, 4)
    if old > 0: _ledger("expire", -old, "allowance", "cycle", "rolled-over credits from last month not used (they last one extra month)", "system")
    if fresh > 0: _ledger("rollover", 0, "allowance", "cycle", f"{fresh:,.0f} unused credits roll into next month (use them first; they expire after one month)", "system")
    return round(fresh, 4)

def _wallet(now=None):
    """Load the wallet, creating it on first use and refreshing the allowance when a new cycle has started."""
    if _v2(): return _v2_wallet(now)
    _init(); now = now or time.time()
    w = db.q("SELECT * FROM credit_wallet WHERE id=1", one=True)
    if not w:
        c = config(); plan = c["default_plan"]; allow = float(c["plans"].get(plan, {}).get("monthly_credits", 0))
        t = time.gmtime(now); start = calendar.timegm((t.tm_year, t.tm_mon, t.tm_mday, 0, 0, 0))
        db.x("INSERT OR IGNORE INTO credit_wallet(id,plan,anchor_day,cycle_start,cycle_end,allowance,allowance_left,topup_left,warned_cycle,updated) "
             "VALUES(1,?,?,?,?,?,?,0,0,?)", (plan, t.tm_mday, start, _add_month(start, t.tm_mday), allow, allow, now))
        _ledger("grant", allow, "allowance", "cycle", f"{plan} monthly allowance", "system")
        w = db.q("SELECT * FROM credit_wallet WHERE id=1", one=True)
    _sweep_holds(now)
    if w.get("sub_id") or w.get("interval") == "y":
        # Subscription-managed: a monthly plan refreshes on invoice.paid. A yearly plan still grants this month's allowance
        # each month inside the paid term (Junior t890s5547: yearly members get the same 50,000 each month), then expires
        # leftover credits if the term ends without a renewal. Top-ups keep working either way.
        annual = (w.get("interval") or "m") == "y"
        term = float(w.get("term_end") or 0)
        if annual and term and now >= w["cycle_end"] and w["cycle_end"] < term - 60:
            while now >= w["cycle_end"] and w["cycle_end"] < term - 60:
                allow = float(config()["plans"].get(w["plan"], {}).get("monthly_credits", w["allowance"]))
                start, end = w["cycle_end"], _add_month(w["cycle_end"], w["anchor_day"])
                db.x("UPDATE credit_wallet SET cycle_start=?, cycle_end=?, allowance=?, allowance_left=allowance_left+?, updated=? WHERE id=1",
                     (start, end, allow, allow, now))
                _ledger("grant", allow, "allowance", "cycle", f"{w['plan']} monthly allowance (annual plan)", "system")
                w = db.q("SELECT * FROM credit_wallet WHERE id=1", one=True)
            return w
        if now >= w["cycle_end"] and w["allowance_left"] > 0:
            _ledger("expire", -w["allowance_left"], "allowance", "cycle", "period ended without a paid renewal", "system")
            db.x("UPDATE credit_wallet SET allowance_left=0, updated=? WHERE id=1", (now,))
            w = db.q("SELECT * FROM credit_wallet WHERE id=1", one=True)
        return w
    while now >= w["cycle_end"]:
        allow = float(config()["plans"].get(w["plan"], {}).get("monthly_credits", w["allowance"]))
        carry = _close_cycle(w)
        start, end = w["cycle_end"], _add_month(w["cycle_end"], w["anchor_day"])
        db.x("UPDATE credit_wallet SET cycle_start=?, cycle_end=?, allowance=?, allowance_left=?, updated=? WHERE id=1", (start, end, allow, allow + carry, now))
        _ledger("grant", allow, "allowance", "cycle", f"{w['plan']} monthly allowance", "system")
        w = db.q("SELECT * FROM credit_wallet WHERE id=1", one=True)
    return w

def plan_label(plan, c=None):
    """Fix 13 Nov (billing P1 item 4): the label matches how the workspace joined. "Free (programme)" only for a programme
    member; a self-serve member on the free plan sees "Free"."""
    c = c or config(); lab = c["plans"].get(plan, {}).get("label", plan)
    if plan == "free":
        try:
            from . import tenancy
            if not tenancy.is_programme(): return "Free"
        except Exception as e:
            from . import ops_alerts; ops_alerts.report("credits.plan_label", e)
    return lab

def balance():
    if not _charged(): return {"charged": False, "message": "This workspace isn't charged credits."}
    with _lock: w = _wallet()
    c = config(); tot = round(w["allowance_left"] + w["topup_left"], 2)   # spendable now (holds already set aside)
    # MASTER_f630 LB-07 part 2 (F-08): a hold is RESERVED, not spent. The wallet takes it out up front (so two actions can't both pass on the
    # same last credits), but the member-facing figures add it back and show it as "reserved" until the work is charged or the hold is
    # released. `available` is what a new action can still take; internal gates read that, never `balance`.
    held = db.q("SELECT amount, from_allow, from_topup, cycle_start FROM credit_holds WHERE status='held'") or []
    v2 = _v2()
    h_a = sum(float(h["from_allow"] or 0) for h in held if v2 or h["cycle_start"] == w["cycle_start"])   # v1: an earlier cycle's allowance expired
    h_t = sum(float(h["from_topup"] or 0) for h in held)
    reserved = round(sum(float(h["amount"] or 0) for h in held), 2)
    low = tot < float(c["low_pct"]) * max(1.0, w["allowance"]); out = tot <= 0
    per = answer_cost(); left = max(0, int(tot // per))
    msg = (f"{OUT_MSG} Your allowance refreshes on {time.strftime('%d %b %Y', time.gmtime(w['cycle_end']))}.") if out else           (f"You've used most of this month's credits: about {left:,} answer{'' if left == 1 else 's'} left." if low else "")
    out_ = {"charged": True, "plan": w["plan"], "plan_label": plan_label(w["plan"], c),
            "allowance": w["allowance"], "allowance_left": round(w["allowance_left"] + h_a, 2), "topup_left": round(w["topup_left"] + h_t, 2),
            "balance": round(tot + h_a + h_t, 2), "available": tot, "low": low, "out": out, "message": msg, "answer_cost": per, "answers_left": left,
            "out_message": OUT_MSG, "button": out_button(), "cycle_start": w["cycle_start"], "cycle_end": w["cycle_end"],
            "clock": "UTC", "topup": {"action": "POST /api/credits/topup", "packs": member_packs()},
            "reserved": reserved,
            "reserved_note": (f"{reserved:,.0f} credits are reserved for work in progress. They're only spent if the work runs, and "
                              "anything unused comes back.") if reserved > 0 else "",
            "subscription": {"linked": bool(w.get("sub_id")), "status": w.get("sub_status") or ("" if w.get("sub_id") else "not linked"),
                             "renews": w["cycle_end"] if w.get("sub_id") else None,
                             "awaiting_renewal": bool(w.get("sub_id")) and time.time() >= w["cycle_end"]},
            # C16: counted from the ledger (this cycle / all time), so they move with real builds and answers
            "used_for": _safe_used_for(w["cycle_start"]), "used_for_all_time": _safe_used_for(None),
            **_rules(w["plan"]),
            **(_v2_balance_extra() if _v2() else {})}
    if is_vip():   # Junior 11 Dec 2026: complimentary unlimited credits (never low, never out, nothing to buy)
        out_.update(unlimited=True, low=False, out=False, message="Unlimited credits are included with your account.")
    return out_

def billing_label():
    """next-da246 F-04: {billing_currency, offer_currency, currency_note}. The product bills in one currency; the member's business figures use
    theirs. Never converted, never a made-up price in the other currency."""
    bc = str(currency() or "gbp").upper(); oc = ""
    try:
        from . import member_context
        oc = member_context.workspace_offer_currency() or ""
    except Exception: pass
    from . import price_book as _pb
    # Membership is priced in USD ($297 / $2,497, 50,000 credits a month; Whop checkout). Never quote the retired £79 Starter plan to members.
    m = _pb.MEMBERSHIP
    line = _pb.membership_price_line(m)
    credits_line = _pb.membership_credits_line(m)
    extra = f", with {credits_line}" if credits_line else ""
    # NEW-03: the brand helper, so a white-label workspace sees its own name
    trial = _pb.membership_trial_line(m)
    note = f"{_brand()} membership is {line}{extra}."
    if trial:
        note += " " + trial
    if oc and oc.upper() != "USD":
        note += f" Your business figures use {oc}."
    elif oc and oc.upper() == "USD" and (currency() or "").lower() != "usd":
        note += f" Your business figures use {oc}."
    return {"billing_currency": bc, "offer_currency": oc or None, "currency_note": note}

def _rules(plan):
    """Addendum c87a9f85 P0-9: the coach-answer cap and the rollover rule, from the same sources /pricing and the legal page use."""
    out = {}
    try: out.update(billing_label())
    except Exception: pass
    try:
        from . import usage; out["answer_max"] = usage.answer_cap()
        out["read_max"] = usage.page_read_cap()   # t937u: a pasted link read, the page visit included
        out["chat_max"] = usage.chat_cap()   # C-02: the one chat number (the composer quote and the cap _settle_one applies)
        try:   # live-fixes-3 (#2): the live-web reply cap, shown in the composer next to chat_max (only while live web is on)
            from . import grok_web as _gw
            out["web_max"] = usage.web_cap() if _gw.enabled() else None
        except Exception: out["web_max"] = None
    except Exception: pass
    try:
        if _v2(): pct = 0 if plan == "free" else int(_rollover_pct(plan) or 0)
        else: pct = 100 if int(config().get("rollover_months") or 0) >= 1 else 0
        out["rollover_pct"] = pct
        from . import price_book as _pb   # next-da246 F-07: the one sentence /pricing and Billing show too
        out["rollover_text"] = _pb.rollover_text(paid=plan != "free" and pct > 0) if (plan == "free" or pct > 0) else "Unused plan credits don't roll over."
    except Exception: pass
    return out

def _safe_used_for(since):
    try: return used_for(since)
    except Exception: return {}

_STATE_CACHE, _STATE_TTL = {}, float(os.environ.get("OPERATOR_CREDIT_STATE_TTL", "3"))
def state():
    """'out', 'low' or '' for the response header. Runs in the HTTP middleware on the event loop for every API request, so the
    answer is cached per workspace database for a few seconds (ent-v1). Only the banner header uses this; debits and checks
    always read the real wallet."""
    try:
        k = str(db.path()); now = time.time(); hit = _STATE_CACHE.get(k)
        if hit and now - hit[0] < _STATE_TTL: return hit[1]
        if not _charged(): v = ""
        else:
            b = balance(); v = "out" if b["out"] else ("low" if b["low"] else "")
        if len(_STATE_CACHE) > 20000: _STATE_CACHE.clear()
        _STATE_CACHE[k] = (now, v); return v
    except Exception: return ""

def check(kind, need=1):
    """Raise OutOfCredits when this action costs credits and the workspace has none left."""
    if not _charged(): return
    c = cost(kind, need)
    if c <= 0: return
    with _lock: w = _wallet()
    if w["allowance_left"] + w["topup_left"] <= 0:
        from .usage import OutOfCredits
        raise OutOfCredits(kind, round(w["allowance_left"] + w["topup_left"], 2), c)

def empty():
    try:
        if not _charged(): return False
        with _lock: w = _wallet()
        return w["allowance_left"] + w["topup_left"] <= 0
    except Exception: return False

# ---------------------------------------------------------------- F-002 / M-1: the out-of-credits experience
OUT_MSG = "You've used this month's credits. You can buy more on the Credits page, or wait for your monthly allowance to refresh. Nothing you've made is lost."
ANSWER_COST_DEFAULT = 13   # a coach answer measured live at 12-16 credits (F-001); used until this workspace has its own history

def paid_open():
    """J3 switch AND CM d2: never open paid checkout while a trader detail is missing or the legal review isn't recorded."""
    from . import whop_billing
    if whop_billing.provider() in ("commas", "disabled"):
        return False
    if (os.environ.get("OPERATOR_PAID_PLANS_OPEN") or "").strip() != "1": return False
    try:
        from . import legal
        return legal.checkout_ready()[0]
    except Exception: return False

def out_button():
    """The one button under every out-of-credits message: Top up once paid plans open, the paid-plan list until then."""
    if paid_open(): return {"label": "Top up", "sub": "", "page": "/credits"}
    try:   # sweep t981u: a paying member is never told to "join the paid-plan list"
        from . import whop_billing
        if whop_billing.provider() in ("whop", "commas") and (_wallet() or {}).get("plan") == "membership":
            if whop_billing.pack_view(): return {"label": "Buy more credits", "sub": "", "page": "/credits"}
            return {"label": "See your credits", "sub": "Your allowance refreshes each month", "page": "/credits"}
    except Exception: pass
    return {"label": "Join the paid-plan list", "sub": "Paid plans open soon", "page": "/credits"}

def answer_cost():
    """Average credits of this workspace's last 20 coach answers (one ledger row each since F-001), else the measured default."""
    try:
        _init()
        rows = db.q("SELECT amount FROM credit_ledger WHERE kind='debit' AND detail LIKE '%coach run%' ORDER BY id DESC LIMIT 20")
        vals = [abs(float(r["amount"])) for r in rows if r["amount"]]
        return max(1, round(sum(vals) / len(vals))) if vals else ANSWER_COST_DEFAULT
    except Exception: return ANSWER_COST_DEFAULT

def action_costs(book=None):
    """A5/A20: the ONE price list every "what's left" line uses (Billing, Credits, plan cards, the low-balance line): the live price
    book, with a coach answer at this workspace's real metered average (answer_cost) instead of the book's flat figure."""
    from . import price_book
    b = book or price_book.current()
    from . import usage
    out = {}
    for k, a in (b.get("actions") or {}).items():   # next-da246 F-06: the figure is the rule the action is really charged by (Billing's figure)
        try: r = usage.charge_rule(k, b)
        except Exception: r = {"mode": "fixed", "credits": a.get("credits")}
        out[k] = {"credits": r.get("credits"), "unit": a.get("unit"), "mode": r.get("mode") or "fixed"}
    if "coach_answer" in out:   # A20: "what's left" counts answers at this workspace's real average; the page shows "up to" the cap (answer_max)
        out["coach_answer"] = {**out["coach_answer"], "credits": answer_cost(), "basis": "your average per answer"}
    return out

def _resume_init():
    db.x("CREATE TABLE IF NOT EXISTS credit_resume(token TEXT PRIMARY KEY, ts REAL, username TEXT, kind TEXT, path TEXT, inputs TEXT, used REAL)")

def save_resume(kind, path, inputs, username=""):
    """Keep what the member typed for a build that stopped at 0 credits, so it can carry on after a top-up (M-1)."""
    try:
        _resume_init(); tok = secrets.token_urlsafe(12)
        db.x("INSERT INTO credit_resume(token,ts,username,kind,path,inputs,used) VALUES(?,?,?,?,?,?,NULL)",
             (tok, time.time(), str(username or "")[:80], str(kind)[:40], str(path)[:200], json.dumps(inputs, default=str)[:200000]))
        return tok
    except Exception: return ""

RESUME_TTL = 30 * 86400
def get_resume(token):
    """The saved inputs for a resume token in THIS workspace (each workspace has its own database), or None."""
    if not isinstance(token, str) or not token or len(token) > 40: return None
    _resume_init()
    r = db.q("SELECT * FROM credit_resume WHERE token=?", (token,), one=True)
    if not r or time.time() - float(r["ts"] or 0) > RESUME_TTL: return None
    try: inputs = json.loads(r["inputs"] or "null")
    except ValueError: inputs = None
    return {"kind": r["kind"], "path": r["path"], "inputs": inputs, "used": bool(r["used"])}

def mark_resumed(token):
    _resume_init(); db.x("UPDATE credit_resume SET used=? WHERE token=?", (time.time(), token))

import contextvars as _cv
_REQ_INPUTS = _cv.ContextVar("opai_req_inputs", default=None)   # (path, json body) of a write made while the wallet reads 'out'
def keep_request_inputs(path, obj):
    return _REQ_INPUTS.set((str(path)[:200], obj))

def resume_from_request(kind):
    """Save the current request's JSON body (set by the app middleware when the wallet is out) under a resume token."""
    v = _REQ_INPUTS.get()
    if not v: return ""
    try:
        from . import usage as _u
        return save_resume(kind, v[0], v[1], _u.user())
    except Exception: return ""

def require(kind, inputs=None, path="", username=""):
    """F-002: the single guard at the start of every paid entry point (coach, AI chat, builds, reviews, voice). At 0 credits it
    raises OutOfCredits before anything runs, so the API answers 402 with the M-1 message and nothing falls back to a template.
    The member's inputs are kept under a resume token."""
    if not empty(): return
    from .usage import OutOfCredits
    try: need = cost(kind, 1)
    except Exception: need = 0
    e = OutOfCredits(kind, 0, need)
    e.resume_token = save_resume(kind, path, inputs, username) if inputs is not None else resume_from_request(kind)
    raise e

def no_charge(detail, username=None):
    """G18: a 0-credit row so the history says an action ran and cost nothing, and why ("Work review: link not opened"). Only in a
    workspace that pays credits; never raises."""
    try:
        if not _charged(): return False
        _init(); _ledger("no_charge", 0, "none", "no_charge", f"No charge: {detail}", username); return True
    except Exception: return False

def debit(kind, qty=1, detail=""):
    """Post-paid metering (AI tokens and other usage only known afterwards): the allowance first, then top-ups. The balance never
    goes below zero: the read and the write happen in one SQLite IMMEDIATE transaction (safe across threads AND processes) and the
    charge is capped at what's left; any shortfall is written on the ledger line as uncollected. After that check()/reserve() refuse."""
    if not _charged(): return 0
    if _v2(): return _v2_debit(kind, qty, detail)
    amt = cost(kind, qty)
    if amt <= 0: return 0
    from . import usage
    with _lock:
        _wallet(); now = time.time()
        with db._lock:
            c = db.conn(); c.isolation_level = None
            try:
                c.execute("BEGIN IMMEDIATE")
                r = c.execute("SELECT allowance_left a, topup_left t FROM credit_wallet WHERE id=1").fetchone()
                av_a, av_t = max(0.0, r["a"]), max(0.0, r["t"])
                take = min(amt, av_a + av_t); a = min(av_a, take); rest = take - a
                c.execute("UPDATE credit_wallet SET allowance_left=allowance_left-?, topup_left=topup_left-?, updated=? WHERE id=1", (a, rest, now))
                short = f" (Not charged: balance was empty, {round(amt - take, 4):g} credits)" if take < amt - 1e-9 else ""
                c.execute("INSERT INTO credit_ledger(ts,kind,amount,bucket,username,ref,detail) VALUES(?,?,?,?,?,?,?)",
                          (now, "debit", round(-take, 4), "allowance" if not rest else ("topup" if not a else "both"), usage.user(), kind,
                           f"{_q(qty)} {kind} {detail}{short}"[:200]))
                c.execute("COMMIT")
            except Exception:
                try: c.execute("ROLLBACK")
                except Exception: pass
                raise
            finally: c.close()
        _warn_if_low()
    return take

# ---------------------------------------------------------------- reserve-then-commit (no parallel overdraw)
HOLD_TTL = 3600   # a hold nobody committed or released (crash) is released after an hour

def reserve(kind, qty=1, detail=""):
    """Atomically take the full cost of an action out of the balance BEFORE it runs. Two parallel actions can't both pass on the
    same last credits: the read and the write happen inside one SQLite IMMEDIATE transaction (safe across threads AND processes).
    Returns a hold id (None when the action is free or the workspace isn't charged). Raises OutOfCredits when the balance is short."""
    if not _charged(): return None
    if _v2(): return _v2_reserve(kind, qty, detail)
    amt = cost(kind, qty)
    if amt <= 0: return None
    from . import usage
    with _lock:
        _wallet(); hid = "h_" + secrets.token_hex(8); now = time.time()
        with db._lock:
            c = db.conn(); c.isolation_level = None
            try:
                c.execute("BEGIN IMMEDIATE")
                r = c.execute("SELECT allowance_left a, topup_left t, cycle_start cs FROM credit_wallet WHERE id=1").fetchone()
                if r["a"] + r["t"] < amt - 1e-9:
                    c.execute("ROLLBACK"); raise usage.OutOfCredits(kind, round(r["a"] + r["t"], 2), amt)
                a = min(max(0.0, r["a"]), amt); t = amt - a
                c.execute("UPDATE credit_wallet SET allowance_left=allowance_left-?, topup_left=topup_left-?, updated=? WHERE id=1", (a, t, now))
                c.execute("INSERT INTO credit_holds(id,ts,kind,qty,amount,from_allow,from_topup,cycle_start,status,username,detail) "
                          "VALUES(?,?,?,?,?,?,?,?,'held',?,?)", (hid, now, kind, qty, amt, a, t, r["cs"], usage.user(), str(detail)[:200]))
                c.execute("COMMIT")
            except usage.OutOfCredits: raise
            except Exception:
                try: c.execute("ROLLBACK")
                except Exception: pass
                raise
            finally: c.close()
    return hid

def commit(hid, detail=""):
    """The action succeeded: the held credits are spent (one ledger debit). Safe to call twice."""
    if not hid: return 0
    if _v2(): return _v2_commit(hid, detail)
    with _lock:
        h = db.q("SELECT * FROM credit_holds WHERE id=?", (hid,), one=True)
        if not h or h["status"] != "held": return 0
        db.x("UPDATE credit_holds SET status='committed' WHERE id=? AND status='held'", (hid,))
        _ledger("debit", -h["amount"], "allowance" if not h["from_topup"] else ("topup" if not h["from_allow"] else "both"), h["kind"],
                f"{_q(h['qty'])} {h['kind']} {detail or h['detail']}"[:200], h["username"])
        _warn_if_low()
    return h["amount"]

def release(hid, why="action didn't run"):
    """The action failed or was refused: the held credits go back where they came from. Allowance taken in an earlier cycle has
    already expired with that cycle, so only its top-up part comes back then."""
    if not hid: return 0
    if _v2(): return _v2_release(hid, why)
    with _lock:
        h = db.q("SELECT * FROM credit_holds WHERE id=?", (hid,), one=True)
        if not h or h["status"] != "held": return 0
        w = _wallet(); back_a = h["from_allow"] if w["cycle_start"] == h["cycle_start"] else 0.0
        db.x("UPDATE credit_holds SET status='released', detail=? WHERE id=? AND status='held'", (f"{h['detail']} | released: {why}"[:200], hid))
        db.x("UPDATE credit_wallet SET allowance_left=allowance_left+?, topup_left=topup_left+?, updated=? WHERE id=1", (back_a, h["from_topup"], time.time()))
    return back_a + h["from_topup"]

def _sweep_holds(now):
    for h in db.q("SELECT id FROM credit_holds WHERE status='held' AND ts<?", (now - HOLD_TTL,)) or []:
        db.x("UPDATE credit_holds SET status='released', detail=detail||' | released: expired' WHERE id=? AND status='held'", (h["id"],))
        r = db.q("SELECT * FROM credit_holds WHERE id=?", (h["id"],), one=True); w = db.q("SELECT cycle_start FROM credit_wallet WHERE id=1", one=True)
        db.x("UPDATE credit_wallet SET allowance_left=allowance_left+?, topup_left=topup_left+? WHERE id=1",
             (r["from_allow"] if w and w["cycle_start"] == r["cycle_start"] else 0.0, r["from_topup"]))

@contextlib.contextmanager
def hold(kind, qty=1, detail=""):
    """with credits.hold("send"): ...  -> reserved before, spent on success, given back on any exception."""
    hid = reserve(kind, qty, detail)
    try: yield hid
    except BaseException:
        release(hid, "action failed"); raise
    commit(hid)

def charge(kind, qty=1, detail=""):
    """Prepaid action that's already happening (reserve + commit in one go): refuses instead of overdrawing."""
    return commit(reserve(kind, qty, detail))

def charge_action(action, qty=1, detail="", provider_cost_usd=None):
    """Billing v2: take a priced action's credits now (price book), refusing instead of overdrawing. Free while v2 is off."""
    return charge(action, qty, detail)

def _warn_if_low():
    w2 = db.q("SELECT * FROM credit_wallet WHERE id=1", one=True)
    tot = w2["allowance_left"] + w2["topup_left"]
    if tot < float(config()["low_pct"]) * max(1.0, w2["allowance"]) and w2["warned_cycle"] != w2["cycle_start"]:
        db.x("UPDATE credit_wallet SET warned_cycle=? WHERE id=1", (w2["cycle_start"],))
        db.audit("credits", "credits_low", "wallet", f"{tot:.0f} left")
        try:
            from . import notifications, usage
            for u in db.q("SELECT username FROM users WHERE role IN ('owner','admin')") or [{"username": usage.user()}]:
                notifications.add(u["username"], "Credits running low", "/credits", "warning",
                                  f"{max(0, tot):,.0f} credits left this cycle. Top up to keep AI, renders and sends running.")
        except Exception as e:
            from . import ops_alerts; ops_alerts.report("credits.low_notice", e)

ROW_LABEL = {"coach": "Coach answer", "coach_answer": "Coach answer", "chat": "Chat answer", "chat_quick": "Quick reply", "review": "Ad review",
             "reviewer": "Work review", "critique": "Draft check", "webinar": "Webinar build", "webinar_build": "Webinar build",
             "funnel": "Funnel build", "funnel_build": "Funnel build", "vsl": "VSL build", "image": "Image", "video": "Video",
             "voice_minute": "Voice minutes", "tokens": "AI answer", "llm_call": "AI request", "tool_call": "Agent step",
             "browser_page": "Web research", "media_render": "Video or image render", "send": "Approved send", "api_action": "Connected-app action", "app_read": "Connected-app read (free)",
             "grant": "Monthly allowance", "topup": "Credit top-up", "refund": "Credits given back", "no_charge": "No charge",
             # fix-all P0-9: a plain name for every priced action and ledger kind
             "ad_review": "Ad review", "funnel_review": "Funnel page review", "vsl_script": "VSL script", "video_review": "Video review",
             "footage_ad": "Ad from your footage", "video_1080p": "Video", "video_4k": "Video (4K)", "voice_realtime_minute": "Live voice minutes",
             "browser_minute": "Web research", "followup_message": "Follow-up message", "report_weekly": "Weekly report", "board_pack": "Board pack",
             "human_call_participant_minute": "Call minutes", "deep_research": "Deep research brief", "hold": "Credits set aside", "settle": "Credits given back", "release": "Credits given back",
             "expire": "Unused allowance expired", "rollover": "Credits rolled over", "cycle": "Monthly allowance", "adjust": "Adjustment",
             "plan": "Plan changed", "welcome": "Welcome credits", "pack": "Credit top-up"}
# fix-all P0-9: one_charge() details written as these plain names are labelled by them (usage.plain_what)
_PLAIN_LEADS = ("Chat answer", "Coach answer", "Quick reply", "Work review", "Draft check", "Client fulfilment", "Lead qualifying", "Onboarding",
                "Check-in review", "Ads check", "Webinar follow-up", "Outreach draft")
# Internal diagnostics that must never reach a member's ledger row (older rows written before fix-all P0-9 are cleaned on read)
_INTERNAL = re.compile(r"\s*\((?:over_cap|uncollected)[^)]*\)|\s+run\s+\d+\b|\b\d[\d,]*\s+tokens\b(?:\s+in\s+\d+\s+calls)?", re.I)

_METERED = ("tokens", "llm_call", "tool_call")
_QTY = re.compile(r"^\s*[\d.,]+\s+(?:tokens|llm_call|tool_call)\b\s*", re.I)
_BUILT = re.compile(r"^((?:Webinar build|Funnel build|VSL build|Sales copy build|Ad pack|Build: [^(]+?)(?:: [a-z]+)?)\s*(?:\(|$)")

def _what(det):
    """The part of a metered row's detail after the internal "4036 tokens" count."""
    return _QTY.sub("", str(det or "")).strip()

def row_label(r):
    """A20 / C16: every ledger row says what it was for ("Coach answer", "Webinar build: script"); never "Used 4,036 tokens"."""
    ref = str(r.get("ref") or "").lower(); kind = str(r.get("kind") or "").lower(); det = str(r.get("detail") or "")
    if ref in _METERED:   # metered AI work: the one_charge() detail says what it was ("AI chat: ...", "coach run 7", "Webinar build: script (...)")
        w = _what(det); m = _BUILT.match(w)
        if m: return m.group(1).strip()
        lw = w.lower()
        if lw.startswith("ai chat"): return "Chat answer"
        if lw.startswith("coach"): return "Coach answer"
        if lw.startswith("agent reviewer"): return "Work review"
        if lw.startswith("agent "): return "Agent work"
        for lead in _PLAIN_LEADS:
            if w.startswith(lead): return lead
    for k in (ref, ref.split(":")[0], kind):
        if k in ROW_LABEL: return ROW_LABEL[k]
    m = re.search(r"\b(coach|review|webinar|funnel|vsl|image|video|research|send)\b", (ref + " " + det).lower())
    if m: return ROW_LABEL.get(m.group(1), m.group(1).title())
    return "Credits added" if float(r.get("amount") or 0) > 0 else "AI work"

# addendum c87a9f85 P0-9: hold/settle diagnostics, raw action codes and chat pointers never reach a member either
_ACTION_CODE = re.compile(r"^\s*[\d.,]+\s+[a-z]+_[a-z0-9_]+\b\s*", re.I)            # "6 browser_minute browser session"
_SETTLE = re.compile(r"\bsettled at\s+[\d.,]+\s+of\s+[\d.,]+\s+held\b.*$", re.I)   # "settled at 70 of 420 held 1 min, closed"
_POINTER = re.compile(r"\s*\(\s*thread\s+\d+(?:\s*,\s*message\s+\d+)?\s*\)|\b(?:thread|message)\s+\d+\b", re.I)
_CODE_WORD = re.compile(r"\b[a-z]+_[a-z0-9_]+\b")

def member_detail(det):
    """A ledger detail as a member may read it: no over-cap diagnostics, token counts or internal run numbers (fix-all P0-9),
    no hold/settle arithmetic, action codes (browser_minute) or thread/message pointers (addendum c87a9f85 P0-9)."""
    d = _INTERNAL.sub("", str(det or ""))
    # QA audit 8 Dec: plan bookkeeping in plain words ("plan free -> membership", "free monthly allowance" were shown raw; there is no free plan to name)
    if re.match(r"^\s*plan\s+free\s*->", d, re.I): return "Membership started"
    if re.match(r"^\s*(?:plan|upgrade)\s+\S+\s*->\s*\S+", d, re.I): return "Membership changed"
    d = re.sub(r"^\s*(?!unused\b)[\w-]+\s+monthly allowance(?:\s*\(annual plan\))?\s*$", "Monthly allowance", d, flags=re.I)
    if _SETTLE.search(d): d = _SETTLE.sub("Unused credits from this action given back", d)
    d = re.sub(r"^\s*released:\s*", "Not used: ", d, flags=re.I)
    d = _ACTION_CODE.sub("", d)
    d = _POINTER.sub("", d)
    d = _CODE_WORD.sub(lambda m: ROW_LABEL.get(m.group(0), "").lower() or m.group(0).replace("_", " "), d)
    d = re.sub(r"\s*\|\s*released:.*$", "", d, flags=re.I)
    d = re.sub(r"[\s,]*\b(?:held|closed)\s*$", "", d, flags=re.I)
    d = re.sub(r"^\s*agent reviewer\b", "Work review", d, flags=re.I)
    d = re.sub(r"^\s*agent [a-z_]+\b", "Agent work", d, flags=re.I)
    d = re.sub(r"^\s*coach\b", "Coach answer", d)
    d = _TIMING.sub("", d)   # next-da246 F-05: "(after the reply)" and other internal timing notes
    d = re.sub(r"\bweb browsing minutes?\b|\bbrowser (?:session|minutes?)\b", "Web research", d, flags=re.I)
    d = re.sub(r"\b(?:over_cap|tokens?)\b", "", d, flags=re.I)
    d = re.sub(r"\b(Web research)(?:\s*[,:·-]?\s*\1)+", r"\1", d)
    return re.sub(r"\s{2,}", " ", d).strip(" ,;:·-")

_TIMING = re.compile(r"\s*\((?:after the reply|late work|held[^)]*|settled[^)]*|closed)\)", re.I)

def member_text(row):
    """next-da246 F-05: the ONE plain label + detail a member reads for a ledger row, applied on read (old rows too)."""
    r = dict(row or {}); lab = row_label(r)
    if str(r.get("ref") or "").lower() in ("browser_minute", "browser_page") or "browser" in str(r.get("detail") or "").lower(): lab = "Web research"
    det = member_detail(r.get("detail") or "")
    return {"label": lab, "detail": det or lab}

def history(limit=100, member=True):
    """The ledger as the member sees it. member=False keeps the stored detail (owner diagnostics / tests: thread and message pointers)."""
    rows = [dict(r) for r in _history_rows(limit)]
    for r in rows:
        r["label"] = row_label(r)
        if str(r.get("ref") or "").lower() in _METERED and _QTY.match(str(r.get("detail") or "")):   # C16: no bare token counts
            r["detail"] = _what(r["detail"]) or r["label"]
        elif re.match(r"^\s*[\d.,]+\s+\w+\s*$", str(r.get("detail") or "")) or not str(r.get("detail") or "").strip():
            r["detail"] = (r["label"] + (" · " + str(r["detail"]).strip() if str(r.get("detail") or "").strip() else "")).strip()
        if member: r.update(member_text(r))
    return rows

USED_FOR = (("webinars", ("Webinar build",)), ("coaching_answers", ("Coach answer",)), ("chat_answers", ("Chat answer", "Quick reply", "AI answer")),
            ("funnels", ("Funnel build",)), ("ad_packs", ("Ad pack",)), ("reviews", ("Ad review", "Work review")),
            ("images", ("Image",)), ("videos", ("Video",)))

def used_for(since=None, limit=5000):
    """C16: what the credits were actually spent on, counted from the ledger (each labelled debit row is one outcome). Rows given back
    (released holds) and refunds don't count. since: a unix time (e.g. the cycle start); None = all time."""
    out = {k: 0 for k, _ in USED_FOR}
    for r in _history_rows(limit):
        r = dict(r)
        if float(r.get("amount") or 0) >= 0 or str(r.get("kind") or "") not in ("debit", "hold"): continue
        if "(given back)" in str(r.get("detail") or "") or (since and float(r.get("ts") or 0) < float(since)): continue
        lab = row_label(r)
        for k, pre in USED_FOR:
            if lab.startswith(pre): out[k] += 1; break
    return out

def _history_rows(limit=100):
    if not _charged(): return []
    _init()
    if _v2():
        # F-141: in billing v2 the hold row IS the debit (append-only, verified ledger: never rewritten). Members see it as a normal
        # charge once the work finished, "(in progress)" while it runs and "(given back)" when it was released.
        try:
            return db.q("SELECT l.ts, CASE WHEN l.kind='hold' AND h.status='committed' THEN 'debit' ELSE l.kind END AS kind, l.amount, l.bucket, "
                        "l.username, l.ref, l.detail || CASE WHEN l.kind='hold' AND h.status='held' THEN ' (in progress)' "
                        "WHEN l.kind='hold' AND h.status='released' THEN ' (given back)' ELSE '' END AS detail "
                        "FROM credit_ledger l LEFT JOIN credit_holds h ON h.id=l.hold_id ORDER BY l.id DESC LIMIT ?", (int(limit),))
        except Exception as e:
            from . import ops_alerts; ops_alerts.report("credits.ledger_view", e)
    return db.q("SELECT ts, kind, amount, bucket, username, ref, detail FROM credit_ledger ORDER BY id DESC LIMIT ?", (int(limit),))

# ---------------------------------------------------------------- owner adjustments
def _paywall_bust():
    """t909u: a plan change (Whop, owner console, subscription) is seen by the paywall at once in this worker (others within 15 s)."""
    try:
        from . import paywall; paywall.invalidate(_tid())
    except Exception: pass

class PlanChanged(Exception):
    """The workspace no longer has the plan the owner reviewed."""


def _reviewed_wallet(connection, expected_plan):
    # Run under BEGIN IMMEDIATE so a webhook or another server process
    # cannot change the plan between this comparison and the ledger change.
    wallet = dict(connection.execute("SELECT * FROM credit_wallet WHERE id=1").fetchone())
    if expected_plan is not None and wallet["plan"] != expected_plan:
        raise PlanChanged()
    return wallet


def _write_membership_period(c, period, now, *, lots):
    """Use the same transaction as the plan grant. Never reissue spent credits."""
    if period is None:
        return
    interval, term = period
    if not ((interval == "y" and term and term > now) or (interval == "m" and term is None)):
        raise ValueError("Invalid membership period")
    c.execute("UPDATE credit_wallet SET interval=?, term_end=?, updated=? WHERE id=1", (interval, term, now))
    if lots:
        # A plan upgrade and an existing allowance normally expire at the
        # monthly boundary. Annual members keep both throughout the paid term.
        # Purchased, promotional and rollover lots keep their own deadlines.
        c.execute("""UPDATE credit_lots SET expires_at=COALESCE(?, (SELECT cycle_end FROM credit_wallet WHERE id=1))
                     WHERE source='allowance' AND remaining>0 AND (expires_at IS NULL OR expires_at>?)""", (term, now))


def sync_membership_period(period):
    """Repair an existing membership or change its interval without resetting the ledger."""
    with _lock, L.txn() as c:
        _reviewed_wallet(c, "membership")
        _write_membership_period(c, period, time.time(), lots=_v2())


def align_membership_allowance(target, by="commas", ref=""):
    """Set the membership allowance to the trial or paid amount without changing the plan name.
    Idempotent on ref: a replayed trial start or day-7 conversion never double-grants credits."""
    target = float(target)
    if not (0 < target <= 1e7):
        raise ValueError("Invalid membership allowance")
    if _v2():
        return _v2_align_membership_allowance(target, by, ref)
    return _v1_align_membership_allowance(target, by, ref)


def _v1_align_membership_allowance(target, by, ref):
    changed = False
    with _lock:
        _wallet()
        with L.txn() as connection:
            w = _reviewed_wallet(connection, "membership")
            current = float(w["allowance"] or 0)
            changed = abs(current - target) >= 1e-9 and not (
                ref and connection.execute("SELECT 1 FROM credit_ledger WHERE ref=? AND kind='plan'", (ref,)).fetchone())
            if changed:
                used = current - float(w["allowance_left"] or 0)
                now = time.time()
                connection.execute("UPDATE credit_wallet SET allowance=?, allowance_left=?, updated=? WHERE id=1",
                                   (target, max(0.0, target - used), now))
                connection.execute("INSERT INTO credit_ledger(ts,kind,amount,bucket,username,ref,detail) VALUES(?,?,?,?,?,?,?)",
                                   (now, "plan", round(target - current, 4), "allowance", by, ref or "membership",
                                    f"membership allowance {current:g} -> {target:g}"))
    if changed:
        db.audit(by, "credits_plan_set", "wallet", f"allowance {target:g}")
    return balance()


def set_plan(plan, by="owner", *, expected_plan=None, membership_period=None):
    if _v2():
        try: return _v2_set_plan(plan, by, expected_plan, membership_period)
        finally: _paywall_bust()
    try: return _v1_set_plan(plan, by, expected_plan, membership_period)
    finally: _paywall_bust()

def _v1_set_plan(plan, by="owner", expected_plan=None, membership_period=None):
    c = config()
    if plan not in c["plans"]: raise ValueError("no such plan")
    with _lock:
        _wallet()
        allow = float(c["plans"][plan]["monthly_credits"])
        with L.txn() as connection:
            w = _reviewed_wallet(connection, expected_plan)
            used = w["allowance"] - w["allowance_left"]
            now = time.time()
            connection.execute("UPDATE credit_wallet SET plan=?, allowance=?, allowance_left=?, updated=? WHERE id=1",
                               (plan, allow, max(0.0, allow - used), now))
            _write_membership_period(connection, membership_period, now, lots=False)
            connection.execute("INSERT INTO credit_ledger(ts,kind,amount,bucket,username,ref,detail) VALUES(?,?,?,?,?,?,?)",
                               (now, "plan", round(allow - w["allowance"], 4), "allowance", by, plan,
                                f"plan {w['plan']} -> {plan} (this cycle's usage carried)"))
    db.audit(by, "credits_plan_set", "wallet", plan); return balance()

def grant(amount, by="owner", why=""):
    if _v2(): return _v2_grant(amount, by, why)
    amount = float(amount)
    if not (-1e7 < amount < 1e7) or amount == 0: raise ValueError("amount must be a non-zero number")
    with _lock:
        _wallet(); db.x("UPDATE credit_wallet SET topup_left=topup_left+? WHERE id=1", (amount,))
        _ledger("adjust", amount, "topup", "owner", why or "owner adjustment", by)
    db.audit(by, "credits_adjusted", "wallet", f"{amount:+g} {why}"[:200]); return balance()

# ---------------------------------------------------------------- top-ups: Stripe Checkout adapter
def stripe_mode():
    """'setup' (no key: nothing can be charged), 'test' (sk_test_), 'live' (sk_live_ AND OPERATOR_CREDITS_STRIPE_LIVE=1), or
    'blocked' (a live key is present but live credit sales aren't switched on)."""
    from . import oauth_connect
    k = oauth_connect.env("OPERATOR_STRIPE_PLATFORM_SECRET_KEY")
    if not k: return "setup"
    if k.startswith(("sk_test_", "rk_test_")): return "test"
    return "live" if oauth_connect.env("OPERATOR_CREDITS_STRIPE_LIVE") == "1" else "blocked"

def checkout(pack_id, username, base_url, transport=None):
    from . import whop_billing
    if whop_billing.provider() in ("commas", "disabled"):
        raise ValueError("This workspace uses hosted membership checkout.")
    if not _charged(): raise ValueError("This workspace isn't charged credits.")
    p = packs().get(pack_id)
    if not p: raise ValueError("no such credit pack")
    from . import tenancy
    _init(); m = stripe_mode(); oid = "co_" + secrets.token_hex(8); t = tenancy.current()
    if _v2() and t:   # B10: new accounts buy at most 3 packs a day; 3 failed payments in an hour pause payments for that hour
        from . import abuse, billing_view
        abuse.check_topup(t["id"], t.get("created"))
        billing_view.check_cap(p["price_minor"])   # B12: the member's own monthly spend cap
    db.x("INSERT INTO credit_orders(id,pack,credits,price_minor,currency,mode,status,username,created) VALUES(?,?,?,?,?,?,?,?,?)",
         (oid, pack_id, p["credits"], p["price_minor"], p["currency"], m, "created", username, time.time()))
    if m in ("setup", "blocked"):
        db.audit(username, "credits_checkout_setup", oid, pack_id)
        return {"order": oid, "mode": m, "checkout_url": None,
                "message": ("Card payments aren't switched on yet, so nothing was charged. Your order is saved, and the team "
                            "will let you know as soon as top-ups are live." if m == "setup" else
                            "A live Stripe key is present, but live credit sales aren't switched on, so nothing was charged.")}
    import requests
    send = transport or requests.request
    data = {"mode": "payment", "success_url": f"{base_url}/preview/#/credits?order={oid}&paid=1", "cancel_url": f"{base_url}/preview/#/credits?order={oid}&cancelled=1",
            "client_reference_id": oid, "metadata[credit_order]": oid, "metadata[tenant]": t["id"], "metadata[credits]": str(p["credits"]),
            "line_items[0][quantity]": "1", "line_items[0][price_data][currency]": p["currency"],
            "line_items[0][price_data][unit_amount]": str(p["price_minor"]), "line_items[0][price_data][product_data][name]": f"{_brand()} credits: {p['label']}"}
    from . import oauth_connect
    if _v2(): data = _v2_checkout_data(data, pack_id, p, oid, send)
    r = send("POST", "https://api.stripe.com/v1/checkout/sessions", data=data, timeout=30,
             headers={"Authorization": "Bearer " + oauth_connect.env("OPERATOR_STRIPE_PLATFORM_SECRET_KEY"), "Idempotency-Key": oid})
    j = r.json() if getattr(r, "content", b"") else {}
    if r.status_code != 200 or not j.get("url"):
        db.x("UPDATE credit_orders SET status='failed' WHERE id=?", (oid,))
        raise RuntimeError("Stripe couldn't start the checkout. Nothing was charged; try again shortly.")
    db.x("UPDATE credit_orders SET status='open', session_id=? WHERE id=?", (j.get("id"), oid))
    db.audit(username, "credits_checkout_started", oid, f"{pack_id} {m}")
    return {"order": oid, "mode": m, "checkout_url": j["url"], "message": "TEST mode: use a Stripe test card." if m == "test" else ""}

def fulfil(order_id, session_id="", paid=True, by="stripe", payment_intent=""):
    """Credit an order once (webhook or TEST completion). Safe to call again."""
    _init()
    with _lock:
        o = db.q("SELECT * FROM credit_orders WHERE id=?", (order_id,), one=True)
        if not o: raise KeyError(order_id)
        if o["status"] == "paid": return {"order": order_id, "duplicate": True, **balance()}
        if session_id and o["session_id"] and session_id != o["session_id"]: raise PermissionError("session doesn't match this order")
        if not paid: return {"order": order_id, "status": o["status"]}
        _wallet(); lab = " (TEST, no charge)" if o["mode"] in ("setup", "test", "blocked") else ""
        # exactly once, even when the same webhook is replayed into several processes at the same moment
        with db._lock:
            c = db.conn(); c.isolation_level = None
            try:
                c.execute("BEGIN IMMEDIATE")
                won = c.execute("UPDATE credit_orders SET status='paid', paid=?, payment_intent=? WHERE id=? AND status<>'paid'",
                                (time.time(), payment_intent or None, order_id)).rowcount == 1
                if won and _v2(): _v2_fulfil_lot(c, o, time.time())
                elif won:
                    c.execute("UPDATE credit_wallet SET topup_left=topup_left+?, updated=? WHERE id=1", (o["credits"], time.time()))
                    c.execute("INSERT INTO credit_ledger(ts,kind,amount,bucket,username,ref,detail) VALUES(?,?,?,?,?,?,?)",
                              (time.time(), "topup", round(o["credits"], 4), "topup", o["username"], order_id, f"{o['pack']}{lab}"[:200]))
                c.execute("COMMIT")
            except Exception:
                try: c.execute("ROLLBACK")
                except Exception: pass
                raise
            finally: c.close()
        if not won: return {"order": order_id, "duplicate": True, **balance()}
    db.audit(by, "credits_topup_paid", order_id, f"{o['credits']} credits {o['mode']}")
    _resume_jobs()
    return {"order": order_id, "credited": o["credits"], **balance()}

# ---------------------------------------------------------------- F-003: return-reconcile (the webhook may be late or not set up)
RECONCILE_MAX_AGE = 2 * 86400   # an open order older than two days is left to the owner (Stripe sessions expire after 24 h)

def reconcile_order(order_id, transport=None, by="return_reconcile"):
    """Ask Stripe about one open order's Checkout Session. Paid -> credited through fulfil(), the same exactly-once path the
    webhook uses (keyed by the order and its session), so a webhook arriving later never credits twice. Never charges anything."""
    _init()
    o = db.q("SELECT * FROM credit_orders WHERE id=?", (order_id,), one=True)
    if not o: raise KeyError(order_id)
    if o["status"] == "paid": return {"order": order_id, "status": "paid", "credited": 0, "duplicate": True}
    if o["mode"] not in ("test", "live") or not o["session_id"] or o["status"] != "open":
        return {"order": order_id, "status": o["status"], "credited": 0}
    s = _stripe("GET", f"/checkout/sessions/{o['session_id']}", transport=transport)
    if s.get("id") != o["session_id"] or (s.get("client_reference_id") or order_id) != order_id             or ((s.get("metadata") or {}).get("credit_order") or order_id) != order_id:
        db.audit(by, "credits_reconcile_mismatch", order_id, str(s.get("id"))[:80])
        return {"order": order_id, "status": "open", "credited": 0}
    if s.get("payment_status") != "paid":
        if s.get("status") == "expired": db.x("UPDATE credit_orders SET status='expired' WHERE id=? AND status='open'", (order_id,))
        return {"order": order_id, "status": "expired" if s.get("status") == "expired" else "pending", "credited": 0}
    res = fulfil(order_id, s["id"], paid=True, by=by, payment_intent=s.get("payment_intent") or "")
    try:
        from . import tenancy
        t = tenancy.current()
        if s.get("payment_intent") and t: _link("pi:" + s["payment_intent"], t["id"])   # a later refund/dispute finds this workspace
    except Exception as e:
        from . import ops_alerts; ops_alerts.report("credits.refund_link", e)
    return {**res, "status": "paid", "credited": 0 if res.get("duplicate") else res.get("credited", 0)}

def reconcile_open_orders(now=None, transport=None):
    """The sweep (ops worker, every few minutes): every open TEST/live order of this workspace from the last two days. Returns how
    many were credited. A Stripe error on one order never stops the others."""
    if not _charged() or stripe_mode() not in ("test", "live"): return 0
    _init(); now = now or time.time(); n = 0
    for o in db.q("SELECT id FROM credit_orders WHERE status='open' AND session_id IS NOT NULL AND created>? AND created<?",
                  (now - RECONCILE_MAX_AGE, now - 30)):
        try: n += 1 if reconcile_order(o["id"], transport=transport, by="reconcile_sweep").get("credited") else 0
        except Exception as e:
            from . import ops_alerts; ops_alerts.report("credits.reconcile", e)
    return n

def _resume_jobs():
    """A top-up landed: paused_for_credits jobs and builds in this workspace pick up again. Never blocks the payment path."""
    out = []
    try:
        from . import creative_jobs; out += creative_jobs.resume_paused()
    except Exception as e:
        from . import ops_alerts; ops_alerts.report("credits.resume_jobs", e)
    try:
        from . import paused_builds; out += paused_builds.resume_paused()
    except Exception as e:
        from . import ops_alerts; ops_alerts.report("credits.resume_builds", e)
    return out

def simulate_paid(order_id, username):
    """SETUP or TEST mode only: complete an order without any charge, clearly labelled TEST. It's refused in live mode."""
    _init(); o = db.q("SELECT * FROM credit_orders WHERE id=?", (order_id,), one=True)
    if not o: raise KeyError(order_id)
    if o["mode"] == "live" or stripe_mode() == "live": raise PermissionError("Live mode: credits arrive only from a real Stripe payment.")
    return fulfil(order_id, by=f"{username} (TEST completion)")

# ---------------------------------------------------------------- Stripe events: top-ups, subscription cycle/tier, refunds
# The platform keeps a small map (owner DB) from Stripe ids to workspaces, so later events that carry no metadata (invoices,
# refunds) still reach the right workspace and only that one.
def _links():
    with db.use(db.DB):
        db.x("CREATE TABLE IF NOT EXISTS credit_links(key TEXT PRIMARY KEY, tenant TEXT, created REAL)")
def _link(key, tid):
    if not key or not tid: return
    _links()
    with db.use(db.DB): db.x("INSERT OR IGNORE INTO credit_links(key,tenant,created) VALUES(?,?,?)", (key, tid, time.time()))
def _linked(*keys):
    _links()
    with db.use(db.DB):
        for k in keys:
            if k:
                r = db.q("SELECT tenant FROM credit_links WHERE key=?", (k,), one=True)
                if r: return r["tenant"]
    return None

def _sub_of(obj):
    """Subscription id on an invoice (old API: invoice.subscription; 2025+ API: invoice.parent.subscription_details.subscription)."""
    sd = ((obj.get("parent") or {}).get("subscription_details") or {})
    s_ = obj.get("subscription") or sd.get("subscription")
    return s_.get("id") if isinstance(s_, dict) else s_, (sd.get("metadata") or obj.get("subscription_details", {}).get("metadata") or {})

def _plan_for(price, meta=None):
    price = price or {}; pp = config()["plan_prices"]; plans = config()["plans"]
    lk = str(price.get("lookup_key") or ""); lkp = lk.split("_")[1] if lk.startswith("opai_") and lk.count("_") >= 3 else None
    for cand in (pp.get(price.get("id")), pp.get(price.get("lookup_key")), (price.get("metadata") or {}).get("plan"), lkp, (meta or {}).get("plan")):
        if cand and cand in plans: return cand
    return None

def _route(ev):
    """Return (tenant id, kind) for events that belong to credits billing, else (None, None) so console handles them."""
    typ = ev.get("type", ""); obj = (ev.get("data") or {}).get("object") or {}; md = obj.get("metadata") or {}
    if typ == "checkout.session.completed":
        if md.get("credit_order"): return md.get("tenant"), "topup"
        if obj.get("mode") == "subscription" and md.get("tenant"): return md.get("tenant"), "sub_checkout"
        return None, None
    if typ.startswith("customer.subscription."):
        # An existing link wins over metadata, so a subscription can never be moved onto another workspace by an event.
        tid = _linked("sub:" + str(obj.get("id")), "cus:" + str(obj.get("customer"))) or md.get("tenant")
        return (tid, "subscription") if tid else (None, None)
    if typ in ("invoice.paid", "invoice.payment_succeeded"):
        sid, smd = _sub_of(obj)
        tid = _linked("sub:" + str(sid), "cus:" + str(obj.get("customer"))) or smd.get("tenant")
        return (tid, "renewal") if tid and sid else (None, None)
    if typ == "charge.refunded":
        tid = _linked("pi:" + str(obj.get("payment_intent")))
        if tid: return tid, "refund"
        tid = _linked("cus:" + str(obj.get("customer"))) if obj.get("invoice") else None
        return (tid, "sub_refund") if tid else (None, None)
    if typ in ("invoice.payment_failed", "invoice.payment_action_required"):
        sid, smd = _sub_of(obj)
        tid = _linked("sub:" + str(sid), "cus:" + str(obj.get("customer"))) or smd.get("tenant")
        return (tid, "dunning") if tid else (None, None)
    if typ in ("charge.dispute.created", "charge.dispute.closed"):
        tid = _linked("pi:" + str(obj.get("payment_intent")))
        return (tid, "dispute") if tid else (None, None)
    if typ in ("payment_intent.succeeded", "payment_intent.payment_failed"):
        tid = md.get("tenant") if md.get("auto_refill") else None
        return (tid, "auto_refill") if tid else (None, None)
    if typ == "customer.updated" or typ.startswith(("tax_id.", "customer.tax_id.")):   # Stripe names them customer.tax_id.*
        tid = _linked("cus:" + str(obj.get("id") if typ == "customer.updated" else obj.get("customer")))
        return (tid, "logged") if tid else (None, None)
    return None, None

def on_stripe_event(ev):
    """Credits-billing Stripe events, each applied once and only inside the workspace it belongs to. Returns None when the event
    isn't a credits event (console then handles it as a member payment)."""
    tid, what = _route(ev)
    if not what: return None
    obj = (ev.get("data") or {}).get("object") or {}; md = obj.get("metadata") or {}
    from . import tenancy
    t = tenancy.get(tid) if tid else None
    if not t or t.get("kind") != "client": return {"credits_event": what, "error": "unknown workspace"}
    with tenancy.use(t):
        _init()
        if ev.get("id"):
            if not db.xn("INSERT OR IGNORE INTO credit_events(event_id,type,ts,result) VALUES(?,?,?,?)", (ev["id"], ev.get("type"), time.time(), "processing")):
                return {"credits_event": what, "duplicate": True}
        try:
            if what == "subscription" and _stale(ev, obj): obj = _refetch_subscription(obj)
            if what == "topup":
                res = fulfil(md.get("credit_order"), obj.get("id", ""), paid=obj.get("payment_status", "paid") == "paid",
                             payment_intent=obj.get("payment_intent") or "")
                if obj.get("payment_intent"): _link("pi:" + obj["payment_intent"], t["id"])
            elif what == "sub_checkout":
                _link("sub:" + str(obj.get("subscription")), t["id"]); _link("cus:" + str(obj.get("customer")), t["id"])
                res = {"linked": obj.get("subscription")}
            elif what == "subscription": res = apply_subscription(obj, ev.get("type"))
            elif what == "renewal":
                res = renew(obj); sid, _ = _sub_of(obj); _link("sub:" + str(sid), t["id"]); _link("cus:" + str(obj.get("customer")), t["id"])
            elif what == "dunning": res = _dunning(obj, ev.get("type"))
            elif what == "dispute": res = _dispute(obj, ev.get("type"))
            elif what == "sub_refund": res = _sub_refund(obj)
            elif what in ("auto_refill", "logged"):
                db.audit("stripe", f"credits_{what}", ev.get("type"), str(obj.get("id"))); res = {"logged": ev.get("type")}
            else: res = claw_back(obj)
        except (KeyError, PermissionError, ValueError) as e:
            if ev.get("id"): db.x("DELETE FROM credit_events WHERE event_id=? AND result='processing'", (ev["id"],))
            return {"credits_event": what, "error": type(e).__name__}
        except BaseException:
            if ev.get("id"): db.x("DELETE FROM credit_events WHERE event_id=? AND result='processing'", (ev["id"],))
            raise
        if ev.get("id"): db.x("UPDATE credit_events SET result=? WHERE event_id=?", (json.dumps(res, default=str)[:500], ev["id"]))
        if _v2() and not (res or {}).get("duplicate"):   # B4/B13: collected money (net of tax, refunds, lost disputes) for reporting
            from . import billing_metrics
            billing_metrics.record_event(ev, what, t["id"], obj)
        if what in ("subscription", "renewal") and not (res or {}).get("duplicate"):
            _resume_jobs()   # Phase 2: an upgrade or a new cycle's allowance picks paused jobs and builds up straight away
        return {"credits_event": what, **(res or {})}

def _period(sub):
    it = (((sub.get("items") or {}).get("data")) or [{}])[0]
    return (sub.get("current_period_start") or it.get("current_period_start"), sub.get("current_period_end") or it.get("current_period_end"),
            it.get("price") or (sub.get("plan") or {}))

def apply_subscription(sub, typ=""):
    """Link the workspace to its subscription, follow the tier (plan) and status. The allowance itself refreshes on invoice.paid."""
    with _lock:
        w = _wallet(); start, end, price = _period(sub); plan = _plan_for(price, sub.get("metadata"))
        status = "canceled" if typ == "customer.subscription.deleted" else str(sub.get("status") or "")
        first = not w.get("sub_id")
        db.x("UPDATE credit_wallet SET sub_id=?, sub_customer=?, sub_status=?, updated=? WHERE id=1", (sub.get("id"), sub.get("customer"), status, time.time()))
        _link("sub:" + str(sub.get("id")), _tid()); _link("cus:" + str(sub.get("customer")), _tid())
        if first and _v2() and status in ("active", "trialing"):
            from . import billing_notices
            billing_notices.cooling_off(str(sub.get("id")))   # B11: consumer cooling-off notice, once per subscription
        if first and end and start:
            # Align this cycle to the paid period; usage so far this cycle carries over.
            db.x("UPDATE credit_wallet SET cycle_start=?, cycle_end=?, anchor_day=? WHERE id=1", (float(start), float(end), time.gmtime(end).tm_mday))
            _ledger("cycle", 0, "allowance", str(sub.get("id")), "billing cycle now follows the subscription renewal date", "stripe")
        elif end and status in ("active", "trialing") and w["cycle_start"] == float(start or 0):
            db.x("UPDATE credit_wallet SET cycle_end=? WHERE id=1", (float(end),))
    if plan and plan != w["plan"]:
        if _v2(): _v2_plan_change(plan, w, sub)
        else: set_plan(plan, by="stripe (subscription tier)")
    if _v2():   # B8: the state machine (billing_state.py) owns billing_state: audit + draft notice on every change
        from . import billing_state as BS
        cur = BS.state()["state"]
        if status in ("unpaid", "canceled", "incomplete_expired"):
            unpaid = status == "unpaid" or cur in ("past_due", "grace") or (sub.get("cancellation_details") or {}).get("reason") == "payment_failed"
            BS.downgrade(f"subscription {status}", final="downgraded" if unpaid else "free")
        elif status == "past_due":
            if cur not in ("past_due", "grace", "downgraded", "paused"): BS.transition("past_due", "subscription past_due")
        elif status in ("active", "trialing"):
            if sub.get("cancel_at_period_end"): BS.transition("canceled_pending", "cancels at period end")
            elif cur in ("past_due", "grace", "downgraded", "paused"): BS.restore("subscription active again")
            else: BS.transition("active", f"subscription {status}")
    db.audit("stripe", "credits_subscription", str(sub.get("id")), f"{status} {plan or ''}")
    return {"subscription": sub.get("id"), "status": status, "plan": plan or w["plan"], "cycle_aligned": first}

def renew(inv):
    """invoice.paid for the workspace subscription: start the new period with a fresh allowance (old allowance expires)."""
    sid, _ = _sub_of(inv)
    lines = ((inv.get("lines") or {}).get("data")) or []
    ln = next((l for l in lines if (l.get("period") or {}).get("end")), {}) or {}
    per = ln.get("period") or {}; start, end = float(per.get("start") or inv.get("period_start") or 0), float(per.get("end") or inv.get("period_end") or 0)
    if not end: raise ValueError("invoice has no period")
    plan = _plan_for(ln.get("price") or (ln.get("pricing") or {}).get("price_details") or {}, inv.get("metadata"))
    if _v2(): return _v2_renew(inv, sid, plan, start, end)
    with _lock:
        w = _wallet()
        if not w.get("sub_id"):
            db.x("UPDATE credit_wallet SET sub_id=?, sub_customer=? WHERE id=1", (sid, inv.get("customer"))); _link("sub:" + str(sid), _tid())
        annual = (end - start) > 40 * 86400
        already = (start <= w["cycle_start"] + 60 and w.get("sub_id") and
                   ((annual and float(w.get("term_end") or 0) >= end - 60) or (not annual and w["cycle_end"] >= end - 60)))
        if already:
            return {"renewal": "already applied", "cycle_end": w["cycle_end"]}
        if plan and plan != w["plan"]: db.x("UPDATE credit_wallet SET plan=? WHERE id=1", (plan,))
        plan = plan or w["plan"]; allow = float(config()["plans"].get(plan, {}).get("monthly_credits", w["allowance"]))
        carry = _close_cycle(w)
        first_end = _add_month(start, time.gmtime(start).tm_mday) if annual else end
        db.x("UPDATE credit_wallet SET cycle_start=?, cycle_end=?, anchor_day=?, allowance=?, allowance_left=?, sub_status='active', interval=?, term_end=?, updated=? WHERE id=1",
             (start, first_end, time.gmtime(start).tm_mday, allow, allow + carry, "y" if annual else "m", end if annual else None, time.time()))
        _ledger("grant", allow, "allowance", str(inv.get("id") or sid), f"{plan} monthly allowance (subscription renewed)", "stripe")
    db.audit("stripe", "credits_renewed", str(sid), f"{plan} {allow:g}")
    return {"renewal": "applied", "plan": plan, "allowance": allow, "cycle_end": first_end, "annual": annual}

def claw_back(charge):
    """A credit pack was refunded (fully or partly): take back the matching share of its credits from the top-up balance. If they
    were already spent, the balance goes below zero and paid actions pause until the next top-up or the owner adjusts it."""
    pi = charge.get("payment_intent")
    with _lock:
        o = db.q("SELECT * FROM credit_orders WHERE payment_intent=?", (pi,), one=True)
        if not o: raise KeyError(pi)
        paid = int(charge.get("amount") or o["price_minor"] or 1); ref = min(int(charge.get("amount_refunded") or 0), paid)
        target = round(o["credits"] * ref / paid, 2); delta = round(target - float(o["clawed"] or 0), 2)
        if delta <= 0: return {"order": o["id"], "clawed": 0, "duplicate": True}
        _wallet()
        if _v2(): _v2_claw_back(charge, o, delta)
        else:
            db.x("UPDATE credit_wallet SET topup_left=topup_left-?, updated=? WHERE id=1", (delta, time.time()))
            _ledger("refund", -delta, "topup", o["id"], f"{o['pack']} refunded ({ref}/{paid} {o['currency']} minor units)", "stripe")
        db.x("UPDATE credit_orders SET clawed=?, refunded_minor=?, status=? WHERE id=?",
             (target, ref, "refunded" if ref >= paid else "partially_refunded", o["id"]))
    db.audit("stripe", "credits_refund_clawback", o["id"], f"-{delta:g} credits")
    return {"order": o["id"], "clawed": delta, **balance()}

def _tid():
    from . import tenancy
    return (tenancy.current() or {}).get("id")


# ================================================================ billing v2 (B2/B3): lots, append-only ledger, holds that settle
# Dispatched from the public functions above when price_book.v2_enabled(). The v1 code path is unchanged and still runs while the
# box flag is off (production default). Spend order, expiry, rollover and the ledger invariants live in credit_lots.py.
from . import credit_lots as L


_OPEN = {}


def _plan_allow(plan):
    try:
        if plan == "free":   # B10: an open sign-up (no MBang programme invite) gets the smaller open_signup_monthly allowance
            tid = _tid()
            if tid not in _OPEN:
                from . import abuse
                _OPEN[tid] = abuse.open_signup(tid)
            if _OPEN[tid]:
                from . import price_book
                return float((price_book.current().get("free") or {}).get("open_signup_monthly", 200))
        return float(config()["plans"].get(plan, {}).get("monthly_credits", 0))
    except Exception: return 0.0


def _rollover_pct(plan):
    from . import price_book
    if plan == "free": return 0.0
    return float(price_book.features(plan).get("rollover_pct", price_book.current().get("rollover", {}).get("pct", 0)) or 0)


def _v2_close_and_grant(c, w, now, new_start, new_end, plan, eid_base, carry_ok=True):
    """End of a cycle (or annual term): unused fresh allowance rolls over ONCE, capped at rollover_pct of the plan allowance, as a
    rollover lot that expires at the end of the next cycle; the rest expires. Then the new allowance lot is granted.
    carry_ok=False: the paid allowance replaces the cycle in progress (no rollover; nothing closed)."""
    pct = _rollover_pct(w["plan"]) if carry_ok else 0; allow_prev = _plan_allow(w["plan"])
    fresh = c.execute("SELECT COALESCE(SUM(remaining),0) s FROM credit_lots WHERE source='allowance' AND remaining>0").fetchone()["s"]
    carry = round(min(fresh, allow_prev * pct / 100.0), 4) if pct > 0 else 0.0
    # expire this cycle's allowance lots now (their expires_at may be the term end for annual plans)
    for l in [dict(r) for r in c.execute("SELECT * FROM credit_lots WHERE source='allowance' AND remaining>0.00001").fetchall()]:
        c.execute("UPDATE credit_lots SET remaining=0 WHERE lot_id=?", (l["lot_id"],))
        L._row(c, L.entry_id("close", l["lot_id"], new_start), "expire", -l["remaining"], l, detail="unused allowance at cycle end",
               actor="system", now=now, reason="cycle end")
    if carry > 0:
        L.grant(c, "rollover", carry, new_end, L.entry_id("rollover", eid_base), kind="rollover", now=now, actor="system",
                reason=f"{pct:g}% of unused allowance rolls over once (expires at the end of the next cycle)")
    allow = _plan_allow(plan)
    if allow > 0:
        exp = new_end if (w.get("interval") or "m") != "y" else max(new_end, float(w.get("term_end") or new_end))
        L.grant(c, "allowance", allow, exp, L.entry_id("allow", eid_base), now=now, actor="system", cycle_start=new_start,
                reason=f"{plan} monthly allowance")
    L.refresh_cache(c, now)


def _v2_wallet(now=None):
    """Create the wallet (Free plan, first allowance lot) on first use, expire lots, release stale holds, roll calendar cycles."""
    _init(); L.init(); now = now or time.time()
    w = db.q("SELECT * FROM credit_wallet WHERE id=1", one=True)
    if not w:
        c0 = config(); plan = c0["default_plan"]; allow = _plan_allow(plan)
        t = time.gmtime(now); start = calendar.timegm((t.tm_year, t.tm_mon, t.tm_mday, 0, 0, 0)); end = _add_month(start, t.tm_mday)
        with L.txn() as c:
            c.execute("INSERT OR IGNORE INTO credit_wallet(id,plan,anchor_day,cycle_start,cycle_end,allowance,allowance_left,topup_left,warned_cycle,"
                      "updated,interval) VALUES(1,?,?,?,?,?,0,0,0,?,'m')", (plan, t.tm_mday, start, end, allow, now))
            if allow > 0: L.grant(c, "allowance", allow, end, L.entry_id(_tid(), "allow", start), now=now, actor="system", cycle_start=start,
                                  reason=f"{plan} monthly allowance")
        w = db.q("SELECT * FROM credit_wallet WHERE id=1", one=True)
    with L.txn() as c:   # B14: a billing-v1 wallet is converted into lots first (balance-preserving, idempotent)
        if L.migrate_plan(c, now): L.migrate_wallet(c, _tid(), now)
    _v2_sweep_holds(now)
    with L.txn() as c:
        # cycle close first (it rolls part of the unused allowance over), then expire whatever is past its date
        w = dict(c.execute("SELECT * FROM credit_wallet WHERE id=1").fetchone())
        annual = (w.get("interval") or "m") == "y"
        if not w.get("sub_id") or annual:
            # calendar cycles: monthly plans without a subscription, and the monthly grants inside an annual term
            while now >= w["cycle_end"] and (not annual or w["cycle_end"] < float(w.get("term_end") or 0) - 60):
                start, end = w["cycle_end"], _add_month(w["cycle_end"], w["anchor_day"])
                if annual:   # annual: unused allowance accumulates until the term ends; just add this month's allowance
                    allow = _plan_allow(w["plan"])
                    if allow > 0: L.grant(c, "allowance", allow, float(w["term_end"]), L.entry_id(_tid(), "allow", start), now=now, actor="system",
                                          cycle_start=start, reason=f"{w['plan']} monthly allowance (annual plan)")
                else:
                    _v2_close_and_grant(c, w, now, start, end, w["plan"], f"{_tid()}|{start}")
                c.execute("UPDATE credit_wallet SET cycle_start=?, cycle_end=?, allowance=?, updated=? WHERE id=1", (start, end, _plan_allow(w["plan"]), now))
                w = dict(c.execute("SELECT * FROM credit_wallet WHERE id=1").fetchone())
        L.expire_lots(c, now); L.refresh_cache(c, now)
    return db.q("SELECT * FROM credit_wallet WHERE id=1", one=True)


def _v2_debit(kind, qty=1, detail="", eid=None, action=None, provider_cost_usd=None):
    amt = cost(kind, qty)
    if amt <= 0: return 0
    with _lock:
        w = _v2_wallet(); before = float(w["allowance_left"] or 0) + float(w["topup_left"] or 0)
        with L.txn() as c:
            r = L.consume(c, amt, eid or ("d_" + secrets.token_hex(8)), cap=True, action=action or kind, detail=f"{_q(qty)} {kind} {detail}",
                          provider_cost_usd=provider_cost_usd)
        _warn_if_low()
    _refill_check(before, before - float(r["taken"] or 0))
    return r["taken"]


def _refill_check(before, after):
    """B7: a debit/hold that crosses below the auto-refill threshold schedules one refill run (opt-in workspaces only)."""
    try:
        from . import auto_refill
        auto_refill.maybe_schedule(before, after)
    except Exception:
        pass
    try:   # B11: low-balance (25% / 10%) and out-of-credits notices, once per cycle each, queued as drafts
        from . import billing_notices
        billing_notices.after_debit(before, after, db.q("SELECT * FROM credit_wallet WHERE id=1", one=True) or {})
    except Exception:
        pass


def _v2_reserve(kind, qty=1, detail="", job_id=None, eid=None, action=None):
    amt = cost(kind, qty)
    if amt <= 0: return None
    from . import usage
    with _lock:
        w0 = _v2_wallet(); now = time.time(); hid = "h_" + secrets.token_hex(8)
        if w0.get("frozen"): raise usage.PaymentsFrozen(kind, round((w0["allowance_left"] or 0) + (w0["topup_left"] or 0), 2), amt)
        if job_id:   # one hold per (action, job): a retried job start reuses it
            h0 = db.q("SELECT id FROM credit_holds WHERE job_id=? AND action=? AND status='held'", (str(job_id), action or kind), one=True)
            if h0: return h0["id"]
        with L.txn() as c:
            r = L.consume(c, amt, eid or ("hold:" + hid), kind="hold", action=action or kind, hold_id=hid, detail=f"{_q(qty)} {kind} {detail}")
            if r is None:
                bal = round(L.available(c, now), 2); raise usage.OutOfCredits(kind, bal, amt)
            a = sum(p for lid, p in r["parts"] if c.execute("SELECT source FROM credit_lots WHERE lot_id=?", (lid,)).fetchone()["source"] in L.ALLOWANCE_SOURCES)
            c.execute("INSERT INTO credit_holds(id,ts,kind,qty,amount,from_allow,from_topup,cycle_start,status,username,detail,parts,action,job_id,est_qty) "
                      "VALUES(?,?,?,?,?,?,?,?,'held',?,?,?,?,?,?)",
                      (hid, now, kind, qty, amt, a, amt - a, 0, usage.user(), str(detail)[:200],
                       json.dumps(r["parts"]), action or kind, job_id, qty))
    return hid


def _v2_commit(hid, detail=""):
    """The held credits are already off the balance (the hold row IS the debit); committing just closes the hold."""
    if not hid: return 0
    with _lock:
        h = db.q("SELECT * FROM credit_holds WHERE id=?", (hid,), one=True)
        if not h or h["status"] != "held": return 0
        db.x("UPDATE credit_holds SET status='committed', settled=? WHERE id=? AND status='held'", (h["amount"], hid))
        _warn_if_low()
    return h["amount"]


def _v2_release(hid, why="action didn't run"):
    if not hid: return 0
    with _lock:
        with L.txn() as c:
            h = c.execute("SELECT * FROM credit_holds WHERE id=?", (hid,)).fetchone()
            if not h or h["status"] != "held": return 0
            c.execute("UPDATE credit_holds SET status='released', detail=? WHERE id=? AND status='held'", (f"{h['detail']} | released: {why}"[:200], hid))
            back = L.restore(c, json.loads(h["parts"] or "[]"), "release:" + hid, hold_id=hid, detail=f"released: {why}", reason=why)
    return back


def _settle_parts(c, h, actual_qty, provider_cost_usd, detail):
    """Apply one held debit on the caller's open credit transaction."""
    hid = h["id"]
    actual = cost(h["action"] or h["kind"], actual_qty)
    if actual > h["amount"] + 1e-9:
        raise ValueError(f"actual {actual:g} credits is more than the {h['amount']:g} held: take a new hold for the rest")
    kept, ret = L.split_parts(json.loads(h["parts"] or "[]"), actual)
    L.restore(c, ret, "settle:" + hid, kind="settle", hold_id=hid, provider_cost_usd=provider_cost_usd,
              detail=f"settled at {actual:g} of {h['amount']:g} held {detail}".strip())
    c.execute("UPDATE credit_holds SET status='committed', settled=?, provider_cost_usd=?, parts=? WHERE id=? AND status='held'",
              (actual, provider_cost_usd, json.dumps(kept), hid))
    return actual


def settle_film(job_id, holds):
    """The reference still and footage have one delivery. Commit both or neither."""
    if not holds:
        return
    if len(holds) == 1:
        hid, qty = holds[0]
        settle(hid, qty, detail="Finished video")
        return
    version_two = _v2()
    with _lock:
        with L.txn() as c:
            for hid, qty in holds:
                h = c.execute("SELECT * FROM credit_holds WHERE id=?", (hid,)).fetchone()
                if not h or h["status"] not in ("held", "committed") or h["qty"] != qty:
                    raise ValueError("Invalid film reservation")
                if version_two and h["job_id"] != job_id:
                    raise ValueError("Reservation belongs to a different film")
                if h["status"] == "committed":
                    continue
                if version_two:
                    _settle_parts(c, h, qty, None, "Finished video")
                else:
                    c.execute("UPDATE credit_holds SET status='committed' WHERE id=? AND status='held'", (hid,))
                    bucket = "allowance" if not h["from_topup"] else ("topup" if not h["from_allow"] else "both")
                    c.execute("INSERT INTO credit_ledger(ts,kind,amount,bucket,username,ref,detail) VALUES(?,?,?,?,?,?,?)",
                              (time.time(), "debit", -h["amount"], bucket, h["username"], h["kind"],
                               f"{_q(qty)} {h['kind']} Finished video"))
        # Low-balance notifications are outside the settlement transaction.
        try:
            _warn_if_low()
        except Exception:
            from . import swallowed
            swallowed.note("credits.film_warning")


def settle(hid, actual_qty, provider_cost_usd=None, detail=""):
    """Charge the ACTUAL amount of a held action (never more than the hold: a bigger job needs a new hold) and give back the rest.
    Records the provider cost on the settle row. Safe to call twice."""
    if not hid: return 0
    if not _v2():
        return commit(hid, detail)
    with _lock:
        with L.txn() as c:
            h = c.execute("SELECT * FROM credit_holds WHERE id=?", (hid,)).fetchone()
            if not h or h["status"] != "held": return 0
            actual = _settle_parts(c, h, actual_qty, provider_cost_usd, detail)
        _warn_if_low()
    return actual


def reserve_action(action, est_qty=1, job_id=None, detail=""):
    """Hold the WORST-CASE credits for an action before it runs (e.g. video seconds x rate). Returns a hold id (None if free)."""
    if not _charged(): return None
    if not _v2(): return reserve(action, est_qty, detail)
    return _v2_reserve(action, est_qty, detail, job_id=job_id, action=action,
                       eid=L.entry_id(_tid(), action, job_id, "hold") if job_id else None)


def _v2_sweep_holds(now):
    for h in db.q("SELECT id FROM credit_holds WHERE status='held' AND ts<?", (now - HOLD_TTL,)) or []:
        _v2_release(h["id"], "expired")


def _v2_set_plan(plan, by="owner", expected_plan=None, membership_period=None):
    """Owner plan change this cycle: the allowance difference is added as allowance (upgrade) or taken from allowance lots (downgrade)."""
    c0 = config()
    if plan not in c0["plans"]: raise ValueError("no such plan")
    with _lock:
        _v2_wallet()
        new = _plan_allow(plan)
        with L.txn() as c:
            w = _reviewed_wallet(c, expected_plan)
            now = time.time()
            diff = round(new - float(w["allowance"] or 0), 4)
            eid = L.entry_id(_tid(), "plan", plan, w["cycle_start"], now)
            if diff > 0: L.grant(c, "allowance", diff, w["cycle_end"], eid, kind="plan", now=now, actor=by, reason=f"plan {w['plan']} -> {plan}")
            elif diff < 0: L.consume(c, -diff, eid, kind="plan", cap=True, sources=L.ALLOWANCE_SOURCES, now=now, reason=f"plan {w['plan']} -> {plan}")
            c.execute("UPDATE credit_wallet SET plan=?, allowance=?, updated=? WHERE id=1", (plan, new, now))
            _write_membership_period(c, membership_period, now, lots=True)
    db.audit(by, "credits_plan_set", "wallet", plan); return balance()


def _v2_align_membership_allowance(target, by, ref):
    changed = False
    with _lock:
        _v2_wallet()
        with L.txn() as c:
            w = _reviewed_wallet(c, "membership")
            current = float(w["allowance"] or 0)
            if abs(current - target) >= 1e-9:
                now = time.time()
                diff = round(target - current, 4)
                eid = L.entry_id(_tid(), "allowance", ref or "membership", target)
                expires = w["cycle_end"]
                if (w.get("interval") or "m") == "y" and w.get("term_end"):
                    expires = max(float(expires or 0), float(w["term_end"]))
                if diff > 0:
                    L.grant(c, "allowance", diff, expires, eid, kind="plan", now=now, actor=by,
                            reason=f"membership allowance {current:g} -> {target:g}")
                elif diff < 0:
                    L.consume(c, -diff, eid, kind="plan", cap=True, sources=L.ALLOWANCE_SOURCES, now=now,
                              reason=f"membership allowance {current:g} -> {target:g}")
                c.execute("UPDATE credit_wallet SET allowance=?, updated=? WHERE id=1", (target, now))
                L.refresh_cache(c, now)
                changed = True
            else:
                changed = False
    if changed:
        db.audit(by, "credits_plan_set", "wallet", f"allowance {target:g}")
    return balance()


def _v2_grant(amount, by="owner", why="", source="comp", expires_days=365, eid=None):
    amount = float(amount)
    if not (-1e7 < amount < 1e7) or amount == 0: raise ValueError("amount must be a non-zero number")
    with _lock:
        _v2_wallet(); now = time.time()
        with L.txn() as c:
            eid = eid or L.entry_id(_tid(), "adjust", by, now, amount)
            if amount > 0:
                L.grant(c, source, amount, now + 86400 * expires_days if expires_days else None, eid, kind="adjust", now=now, actor=by, reason=why or "owner adjustment")
                L.settle_overdraft(c, now)
            else: L.consume(c, -amount, eid, kind="adjust", cap=True, now=now, reason=why or "owner adjustment")
    db.audit(by, "credits_adjusted", "wallet", f"{amount:+g} {why}"[:200]); return balance()


def _v2_fulfil_lot(c, o, now):
    """Inside fulfil's exactly-once transaction: the paid pack becomes a top-up lot that expires 12 months after purchase."""
    from . import price_book
    days = int(price_book.current().get("topup_expiry_days", 365))
    lab = " (TEST, no charge)" if o["mode"] in ("setup", "test", "blocked") else ""
    L.grant(c, "topup", float(o["credits"]), now + 86400 * days, "order:" + o["id"], kind="topup", order_id=o["id"], now=now,
            actor=o["username"], reason=f"{o['pack']}{lab}; expires {time.strftime('%d %b %Y', time.gmtime(now + 86400 * days))}")
    L.settle_overdraft(c, now)


def _v2_renew(inv, sid, plan, start, end):
    with _lock:
        w = _v2_wallet(); now = time.time()
        with L.txn() as c:
            if L._dup(c, L.entry_id("allow", f"inv|{inv.get('id') or sid}|{start}")): return {"renewal": "already applied", "cycle_end": w["cycle_end"]}
            # The first invoice of a subscription covers the cycle the subscription event already aligned (same start): that cycle is
            # not closing, so its allowance is replaced, never rolled over (otherwise event order would decide a 50% bonus).
            same_cycle = abs(float(w["cycle_start"] or 0) - float(start)) < 1
            prev_plan = w["plan"]   # the closing cycle rolls over under the plan it was on (a Free cycle never rolls into a paid one)
            if plan and plan != w["plan"]: c.execute("UPDATE credit_wallet SET plan=? WHERE id=1", (plan,)); w = dict(c.execute("SELECT * FROM credit_wallet WHERE id=1").fetchone())
            if not w.get("sub_id"): c.execute("UPDATE credit_wallet SET sub_id=?, sub_customer=? WHERE id=1", (sid, inv.get("customer")))
            annual = (end - start) > 40 * 86400
            c.execute("UPDATE credit_wallet SET interval=?, term_end=? WHERE id=1", ("y" if annual else "m", end if annual else None))
            w = dict(c.execute("SELECT * FROM credit_wallet WHERE id=1").fetchone())
            first_end = _add_month(start, time.gmtime(start).tm_mday) if annual else end
            _v2_close_and_grant(c, {**w, "plan": prev_plan}, now, start, first_end, plan or w["plan"], f"inv|{inv.get('id') or sid}|{start}",
                                carry_ok=not same_cycle)
            c.execute("UPDATE credit_wallet SET cycle_start=?, cycle_end=?, anchor_day=?, allowance=?, sub_status='active', updated=? WHERE id=1",
                      (start, first_end, time.gmtime(start).tm_mday, _plan_allow(plan or w["plan"]), now))
    plan = plan or w["plan"]
    from . import billing_state as BS
    if BS.state()["state"] in ("past_due", "grace", "downgraded", "paused"): BS.restore("invoice paid")
    else: BS.transition("active", "invoice paid", by="stripe")
    db.audit("stripe", "credits_renewed", str(sid), f"{plan} {_plan_allow(plan):g}")
    return {"renewal": "applied", "plan": plan, "allowance": _plan_allow(plan), "cycle_end": first_end, "annual": annual}


def _v2_claw_back(charge, o, delta, event_id=""):
    """Refund of a pack: take back unspent credits from THAT lot first; whatever was already spent becomes an overdraft lot."""
    now = time.time(); eid = "refund:" + (event_id or f"{o['id']}:{charge.get('amount_refunded')}")
    with L.txn() as c:
        lot = c.execute("SELECT * FROM credit_lots WHERE order_id=? AND source='topup'", (o["id"],)).fetchone()
        took = 0.0
        if lot and lot["remaining"] > 0:
            took = round(min(lot["remaining"], delta), 4)
            c.execute("UPDATE credit_lots SET remaining=remaining-? WHERE lot_id=?", (took, lot["lot_id"]))
            L._row(c, eid, "refund", -took, dict(lot), ref=o["id"], detail=f"{o['pack']} refunded: unspent credits taken back", now=now,
                   stripe_object=charge.get("id"), reason="refund")
        short = round(delta - took, 4)
        if short > 0: L.overdraft(c, short, eid + "#od", reason=f"{o['pack']} refunded after {short:g} of its credits were spent", now=now,
                                  stripe_object=charge.get("id"))
        L.refresh_cache(c, now)
    return took, short


def _v2_balance_extra():
    from . import price_book
    w = db.q("SELECT * FROM credit_wallet WHERE id=1", one=True) or {}
    tot = (w.get("allowance_left") or 0) + (w.get("topup_left") or 0)
    # C16: "outcomes" is what the credits were spent on this cycle (from the ledger); "can_buy" is what the balance left still buys
    return {"lots": L.lots_view(), "outcomes": _safe_used_for(w.get("cycle_start")), "can_buy": price_book.outcomes(tot, costs=action_costs()), "price_book_version": price_book.current()["version"],
            "interval": w.get("interval") or "m", "term_end": w.get("term_end")}


# ================================================================ billing v2 (B6): Checkout with price ids + Stripe Tax, subscriptions, portal
STRIPE_API = "https://api.stripe.com/v1"


def _stripe(method, path, data=None, transport=None, idem=None):
    """One Stripe call in TEST (or switched-on live) mode. setup/blocked never call Stripe. The key is never logged."""
    m = stripe_mode()
    if m not in ("test", "live"): raise RuntimeError("Card payments aren't switched on, so nothing was charged.")
    import requests
    from . import oauth_connect
    send = transport or requests.request
    h = {"Authorization": "Bearer " + oauth_connect.env("OPERATOR_STRIPE_PLATFORM_SECRET_KEY")}
    if idem: h["Idempotency-Key"] = idem
    r = send(method, STRIPE_API + path, data=data, timeout=30, headers=h)
    j = r.json() if getattr(r, "content", b"") else {}
    if r.status_code != 200: raise RuntimeError("Stripe refused the request. Nothing was charged; try again shortly.")
    return j


def _price_id(lookup):
    from . import price_book
    return (price_book.current().get("plan_prices") or {}).get(lookup)


def _tax(data):
    from . import price_book
    if price_book.flag("stripe_tax_enabled"):
        data.update({"automatic_tax[enabled]": "true", "customer_update[address]": "auto", "customer_update[name]": "auto",
                     "tax_id_collection[enabled]": "true", "billing_address_collection": "required"})
    return data


def _customer(transport=None):
    """One Stripe customer per workspace (stored as credit_wallet.sub_customer), created on first checkout."""
    w = _wallet()
    if w.get("sub_customer"): return w["sub_customer"]
    from . import tenancy
    t = tenancy.current() or {}
    j = _stripe("POST", "/customers", {"name": str(t.get("name") or t.get("id"))[:120], "metadata[tenant]": t.get("id", "")},
                transport, idem=f"opai-cus-{t.get('id')}")
    db.x("UPDATE credit_wallet SET sub_customer=? WHERE id=1", (j["id"],)); _link("cus:" + j["id"], t.get("id")); return j["id"]


def _v2_checkout_data(data, pack_id, p, oid, transport=None):
    from . import price_book
    b = price_book.current(); cur = p["currency"]; pid = _price_id(f"opai_pack_{pack_id.replace('pack_', '')}_{cur}")
    if pid:
        for k in [k for k in data if k.startswith("line_items[0][price_data]")]: data.pop(k)
        data["line_items[0][price]"] = pid
    data["customer"] = _customer(transport)
    data.update({"metadata[price_book_version]": b["version"], "metadata[lot_type]": "topup",
                 "payment_intent_data[metadata][tenant]": data.get("metadata[tenant]", ""), "payment_intent_data[metadata][credit_order]": oid})
    w = _wallet(); disc = b.get("pack_member_discount") or {}
    if w["plan"] != "free" and disc.get("method") == "coupon": data["discounts[0][coupon]"] = disc.get("coupon")
    return _tax(data)


def founding_eligible(now=None):
    """Founding prices: owner flag on, inside the founding window, and this workspace joined from the waitlist / a founding invite."""
    from . import price_book, tenancy
    if not price_book.flag("founding_enabled"): return False
    f = price_book.current().get("founding") or {}; start = f.get("window_start"); now = now or time.time()
    if not start or not (float(start) <= now < float(start) + float(f.get("window_days") or 14) * 86400): return False
    tid = (tenancy.current() or {}).get("id")
    try: return bool(tenancy.reg_exec("SELECT 1 AS x FROM signups WHERE tid=? AND via IN ('waitlist','founding') LIMIT 1", (tid,), one=True))
    except Exception: return False


def subscribe(plan_id, interval, currency, founding=False, username="-", base_url="", transport=None):
    """A Checkout Session in subscription mode for a paid plan (TEST mode while the live switch is off)."""
    from . import whop_billing
    if whop_billing.provider() in ("commas", "disabled"):
        raise ValueError("This workspace uses hosted membership checkout.")
    if not _charged(): raise ValueError("This workspace isn't charged credits.")
    if not _v2(): raise ValueError("Plans are sold through billing v2, which is switched off.")
    c = config()
    if plan_id not in c["plans"] or plan_id == "free": raise ValueError("no such plan")
    if interval not in ("m", "y"): raise ValueError("interval must be m or y")
    if currency not in ("usd", "gbp"): raise ValueError("currency must be usd or gbp")
    if founding and not founding_eligible(): raise PermissionError("Founding prices aren't open for this workspace.")
    from . import tenancy, price_book
    m = stripe_mode(); t = tenancy.current()
    if m in ("setup", "blocked"):
        db.audit(username, "credits_subscribe_setup", plan_id, f"{interval} {currency}")
        return {"mode": m, "checkout_url": None, "message": "Card payments aren't switched on yet, so nothing was charged."}
    lk = f"opai_{plan_id}_{'founding_' if founding else ''}{interval}_{currency}"; pid = _price_id(lk)
    if not pid:   # fix 13 Nov (billing P1): never a 502 for a catalogue that isn't published yet; say what to do instead
        db.audit(username, "credits_subscribe_unpriced", plan_id, f"{lk} {m}")
        return {"mode": m, "checkout_url": None, "setup_needed": True, "alternative": "packs", "plan": plan_id,
                "message": "Plans aren't on sale yet, so nothing was charged. Choose a credit pack instead on the Credits page; "
                           "plans open as soon as they're set up."}
    ver = price_book.current()["version"]; ref = "sub_" + secrets.token_hex(6)
    data = {"mode": "subscription", "customer": _customer(transport), "line_items[0][price]": pid, "line_items[0][quantity]": "1",
            "success_url": f"{base_url}/preview/#/agent?plan={plan_id}&subscribed=1", "cancel_url": f"{base_url}/preview/#/credits?cancelled=1",
            "client_reference_id": ref, "allow_promotion_codes": "true", "metadata[tenant]": t["id"], "metadata[plan]": plan_id,
            "subscription_data[metadata][tenant]": t["id"], "subscription_data[metadata][plan]": plan_id,
            "subscription_data[metadata][founding]": str(bool(founding)).lower(), "subscription_data[metadata][price_book_version]": ver}
    j = _stripe("POST", "/checkout/sessions", _tax(data), transport, idem=ref)
    db.audit(username, "credits_subscribe_started", plan_id, f"{interval} {currency} founding={bool(founding)} {m}")
    return {"mode": m, "checkout_url": j.get("url"), "message": "TEST mode: use a Stripe test card." if m == "test" else ""}


def portal(return_url, transport=None):
    """A Stripe Customer Portal session for this workspace (manage plan, card, invoices, cancel at period end)."""
    from . import whop_billing
    if whop_billing.provider() in ("commas", "disabled"):
        raise ValueError("This workspace uses hosted membership checkout.")
    if not _charged(): raise ValueError("This workspace isn't charged credits.")
    w = _wallet()
    if not w.get("sub_customer"): raise ValueError("There's no billing account for this workspace yet.")
    from . import price_book
    data = {"customer": w["sub_customer"], "return_url": return_url}
    cfg = price_book.current().get("stripe_portal_configuration")
    if cfg: data["configuration"] = cfg
    return {"url": _stripe("POST", "/billing_portal/sessions", data, transport).get("url")}


def _stale(ev, obj):
    """True when this subscription event is older than one already applied (Stripe can deliver out of order)."""
    key = "subevt:" + str(obj.get("id")); created = float(ev.get("created") or 0)
    _links()
    with db.use(db.DB):
        db.x("CREATE TABLE IF NOT EXISTS credit_obj_state(key TEXT PRIMARY KEY, created REAL)")
        r = db.q("SELECT created FROM credit_obj_state WHERE key=?", (key,), one=True)
        if r and created < r["created"]: return True
        db.x("INSERT INTO credit_obj_state(key, created) VALUES(?,?) ON CONFLICT(key) DO UPDATE SET created=MAX(created, excluded.created)", (key, created))
    return False


def _refetch_subscription(obj, transport=None):
    """Out-of-order delivery: use the subscription as Stripe has it NOW (TEST mode); without a key keep the event's copy."""
    try: return _stripe("GET", f"/subscriptions/{obj['id']}", None, transport) if stripe_mode() == "test" else obj
    except Exception: return obj


def _v2_plan_change(plan, w, sub):
    """Upgrade mid-cycle: add the allowance difference pro-rata by the days left now (Stripe prorates the charge).
    Downgrade: nothing changes until the period ends (the next invoice.paid carries the new plan)."""
    new, old = _plan_allow(plan), _plan_allow(w["plan"])
    if new <= old:
        db.audit("stripe", "credits_downgrade_at_period_end", plan, f"from {w['plan']}"); return
    now = time.time(); span = max(1.0, float(w["cycle_end"]) - float(w["cycle_start"])); left = max(0.0, float(w["cycle_end"]) - now)
    add = float(int((new - old) * min(1.0, left / span)))
    with _lock:
        with L.txn() as c:
            if add > 0:
                L.grant(c, "allowance", add, w["cycle_end"], L.entry_id(_tid(), "upgrade", sub.get("id"), plan, w["cycle_start"]), kind="plan",
                        now=now, actor="stripe", reason=f"upgrade {w['plan']} -> {plan}, pro-rata {left / 86400:.1f} of {span / 86400:.1f} days")
            c.execute("UPDATE credit_wallet SET plan=?, allowance=?, updated=? WHERE id=1", (plan, new, now))
    db.audit("stripe", "credits_upgrade", plan, f"+{add:g} allowance")


def _dunning(inv, typ):
    """invoice.payment_failed / payment_action_required: the workspace goes past_due (credits stay usable, no new allowance)."""
    _wallet()
    db.x("UPDATE credit_wallet SET sub_status=?, updated=? WHERE id=1", ("past_due", time.time()))
    db.audit("stripe", "credits_dunning", str(inv.get("id")), typ)
    from . import billing_state as BS, billing_notices
    billing_notices.payment_failed(str(inv.get("id")), int(inv.get("attempt_count") or 1))   # B11: once per retry
    if BS.state()["state"] not in ("past_due", "grace", "downgraded", "paused"): BS.transition("past_due", typ, by="stripe")
    st = BS.state()["state"]
    return {"billing_state": st, "invoice": inv.get("id"), "action_required": typ.endswith("action_required")}


def _dispute(d, typ):
    """B9: a dispute OPENED freezes paid actions (402) and claws back the disputed pack. CLOSED unfreezes: won gives the credits back
    (as a top-up lot), lost keeps the claw-back and records the dispute fee."""
    pi = d.get("payment_intent"); o = db.q("SELECT * FROM credit_orders WHERE payment_intent=?", (pi,), one=True)
    db.audit("stripe", "credits_dispute", str(d.get("id")), f"{typ} {d.get('status')}")
    _wallet(); amt = int(d.get("amount") or (o or {}).get("price_minor") or 0)
    if typ.endswith("created"):
        db.x("UPDATE credit_wallet SET frozen=1, updated=? WHERE id=1", (time.time(),))
        res = claw_back({"payment_intent": pi, "amount": amt, "amount_refunded": amt, "id": d.get("id")}) if o else {}
        return {"dispute": d.get("id"), "status": d.get("status"), "frozen": True, "clawed": res.get("clawed", 0)}
    db.x("UPDATE credit_wallet SET frozen=0, updated=? WHERE id=1", (time.time(),))
    if d.get("status") == "won" and o:
        o = db.q("SELECT * FROM credit_orders WHERE id=?", (o["id"],), one=True); back = float(o["clawed"] or 0)
        if back > 0:
            with _lock:
                with L.txn() as c:
                    L.grant(c, "topup", back, time.time() + 365 * 86400, "dispute_won:" + str(d.get("id")), kind="dispute_won", order_id=o["id"],
                            actor="stripe", reason="dispute won: credits restored", stripe_object=d.get("id"))
                    L.settle_overdraft(c, time.time())
            db.x("UPDATE credit_orders SET clawed=0, refunded_minor=0, status='paid' WHERE id=?", (o["id"],))
        return {"dispute": d.get("id"), "won": True, "restored": back}
    fee = ((d.get("balance_transactions") or [{}])[0] or {}).get("fee")
    db.audit("stripe", "credits_dispute_lost", str(d.get("id")), f"fee {fee}" if fee is not None else "fee not reported")
    return {"dispute": d.get("id"), "lost": d.get("status") == "lost", "fee_minor": fee}


def _sub_refund(ch):
    """B9: a refunded subscription invoice takes back the same share of the allowance that is still unspent this cycle."""
    _wallet(); paid = max(1, int(ch.get("amount") or 1)); ref = min(int(ch.get("amount_refunded") or 0), paid)
    left = float(db.q("SELECT COALESCE(SUM(remaining),0) s FROM credit_lots WHERE source IN ('allowance','rollover') AND remaining>0", one=True)["s"])
    take = round(left * ref / paid, 4)
    if take > 0:
        with _lock:
            with L.txn() as c:
                L.consume(c, take, "subrefund:" + str(ch.get("id")) + ":" + str(ref), kind="refund", cap=True, sources=L.ALLOWANCE_SOURCES,
                          reason=f"subscription invoice refunded ({ref}/{paid})")
    db.audit("stripe", "credits_sub_refund", str(ch.get("id")), f"-{take:g} allowance")
    return {"refund": ch.get("id"), "allowance_taken": take}
