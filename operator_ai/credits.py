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
import calendar, contextlib, json, math, secrets, threading, time
from pathlib import Path
from . import db

DEFAULT_CONFIG = {
    "credit_usd": 0.01,          # 1 credit = $0.01 of provider cost after margin
    "margin": 0.5,               # 50% over provider cost
    "low_pct": 0.1,
    "default_plan": "starter",
    # ESTIMATED provider costs (USD per `per` units). Replace them with real invoice figures before launch.
    "rates": {"tokens": {"cost_usd": 0.002, "per": 1000}, "browser_page": {"cost_usd": 0.002, "per": 1},
              "media_render": {"cost_usd": 0.04, "per": 1}, "send": {"cost_usd": 0.001, "per": 1},
              "llm_call": {"credits": 0}, "tool_call": {"credits": 0}, "api_action": {"credits": 0}},
    "plans": {"starter": {"label": "Starter", "monthly_credits": 5000}, "growth": {"label": "Growth", "monthly_credits": 20000},
              "scale": {"label": "Scale", "monthly_credits": 60000}},
    "packs": {"pack_1k": {"label": "1,000 credits", "credits": 1000, "price_minor": 1500, "currency": "gbp"},
              "pack_5k": {"label": "5,000 credits", "credits": 5000, "price_minor": 6500, "currency": "gbp"},
              "pack_20k": {"label": "20,000 credits", "credits": 20000, "price_minor": 24000, "currency": "gbp"}},
}
_lock = threading.RLock(); _ready = set()


# ---------------------------------------------------------------- platform config (owner only)
def _cfg_path():
    from . import config
    return Path(config.DATA_DIR) / "credits_config.json"
_cc = {"m": None, "v": None}
def config():
    try: m = _cfg_path().stat().st_mtime_ns
    except OSError: m = 0
    if _cc["m"] == m and _cc["v"]: return json.loads(json.dumps(_cc["v"]))
    c = _load(); _cc.update(m=m, v=c); return json.loads(json.dumps(c))
def _load():
    c = json.loads(json.dumps(DEFAULT_CONFIG))
    try:
        saved = json.loads(_cfg_path().read_text())
        for k in ("credit_usd", "margin", "low_pct", "default_plan"):
            if k in saved: c[k] = saved[k]
        for k in ("rates", "plans", "packs"):
            if isinstance(saved.get(k), dict): c[k] = {**c[k], **saved[k]}
    except (OSError, ValueError): pass
    return c

def set_config(patch, by="owner"):
    """Validate and save the owner's changes. Unknown keys are rejected, and numbers must be non-negative."""
    from .usage import KINDS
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
        else: raise ValueError(f"unknown setting: {k}")
    with _lock:
        tmp = _cfg_path().with_suffix(".tmp"); tmp.write_text(json.dumps(cur, indent=1)); tmp.replace(_cfg_path()); _cc['m'] = None
    try:
        with db.use(db.DB): db.audit(by, "credits_config_changed", "platform", json.dumps(patch)[:400])
    except Exception: pass
    return public_config()

def packs():
    return {k: v for k, v in config()["packs"].items() if v}

def public_config():
    c = config(); c["packs"] = packs(); c["rate_credits"] = {k: rate(k, c) for k in c["rates"]}; return c

def rate(kind, c=None):
    """Credits per ONE unit of `kind`."""
    c = c or config(); r = c["rates"].get(kind)
    if not r: return 0.0
    if "credits" in r: return float(r["credits"])
    return float(r["cost_usd"]) / float(r.get("per") or 1) * (1 + float(c["margin"])) / float(c["credit_usd"])

def cost(kind, qty=1): return round(rate(kind) * float(qty), 4)

# ---------------------------------------------------------------- workspace wallet (tenant DB)
def _charged():
    """Only client workspaces pay. The owner's own workspace (and legacy single-tenant mode) is never charged."""
    from . import tenancy
    t = tenancy.current()
    return bool(t) and t.get("kind") == "client"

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
        _ready.add(p)

