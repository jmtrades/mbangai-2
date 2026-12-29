"""Usage metering on every action (W6 enterprise, 31 Oct).

What is counted, per workspace (tenant DB) and per signed-in user, one row per event in `usage_events`:
  tokens        model tokens (prompt + completion) reported by the AI API       llm_call   one AI request
  tool_call     one agent tool step (runtime.Run.tool)                           browser_page  one page opened by the reader browser
  media_render  one image/video render (in-house renderer or Higgsfield job)     send       one outgoing action executed after approval
  api_action    one successful state-changing API request (POST/PUT/PATCH/DELETE)

Limits: settings `usage_limits` = {kind: per-day max}. Client workspaces get DEFAULT_CLIENT_LIMITS; the owner workspace has none
unless the owner sets them. `usage_limits` is NOT in settings.DEFAULTS, so a workspace can't raise its own limits over /api/settings;
only the platform owner can (POST /api/owner/usage/limits/{tid}). ai_token_budget is a separate, older gate and is never touched here.
Over a limit: tools raise UsageLimit (HTTP 429 with a plain message); the AI path just goes quiet (llm._off()) so the rules-only
fallbacks answer instead. Metering never breaks the action it measures: any error inside record() is swallowed.
Day boundaries are UTC (one clock for every workspace; the owner view shows the UTC day)."""
from . import swallowed as _sw   # audit 596beae5 item 31: swallowed exceptions on outbound paths are logged
import contextvars, threading, time
from . import db

KINDS = ("tokens", "llm_call", "tool_call", "browser_page", "media_render", "send", "api_action")
DEFAULT_CLIENT_LIMITS = {"tokens": 50_000_000, "tool_call": 2000, "browser_page": 300, "media_render": 40, "send": 300, "api_action": 5000}   # t930u: 50M tokens/day so a paid member with credits left is not dropped to the built-in fallback; credits are the member limit
_CTX = contextvars.ContextVar("opai_usage", default=None)
# Billing v2 actions (operator_ai/price_book.py): the member-facing priced units. While an action runs, the legacy metered kinds
# above (tokens, tool steps, renders...) are counted for cost only and charge 0 credits: the action price covers them.
ACTIONS = ("chat_quick", "coach_answer", "vsl_script", "ad_review", "funnel_review", "video_review", "footage_ad", "funnel_build", "webinar_build",
           "image", "video_1080p", "video_4k", "voice_minute", "voice_realtime_minute", "browser_minute", "followup_message",
           "report_weekly", "human_call_participant_minute", "board_pack", "deep_research")
_ACTION = contextvars.ContextVar("opai_action", default=None)
_ready = set(); _rl = threading.Lock()
_cache = {}; CACHE_S = 5.0

class UsageLimit(Exception):
    def __init__(self, kind, used, limit):
        self.kind, self.used, self.limit = kind, used, limit
        super().__init__(f"Daily limit reached for {LABEL.get(kind, kind)} ({used:,} of {limit:,} today, UTC). It resets at midnight UTC; the workspace owner can raise it.")

class OutOfCredits(UsageLimit):
    """No credits left (operator_ai/credits.py). Subclass of UsageLimit so every existing handler stops the action; the API answers
    402 with a top-up action instead of 429."""
    fix = "Top up credits (Credits page) or wait for your monthly allowance to refresh."
    resume_token = ""   # F-002: set by credits.require() when the member's inputs were kept for after a top-up
    def __init__(self, kind, balance, cost):
        balance = _available(balance) or 0.0
        self.kind, self.used, self.limit, self.balance, self.cost = kind, 0, 0, balance, cost
        Exception.__init__(self, f"You're out of credits ({LABEL.get(kind, kind)} costs {cost:g} credits; balance {balance:g}). "
                                 "Top up on the Credits page, or wait for your monthly allowance to refresh.")

class PaymentsFrozen(OutOfCredits):
    """Billing v2 B9: a card dispute is open on this workspace, so paid actions are paused (402) until it's resolved."""
    fix = "Paid actions are paused while a card dispute is open. Contact support to resolve it."
    def __init__(self, kind, balance=0, cost=0):
        OutOfCredits.__init__(self, kind, balance, cost)
        Exception.__init__(self, "Paid actions are paused while a card payment dispute is open on this workspace. "
                                 "Contact support to resolve it; your credits are kept safe.")

