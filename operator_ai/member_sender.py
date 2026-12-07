"""d1 / GA-01: platform sending for members, so an approved draft can go out with no member mailbox connected.

Order of choice for an approved email (delivery_bridge picks it):
  1. inbox     the member's own connected email (Gmail, SMTP or their own key): the existing exec_hub email_send path, unchanged.
  2. domain    the member's own domain, authenticated on the platform's mail account (DNS records + "Verify"): From is their domain.
  3. platform  on the member's behalf: From "<Member name> via MBang AI" <OPERATOR_PLATFORM_SENDER, default send@mail.mbangai.com>,
               Reply-To the member's own address, verified by a one-time code.
Routes 2 and 3 go through the hidden exec_hub area "platform_send" (areas/email_send.py), so every send is still the owner's tap
(prospect mail always waits for approval; a coach's approval waits in the owner's Actions), read back and audited.

Switches (Standing rule 0.3: new sending ships OFF):
  live_platform_send_enabled  box-only master kill switch (owner database, settings.BOX_ONLY, scripts/tenant_admin.py platform-send).
  platform_send_enabled       the owner console switch (owner database, Owner console > Sending). Default OFF.
  Both must be ON and the server must hold the platform mail key (env OPERATOR_PLATFORM_SENDGRID_KEY) before anything leaves.
  Until then the member sees "Sending isn't switched on yet" / "not set up", never a pretend send.
Needs the owner (NJ-2): approve sending as "<Member> via MBang AI" from mail.mbangai.com, the 200/day cap and the shared reputation risk.

Guards on every platform send (re-checked when the approved action runs):
  per-workspace daily cap (owner database platform_send_daily_cap, default 200 per UTC day) and a per-recipient cap
  (platform_send_recipient_cap, default 3 in any 24 hours); the existing suppression list and lifecycle opt-outs / bounces /
  complaints; never marketing mail to a contact with no recorded email consent (lifecycle events); a verified Reply-To; the member's
  postal address in the footer with the AI disclosure, an unsubscribe link and List-Unsubscribe (+ one-click POST) headers.
The verification code is the member's own transactional mail (no approval, rule 0.3.2) but uses the same switches and transport."""
import hashlib, hmac, json, os, re, secrets, time

from fastapi import APIRouter, Body, Depends, HTTPException
from fastapi.responses import HTMLResponse

from . import auth, db, settings

BRAND = "MBang AI"
SENDER_ENV = "OPERATOR_PLATFORM_SENDER"
KEY_ENV = "OPERATOR_PLATFORM_SENDGRID_KEY"
DEFAULT_SENDER = "send@mail.mbangai.com"
BOX_FLAG = "live_platform_send_enabled"        # box-only master kill switch (settings.BOX_ONLY)
OWNER_FLAG = "platform_send_enabled"           # owner console switch
CAP_KEY, RCAP_KEY = "platform_send_daily_cap", "platform_send_recipient_cap"
DAILY_CAP, RECIPIENT_CAP, RECIPIENT_WINDOW = 200, 3, 24 * 3600
CODE_TTL, CODE_TRIES, CODES_PER_HOUR = 15 * 60, 5, 5
PROFILE = "member_sender"                      # tenant settings: from_name, postal_address, reply_to, reply_to_verified_at, domain
EMAIL = re.compile(r"^[^@\s<>]+@[^@\s<>]+\.[a-z]{2,}$", re.I)
DOMAIN = re.compile(r"^(?=.{4,253}$)(?:[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?\.)+[a-z]{2,63}$", re.I)
FREE_MAIL = {"gmail.com", "googlemail.com", "outlook.com", "hotmail.com", "live.com", "yahoo.com", "icloud.com", "me.com", "aol.com", "proton.me", "protonmail.com"}
MARKETING_AGENTS = {"lifecycle", "retention", "referrals", "lead_magnet"}
OFF_MSG = "Sending isn't switched on yet, so nothing was sent."
NOT_SET_UP_MSG = "Sending from MBang AI isn't set up on this server yet, so nothing was sent."
DOMAIN_API = None    # tests: fn(method, path, body) -> dict. Live: the platform mail account's domain-authentication API.


