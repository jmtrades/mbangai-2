"""Platform-wide daily AI cap (launch48, for the 700-member waitlist). Every member workspace's model tokens are also added to one
shared per-day counter (DATA_DIR/global_usage.db, UTC days, shared by every worker process). Once today's member total reaches
OPERATOR_GLOBAL_DAILY_TOKENS, new member AI calls get the friendly "busy" answer (llm.LLMError -> each caller's labelled fallback)
until midnight UTC, so a burst of members can never run the AI bill past the owner's daily ceiling. The owner workspace is exempt
and never counted. 0 / unset = 60M tokens (about $75-$90 a day at the current text-model list price); "off" disables the cap.
Per-member limits (usage.DEFAULT_CLIENT_LIMITS, the credits wallet) still apply first; this is the backstop over all of them."""
import os, sqlite3, threading, time
from . import config

DEFAULT_TOKENS = 60_000_000
MSG = "AI busy: today's AI capacity for all members is used up. It resets at midnight UTC; your work so far is saved."
_L = threading.Lock(); _cache = {"t": 0.0, "day": "", "n": 0}; CACHE_S = 3.0

def limit():
    v = os.environ.get("OPERATOR_GLOBAL_DAILY_TOKENS", "").strip().lower()
    if v in ("off", "none", "-1"): return 0
    try: return int(float(v)) if v and float(v) > 0 else DEFAULT_TOKENS
    except ValueError: return DEFAULT_TOKENS

def _day(ts=None): return time.strftime("%Y-%m-%d", time.gmtime(ts or time.time()))
def _conn():
    c = sqlite3.connect(str(config.DATA_DIR / "global_usage.db"), timeout=10)
    c.execute("CREATE TABLE IF NOT EXISTS day_tokens(day TEXT PRIMARY KEY, tokens INTEGER NOT NULL DEFAULT 0, calls INTEGER NOT NULL DEFAULT 0)")
    return c

def _member():
    try:
        from . import tenancy
        t = tenancy.current(); return bool(t and t.get("kind") == "client")
    except Exception: return False

def add(tokens, calls=1):
    """Count a member's model call (never raises: metering never breaks the action)."""
    if not _member() or tokens <= 0: return
    try:
        with _L:
            c = _conn(); d = _day()
            c.execute("INSERT INTO day_tokens(day,tokens,calls) VALUES(?,?,?) ON CONFLICT(day) DO UPDATE SET tokens=tokens+excluded.tokens, calls=calls+excluded.calls",
                      (d, int(tokens), int(calls)))
            c.commit(); c.close()
            if _cache["day"] == d: _cache["n"] += int(tokens)
    except Exception: pass

def used_today():
    now = time.time(); d = _day(now)
    if _cache["day"] == d and now - _cache["t"] < CACHE_S: return _cache["n"]
    try:
        c = _conn(); r = c.execute("SELECT tokens FROM day_tokens WHERE day=?", (d,)).fetchone(); c.close()
        n = int(r[0]) if r else 0
    except Exception: n = 0
    _cache.update(t=now, day=d, n=n); return n

def over():
    """True when a MEMBER call should be refused (owner calls are never refused here)."""
    lim = limit()
    return bool(lim) and _member() and used_today() >= lim

def status():
    lim = limit(); u = used_today()
    return {"day_utc": _day(), "member_tokens_today": u, "limit": lim, "on": bool(lim), "left": max(0, lim - u) if lim else None}
