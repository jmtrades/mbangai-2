"""Studio Video Ads for paid members: 3 included each billing month, then purchased extras.

The render runs on the platform's managed studio key. Member-facing copy never names the renderer.
The ledger lives in the main database (one row per workspace), separate from chat credits."""
import re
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


def _row(tid):
    """Caller holds the main database. Resets the included counter when the UTC month changes."""
    _ensure()
    per = period()
    r = db.q("SELECT * FROM studio_video_ledger WHERE tenant=?", (tid,), one=True)
    if not r:
        db.x("INSERT INTO studio_video_ledger(tenant,period,included_used,purchased,updated) VALUES(?,?,0,0,?)",
             (tid, per, time.time()))
        r = db.q("SELECT * FROM studio_video_ledger WHERE tenant=?", (tid,), one=True)
    elif (r["period"] or "") != per:
        db.x("UPDATE studio_video_ledger SET period=?, included_used=0, updated=? WHERE tenant=?",
             (per, time.time(), tid))
        r = db.q("SELECT * FROM studio_video_ledger WHERE tenant=?", (tid,), one=True)
    return r


def balance(tid):
    empty = {"included_allowance": 0, "included_used": 0, "included_remaining": 0, "purchased": 0,
             "purchased_video_credits": 0, "period": period(), "total": 0}
    if not tid:
        return empty
    paid = is_paid(tid)
    with _LOCK:
        with db.use(db.DB):
            r = _row(tid)
            used = int(r["included_used"] or 0)
            pur = int(r["purchased"] or 0)
            per = r["period"] or period()
    allow = INCLUDED if paid else 0
    rem = max(0, allow - used) if allow else 0
    return {"included_allowance": allow, "included_used": used if allow else 0, "included_remaining": rem,
            "purchased": pur, "purchased_video_credits": pur, "period": per, "total": rem + pur}


def can_render(tid):
    b = balance(tid)
    return b["included_remaining"] + b["purchased"] > 0


def consume(tid):
    """Use 1 included Studio Video Ad first, then 1 purchased. None when both are empty."""
    if not tid:
        return None
    paid = is_paid(tid)
    with _LOCK:
        with db.use(db.DB):
            _row(tid)
            allow = INCLUDED if paid else 0
            now = time.time()
            # One conditional update: two requests cannot both spend the last included ad or the last purchased credit.
            if allow and db.xn("UPDATE studio_video_ledger SET included_used=included_used+1, updated=? WHERE tenant=? AND included_used<?",
                               (now, tid, allow)):
                return "included"
            if db.xn("UPDATE studio_video_ledger SET purchased=purchased-1, updated=? WHERE tenant=? AND purchased>0",
                     (now, tid)):
                return "purchased"
    return None


def refund(tid, kind):
    """Give a draw back when the studio render did not deliver a file."""
    if not tid or kind not in ("included", "purchased"):
        return False
    with _LOCK:
        with db.use(db.DB):
            _row(tid)
            now = time.time()
            if kind == "included":
                db.xn("UPDATE studio_video_ledger SET included_used=CASE WHEN included_used>0 THEN included_used-1 ELSE 0 END, updated=? WHERE tenant=?",
                      (now, tid))
            else:
                db.xn("UPDATE studio_video_ledger SET purchased=purchased+1, updated=? WHERE tenant=?",
                      (now, tid))
    return True


def grant(tid, n, ref):
    """Add purchased Studio Video Ads. The same ref is applied once."""
    try:
        n = int(n)
    except (TypeError, ValueError):
        return False
    if not tid or n < 1 or n > 100 or not ref:
        return False
    with _LOCK:
        with db.use(db.DB):
            _ensure()
            if not db.xn("INSERT OR IGNORE INTO studio_video_grants(ref,tenant,n,created) VALUES(?,?,?,?)",
                         (str(ref)[:140], tid, n, time.time())):
                return False
            _row(tid)
            db.x("UPDATE studio_video_ledger SET purchased=purchased+?, updated=? WHERE tenant=?",
                 (n, time.time(), tid))
    return True


def public_view(tid, buy_url=None):
    b = balance(tid)
    left, allow, extra = b["included_remaining"], b["included_allowance"] or INCLUDED, b["purchased"]
    line = f"{left} of {allow} Studio Video Ads left this month"
    if extra:
        line += f" · {extra} extra Studio Video Ad" + ("" if extra == 1 else "s")
    return {**b, "line": line, "buy_url": buy_url, "label": "Studio Video Ads"}


def notify_save(email, ip=""):
    email = (email or "").strip().lower()
    if not EMAIL_RX.match(email) or len(email) > 200:
        return False
    with db.use(db.DB):
        _ensure()
        db.x("INSERT INTO checkout_notify(email,created,ip) VALUES(?,?,?)", (email, time.time(), str(ip or "")[:80]))
    return True