LABEL = {"tokens": "AI tokens", "llm_call": "AI requests", "tool_call": "agent tool steps", "browser_page": "web pages read",
         "media_render": "image/video renders", "send": "approved sends", "api_action": "changes", "app_read": "connected-app reads (free)"}

def _day(ts=None): return time.strftime("%Y-%m-%d", time.gmtime(ts or time.time()))

def _init():
    p = str(db.path())
    if db.prepared(_ready, "usage_events"): return
    with _rl:
        db.x("CREATE TABLE IF NOT EXISTS usage_events(id INTEGER PRIMARY KEY, ts REAL, day TEXT, username TEXT, kind TEXT, qty REAL, detail TEXT)")
        db.x("CREATE INDEX IF NOT EXISTS usage_day_kind ON usage_events(day, kind)")
        _ready.add(p)

# ---------------- who is acting
def begin():
    """Called by the request middleware: a mutable holder that auth fills in (contextvars set inside a sync dependency don't flow back)."""
    h = {"user": None}; return _CTX.set(h), h
def end(tok):
    try: _CTX.reset(tok)
    except Exception: _sw.note("usage.end")
def set_user(username):
    h = _CTX.get()
    if h is not None and username: h["user"] = username
def user():
    h = _CTX.get(); return (h or {}).get("user") or "system"

def _tenant():
    from . import tenancy
    t = tenancy.current() or {}
    return t.get("id") or "owner", t.get("kind") != "owner" and bool(t)

# ---------------- limits
def limits():
    from . import settings
    try: v = settings.get("usage_limits", None)
    except Exception: v = None
    if isinstance(v, dict):
        out = {k: int(n) for k, n in v.items() if k in KINDS and n is not None and int(n) >= 0}
    else:
        out = dict(DEFAULT_CLIENT_LIMITS) if _tenant()[1] else {}
    # t930u: a client workspace's daily token meter must not cut in before monthly credits do. A stored copy of the old
    # 2M default is lifted to 50M. 0 stays 0 (an explicit shut-off). Owner workspace is unchanged.
    if _tenant()[1] and "tokens" in out and 0 < out["tokens"] < 50_000_000:
        out = {**out, "tokens": 50_000_000}
    return out

def used_today(kind):
    _init()
    r = db.q("SELECT COALESCE(SUM(qty),0) n FROM usage_events WHERE day=? AND kind=?", (_day(), kind), one=True)
    return int(r["n"] or 0)

def check(kind, need=1):
    """Raise UsageLimit if this action would go over today's limit for the bound workspace (or OutOfCredits when it has none)."""
    from . import credits
    credits.check(kind, need)
    _check_limit(kind, need)

def _check_limit(kind, need=1):
    lim = limits().get(kind)
    if lim is None: return
    u = used_today(kind)
    if u + need > lim: raise UsageLimit(kind, u, lim)

def over(kind):
    """Cheap cached 'already over the limit?' for hot paths (llm._off)."""
    try:
        key = (str(db.path()), kind); c = _cache.get(key)
        if c and time.time() - c[0] < CACHE_S: return c[1]
        from . import credits
        lim = limits().get(kind); v = (lim is not None and used_today(kind) >= lim) or (credits.cost(kind, 1000 if kind == "tokens" else 1) > 0 and credits.empty())
        _cache[key] = (time.time(), v); return v
    except Exception: _sw.note("usage.over"); return False

