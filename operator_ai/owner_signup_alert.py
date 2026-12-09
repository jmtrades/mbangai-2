"""Owner sign-up alert (8 Dec 2026). Every new member sign-up, whether by email link, Google, an invite code or the community code,
sends ONE short notification email to the owner account and to nobody else.

  To       OWNER_ALERT_TO, fixed in code. It is not a setting and no request, member or tenant value can change it or add a recipient.
  Says     the member's name and email, the sign-up method, the plan, the UK time, the workspace id. No link, no token, no password.
  Through  the sign-up mail provider that already sends the verification links (signup_mail: OPERATOR_SIGNUP_MAIL=provider + its
           settings). Transport "off": nothing is sent. Transport "dev" (local, never production): one labelled line in
           <data dir>/outbox/owner_signup_alerts.jsonl, nothing leaves the machine.
  Once     one row per member in the registry (owner_signup_alerts, primary key = the sign-in name) is claimed BEFORE anything is
           sent, so a retry, a double click or a second worker can never send a second alert for the same member.

The member's sign-up never waits on this and never fails because of it: the provider call runs on a short background thread and
every error is swallowed after being written to the audit trail. An accepted message is not called delivered."""
import datetime as _dt, json, re, sqlite3, threading, time
from pathlib import Path
from zoneinfo import ZoneInfo

OWNER_ALERT_TO = "jmtrades1990@gmail.com"     # the owner account. The only address this module ever sends to.
METHODS = {"email": "Email link", "google": "Google", "invite": "Invite code", "community": "Community code"}
_UK = ZoneInfo("Europe/London")
_CTRL = re.compile(r"[\x00-\x1f\x7f]+")


def _clean(v, n=120):
    """One line, no control characters (a name with a line break can never add a header or a second recipient)."""
    return _CTRL.sub(" ", str(v or "")).strip()[:n]

def uk_time(at=None):
    return _dt.datetime.fromtimestamp(at or time.time(), _UK).strftime("%a %d %b %Y %H:%M") + " UK time"

def method_label(via):
    return METHODS.get(str(via or "").strip().lower(), _clean(via, 40) or "Unknown")

def plan_for(tenant):
    """The plan label the member's own Billing screen shows (credits.balance), read inside their workspace. Never raises."""
    try:
        from . import tenancy, credits
        with tenancy.use(tenant):
            b = credits.balance() or {}
        label = _clean(b.get("plan_label") or "", 60)
        if label: return label + ("" if b.get("charged") else " (nothing charged yet)")
    except Exception: pass
    return "Not chosen yet (nothing charged)"

def compose(name, email, via, plan, at=None, tid=""):
    from . import config
    b = config.PRODUCT_BRAND
    name, email, plan, tid = _clean(name, 80) or "(no name given)", _clean(email, 120), _clean(plan, 80) or "Not chosen yet", _clean(tid, 80)
    lines = [f"New {b} member sign-up.", "",
             f"Name: {name}", f"Email: {email}", f"Sign-up method: {method_label(via)}", f"Plan: {plan}", f"Time: {uk_time(at)}"]
    if tid: lines.append(f"Workspace: {tid}")
    lines += ["", f"This alert goes to the owner account only ({OWNER_ALERT_TO}). One email per new member."]
    return {"subject": f"New {b} member: {name}"[:120], "from_name": b, "text": "\n".join(lines)}


# ---------------------------------------------------------------- the one sender
def _provider_send(to, msg):
    """The only network call in this module: the sign-up mail provider's own sender. Tests replace `_transport`."""
    from . import signup_mail
    st = signup_mail.provider_status()
    if not st["configured"]: return {"accepted": False, "delivered": False, "reason": "mail provider not set up"}
    return (signup_mail._send_sendgrid if st["provider"] == "sendgrid" else signup_mail._send_smtp)(to, msg)

_transport = _provider_send
def _spawn(fn): threading.Thread(target=fn, daemon=True, name="owner-signup-alert").start()

def _outbox():
    from . import config
    d = Path(config.DATA_DIR) / "outbox"; d.mkdir(parents=True, exist_ok=True)
    return d / "owner_signup_alerts.jsonl"

def _claim(username, at):
    """True for exactly one caller per member, across threads and processes (registry primary key)."""
    from . import tenancy
    tenancy.reg_exec("CREATE TABLE IF NOT EXISTS owner_signup_alerts(username TEXT PRIMARY KEY, at REAL, state TEXT)", write=True)
    try: return tenancy.reg_exec("INSERT INTO owner_signup_alerts(username, at, state) VALUES(?,?,?)", (username, at, "claimed"), write="rowcount") == 1
    except sqlite3.IntegrityError: return False

def _mark(username, state):
    try:
        from . import tenancy, db
        tenancy.reg_exec("UPDATE owner_signup_alerts SET state=? WHERE username=?", (state[:40], username), write=True)
        with db.use(db.DB): db.audit("signup", f"owner_signup_alert_{state}"[:60], f"user:{username}", f"to the owner account; {state}")
    except Exception: pass

def sent_for(username):
    """The registry row for this member's alert, or None (owner tooling and tests)."""
    try:
        from . import tenancy
        return tenancy.reg_exec("SELECT * FROM owner_signup_alerts WHERE username=?", (str(username or "").strip().lower(),), one=True)
    except Exception: return None

def _deliver(username, msg):
    try:
        r = _transport(OWNER_ALERT_TO, msg) or {}
        _mark(username, "accepted" if r.get("accepted") else ("unknown" if r.get("accepted") is None else "refused"))
        return r
    except Exception as e:
        _mark(username, "failed"); print("owner sign-up alert failed:", type(e).__name__)
        return {"accepted": False, "delivered": False, "reason": type(e).__name__}

def notify(username, display, via, tid="", tenant=None, at=None):
    """Called once a new member's workspace exists. Sends at most one alert for `username`, only to OWNER_ALERT_TO.
    Returns what happened ({"sent": bool, "to": ..., "state": ...}); never raises into the sign-up."""
    try:
        from . import signup_mail
        username = str(username or "").strip().lower()
        if not username: return {"sent": False, "state": "no member"}
        at = at or time.time()
        if not _claim(username, at): return {"sent": False, "state": "already alerted"}
        msg = compose(display, username, via, plan_for(tenant) if tenant else "Not chosen yet (nothing charged)", at, tid)
        tr = signup_mail.transport()
        if tr == "dev" and not signup_mail.is_production():
            line = {"label": "DEV ONLY - not delivered", "kind": "owner_signup_alert", "to": OWNER_ALERT_TO, "at": at, **msg}
            with open(_outbox(), "a", encoding="utf-8") as f: f.write(json.dumps(line) + "\n")
            _mark(username, "dev_outbox"); return {"sent": False, "to": OWNER_ALERT_TO, "state": "dev_outbox"}
        if tr != "provider" or (_transport is _provider_send and not signup_mail.provider_status()["configured"]):
            _mark(username, "mail_off"); return {"sent": False, "to": OWNER_ALERT_TO, "state": "mail_off"}
        _spawn(lambda: _deliver(username, msg))
        return {"sent": True, "to": OWNER_ALERT_TO, "state": "handed to the mail provider"}
    except Exception as e:
        print("owner sign-up alert:", type(e).__name__)
        return {"sent": False, "state": type(e).__name__}