class NotReady(Exception):
    """A plain, member-safe reason the platform path can't be used right now."""
    def __init__(self, code, message):
        super().__init__(message); self.code, self.message = code, message


# ---------------------------------------------------------------- switches (owner database)
def _owner_get(k, default=None):
    try:
        with db.use(db.DB): return settings.get(k, default)
    except Exception: return default

def _on(v): return v is True or str(v).strip().lower() in ("1", "true", "on", "yes")

def sender():
    v = (os.environ.get(SENDER_ENV) or "").strip()
    return v if EMAIL.match(v) else DEFAULT_SENDER

def configured():
    from .areas import email_send as EM
    return bool((os.environ.get(KEY_ENV) or "").strip()) or EM.PLATFORM_TRANSPORT is not None

def flags():
    return {"box": _on(_owner_get(BOX_FLAG, False)), "owner": _on(_owner_get(OWNER_FLAG, False)), "configured": configured()}

def platform_on():
    f = flags(); return f["box"] and f["owner"] and f["configured"]

def area_mode():
    """exec_hub mode_fn for the platform_send area: live only with both switches ON and the key present; otherwise setup."""
    return "live" if platform_on() else "setup"

def caps():
    def _int(k, d):
        try: return max(1, int(_owner_get(k, d) or d))
        except (TypeError, ValueError): return d
    return {"daily": _int(CAP_KEY, DAILY_CAP), "recipient": _int(RCAP_KEY, RECIPIENT_CAP)}

def off_reason():
    """None when platform sending may be used, else (code, plain message)."""
    f = flags()
    if not (f["box"] and f["owner"]): return ("off", OFF_MSG)
    if not f["configured"]: return ("not_set_up", NOT_SET_UP_MSG)
    try:   # JI-10 (NJ-2): the sending domain must be authenticated; any doubt is "not ready" (fail-closed)
        from . import readiness
        if readiness.platform_mail_domain()["status"] != "ready": return ("domain_not_ready", NOT_SET_UP_MSG)
    except Exception: return ("domain_not_ready", NOT_SET_UP_MSG)
    return None


# ---------------------------------------------------------------- the member's sender profile (tenant database)
def _init():
    db.x("CREATE TABLE IF NOT EXISTS member_sender_codes(email TEXT, code_h TEXT, created REAL, exp REAL, tries INTEGER DEFAULT 0, used REAL)")
    db.x("CREATE TABLE IF NOT EXISTS platform_sends(id INTEGER PRIMARY KEY AUTOINCREMENT, ts REAL, recipient TEXT, route TEXT, kind TEXT, message_id TEXT, xid TEXT)")

def profile():
    p = settings.get(PROFILE, None)
    return dict(p) if isinstance(p, dict) else {}

def _save(p, by): settings.put(PROFILE, p, by)

def _tenant():
    from . import tenancy
    t = tenancy.current() or {}
    return t

def _tid():
    t = _tenant(); return str(t["id"]) if t and not t.get("legacy") else "owner"

def member_name(p=None):
    p = profile() if p is None else p
    n = str(p.get("from_name") or "").strip()
    if not n: n = str(_tenant().get("name") or "").strip()
    n = re.sub(r"[\r\n<>\"]", "", n)[:60].strip()
    return n or "Your coach"

def verified(p=None):
    p = profile() if p is None else p
    return bool(p.get("reply_to") and p.get("reply_to_verified_at"))

def started(p=None):
    p = profile() if p is None else p
    return bool(p.get("reply_to") or p.get("domain"))

def save_profile(data, user):
    p = profile(); errs = []
    if "from_name" in data:
        v = re.sub(r"[\r\n<>\"]", "", str(data.get("from_name") or "")).strip()[:60]
        p["from_name"] = v
    if "postal_address" in data:
        v = re.sub(r"\s+\n", "\n", str(data.get("postal_address") or "")).strip()[:300]
        if v and len(v) < 8: errs.append("Add your full postal address (street, town and postcode).")
        else: p["postal_address"] = v
    if errs: raise ValueError(" ".join(errs))
    _save(p, _who(user)); return status()

def _who(user): return (user or {}).get("username") or "owner"

def _code_h(email, code):
    from . import abuse
    return hmac.new(abuse._key(), f"sender-code|{email.lower()}|{code}".encode(), hashlib.sha256).hexdigest()


