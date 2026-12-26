"""A1/A2: what every reply guard did, where the platform owner can see it.

run_guard()  the one way a guard runs on a reply: a crash is logged with its traceback, recorded as "error" and fails safe.
crashed()    the same record for a guard that isn't a plain text -> text step (call it inside the except block).
record()     one row in guard_events (platform database) and one JSON line on stdout.
counts()     guard / action counts for the owner page. Counts only.

A row holds ids, a guard name and a short reason code. Never reply text, a member's words, a figure or a name. Nothing here may break a turn."""
import contextlib
import contextvars
import json
import logging
import re
import sys
import threading
import time
import traceback

ACTIONS = ("pass", "rewritten", "blocked", "error")
TURN = "reply"            # one row a finished turn: what the rates are out of
KEEP_DAYS, KEEP_ROWS = 30, 200_000
_BUF = contextvars.ContextVar("guard_events_turn", default=None)
_ready, _L = set(), threading.Lock()
_writes = 0
_SHA = {}
SCHEMA = ("CREATE TABLE IF NOT EXISTS guard_events(id INTEGER PRIMARY KEY, ts REAL, tenant_id TEXT, thread_id INTEGER, message_id INTEGER, "
          "guard TEXT, action TEXT, reason_code TEXT, error_type TEXT, build_sha TEXT)",
          "CREATE INDEX IF NOT EXISTS guard_events_ts ON guard_events(ts)")


class _Stdout(logging.StreamHandler):
    """Writes to whatever stdout is now. The web server's own handler writes to stderr, and its config never touches this logger."""
    def __init__(self): logging.Handler.__init__(self)
    @property
    def stream(self): return sys.stdout


LOG = logging.getLogger("mbang.guards")
LOG.setLevel(logging.INFO)
LOG.propagate = False
if not LOG.handlers:
    _h = _Stdout(); _h.setFormatter(logging.Formatter("%(message)s")); LOG.addHandler(_h)


def line(event, data):
    """One single-line JSON record on stdout. Callers pass ids, counts and codes only."""
    try: LOG.info(json.dumps({"event": event, **data}, separators=(",", ":"), default=str))
    except Exception: pass


def _code(v, n=48):
    return re.sub(r"[^a-z0-9_.:-]+", "_", str(v or "").lower())[:n].strip("_")


def build_sha():
    if "v" not in _SHA:
        try:
            from . import readiness
            _SHA["v"] = str(readiness.candidate().get("sha") or "")[:12]
        except Exception: _SHA["v"] = ""
    return _SHA["v"]


def _tenant():
    try:
        from . import db, tenancy
        t = (tenancy.current() or {}).get("id")
        return str(t) if t else "demo" if db.is_demo_db() else "owner"
    except Exception: return "unknown"


@contextlib.contextmanager
def turn(thread_id=None, message_id=None):
    """Everything recorded inside is written once: at flush(), or when the turn ends."""
    box = {"thread": thread_id, "message": message_id, "tenant": _tenant(), "rows": [], "seen": set()}
    tok = _BUF.set(box)
    try: yield box
    finally:
        _BUF.reset(tok)
        rows, box["rows"] = box["rows"][box.get("written", 0):], None
        _write(rows)


def summarise(proof=None):
    """Record the outcome in the same batch as the checks that determined it."""
    box = _BUF.get()
    if not box or box.get("summarised") or not isinstance(box.get("rows"), list):
        return
    if proof is not None and proof.gate != "pass":
        record("grounding", proof.gate, proof.reason)
    actions = {row[5] for row in box["rows"]}
    record(TURN, next((a for a in ("error", "blocked", "rewritten") if a in actions), "pass"))
    box["summarised"] = True


def flush(*, final=False, proof=None):
    """Write what this turn recorded so far. Called just before the reply is marked finished, so whoever sees it finished can read its rows.
    The rows stay in the turn's list; the end of the turn writes only what came after."""
    try:
        box = _BUF.get() or {}; rows = box.get("rows")
        if not isinstance(rows, list): return
        if final: summarise(proof)
        new, box["written"] = rows[box.get("written", 0):], len(rows)
        _write(new)
    except Exception: pass


def record(guard, action, reason="", error_type=""):
    try:
        if action not in ACTIONS: action = "error"
        box = _BUF.get() or {}
        guard, reason = _code(guard) or "other", _code(reason)
        error_type = re.sub(r"\W", "", str(error_type or ""))[:48]
        key = (guard, action, reason, error_type)
        seen = box.get("seen")
        if seen is not None:   # a streamed reply runs the same guard many times: one row a turn says it happened
            if key in seen: return
            seen.add(key)
        row = (time.time(), box.get("tenant") or _tenant(), box.get("thread"), box.get("message"), *key, build_sha())
        if action != "pass":
            line("guard", dict(zip(("tenant_id", "thread_id", "message_id", "guard", "action", "reason_code", "error_type", "build_sha"), row[1:])))
        if isinstance(box.get("rows"), list): box["rows"].append(row)
        else: _write([row])
    except Exception: pass


def _init():
    """Caller has bound the platform database."""
    from . import db
    if db.prepared(_ready, "guard_events"): return
    for s in SCHEMA: db.x(s)
    _ready.add(str(db.path()))