# ---------------- record
def record(kind, qty=1, detail="", enforce=False, charge=True):
    """Count one event. enforce=True checks the daily limit first and takes the credits atomically BEFORE the action (raises
    UsageLimit/OutOfCredits and records nothing when refused: no parallel overdraw). charge=False counts the event only (its
    credits were already taken by a hold())."""
    if enforce:
        _check_limit(kind, qty)
        from . import credits; credits.charge(kind, qty, detail)
    try:
        _init()
        db.x("INSERT INTO usage_events(ts,day,username,kind,qty,detail) VALUES(?,?,?,?,?,?)", (time.time(), _day(), user(), kind, qty, str(detail or "")[:200]))
    except Exception: _sw.note("usage.record")
    if enforce or not charge: return
    box = _ONE.get()
    if box is not None and kind == "tokens" and _ACTION.get() is None:   # F-001/F-141: inside one_charge() tokens are added up, charged once
        with _ONE_LOCK:
            if not box.get("closed") or box.get("void"):   # a voided box absorbs late tokens too (never a separate debit)
                box["tokens"] += qty; box["calls"] += 1
                return
        if not detail: detail = f"{box.get('label') or box.get('what') or ''} (after the reply)"   # late work after the row was written
    try:
        from . import credits; credits.debit(kind, qty, detail)
    except Exception: _sw.note("usage.record")

# ---- F-001: one charge per question. A coach answer can make several model calls (search wording, the answer, a guard rewrite or a
# retry). Each used to be its own debit, so one question showed as two or three charges (12-26 credits). Inside one_charge() they are
# added up and written as ONE ledger row when the answer is finished, capped at the price book's coach_answer_max_credits; anything
# above the cap is absorbed and noted for the owner. If the run raises, nothing is charged.
_ONE = contextvars.ContextVar("opai_one_charge", default=None)
_ONE_LOCK = threading.RLock()
ANSWER_MAX_CREDITS = 16.0

def answer_cap():
    try:
        from . import price_book
        return float(price_book.view().get("coach_answer_max_credits") or ANSWER_MAX_CREDITS)
    except Exception: return ANSWER_MAX_CREDITS

def one_charge_active(): return _ONE.get() is not None

def relabel(what):
    """C16: name what the open one_charge() row paid for ("Webinar build: script"). The row's detail becomes "<what> (<old detail>)"
    so the credits history says what the credits bought, not just "AI chat". First call wins; no-op outside a box."""
    box = _ONE.get()
    if box is None or not what: return False
    with _ONE_LOCK:
        if box.get("closed") or box.get("kind_label"): return False
        box["kind_label"] = str(what)[:60]
    return True

def cap_open(credits_max):
    """addendum c87a9f85 E-11: lower the open one_charge() box's cap (never raise it). A not-covered coach answer inside an agent-chat
    turn is charged at most the chat_quick price, not the metered chat-turn cap. No-op outside a box."""
    box = _ONE.get()
    try: n = float(credits_max)
    except (TypeError, ValueError): _sw.note("usage.cap_open"); return False
    if box is None or n <= 0: return False
    with _ONE_LOCK:
        if box.get("closed"): return False
        box["cap"] = min(float(box.get("cap") or n), n)
    return True

# ---- P0-02 / AG-33: one quote per chat turn covers EVERY spend the turn starts (the chat part, renders, browser minutes). The agent
# sets the quoted total on the open one_charge() box (turn_budget); a side step asks turn_reserve() before it holds anything and is
# refused (the agent asks first, at 0) when it would go past the quote; the chat part is then charged at most what is left.
def turn_budget(n):
    box = _ONE.get()
    try: n = float(n)
    except (TypeError, ValueError): _sw.note("usage.turn_budget"); return False
    if box is None or n <= 0: return False
    with _ONE_LOCK: box["budget"] = n
    return True

def _tok_cost(box):
    try:
        from . import credits
        return float(credits.cost("tokens", int(box.get("tokens") or 0))) if int(box.get("tokens") or 0) > 0 else 0.0
    except Exception: _sw.note("usage._tok_cost"); return 0.0

def turn_remaining():
    """Credits the open turn can still start (None: no turn budget open). Chat tokens so far count at their real price."""
    box = _ONE.get()
    if box is None or box.get("budget") is None: return None
    spent = float(box.get("side") or 0) + float(box.get("extra_spent") or 0) + min(_tok_cost(box), float(box.get("cap") or 1e18))
    return max(0.0, round(float(box["budget"]) - spent, 4))

def _available(value):
    """An empty wallet has no spendable credits. An invalid reading cannot authorise a spend."""
    import math
    if value is None or value == "": return 0.0
    if isinstance(value, bool): return None
    try: n = float(value)
    except (TypeError, ValueError, OverflowError):
        _sw.note("usage.invalid_amount")
        return None
    return max(0., n) if math.isfinite(n) else None