# ---------------------------------------------------------------- one-time code for the Reply-To address
def start_verify(email, user, now=None):
    """Send a 6-digit code to the member's own address. Uses the platform switches and transport: with sending OFF nothing is sent
    and the member is told so. Returns {"sent": bool, "message": str}."""
    _init(); now = now or time.time(); email = str(email or "").strip().lower()
    if not EMAIL.match(email): raise ValueError("Enter a valid email address.")
    p = profile()
    if p.get("reply_to", "").lower() != email:
        p["reply_to"] = email; p.pop("reply_to_verified_at", None); _save(p, _who(user))
    why = off_reason()
    if why: return {"sent": False, "message": why[1] + " Your address is saved; you can verify it as soon as sending is switched on."}
    n = db.q("SELECT COUNT(*) n FROM member_sender_codes WHERE created>?", (now - 3600,), one=True)["n"]
    if n >= CODES_PER_HOUR: raise ValueError("Too many codes in the last hour. Wait a little and try again.")
    code = f"{secrets.randbelow(10 ** 6):06d}"
    db.x("UPDATE member_sender_codes SET used=? WHERE used IS NULL", (now,))   # only the newest code works
    db.x("INSERT INTO member_sender_codes(email, code_h, created, exp) VALUES(?,?,?,?)", (email, _code_h(email, code), now, now + CODE_TTL))
    body = (f"Your {BRAND} verification code is {code}.\n\nEnter it in Settings > Sending to confirm replies to the emails we send for you "
            f"come back to this address. It expires in {CODE_TTL // 60} minutes. If you didn't ask for it, ignore this email.")
    from .areas import email_send as EM
    from . import exec_hub as hub
    env = {"from_email": sender(), "from_name": BRAND, "reply_to": None, "transactional": True}
    try:
        mid = EM.platform_deliver(hub.Http("platform_send", "live"), email, f"Your {BRAND} verification code", body + EM.platform_footer(None, transactional=True), env)
    except hub.ExError as e:
        return {"sent": False, "message": f"The code couldn't be sent: {e}"}
    _log(email, "code", "code", mid, None, now)
    db.audit(_who(user), "sender_code_sent", "member_sender", "")
    return {"sent": True, "message": f"We sent a 6-digit code to {email}. Enter it below; it expires in {CODE_TTL // 60} minutes."}

def confirm_verify(code, user, now=None):
    _init(); now = now or time.time(); p = profile(); email = str(p.get("reply_to") or "").lower()
    code = re.sub(r"\D", "", str(code or ""))
    r = db.q("SELECT rowid, * FROM member_sender_codes WHERE email=? AND used IS NULL ORDER BY created DESC LIMIT 1", (email,), one=True) if email else None
    if not r or r["exp"] < now: raise ValueError("That code has expired or was never sent. Ask for a new one.")
    if int(r["tries"] or 0) >= CODE_TRIES: raise ValueError("Too many wrong tries. Ask for a new code.")
    if len(code) != 6 or not hmac.compare_digest(_code_h(email, code), r["code_h"]):
        db.x("UPDATE member_sender_codes SET tries=COALESCE(tries,0)+1 WHERE rowid=?", (r["rowid"],))
        raise ValueError("That code isn't right. Check the email and try again.")
    db.x("UPDATE member_sender_codes SET used=? WHERE rowid=?", (now, r["rowid"]))
    p["reply_to_verified_at"] = now; _save(p, _who(user))
    db.audit(_who(user), "sender_reply_to_verified", "member_sender", "")
    return status()


# ---------------------------------------------------------------- optional: the member's own domain
def _domain_call(method, path, body=None):
    if DOMAIN_API is not None: return DOMAIN_API(method, path, body)
    key = (os.environ.get(KEY_ENV) or "").strip()
    if not key: raise NotReady("not_set_up", NOT_SET_UP_MSG)
    import requests
    try:
        r = requests.request(method, "https://api.sendgrid.com/v3" + path, json=body, timeout=30,
                             headers={"Authorization": f"Bearer {key}", "Content-Type": "application/json"})
    except requests.RequestException as e:
        raise NotReady("network", f"The domain check couldn't reach the mail service ({type(e).__name__}). Try again in a minute.")
    if r.status_code >= 400: raise NotReady("provider", f"The mail service refused the domain request (HTTP {r.status_code}). Check the domain and try again.")
    try: return r.json() if r.content else {}
    except ValueError: return {}