def _write(rows):
    global _writes
    if not rows: return
    try:
        from . import db
        with db.use(db.DB):
            _init()
            with db._lock, contextlib.closing(db.conn()) as c, c:
                c.executemany("INSERT INTO guard_events(ts,tenant_id,thread_id,message_id,guard,action,reason_code,error_type,build_sha) VALUES(?,?,?,?,?,?,?,?,?)", rows)
            with _L:
                _writes += 1; prune = _writes % 200 == 1
            if prune: trim()
    except Exception as e: line("guard_events_unwritten", {"error_type": type(e).__name__, "rows": len(rows)})


def trim(now=None):
    """Retention: 30 days, and never more than KEEP_ROWS."""
    from . import db
    with db.use(db.DB):
        _init()
        db.x("DELETE FROM guard_events WHERE ts<?", ((now or time.time()) - KEEP_DAYS * 86400,))
        db.x("DELETE FROM guard_events WHERE id <= (SELECT MAX(id) FROM guard_events) - ?", (KEEP_ROWS,))


def crashed(guard, exc=None):
    """Call inside an except block. The traceback goes to stderr, the row says which guard and what type of error (never its message)."""
    try:
        e = exc or sys.exc_info()[1]
        traceback.print_exception(e) if e is not None else None
        record(guard, "error", "crashed", type(e).__name__ if e is not None else "")
    except Exception: pass


def run_guard(name, fn, text, *, safe=None, reason="changed", blocked=None):
    """fn(text) -> text. A crash never passes silently: it is recorded, and `safe(text)` (or the text itself, for a guard that only
    tidies wording) is what goes on. `blocked(before, after)` says when a change was a refusal and not a rewrite."""
    try:
        out = fn(text)
        if not isinstance(out, str): raise TypeError("a guard returned no text")
    except Exception as e:
        crashed(name, e)
        if safe is None: return text
        try: return safe(text)
        except Exception as e2:
            crashed(name + ".safe", e2); return UNCHECKED
    if out != text: record(name, "blocked" if blocked and blocked(text, out) else "rewritten", reason)
    return out


# ---- what is said when a claim or number check could not run
UNCHECKED = "I couldn't check this reply, so I've left it out. Please ask me again."
_PART = re.compile(r"(?<=[.!?])\s+(?=[\"'*_(]*[A-Z0-9])|(?<=\n)")
_DONE = re.compile(r"\b(?:I|we)(?:['’]ve| have|['’]m| am)?\s+(?:(?:just|now|already|successfully|also)\s+)*(?:\w+ed|sent|built|made|put|set|sen[dt]|written|wrote|ran|run|found|got)\b|"
                   r"\b(?:has|have|is|are|was|were)\s+(?:(?:now|been|just|already|successfully)\s+)*(?:sent|published|posted|launched|live|paused|scheduled|booked|created|added|updated|saved|deleted|removed|changed|built|queued|done|ready)\b", re.I)
_FIGURE = re.compile(r"\d")
_YOURS = re.compile(r"\b(?:you|your|you['’]ve|we|our|the (?:account|campaign|crm|client))\b", re.I)


def _without(text, bad, note):
    out, cut = "", 0
    for p in _PART.split(text or ""):
        if p.strip() and bad(p):
            cut += 1
            if p.endswith("\n") and out and not out.endswith("\n"): out += "\n"
            continue
        out += p if not out or out.endswith("\n") else " " + p
    if not cut: return text
    out = re.sub(r"\n{3,}", "\n\n", out).strip()
    return f"{out}\n\n{note}" if len(re.findall(r"\w+", out)) >= 4 else UNCHECKED


def safe_actions(text):
    """The action check crashed: nothing in the reply may say something was done."""
    return _without(text, _DONE.search, "I couldn't confirm what was completed, so I've left that out. Check the workspace, or ask me again.")


def safe_numbers(text):
    """The figure check crashed: no figure about the member's own business stays."""
    return _without(text, lambda p: _FIGURE.search(p) and _YOURS.search(p), "I couldn't check some of the figures in this reply, so I've left them out. Please ask me again.")


# ---- the owner's counts
def counts(now=None, hours=24, tenants=None):
    """{"turns": n, "rows": [{guard, <action>: n, error_rate_pct}]}. tenants=None counts every workspace, else only the ids given."""
    from . import db
    now = now or time.time()
    with db.use(db.DB):
        _init()
        rows = db.q("SELECT tenant_id, guard, action, COUNT(*) n FROM guard_events WHERE ts>=? GROUP BY tenant_id, guard, action", (now - hours * 3600,))
    if tenants is not None: rows = [r for r in rows if r["tenant_id"] in tenants]
    turns = sum(r["n"] for r in rows if r["guard"] == TURN)
    by = {}
    for r in rows:
        if r["guard"] == TURN: continue
        g = by.setdefault(r["guard"], {"guard": r["guard"], **{a: 0 for a in ACTIONS}})
        g[r["action"] if r["action"] in ACTIONS else "error"] += r["n"]
    for g in by.values():   # a guard leaves a row only when it did something, so what it's out of is the number of finished replies
        g["error_rate_pct"] = round(100.0 * g["error"] / max(turns, sum(g[a] for a in ACTIONS)), 1)
    return {"hours": hours, "turns": turns, "rows": sorted(by.values(), key=lambda g: (-g["error"], -g["blocked"], -g["rewritten"], g["guard"]))}