def _add_month(ts, anchor_day):
    t = time.gmtime(ts); y, m = (t.tm_year + (t.tm_mon // 12), t.tm_mon % 12 + 1)
    d = min(anchor_day, calendar.monthrange(y, m)[1])
    return calendar.timegm((y, m, d, 0, 0, 0))

def _ledger(kind, amount, bucket, ref="", detail="", username=None):
    from . import usage
    db.x("INSERT INTO credit_ledger(ts,kind,amount,bucket,username,ref,detail) VALUES(?,?,?,?,?,?,?)",
         (time.time(), kind, round(amount, 4), bucket, username or usage.user(), ref, str(detail)[:200]))

def _wallet(now=None):
    """Load the wallet, creating it on first use and refreshing the allowance when a new cycle has started."""
    _init(); now = now or time.time()
    w = db.q("SELECT * FROM credit_wallet WHERE id=1", one=True)
    if not w:
        c = config(); plan = c["default_plan"]; allow = float(c["plans"].get(plan, {}).get("monthly_credits", 0))
        t = time.gmtime(now); start = calendar.timegm((t.tm_year, t.tm_mon, t.tm_mday, 0, 0, 0))
        db.x("INSERT OR IGNORE INTO credit_wallet(id,plan,anchor_day,cycle_start,cycle_end,allowance,allowance_left,topup_left,warned_cycle,updated) "
             "VALUES(1,?,?,?,?,?,?,0,0,?)", (plan, t.tm_mday, start, _add_month(start, t.tm_mday), allow, allow, now))
        _ledger("grant", allow, "allowance", "cycle", f"{plan} monthly allowance", "system")
        w = db.q("SELECT * FROM credit_wallet WHERE id=1", one=True)
    while now >= w["cycle_end"]:
        allow = float(config()["plans"].get(w["plan"], {}).get("monthly_credits", w["allowance"]))
        if w["allowance_left"] > 0: _ledger("expire", -w["allowance_left"], "allowance", "cycle", "unused monthly allowance (doesn't roll over)", "system")
        start, end = w["cycle_end"], _add_month(w["cycle_end"], w["anchor_day"])
        db.x("UPDATE credit_wallet SET cycle_start=?, cycle_end=?, allowance=?, allowance_left=?, updated=? WHERE id=1", (start, end, allow, allow, now))
        _ledger("grant", allow, "allowance", "cycle", f"{w['plan']} monthly allowance", "system")
        w = db.q("SELECT * FROM credit_wallet WHERE id=1", one=True)
    return w

def balance():
    if not _charged(): return {"charged": False, "message": "This workspace isn't charged credits."}
    with _lock: w = _wallet()
    c = config(); tot = round(w["allowance_left"] + w["topup_left"], 2)
    low = tot < float(c["low_pct"]) * max(1.0, w["allowance"]); out = tot <= 0
    msg = ("You're out of credits. Metered actions (AI, page reads, renders, sends) are paused until you top up or your allowance "
           f"refreshes on {time.strftime('%d %b %Y', time.gmtime(w['cycle_end']))} (UTC).") if out else \
          (f"Low balance: {tot:,.0f} credits left." if low else "")
    return {"charged": True, "plan": w["plan"], "plan_label": c["plans"].get(w["plan"], {}).get("label", w["plan"]),
            "allowance": w["allowance"], "allowance_left": round(w["allowance_left"], 2), "topup_left": round(w["topup_left"], 2),
            "balance": tot, "low": low, "out": out, "message": msg, "cycle_start": w["cycle_start"], "cycle_end": w["cycle_end"],
            "clock": "UTC", "topup": {"action": "POST /api/credits/topup", "packs": packs()}}

def state():
    """'out', 'low' or '' for the response header (cheap enough for the middleware: one indexed row)."""
    try:
        if not _charged(): return ""
        b = balance(); return "out" if b["out"] else ("low" if b["low"] else "")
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

def debit(kind, qty=1, detail=""):
    """Charge one metered event: the allowance first, then top-up credits. The last action may take the balance a little below zero;
    after that, check() refuses."""
    if not _charged(): return 0
    amt = cost(kind, qty)
    if amt <= 0: return 0
    with _lock:
        w = _wallet(); a = min(max(0.0, w["allowance_left"]), amt); rest = amt - a
        db.x("UPDATE credit_wallet SET allowance_left=allowance_left-?, topup_left=topup_left-?, updated=? WHERE id=1", (a, rest, time.time()))
        _ledger("debit", -amt, "allowance" if not rest else ("topup" if not a else "both"), kind, f"{qty:g} {kind} {detail}"[:200])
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
            except Exception: pass
    return amt

def history(limit=100):
    if not _charged(): return []
    _init(); return db.q("SELECT ts, kind, amount, bucket, username, ref, detail FROM credit_ledger ORDER BY id DESC LIMIT ?", (int(limit),))

# ---------------------------------------------------------------- owner adjustments
def set_plan(plan, by="owner"):
    c = config()
    if plan not in c["plans"]: raise ValueError("no such plan")
    with _lock:
        w = _wallet(); allow = float(c["plans"][plan]["monthly_credits"]); used = w["allowance"] - w["allowance_left"]
        db.x("UPDATE credit_wallet SET plan=?, allowance=?, allowance_left=?, updated=? WHERE id=1", (plan, allow, allow - used, time.time()))
        _ledger("plan", allow - w["allowance"], "allowance", plan, f"plan {w['plan']} -> {plan} (this cycle's usage carried)", by)
    db.audit(by, "credits_plan_set", "wallet", plan); return balance()

def grant(amount, by="owner", why=""):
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
    if not _charged(): raise ValueError("This workspace isn't charged credits.")
    p = packs().get(pack_id)
    if not p: raise ValueError("no such credit pack")
    from . import tenancy
    _init(); m = stripe_mode(); oid = "co_" + secrets.token_hex(8); t = tenancy.current()
    db.x("INSERT INTO credit_orders(id,pack,credits,price_minor,currency,mode,status,username,created) VALUES(?,?,?,?,?,?,?,?,?)",
         (oid, pack_id, p["credits"], p["price_minor"], p["currency"], m, "created", username, time.time()))
    if m in ("setup", "blocked"):
        db.audit(username, "credits_checkout_setup", oid, pack_id)
        return {"order": oid, "mode": m, "checkout_url": None,
                "message": ("Card payments aren't switched on yet, so nothing was charged. The platform owner needs to connect Stripe "
                            "(see docs/CONNECT_SETUP.md). Your order is saved." if m == "setup" else
                            "A live Stripe key is present, but live credit sales aren't switched on, so nothing was charged.")}
    import requests
    send = transport or requests.request
    data = {"mode": "payment", "success_url": f"{base_url}/credits?order={oid}&paid=1", "cancel_url": f"{base_url}/credits?order={oid}&cancelled=1",
            "client_reference_id": oid, "metadata[credit_order]": oid, "metadata[tenant]": t["id"], "metadata[credits]": str(p["credits"]),
            "line_items[0][quantity]": "1", "line_items[0][price_data][currency]": p["currency"],
            "line_items[0][price_data][unit_amount]": str(p["price_minor"]), "line_items[0][price_data][product_data][name]": f"MBang AI credits: {p['label']}"}
    from . import oauth_connect
    r = send("POST", "https://api.stripe.com/v1/checkout/sessions", data=data, timeout=30,
             headers={"Authorization": "Bearer " + oauth_connect.env("OPERATOR_STRIPE_PLATFORM_SECRET_KEY"), "Idempotency-Key": oid})
    j = r.json() if getattr(r, "content", b"") else {}
    if r.status_code != 200 or not j.get("url"):
        db.x("UPDATE credit_orders SET status='failed' WHERE id=?", (oid,))
        raise RuntimeError("Stripe couldn't start the checkout. Nothing was charged; try again shortly.")
    db.x("UPDATE credit_orders SET status='open', session_id=? WHERE id=?", (j.get("id"), oid))
    db.audit(username, "credits_checkout_started", oid, f"{pack_id} {m}")
    return {"order": oid, "mode": m, "checkout_url": j["url"], "message": "TEST mode: use a Stripe test card." if m == "test" else ""}

def fulfil(order_id, session_id="", paid=True, by="stripe"):
    """Credit an order once (webhook or TEST completion). Safe to call again."""
    _init()
    with _lock:
        o = db.q("SELECT * FROM credit_orders WHERE id=?", (order_id,), one=True)
        if not o: raise KeyError(order_id)
        if o["status"] == "paid": return {"order": order_id, "duplicate": True, **balance()}
        if session_id and o["session_id"] and session_id != o["session_id"]: raise PermissionError("session doesn't match this order")
        if not paid: return {"order": order_id, "status": o["status"]}
        _wallet(); db.x("UPDATE credit_orders SET status='paid', paid=? WHERE id=?", (time.time(), order_id))
        db.x("UPDATE credit_wallet SET topup_left=topup_left+?, updated=? WHERE id=1", (o["credits"], time.time()))
        lab = " (TEST, no charge)" if o["mode"] in ("setup", "test", "blocked") else ""
        _ledger("topup", o["credits"], "topup", order_id, f"{o['pack']}{lab}", o["username"])
    db.audit(by, "credits_topup_paid", order_id, f"{o['credits']} credits {o['mode']}"); return {"order": order_id, "credited": o["credits"], **balance()}

def simulate_paid(order_id, username):
    """SETUP or TEST mode only: complete an order without any charge, clearly labelled TEST. It's refused in live mode."""
    _init(); o = db.q("SELECT * FROM credit_orders WHERE id=?", (order_id,), one=True)
    if not o: raise KeyError(order_id)
    if o["mode"] == "live" or stripe_mode() == "live": raise PermissionError("Live mode: credits arrive only from a real Stripe payment.")
    return fulfil(order_id, by=f"{username} (TEST completion)")

def on_stripe_event(ev):
    """checkout.session.completed for a credit order: find the workspace from the metadata and credit it, inside that workspace only."""
    obj = (ev.get("data") or {}).get("object") or {}; md = obj.get("metadata") or {}
    oid, tid = md.get("credit_order"), md.get("tenant")
    if not oid or not tid: return None
    from . import tenancy
    t = tenancy.get(tid)
    if not t: return {"credit_order": oid, "error": "unknown workspace"}
    with tenancy.use(t):
        try: return fulfil(oid, obj.get("id", ""), paid=obj.get("payment_status", "paid") == "paid")
        except (KeyError, PermissionError) as e: return {"credit_order": oid, "error": type(e).__name__}