def _records(dns):
    out = []
    for name, rec in sorted((dns or {}).items()):
        if not isinstance(rec, dict) or not rec.get("host"): continue
        out.append({"id": str(name), "type": str(rec.get("type") or "cname").upper(), "host": str(rec.get("host")), "value": str(rec.get("data") or ""),
                    "valid": bool(rec.get("valid"))})
    return out

def add_domain(domain, user):
    domain = str(domain or "").strip().lower().rstrip(".")
    if domain.startswith("www."): domain = domain[4:]
    if not DOMAIN.match(domain): raise ValueError("Enter a domain like yourbusiness.com (no https:// or slashes).")
    if domain in FREE_MAIL: raise ValueError("Use a domain you own. Free email domains can't be authenticated.")
    why = off_reason()
    if why: raise NotReady(*why)
    j = _domain_call("POST", "/whitelabel/domains", {"domain": domain, "subdomain": "em", "automatic_security": True, "default": False})
    p = profile(); p["domain"] = {"name": domain, "id": j.get("id"), "records": _records(j.get("dns")), "valid": bool(j.get("valid")), "added_at": time.time()}
    _save(p, _who(user)); db.audit(_who(user), "sender_domain_added", "member_sender", domain)
    return status()

def verify_domain(user):
    p = profile(); d = p.get("domain") or {}
    if not d.get("id"): raise ValueError("Add your domain first.")
    why = off_reason()
    if why: raise NotReady(*why)
    j = _domain_call("POST", f"/whitelabel/domains/{d['id']}/validate", None)
    res = (j or {}).get("validation_results") or {}
    for rec in d.get("records") or []:
        v = res.get(rec["id"])
        if isinstance(v, dict): rec["valid"] = bool(v.get("valid")); rec["reason"] = str(v.get("reason") or "")[:200] or None
    d["valid"] = bool((j or {}).get("valid")); d["checked_at"] = time.time()
    if d["valid"]: d["verified_at"] = time.time()
    p["domain"] = d; _save(p, _who(user)); db.audit(_who(user), "sender_domain_checked", "member_sender", "valid" if d["valid"] else "not yet")
    return status()

def remove_domain(user):
    p = profile(); d = p.pop("domain", None); _save(p, _who(user))
    db.audit(_who(user), "sender_domain_removed", "member_sender", (d or {}).get("name") or "")
    return status()


# ---------------------------------------------------------------- choosing the route + guards
def inbox_live():
    try:
        from . import exec_hub as hub
        hub.load_areas(); return hub.mode("email_send") == "live"
    except Exception: return False

def choose(p=None):
    """-> {"route": "inbox"|"domain"|"platform"|None, "code": reason when None, "message": plain text}."""
    if inbox_live(): return {"route": "inbox", "code": None, "message": "Your connected email sends it."}
    p = profile() if p is None else p
    why = off_reason()
    if why: return {"route": None, "code": why[0], "message": why[1]}
    if not verified(p):
        return {"route": None, "code": "unverified", "message": "your reply-to address isn't verified yet: verify it in Settings > Sending (we email you a "
                "6-digit code)"}
    if not str(p.get("postal_address") or "").strip():
        return {"route": None, "code": "no_postal_address", "message": "your postal address is missing: add it in Settings > Sending (the law asks for it "
                "in every marketing email)"}
    d = p.get("domain") or {}
    if d.get("valid") and d.get("name"): return {"route": "domain", "code": None, "message": f"Sent from your own domain, {d['name']}."}
    return {"route": "platform", "code": None, "message": f"Sent by {BRAND} on your behalf; replies go to {p.get('reply_to')}."}

def is_marketing(row):
    m = row.get("meta") or {}
    if isinstance(m, str):
        try: m = json.loads(m or "{}")
        except Exception: m = {}
    purpose = str(m.get("purpose") or "").lower()
    if purpose in ("transactional", "reminder", "followup", "follow-up", "reply"): return False
    if m.get("transactional"): return False
    return purpose == "marketing" or row.get("agent") in MARKETING_AGENTS