def turn_reserve(n, what=""):
    """True when the open turn's quote still covers n more credits (and books them on the turn); False: ask the member first."""
    box = _ONE.get()
    n = _available(n)
    if n is None: return False
    if box is None or box.get("budget") is None or n <= 0: return True
    with _ONE_LOCK:
        left = turn_remaining()
        if left is not None and n > left + 1e-9: return False
        box["side"] = float(box.get("side") or 0) + n
        box.setdefault("side_items", []).append((str(what)[:40], n))
    return True

def turn_reserve_or_extend(n, what="", available=None):
    """t1089u (live 11 Dec: "wheres the creatives" -> 3 blocked render rows). A render the turn's quote did not name (a follow-up like
    "where are the creatives", a launch's ad pack) is booked on the open turn when the workspace really has the credits: the turn budget grows by the render
    price, never past the balance. Returns (ok, why): why is "" / "insufficient" (balance can't cover it: nothing is charged) / "cap" (no balance
    figure to check against, so ask first). No open turn budget: always ok (the render's own hold still checks the balance)."""
    if turn_reserve(n, what): return True, ""
    box = _ONE.get()
    n = _available(n)
    if n is None: return False, "cap"
    if box is None or box.get("budget") is None or n <= 0: return True, ""
    if available is None:
        try:
            from . import credits
            b = credits.balance() or {}
            available = b.get("available", b.get("balance"))
        except Exception: _sw.note("usage.turn_reserve_or_extend"); return False, "cap"
    available = _available(available)
    if available is None: return False, "cap"
    with _ONE_LOCK:
        new_budget = round(float(box["budget"]) + n, 4)   # the whole render is added on top of the quote, so the reply keeps its own share
        if float(available) + 1e-9 < new_budget: return False, "insufficient"
        previous = box["budget"]
        box["budget"] = new_budget
        if turn_reserve(n, what): return True, ""
        box["budget"] = previous
        return False, "cap"

def turn_side_spent(n):
    """A side spend already settled inside this turn (counted once, not reserved first)."""
    box = _ONE.get()
    if box is None: return
    with _ONE_LOCK: box["side"] = float(box.get("side") or 0) + float(n or 0)

def chat_quick_price():
    """The short-answer cap is an action price. Keep the old ceiling even if a new book charges more."""
    try:
        from . import price_book
        return min(12.0, float(price_book.action_credits("chat_quick")))
    except Exception:
        _sw.note("usage.chat_quick_price")
        return 0.0   # never guess a price when the active book is unreadable

CHAT_TURN_MAX_CREDITS = 30.0

def chat_cap():
    """F-141: the most one AI-chat turn (every model call, tool call and retry in it) can cost. Price book chat_turn_max_credits."""
    try:
        from . import price_book
        return float(price_book.view().get("chat_turn_max_credits") or CHAT_TURN_MAX_CREDITS)
    except Exception: return CHAT_TURN_MAX_CREDITS

# Live web research (the model's own web search): a measured $0.21 turn would price at about 315 credits uncapped but was held to the
# 30-credit chat cap (a 58% margin, a loss at the cheapest credit). A turn that really used live web is capped at this number instead,
# and chat_quote quotes it up front for messages that will search, so the charge never goes above the quote. Price book web_turn_max_credits.
WEB_TURN_MAX_CREDITS = 120.0   # t937u: was 160 (Junior: research 160 -> 120)

def web_cap():
    try:
        from . import price_book
        return float(price_book.view().get("web_turn_max_credits") or WEB_TURN_MAX_CREDITS)
    except Exception: return WEB_TURN_MAX_CREDITS

# t937u: a plain page read (a link the member pasted, no screenshot or design review asked for) is one flat-capped chat turn: up to this many
# credits for the whole message, the page visit included (it used to add two browser minutes, 140, on top of the reply). Design reviews
# and screenshots keep their own prices. chat_quote quotes this number up front and the turn budget holds the charge to it.
PAGE_READ_MAX_CREDITS = 25.0

def page_read_cap():
    try:
        from . import price_book
        return float(price_book.view().get("page_read_max_credits") or PAGE_READ_MAX_CREDITS)
    except Exception: return PAGE_READ_MAX_CREDITS

