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


def consume(tid, n=1):
    """Use included Video Ads first, then purchased credits. None when the balance cannot cover n."""
    try:
        n = int(n)
    except (TypeError, ValueError):
        return None
    if not tid or n < 1:
        return None
    paid = is_paid(tid)
    with _LOCK:
        with db.use(db.DB):
            r = _row(tid)
            allow = INCLUDED if paid else 0
            used = int(r["included_used"] or 0)
            pur = int(r["purchased"] or 0)
            included_left = max(0, allow - used) if allow else 0
            if included_left + pur < n:
                return None
            take_included = min(n, included_left)
            take_purchased = n - take_included
            now = time.time()
            if take_included and not db.xn(
                "UPDATE studio_video_ledger SET included_used=included_used+?, updated=? WHERE tenant=? AND included_used+?<=?",
                (take_included, now, tid, take_included, allow),
            ):
                return None
            if take_purchased and not db.xn(
                "UPDATE studio_video_ledger SET purchased=purchased-?, updated=? WHERE tenant=? AND purchased>=?",
                (take_purchased, now, tid, take_purchased),
            ):
                if take_included:
                    db.xn("UPDATE studio_video_ledger SET included_used=CASE WHEN included_used>=? THEN included_used-? ELSE 0 END, updated=? WHERE tenant=?",
                          (take_included, take_included, now, tid))
                return None
            if take_included and take_purchased:
                return f"mixed:{take_included}:{take_purchased}"
            return "included" if take_included else "purchased"


def refund(tid, kind):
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
    with _LOCK:
        with db.use(db.DB):
            _row(tid)
            now = time.time()
            if included_n:
                db.xn("UPDATE studio_video_ledger SET included_used=CASE WHEN included_used>=? THEN included_used-? ELSE 0 END, updated=? WHERE tenant=?",
                      (included_n, included_n, now, tid))
            if purchased_n:
                db.xn("UPDATE studio_video_ledger SET purchased=purchased+?, updated=? WHERE tenant=?",
                      (purchased_n, now, tid))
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
    line = f"{left} of {allow} Video Ads left this month"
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
