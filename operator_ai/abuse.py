"""Billing v2 B10: welcome-credit eligibility and anti-abuse. Cross-workspace records live in the platform (owner) DB and hold
only HMACs of identifiers (email, phone, card fingerprint, device fingerprint, /24 IP range); the raw value is never stored.

Welcome grant (price_book free.welcome_credits, valid welcome_days, once per person) needs ALL of:
  - the workspace joined through an MBang programme invite (invite or community code), not an open sign-up;
  - email verified (the verified-email sign-up path, or mark_email_verified from a later verification);
  - phone verified by a one-time code. The code goes out as an SMS DRAFT through the approval queue (db.enqueue); with no live SMS
    path the request is held for owner review instead (nothing is sent automatically);
  - no earlier grant matching the email, phone, card, device or /24 range; not a disposable email domain;
  - fewer than SIGNUPS_PER_IP_DAY sign-ups from that IP today and fewer than WELCOME_PER_24_DAY grants for the /24 today.
Outcomes: grant | review (an owner queue item) | deny, always with reasons.
Rate limits: top-ups for accounts under 7 days old (3 a day), credit-code redemptions (5 a day), failed payments (3 an hour blocks
further payment attempts for that hour).
"""
import hashlib, hmac, ipaddress, json, secrets, time
from pathlib import Path
from . import db

SIGNUPS_PER_IP_DAY = 3
WELCOME_PER_24_DAY = 2
YOUNG_TOPUPS_PER_DAY = 3
YOUNG_DAYS = 7
REDEEMS_PER_DAY = 5
FAILED_PAYMENTS_PER_HOUR = 3
OTP_TTL = 600
OTP_TRIES = 5
DAY = 86400.0


class Limited(ValueError):
    pass


def _init():
    with db.use(db.DB):
        db.x("CREATE TABLE IF NOT EXISTS abuse_key(id INTEGER PRIMARY KEY CHECK(id=1), k TEXT)")
        db.x("CREATE TABLE IF NOT EXISTS abuse_ids(id INTEGER PRIMARY KEY, tenant TEXT, username TEXT, kind TEXT, h TEXT, ts REAL)")
        db.x("CREATE INDEX IF NOT EXISTS abuse_ids_h ON abuse_ids(kind, h)")
        db.x("CREATE TABLE IF NOT EXISTS abuse_events(id INTEGER PRIMARY KEY, bucket TEXT, k TEXT, ts REAL)")
        db.x("CREATE INDEX IF NOT EXISTS abuse_events_k ON abuse_events(bucket, k, ts)")
        db.x("CREATE TABLE IF NOT EXISTS abuse_verify(tenant TEXT, username TEXT, email_at REAL, phone_h TEXT, phone_at REAL, otp_h TEXT, "
             "otp_exp REAL, otp_tries INTEGER DEFAULT 0, PRIMARY KEY(tenant, username))")
        db.x("CREATE TABLE IF NOT EXISTS welcome_decisions(tenant TEXT, username TEXT, decision TEXT, reasons TEXT, ts REAL)")


def _key():
    _init()
    with db.use(db.DB):
        r = db.q("SELECT k FROM abuse_key WHERE id=1", one=True)
        if not r:
            db.x("INSERT OR IGNORE INTO abuse_key(id,k) VALUES(1,?)", (secrets.token_hex(32),))
            r = db.q("SELECT k FROM abuse_key WHERE id=1", one=True)
    return bytes.fromhex(r["k"])


def H(kind, value):
    """HMAC of a normalised identifier. The raw value is never stored or logged."""
    v = str(value or "").strip().lower()
    if kind == "phone": v = "".join(ch for ch in v if ch.isdigit() or ch == "+")
    return hmac.new(_key(), f"{kind}|{v}".encode(), hashlib.sha256).hexdigest() if v else ""


def ip24(ip):
    try:
        a = ipaddress.ip_address(str(ip or "").strip())
        net = ipaddress.ip_network(f"{a}/24" if a.version == 4 else f"{a}/48", strict=False)
        return str(net)
    except ValueError:
        return ""


_DISPOSABLE = None