def mark_plain_read():
    box = _ONE.get()
    if box is None: return False
    with _ONE_LOCK: box["plain_read"] = 3   # at most 3 page visits ride on the flat price in one turn
    return True

def plain_read_take():
    """True (and uses one of the turn's flat-price visits) when the open chat turn was quoted as a plain page read: the page visit is not
    metered by the minute."""
    box = _ONE.get()
    if box is None: return False
    with _ONE_LOCK:
        n = int(box.get("plain_read") or 0)
        if n <= 0: return False
        box["plain_read"] = n - 1
    return True

def mark_web_turn():
    """Called by grok_web.ask after a live-web answer inside a chat turn: this turn's cap becomes web_cap(). Nothing happens outside a
    chat turn (deep research and other priced actions have their own price)."""
    box = _ONE.get()
    if box is None or _ACTION.get() is not None: return False
    with _ONE_LOCK: box["web"] = True
    return True

def _settle_one(box, what):
    with _ONE_LOCK:
        if box.get("closed"): return box.get("credits") or 0
        box["closed"] = True
        void = box.get("void")
    if void:   # P9 #3: the answer was a built-in fallback (fallback.void_charge): nothing is debited
        if box.get("void_reason"):   # G18: the history says it ran and cost nothing, and why
            from . import credits
            credits.no_charge(box["void_reason"])
        return 0
    tok = int(box.get("tokens") or 0)
    if tok <= 0: return 0
    from . import credits
    cap = box.get("cap") or answer_cap()
    rule = _BOX_CAP.get(box.get("what") or what)
    if box.get("web") and what == "AI chat": cap = web_cap()   # live-web turn: its own cap (the quote and turn budget still bound it)
    elif rule: cap = min(cap, globals()[rule]())   # fix-all P0-9: the cap Billing publishes ("up to N") is the cap enforced here
    if box.get("budget") is not None:   # P0-02 / AG-33: renders and browser minutes this turn started come out of the same quote
        left = float(box["budget"]) - float(box.get("side") or 0) - float(box.get("extra_spent") or 0)
        if left <= 0: return 0
        cap = min(cap, left) if cap and cap > 0 else left
    full = credits.cost("tokens", tok); qty = tok; note = ""
    if full > cap > 0:
        qty = max(1, int(tok * cap / full))
        # fix-all P0-9: the over-cap diagnostics go to the owner's audit record only, never into the member's ledger row
        try:
            if not box.get("over_cap_logged") and round(full - cap, 2) > 0:
                box["over_cap_logged"] = True
                db.audit("system", "answer_over_cap", str(box.get("ref") or ""),
                      f"over_cap: {what} run={box.get('ref') or '-'} tokens={tok} calls={box.get('calls')} full={round(full, 2)} cap={cap} absorbed={round(full - cap, 2):g}")
        except Exception: _sw.note("usage._settle_one")
    if box.get("cut_short"):   # retest 29b01706 (A15): output cut short -> half price, said on the ledger row
        qty = max(1, qty // 2); miss = [str(m) for m in (box.get("missing") or [])][:8]   # fix-all P0-4: name the same parts as the notice
        note = f" (cut short: {', '.join(miss)} missing, half price)" if miss else " (cut short: half price)"
    kl = box.get("kind_label")
    if box.get("label"): return credits.debit("tokens", qty, (f"{kl} ({box['label']})" if kl else box["label"]) + note)
    plain = plain_what(what)   # fix-all P0-9: "Work review", never "agent reviewer run 5"
    return credits.debit("tokens", qty, (f"{kl} ({plain})" if kl else plain) + note)

def review_cap():
    """The most one work review (ad, funnel page, VSL, Loom) can cost: the price book's published work_review figure."""
    try:
        from . import price_book
        return float(price_book.estimate("work_review")["credits"])
    except Exception: _sw.note("usage.review_cap"); return 20.0

# fix-all P0-9: ONE table for how each metered action is really charged. _settle_one caps a box by its "what" from here and Billing
# shows the same cap as "up to N", so the published price can never be lower than a charge.
_BOX_CAP = {"AI chat": "chat_cap", "coach": "answer_cap", "agent reviewer": "review_cap"}   # names, so a patched/updated cap is read live
METERED = {"chat_quick": "AI chat", "vsl_script": "AI chat", "coach_answer": "coach", "ad_review": "agent reviewer", "funnel_review": "agent reviewer"}
_PLAIN = {"AI chat": "Chat answer", "coach": "Coach answer", "agent reviewer": "Work review", "agent fulfilment": "Client fulfilment",
          "agent sales": "Lead qualifying", "agent onboarding": "Onboarding", "agent accountability": "Check-in review",
          "agent ads_ops": "Ads check", "agent webinar_ops": "Webinar follow-up", "agent critique": "Draft check"}

def plain_what(what):
    """A member-readable name for a one_charge() box ("agent reviewer" -> "Work review"); unknown agents read "Agent work"."""
    w = str(what or "").strip()
    if w in _PLAIN: return _PLAIN[w]
    if w.lower().startswith("agent "): return "Agent work"
    return w or "AI work"

def charge_rule(action, book=None):
    """How one priced action is charged, in the form Billing shows: {"action", "mode": fixed|up_to|free, "credits", "unit"}.
    Fixed actions take their price-book price (record_action / billed); metered ones are settled by _settle_one under the cap above."""
    import math
    from . import price_book
    b = book or price_book.current()
    a = (b.get("actions") or {}).get(action) or {}
    unit = a.get("unit") or ""
    if action in (b.get("free_actions") or []): return {"action": action, "mode": "free", "credits": 0, "unit": unit}
    if action in METERED: return {"action": action, "mode": "up_to", "credits": int(math.ceil(globals()[_BOX_CAP[METERED[action]]]() - 1e-9)), "unit": unit}
    return {"action": action, "mode": "fixed", "credits": a.get("credits"), "unit": unit}

def charge_rules(book=None):
    return {k: charge_rule(k, book) for k in ACTIONS}

def settle_now(box):
    """F-141: write the turn's one ledger row now (before the reply is marked done, so the reply can show 'Used N credits'). Later
    token use in the same context is charged as its own labelled row. Returns the credits taken."""
    if not box: return 0
    try: box["credits"] = _settle_one(box, box.get("what") or "") or 0
    except Exception: _sw.note("usage.settle_now")
    return box.get("credits") or 0

import contextlib as _cl0
@_cl0.contextmanager
def one_charge(what="coach", label=None, cap=None):
    """with usage.one_charge("coach") as box: ...  -> box["credits"] holds what was taken (one ledger row) after the block. Nested
    inside another one_charge or a priced action it does nothing (the outer one charges). label: the ledger row's whole detail;
    cap: the most this one row may take (default the coach answer cap)."""
    if _ONE.get() is not None or _ACTION.get() is not None:
        yield None; return
    box = {"tokens": 0, "calls": 0, "ref": None, "credits": 0, "what": what, "label": label, "cap": cap, "closed": False}
    tok = _ONE.set(box); ok = False
    try:
        yield box; ok = True
    finally:
        _ONE.reset(tok)
        if ok and not box.get("closed"):
            try: box["credits"] = _settle_one(box, what) or 0
            except Exception: _sw.note("usage.one_charge")
        else: box["closed"] = True   # a run that raised charges nothing; later use is its own row

import contextlib as _cl

def action_active(): return _ACTION.get() is not None
def current_action(): return _ACTION.get()

@_cl.contextmanager
def action(name, job_id=None):
    """with usage.action("coach_answer"): ... -> metered kinds inside are cost-only (no second charge)."""
    if name not in ACTIONS: raise KeyError(f"unknown action {name}")
    tok = _ACTION.set({"action": name, "job_id": job_id})
    try: yield
    finally: _ACTION.reset(tok)

def record_action(action, qty=1, detail="", hold_id=None, provider_cost_usd=None):
    """Charge a priced action. With hold_id the hold is settled at the actual qty (credits.settle); otherwise the credits are taken
    atomically now (refused with OutOfCredits when short). The event is counted as kind 'action:<name>'."""
    if action not in ACTIONS: raise KeyError(f"unknown action {action}")
    from . import credits
    if hold_id: credits.settle(hold_id, qty, provider_cost_usd=provider_cost_usd)
    else: credits.charge_action(action, qty, detail, provider_cost_usd=provider_cost_usd)
    try:
        _init()
        db.x("INSERT INTO usage_events(ts,day,username,kind,qty,detail) VALUES(?,?,?,?,?,?)",
             (time.time(), _day(), user(), "action:" + action, qty, str(detail or "")[:200]))
    except Exception: _sw.note("usage.record_action")

HOLD_AT = 100   # actions priced at 100 credits or more are held up front (worst case) and settled; cheaper ones are charged on success


@_cl.contextmanager
def billed(name, qty=1, job_id=None, detail=""):
    """Run one priced action: with usage.billed("funnel_build"): ... The LLM tokens inside are metered for cost only (not charged
    again). Big actions (>= HOLD_AT credits) hold the worst case first and settle on success; small ones are checked first and
    charged on success. Any exception releases the hold / charges nothing. Nested inside another action: metered only."""
    if name not in ACTIONS: raise KeyError(f"unknown action {name}")
    if action_active():
        yield None; return
    from . import credits
    need = credits.cost(name, qty) if credits._charged() and credits._v2() else 0
    hid = credits.reserve_action(name, qty, job_id=job_id, detail=detail) if need >= HOLD_AT else None
    if need and not hid:
        credits.check(name, qty)
        # sweep t981u: a small action used to run the AI work and only then fail to charge when the balance was short (the result was
        # thrown away and every retry repeated it). Refuse before the work instead.
        try: avail = _available((credits.balance() or {}).get("available"))
        except Exception: avail = None
        if avail is not None and avail < need: raise OutOfCredits(name, round(avail, 2), need)
    act = {"action": name, "job_id": job_id}
    tok = _ACTION.set(act)
    try:
        yield hid
    except BaseException:
        _ACTION.reset(tok); tok = None
        if hid: credits.release(hid, "failed")
        raise
    finally:
        if tok is not None: _ACTION.reset(tok)
    if act.get("void"):   # P9 #36: the build came from the built-in template (fallback.void_charge): nothing is charged
        if hid: credits.release(hid, "built-in fallback, no AI used")
        return
    if need: record_action(name, qty, detail, hold_id=hid)


@_cl.contextmanager
def hold(kind, qty=1, detail=""):
    """Prepaid action with an uncertain outcome (e.g. an approved send): daily limit check, credits reserved atomically, the event
    is counted and the credits spent only if the block succeeds; on any exception the credits go back."""
    _check_limit(kind, qty)
    from . import credits
    with credits.hold(kind, qty, detail):
        yield
    record(kind, qty, detail, charge=False)

def record_llm(u):
    try:
        tok = int((u or {}).get("total_tokens") or ((u or {}).get("prompt_tokens") or 0) + ((u or {}).get("completion_tokens") or 0))
        record("llm_call", 1)
        if tok: record("tokens", tok)
        if tok:
            from . import global_cap; global_cap.add(tok)   # launch48: platform-wide daily member AI ceiling
    except Exception: _sw.note("usage.record_llm")

# ---------------- views
def summary(days=7):
    _init(); since = _day(time.time() - 86400 * (max(1, min(int(days), 90)) - 1))
    rows = db.q("SELECT day, username, kind, SUM(qty) n, COUNT(*) events FROM usage_events WHERE day>=? GROUP BY day, username, kind ORDER BY day DESC", (since,))
    tot, by_user, by_day = {}, {}, {}
    for r in rows:
        n = int(r["n"] or 0); tot[r["kind"]] = tot.get(r["kind"], 0) + n
        by_user.setdefault(r["username"], {}); by_user[r["username"]][r["kind"]] = by_user[r["username"]].get(r["kind"], 0) + n
        by_day.setdefault(r["day"], {}); by_day[r["day"]][r["kind"]] = by_day[r["day"]].get(r["kind"], 0) + n
    lim = limits(); today = {k: used_today(k) for k in KINDS}
    return {"since": since, "days": days, "clock": "UTC", "totals": tot, "by_user": by_user, "by_day": by_day, "today": today,
            "limits": lim, "remaining_today": {k: max(0, v - today.get(k, 0)) for k, v in lim.items()},
            "labels": LABEL, "workspace": _tenant()[0]}
