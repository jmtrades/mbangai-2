"""Studio Video Ads for paid members: 3 included each billing month, then purchased extras.

The render runs on the platform's managed studio key. Member-facing copy never names the renderer.
The ledger lives in the main database (one row per workspace), separate from chat credits."""
import re
from contextlib import closing, contextmanager
import sqlite3
import time
import threading

from . import db

INCLUDED = 3
EMAIL_RX = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")
_LOCK = threading.Lock()


def _ensure():
    db.x("""CREATE TABLE IF NOT EXISTS studio_video_ledger(
            tenant TEXT PRIMARY KEY, period TEXT, included_used INTEGER DEFAULT 0,
            purchased INTEGER DEFAULT 0, updated REAL)""")
    db.x("""CREATE TABLE IF NOT EXISTS studio_video_grants(
            ref TEXT PRIMARY KEY, tenant TEXT, n INTEGER, created REAL)""")
    db.x("""CREATE TABLE IF NOT EXISTS studio_video_returns(
            tenant TEXT NOT NULL, job TEXT NOT NULL, created REAL, PRIMARY KEY(tenant,job))""")
    db.x("""CREATE TABLE IF NOT EXISTS checkout_notify(
            id INTEGER PRIMARY KEY AUTOINCREMENT, email TEXT, created REAL, ip TEXT)""")


def period(now=None):
    return time.strftime("%Y-%m", time.gmtime(now or time.time()))


def is_paid(tid):
    """True when this workspace is on a paid plan. Free workspaces get no included Studio Video Ads."""
    if not tid:
        return False
    try:
        from . import tenancy, credits
        t = tenancy.get(tid)
        if not t or t.get("kind") != "client":
            return False
        with tenancy.use(t):
            plan = str((credits._wallet() or {}).get("plan") or "free")
        return plan not in ("", "free")
    except Exception:
        return False


@contextmanager
def _wallet(tid):
    """Serialize rollover, draw, and purchase writes even across processes."""
    with _LOCK, db.use(db.DB):
        _ensure()
        with closing(db.conn()) as c, c:
            c.execute("BEGIN IMMEDIATE")
            per, now = period(), time.time()
            c.execute("""INSERT INTO studio_video_ledger(tenant,period,included_used,purchased,updated)
                         VALUES(?,?,0,0,?) ON CONFLICT(tenant) DO UPDATE SET
                         period=excluded.period,included_used=0,updated=excluded.updated
                         WHERE studio_video_ledger.period IS NOT excluded.period""", (tid, per, now))
            yield c, c.execute("SELECT * FROM studio_video_ledger WHERE tenant=?", (tid,)).fetchone()


def _row(tid):
    """A balance display must never reserve a writer or roll a ledger forward."""
    with db.use(db.DB):
        try:
            return db.q("SELECT period, included_used, purchased FROM studio_video_ledger WHERE tenant=?",
                        (tid,), one=True) or {}
        except sqlite3.OperationalError as exc:
            # The first actual grant or draw creates the ledger.
            if str(exc) != "no such table: studio_video_ledger":
                raise
            return {}


def balance(tid):
    return _summary(tid, is_paid(tid) if tid else False)


def _summary(tid, paid):
    r = _row(tid) if tid else {}
    per = period()
    used = int(r.get("included_used") or 0) if r.get("period") == per else 0
    pur = int(r.get("purchased") or 0)
    allow = INCLUDED if paid else 0
    rem = max(0, allow - used) if allow else 0
    return {"included_allowance": allow, "included_used": used if allow else 0, "included_remaining": rem,
            "purchased": pur, "purchased_video_credits": pur, "period": per, "total": rem + pur}


def can_render(tid):
    b = balance(tid)
    return b["included_remaining"] + b["purchased"] > 0


def consume(tid, n=1):
    """Use included Video Ads first, then purchased credits. None when the balance cannot cover n."""
    try:
        n = int(n)
    except (TypeError, ValueError):
        return None
    if not tid or n < 1:
        return None
    paid = is_paid(tid)
    with _wallet(tid) as (c, r):
        left = max(0, INCLUDED - int(r["included_used"])) if paid else 0
        take_included = min(n, left)
        take_purchased = n - take_included
        if take_purchased > int(r["purchased"]):
            return None
        c.execute("""UPDATE studio_video_ledger SET included_used=included_used+?,
                   purchased=purchased-?, updated=? WHERE tenant=?""",
                  (take_included, take_purchased, time.time(), tid))
        if n > 1:
            return f"mixed:{take_included}:{take_purchased}"
        return "included" if take_included else "purchased"


def refund(tid, kind, *, ref=None, draw_period=None):
    """Give a draw back when the studio render did not deliver a file."""
    if not tid or not kind:
        return False
    included_n, purchased_n = 0, 0
    if kind == "included":
        included_n = 1
    elif kind == "purchased":
        purchased_n = 1
    elif str(kind).startswith("mixed:"):
        try:
            _, a, b = str(kind).split(":")
            included_n, purchased_n = int(a), int(b)
        except ValueError:
            return False
    else:
        return False
    if not (0 <= included_n <= INCLUDED and 0 <= purchased_n <= 100 and included_n + purchased_n):
        return False
    with _wallet(tid) as (c, r):
        if ref and not c.execute("INSERT OR IGNORE INTO studio_video_returns VALUES (?,?,?)",
                                 (tid, ref, time.time())).rowcount:
            return False
        if draw_period and r["period"] != draw_period:
            included_n = 0
        c.execute("""UPDATE studio_video_ledger SET included_used=max(0,included_used-?),
                  purchased=purchased+?, updated=? WHERE tenant=?""",
                  (included_n, purchased_n, time.time(), tid))
    return True


def grant(tid, n, ref):
    """Add purchased Studio Video Ads. The same ref is applied once."""
    try:
        n = int(n)
    except (TypeError, ValueError):
        return False
    if not tid or n < 1 or n > 100 or not ref:
        return False
    with _wallet(tid) as (c, _):
        if not c.execute("INSERT OR IGNORE INTO studio_video_grants(ref,tenant,n,created) VALUES(?,?,?,?)",
                         (str(ref)[:140], tid, n, time.time())).rowcount:
            return False
        c.execute("UPDATE studio_video_ledger SET purchased=purchased+?, updated=? WHERE tenant=?",
                  (n, time.time(), tid))
    return True


def public_view(tid, buy_url=None, *, plan=None):
    """Reuse the signed-in wallet snapshot for display only. Draws always check the live plan."""
    from . import tenancy
    current = tenancy.current() or {}
    if plan is not None and current.get("kind") == "client" and current.get("id") == tid and tid:
        b = _summary(tid, bool(plan) and plan != "free")
    else:
        b = balance(tid)
    left, allow, extra = b["included_remaining"], b["included_allowance"], b["purchased"]
    line = f"{left} of {allow} Video Ads left this month" if allow else "No Video Ads included in this plan"
    if extra:
        line += f" · {extra} extra Video Ad credit" + ("" if extra == 1 else "s")
    return {**b, "line": line, "buy_url": buy_url, "label": "Video Ads"}


def notify_save(email, ip=""):
    email = (email or "").strip().lower()
    if not EMAIL_RX.match(email) or len(email) > 200:
        return False
    with db.use(db.DB):
        _ensure()
        db.x("INSERT INTO checkout_notify(email,created,ip) VALUES(?,?,?)", (email, time.time(), str(ip or "")[:80]))
    return True