def disposable(email):
    global _DISPOSABLE
    if _DISPOSABLE is None:
        f = Path(__file__).parent / "disposable_domains.txt"
        _DISPOSABLE = {l.strip().lower() for l in f.read_text(encoding="utf-8").splitlines() if l.strip() and not l.startswith("#")}
    d = str(email or "").rsplit("@", 1)[-1].strip().lower()
    return bool(d) and (d in _DISPOSABLE or any(d.endswith("." + x) for x in _DISPOSABLE))


# ---------------------------------------------------------------- counters
def hit(bucket, k, now=None):
    _init()
    with db.use(db.DB): db.x("INSERT INTO abuse_events(bucket,k,ts) VALUES(?,?,?)", (bucket, str(k), now or time.time()))


def count(bucket, k, window, now=None):
    _init(); now = now or time.time()
    with db.use(db.DB):
        return db.q("SELECT COUNT(*) n FROM abuse_events WHERE bucket=? AND k=? AND ts>?", (bucket, str(k), now - window), one=True)["n"]


def note_signup(tid, username, ip, email="", device="", now=None):
    """Called once a workspace is created: counts the sign-up for its IP and remembers its identifiers (as HMACs)."""
    now = now or time.time()
    hit("signup_ip", H("ip", ip), now)
    _init()
    with db.use(db.DB):
        for kind, raw in (("ip24", ip24(ip)), ("device", device), ("email", email)):
            h = H(kind, raw)
            if h: db.x("INSERT INTO abuse_ids(tenant,username,kind,h,ts) VALUES(?,?,?,?,?)", (tid, username, f"seen_{kind}", h, now))
        db.x("INSERT OR IGNORE INTO abuse_verify(tenant,username) VALUES(?,?)", (tid, username))
    _remember_ip(tid, username, ip, now)


def _remember_ip(tid, username, ip, now):
    with db.use(db.DB):
        db.x("INSERT INTO abuse_events(bucket,k,ts) VALUES('signup_ip_of',?,?)", (f"{tid}|{username}|{H('ip', ip)}|{H('ip24', ip24(ip))}", now))


def _signup_ip(tid, username):
    with db.use(db.DB):
        r = db.q("SELECT k, ts FROM abuse_events WHERE bucket='signup_ip_of' AND k LIKE ? ORDER BY id DESC LIMIT 1", (f"{tid}|{username}|%",), one=True)
    if not r: return None, None, None
    _, _, iph, net = r["k"].split("|", 3)
    return iph, net, r["ts"]


def mark_email_verified(tid, username, email, now=None):
    _init()
    with db.use(db.DB):
        db.x("INSERT OR IGNORE INTO abuse_verify(tenant,username) VALUES(?,?)", (tid, username))
        db.x("UPDATE abuse_verify SET email_at=? WHERE tenant=? AND username=?", (now or time.time(), tid, username))
        h = H("email", email)
        if h and not db.q("SELECT 1 FROM abuse_ids WHERE tenant=? AND kind='seen_email' AND h=?", (tid, h), one=True):
            db.x("INSERT INTO abuse_ids(tenant,username,kind,h,ts) VALUES(?,?,?,?,?)", (tid, username, "seen_email", h, now or time.time()))


def note_card(tid, username, fingerprint, now=None):
    """Stripe payment_method.card.fingerprint, from a SetupIntent or the first purchase (stored as an HMAC)."""
    h = H("card", fingerprint)
    if not h: return
    _init()
    with db.use(db.DB):
        if not db.q("SELECT 1 FROM abuse_ids WHERE tenant=? AND kind='seen_card' AND h=?", (tid, h), one=True):
            db.x("INSERT INTO abuse_ids(tenant,username,kind,h,ts) VALUES(?,?,?,?,?)", (tid, username, "seen_card", h, now or time.time()))


# ---------------------------------------------------------------- phone one-time code (through the approval queue)
def sms_live():
    """The SMS channel is only a mock until a real provider is connected (channels.GO_LIVE); then codes still go via approval."""
    try:
        from . import channels
        return bool(getattr(channels, "sms_live", lambda: False)())
    except Exception:
        return False