def has_consent_record(addr):
    try:
        from . import lifecycle
        return any(e["type"] == "consented" and e["channel"] in ("email", "all") for e in lifecycle.events(addr))
    except Exception: return False

def suppressed(addr):
    """-> the reason this address must never get mail (opt-out / bounce / complaint / suppression list / never-contact), or None."""
    try:
        from . import lifecycle
        c = lifecycle.consent(addr, "email")
        if not c["ok"]: return c["reasons"][0]
    except Exception: pass
    try:
        from .areas import email_send as EM
        if str(addr).lower() in EM.suppressed(): return "suppressed"
    except Exception: pass
    return None

def _day_start(now): return now - (now % 86400)

def counts(to=None, now=None):
    _init(); now = now or time.time()
    day = db.q("SELECT COUNT(*) n FROM platform_sends WHERE kind='mail' AND ts>=?", (_day_start(now),), one=True)["n"]
    rec = db.q("SELECT COUNT(*) n FROM platform_sends WHERE kind='mail' AND lower(recipient)=? AND ts>=?", (str(to or "").lower(), now - RECIPIENT_WINDOW), one=True)["n"] if to else 0
    return {"today": int(day), "recipient": int(rec)}

def cap_block(to, now=None):
    c = caps(); n = counts(to, now)
    if n["today"] >= c["daily"]:
        return f"today's limit of {c['daily']} emails sent for you has been reached; it can go after midnight UTC"
    if n["recipient"] >= c["recipient"]:
        return f"{to} has already had {c['recipient']} emails from you in the last 24 hours; it can go once that window has passed"
    return None

def precheck(row, to, now=None):
    """Recipient guards before an approved draft is handed to the platform: (state, text, retry) to stop, or None to go ahead.
    state 'skipped' = never send to this person; 'blocked' = can go later (cap)."""
    why = suppressed(to)
    if why: return ("skipped", f"NOT SENT: {to} has opted out or can't receive email ({why.replace('_', ' ')}), so it was skipped.", False)
    if is_marketing(row) and not has_consent_record(to):
        return ("skipped", f"NOT SENT: there's no recorded consent from {to} to get marketing email, so it was skipped. Record their opt-in first.", False)
    c = cap_block(to, now)
    if c: return ("blocked", c, True)
    return None

def _log(to, kind, route, mid, xid, now=None):
    _init(); db.x("INSERT INTO platform_sends(ts, recipient, route, kind, message_id, xid) VALUES(?,?,?,?,?,?)",
                  (now or time.time(), str(to).lower(), route, kind, mid, xid))

def log_send(to, route, mid, xid=None, now=None): _log(to, "mail", route, mid, xid, now)


# ---------------------------------------------------------------- envelope + unsubscribe
def envelope(route, p=None):
    """From / Reply-To / footer details for one platform send (route domain or platform)."""
    p = profile() if p is None else p
    name = member_name(p); reply = p.get("reply_to")
    if route == "domain":
        d = (p.get("domain") or {}).get("name") or ""
        local = reply.split("@")[0] if reply and reply.lower().endswith("@" + d) else "hello"
        return {"from_email": f"{local}@{d}", "from_name": name, "reply_to": reply, "postal": p.get("postal_address"), "name": name, "route": route}
    return {"from_email": sender(), "from_name": f"{name} via {BRAND}", "reply_to": reply, "postal": p.get("postal_address"), "name": name, "route": route}

def _unsub_init():
    db.x("CREATE TABLE IF NOT EXISTS platform_unsub(token TEXT PRIMARY KEY, tenant TEXT, email TEXT, created REAL, used REAL)")

def unsub_token(email):
    """One opaque token per (workspace, address), stored in the owner database. The URL carries no address."""
    tid = _tid(); email = str(email).strip().lower()
    with db.use(db.DB):
        _unsub_init()
        r = db.q("SELECT token FROM platform_unsub WHERE tenant=? AND email=?", (tid, email), one=True)
        if r: return r["token"]
        tok = secrets.token_urlsafe(24)
        db.x("INSERT INTO platform_unsub(token, tenant, email, created) VALUES(?,?,?,?)", (tok, tid, email, time.time()))
        return tok