def phone_start(tid, username, phone, now=None):
    now = now or time.time(); ph = H("phone", phone)
    if not ph or len("".join(c for c in str(phone) if c.isdigit())) < 7: raise ValueError("Enter a full mobile number with its country code.")
    if count("otp_start", f"{tid}|{username}", 3600, now) >= 3: raise Limited("Too many codes asked for. Try again in an hour.")
    hit("otp_start", f"{tid}|{username}", now)
    code = f"{secrets.randbelow(10 ** 6):06d}"
    _init()
    with db.use(db.DB):
        db.x("INSERT OR IGNORE INTO abuse_verify(tenant,username) VALUES(?,?)", (tid, username))
        db.x("UPDATE abuse_verify SET phone_h=?, otp_h=?, otp_exp=?, otp_tries=0 WHERE tenant=? AND username=?",
             (ph, H("otp", f"{ph}|{code}"), now + OTP_TTL, tid, username))
    if not sms_live():
        return {"held": True, "message": "Text messages aren't switched on yet, so the team will check your number instead. Nothing was sent."}
    db.enqueue(f"otp-{tid}-{int(now)}", "billing", "sms (verification code)", "sms", str(phone), "MBang AI code",
               f"Your MBang AI code is {code}. It expires in 10 minutes.", meta={"transactional": True, "otp": True})
    return {"held": False, "message": "We've queued a text with your code."}


def phone_check(tid, username, code, now=None):
    now = now or time.time(); _init()
    with db.use(db.DB):
        v = db.q("SELECT * FROM abuse_verify WHERE tenant=? AND username=?", (tid, username), one=True)
        if not v or not v["otp_h"] or now > float(v["otp_exp"] or 0) or int(v["otp_tries"] or 0) >= OTP_TRIES:
            raise ValueError("That code has expired. Ask for a new one.")
        db.x("UPDATE abuse_verify SET otp_tries=otp_tries+1 WHERE tenant=? AND username=?", (tid, username))
        if not hmac.compare_digest(v["otp_h"], H("otp", f"{v['phone_h']}|{str(code).strip()}")): raise ValueError("That code isn't right.")
        db.x("UPDATE abuse_verify SET phone_at=?, otp_h=NULL WHERE tenant=? AND username=?", (now, tid, username))
        db.x("INSERT INTO abuse_ids(tenant,username,kind,h,ts) VALUES(?,?,?,?,?)", (tid, username, "seen_phone", v["phone_h"], now))
    return {"verified": True}


# ---------------------------------------------------------------- the decision
def _via(tid, username):
    from . import tenancy
    r = tenancy.reg_exec("SELECT via FROM signups WHERE username=? AND tid=?", (username, tid), one=True) or \
        tenancy.reg_exec("SELECT via FROM signups WHERE tid=? ORDER BY created LIMIT 1", (tid,), one=True)
    return (r or {}).get("via") or ""


def open_signup(tid):
    try:
        from . import tenancy
        r = tenancy.reg_exec("SELECT via FROM signups WHERE tid=? ORDER BY created LIMIT 1", (tid,), one=True)
        return bool(r and r.get("via") == "email")
    except Exception:
        return False


def welcome_eligible(tid, username, device="", now=None, email=""):
    """{'decision': 'grant'|'review'|'deny', 'reasons': [...]}. Never grants twice to the same person."""
    now = now or time.time(); _init(); deny, review = [], []
    with db.use(db.DB):
        if db.q("SELECT 1 FROM welcome_decisions WHERE tenant=? AND decision='grant'", (tid,), one=True):
            return {"decision": "deny", "reasons": ["this workspace already had its welcome credits"]}
        mine = db.q("SELECT kind, h FROM abuse_ids WHERE tenant=?", (tid,))
        v = db.q("SELECT * FROM abuse_verify WHERE tenant=? AND username=?", (tid, username), one=True) or {}
    via = _via(tid, username)
    if via not in ("invite", "community"): deny.append("open sign-up: welcome credits come with an MBang programme invite")
    if not v.get("email_at"): review.append("email not verified yet")
    if not v.get("phone_at"): (review if not sms_live() else deny).append("phone not verified yet")
    dh = H("device", device)
    ids = [(m["kind"].replace("seen_", ""), m["h"]) for m in mine] + ([("device", dh)] if dh else [])
    with db.use(db.DB):
        for kind, h in ids:
            if kind == "ip24": continue
            if db.q("SELECT 1 FROM abuse_ids WHERE kind=? AND h=? AND tenant<>? AND tenant IN (SELECT tenant FROM welcome_decisions "
                    "WHERE decision='grant')", ("got_" + kind, h, tid), one=True):
                deny.append(f"the same {kind} already received welcome credits")
    iph, net, _ = _signup_ip(tid, username)
    if iph and count("signup_ip", iph, DAY, now) > SIGNUPS_PER_IP_DAY: deny.append("too many sign-ups from this connection today")
    if net and count("welcome_24", net, DAY, now) >= WELCOME_PER_24_DAY: deny.append("too many welcome grants from this network today")
    if email and disposable(email): deny.append("disposable email addresses can't get welcome credits")
    return {"decision": "deny" if deny else ("review" if review else "grant"), "reasons": deny + review}


def claim_welcome(tid, username, email="", device="", now=None):
    """Run the decision; grant the welcome lot, hold it for owner review (a queue item), or deny. Always recorded."""
    from . import tenancy, credits, credit_lots as L, price_book
    now = now or time.time()
    d = welcome_eligible(tid, username, device, now, email)
    _init()
    with db.use(db.DB):
        db.x("INSERT INTO welcome_decisions(tenant,username,decision,reasons,ts) VALUES(?,?,?,?,?)",
             (tid, username, d["decision"], json.dumps(d["reasons"])[:1000], now))
        db.audit("abuse", "welcome_" + d["decision"], tid, "; ".join(d["reasons"])[:200])
    if d["decision"] == "review":
        with db.use(db.DB):
            db.enqueue(f"welcome-{tid}", "billing", "welcome review", "internal", "owner", "Welcome credits: needs a look",
                       f"Workspace {tid} asked for welcome credits. Waiting on: " + "; ".join(d["reasons"]) + ".", meta={"tenant": tid})
        return d
    if d["decision"] != "grant": return d
    return {**d, **_grant(tid, username, device, now)}


def _grant(tid, username, device="", now=None, actor="system"):
    """The welcome lot itself (once per workspace: a stable entry id), plus the identifiers marked as having had it."""
    from . import tenancy, credits, credit_lots as L, price_book
    now = now or time.time()
    f = price_book.current().get("free") or {}; amt = float(f.get("welcome_credits", 2000)); days = int(f.get("welcome_days", 30))
    t = tenancy.get(tid)
    with tenancy.use(t):
        credits._wallet()
        with credits._lock:
            with L.txn() as c:
                L.grant(c, "welcome", amt, now + days * DAY, L.entry_id(tid, "welcome"), kind="welcome", now=now, actor=actor,
                        reason=f"welcome credits, valid {days} days")
                L.settle_overdraft(c, now)
    with db.use(db.DB):
        for m in db.q("SELECT kind, h FROM abuse_ids WHERE tenant=?", (tid,)):
            db.x("INSERT INTO abuse_ids(tenant,username,kind,h,ts) VALUES(?,?,?,?,?)", (tid, username, m["kind"].replace("seen_", "got_"), m["h"], now))
        dh = H("device", device)
        if dh: db.x("INSERT INTO abuse_ids(tenant,username,kind,h,ts) VALUES(?,?,?,?,?)", (tid, username, "got_device", dh, now))
    iph, net, _ = _signup_ip(tid, username)
    if net: hit("welcome_24", net, now)
    return {"credits": amt, "expires_in_days": days}


# ---------------------------------------------------------------- payment rate limits
def check_topup(tid, created, now=None):
    now = now or time.time()
    if count("payment_failed", tid, 3600, now) >= FAILED_PAYMENTS_PER_HOUR:
        raise Limited("Several card payments failed in the last hour, so new payments are paused for a while. Try again later.")
    if created and now - float(created) < YOUNG_DAYS * DAY and count("topup", tid, DAY, now) >= YOUNG_TOPUPS_PER_DAY:
        raise Limited(f"New accounts can buy up to {YOUNG_TOPUPS_PER_DAY} credit packs a day. Try again tomorrow.")
    hit("topup", tid, now)


def payment_failed(tid, now=None):
    hit("payment_failed", tid, now)


def check_redeem(tid, now=None):
    now = now or time.time()
    if count("redeem", tid, DAY, now) >= REDEEMS_PER_DAY: raise Limited(f"Up to {REDEEMS_PER_DAY} codes a day. Try again tomorrow.")
    hit("redeem", tid, now)