def unsub_url(email):
    base = ""
    try:   # F-1: the same absolute https origin as every platform mail link
        from . import signup_mail, oauth_connect
        base = signup_mail.mail_base(None) or (oauth_connect.public_base(None) or "").rstrip("/")
    except Exception: base = ""
    return f"{base}/api/public/unsubscribe?t={unsub_token(email)}"

def apply_unsubscribe(token):
    """Record the opt-out in the right workspace. True when the token was known."""
    tok = str(token or "")[:80]
    if not re.match(r"^[A-Za-z0-9_-]{16,80}$", tok): return False
    with db.use(db.DB):
        _unsub_init(); r = db.q("SELECT tenant, email FROM platform_unsub WHERE token=?", (tok,), one=True)
        if not r: return False
        db.x("UPDATE platform_unsub SET used=? WHERE token=?", (time.time(), tok))
    from . import lifecycle, tenancy
    def _rec():
        lifecycle.record_event(r["email"], "opted_out", "email", "unsubscribe link")
        try:   # t943u: Gmail sends (email_send) check this workspace's do-not-email list; the link adds the address to it too
            from . import settings
            cur = list(settings.get("ex_email_suppress") or [])
            if r["email"] not in cur: settings.put("ex_email_suppress", cur + [r["email"]], "exec_hub")
        except Exception as e:
            from . import swallowed as _sw; _sw.note("member_sender.unsub_suppress", e)
    if r["tenant"] == "owner":
        with db.use(db.DB): _rec()
    else:
        with tenancy.use(r["tenant"]): _rec()
    return True


# ---------------------------------------------------------------- views
def status():
    p = profile(); f = flags(); c = choose(p); d = p.get("domain") or {}
    if c["route"] == "inbox": state, line = "inbox", "Your connected email sends approved emails. Nothing here is needed."
    elif not (f["box"] and f["owner"]): state, line = "off", "Sending isn't switched on yet. You can save your details now; nothing is sent until it is."
    elif not f["configured"]: state, line = "not_set_up", "Not set up on this server yet. You can save your details now; nothing is sent until it is."
    elif c["route"]: state, line = "ready", c["message"]
    else: state, line = "needs_you", c["message"][:1].upper() + c["message"][1:] + "."
    cp = caps(); n = counts()
    return {"state": state, "line": line, "route": c["route"], "switched_on": f["box"] and f["owner"], "set_up": f["configured"],
            "from_name": p.get("from_name") or "", "from_preview": envelope("domain" if c["route"] == "domain" else "platform", p)["from_name"],
            "sender": sender() if c["route"] != "domain" else envelope("domain", p)["from_email"],
            "postal_address": p.get("postal_address") or "", "reply_to": p.get("reply_to") or "", "reply_to_verified": verified(p),
            "domain": ({"name": d.get("name"), "valid": bool(d.get("valid")), "records": d.get("records") or [], "checked_at": d.get("checked_at")} if d.get("name") else None),
            "daily_cap": cp["daily"], "recipient_cap": cp["recipient"], "sent_today": n["today"],
            "order": ["Your connected email, when you've connected one", "Your own domain, once verified", f"{BRAND} on your behalf"]}

def owner_view():
    f = flags(); cp = caps()
    missing = [] if f["configured"] else [KEY_ENV]
    return {"box_on": f["box"], "owner_on": f["owner"], "configured": f["configured"], "missing": missing, "sender": sender(), "sender_env": SENDER_ENV,
            "daily_cap": cp["daily"], "recipient_cap": cp["recipient"], "live": platform_on(),
            "note": ("Members' approved emails go out as \"<Member> via " + BRAND + "\" only when this switch AND the server's master send switch "
                     "are on and the server has its mail key. Your call: sending as <Member> via " + BRAND + ", the daily cap, shared reputation.")}   # t984u: human labels, no setting names

def set_owner(on=None, daily_cap=None, recipient_cap=None, user=None):
    by = _who(user)
    with db.use(db.DB):
        if on is not None: settings.put(OWNER_FLAG, bool(on), by); db.audit(by, "platform_send_switch", OWNER_FLAG, "ON" if on else "OFF")
        for k, v, lo, hi in ((CAP_KEY, daily_cap, 1, 5000), (RCAP_KEY, recipient_cap, 1, 20)):
            if v is None: continue
            try: v = int(v)
            except (TypeError, ValueError): raise ValueError("Caps must be whole numbers.")
            if not lo <= v <= hi: raise ValueError(f"Keep that cap between {lo} and {hi}.")
            settings.put(k, v, by)
    return owner_view()


# ---------------------------------------------------------------- routes
router = APIRouter()
R = auth.require

def _err(e):
    if isinstance(e, NotReady): raise HTTPException(409, e.message)
    raise HTTPException(400, str(e))

@router.get("/api/sending")
def api_status(u=Depends(R("settings"))): return status()

@router.post("/api/sending/profile")
def api_profile(b: dict = Body(...), u=Depends(R("settings"))):
    try: return save_profile(b if isinstance(b, dict) else {}, u)
    except ValueError as e: _err(e)

@router.post("/api/sending/verify/start")
def api_verify_start(b: dict = Body(...), u=Depends(R("settings"))):
    try: return {**start_verify((b or {}).get("email"), u), "status": status()}
    except ValueError as e: _err(e)

@router.post("/api/sending/verify/confirm")
def api_verify_confirm(b: dict = Body(...), u=Depends(R("settings"))):
    try: return confirm_verify((b or {}).get("code"), u)
    except ValueError as e: _err(e)

@router.post("/api/sending/domain")
def api_domain(b: dict = Body(...), u=Depends(R("settings"))):
    try: return add_domain((b or {}).get("domain"), u)
    except (ValueError, NotReady) as e: _err(e)

@router.post("/api/sending/domain/verify")
def api_domain_verify(u=Depends(R("settings"))):
    try: return verify_domain(u)
    except (ValueError, NotReady) as e: _err(e)

@router.delete("/api/sending/domain")
def api_domain_remove(u=Depends(R("settings"))): return remove_domain(u)

@router.get("/api/owner/platform-send")
def api_owner_get(u=Depends(R("console"))): return owner_view()

@router.post("/api/owner/platform-send")
def api_owner_set(b: dict = Body(...), u=Depends(R("console"))):
    b = b if isinstance(b, dict) else {}
    try: return set_owner(b.get("on") if "on" in b else None, b.get("daily_cap"), b.get("recipient_cap"), u)
    except ValueError as e: _err(e)

_PAGE = ("<!doctype html><html lang=\"en\"><head><meta charset=\"utf-8\"><meta name=\"viewport\" content=\"width=device-width,initial-scale=1\">"
         "<meta name=\"robots\" content=\"noindex\"><title>Unsubscribe</title><style>body{{font:16px/1.5 system-ui,sans-serif;max-width:32rem;margin:4rem auto;"
         "padding:0 1rem;color:#1a1a1a}}button{{font:inherit;padding:.5rem 1rem;border-radius:8px;border:1px solid #888;background:#fff;cursor:pointer}}</style>"
         "</head><body>{body}</body></html>")

@router.get("/api/public/unsubscribe", response_class=HTMLResponse)
def public_unsub_page(t: str = ""):
    """GET never changes anything (mail scanners open links). The button posts the one-click unsubscribe."""
    tok = re.sub(r"[^A-Za-z0-9_-]", "", t or "")[:80]
    body = ("<h1>Unsubscribe</h1><p>Stop getting these emails? One click and you won't hear from this sender again.</p>"
            f"<form method=\"post\" action=\"/api/public/unsubscribe?t={tok}\"><button type=\"submit\">Unsubscribe</button></form>")
    return HTMLResponse(_PAGE.format(body=body), headers={"cache-control": "no-store"})

@router.post("/api/public/unsubscribe", response_class=HTMLResponse)
def public_unsub(t: str = ""):
    ok = apply_unsubscribe(t)
    body = ("<h1>You're unsubscribed</h1><p>You won't get any more emails from this sender.</p>" if ok
            else "<h1>Link not recognised</h1><p>This unsubscribe link isn't valid. Reply to the email with the word unsubscribe and the sender will remove you.</p>")
    return HTMLResponse(_PAGE.format(body=body), status_code=200 if ok else 404, headers={"cache-control": "no-store"})
