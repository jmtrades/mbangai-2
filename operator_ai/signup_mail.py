"""Mail boundary for sign-up verification and password-reset links (P18). The ONLY place a verification token leaves the process.

Transports (env OPERATOR_SIGNUP_MAIL, default "off"):
  off       nothing is sent. Returns {"transport": "off", "delivered": False, "reason": "mail not configured"}. The caller still answers
            the visitor neutrally and leaves the owner an in-app notice that mail is not configured.
  dev       local development and tests only: appends one labelled JSON line to <OPERATOR_DATA_DIR>/outbox/signup_mail.jsonl and
            returns {"transport": "dev", "delivered": False}. Nothing leaves the machine. Refused in production.
  provider  a real provider, chosen by OPERATOR_SIGNUP_MAIL_PROVIDER (sendgrid or smtp) with OPERATOR_SIGNUP_MAIL_FROM and that provider's
            settings (provider_status() names any that are missing). Missing settings raise NotConfigured, so no caller can believe a message
            went out. set_provider(fn) overrides it; the function must return a truthful {"delivered": bool, ...}.
            A provider accepting a message is not delivery: the answer is {"accepted": True, "delivered": False, "message_id": ...}.
            Delivery and bounce status need the provider's event feed, which is not wired, so delivered stays False here.

Rules: the token is never logged (the outbox line in dev mode is the one deliberate exception, and it is labelled DEV); callers store
only its sha256; delivered=True is never fabricated."""
import json, os, re, time
from pathlib import Path
from . import config

KINDS = ("signup", "reset", "exists")   # F-010: exists = "you already have an account" (no token)
_PROVIDER = {"fn": None}

class NotConfigured(RuntimeError):
    """A live mail provider was requested but none is wired. The caller must fall back to the neutral answer, never claim delivery."""

def transport():
    v = (os.environ.get("OPERATOR_SIGNUP_MAIL") or "off").strip().lower()
    return v if v in ("off", "dev", "provider") else "off"

def is_production():
    """True on a hosted / public deployment: OPERATOR_ENV=production|prod|live, or cookies marked secure (served over HTTPS)."""
    env = (os.environ.get("OPERATOR_ENV") or "").strip().lower()
    return env in ("production", "prod", "live") or (os.environ.get("OPERATOR_COOKIE_SECURE") or "0").strip() == "1"

MAIL_OFF = ("Email isn't set up on this server yet, so I can't send you a link. Ask your workspace owner for an invite code, "
            "or use your recovery code to reset a password.")

def ready():
    """Can a sign-up / reset link actually leave this server? (Stress test 12 Nov 2026: with mail off the API said "we've sent a link".)
    The answer is the same for every address, so saying no leaks nothing about which accounts exist."""
    t = transport()
    if t == "dev": return not is_production()
    if t == "provider": return bool(_PROVIDER["fn"]) or bool(provider_status()["configured"])
    return False

def dev_tokens_visible():
    """Only a non-production process with the dev transport may echo a token in an API response (labelled dev)."""
    return transport() == "dev" and not is_production()

def outbox_path() -> Path:
    d = Path(config.DATA_DIR) / "outbox"; d.mkdir(parents=True, exist_ok=True)
    return d / "signup_mail.jsonl"

def set_provider(fn):
    """Register a verified provider callable(kind, to, token_or_link, tenant_hint) -> {"delivered": bool, ...}. None unregisters."""
    _PROVIDER["fn"] = fn

def _setting(name): return (os.environ.get(name) or "").strip()

def provider_status():
    """Which provider is chosen and which settings are missing, by NAME only. Never reads out a value."""
    p = _setting("OPERATOR_SIGNUP_MAIL_PROVIDER").lower()
    need = {"sendgrid": ["OPERATOR_SIGNUP_MAIL_SENDGRID_KEY"], "smtp": ["OPERATOR_SIGNUP_MAIL_SMTP_HOST"]}.get(p)
    if need is None: return {"provider": p or None, "configured": False, "missing": ["OPERATOR_SIGNUP_MAIL_PROVIDER (sendgrid or smtp)"]}
    missing = [n for n in need + ["OPERATOR_SIGNUP_MAIL_FROM"] if not _setting(n)]
    return {"provider": p, "configured": not missing, "missing": missing}

def _not_accepted(provider, reason, unknown=False, config=False):
    """config=True: the provider refused because of OUR settings (bad/expired key, sender not allowed), so no address can get mail."""
    return {"provider": provider, "accepted": None if unknown else False, "delivered": False, "reason": reason, **({"config": True} if config else {})}

def _send_sendgrid(to, msg):
    from .live import net
    body = {"personalizations": [{"to": [{"email": to}]}], "from": {"email": _setting("OPERATOR_SIGNUP_MAIL_FROM"), "name": msg["from_name"]},
            "subject": msg["subject"], "content": [{"type": "text/plain", "value": msg["text"]}] + ([{"type": "text/html", "value": msg["html"]}] if msg.get("html") else []),
            # the link carries a single-use token: click tracking would rewrite it and pass it through the provider's redirect
            "tracking_settings": {"click_tracking": {"enable": False, "enable_text": False}, "open_tracking": {"enable": False}}}
    try:
        r = net.request("POST", "https://api.sendgrid.com/v3/mail/send", json=body, attempts=1,
                        headers={"Authorization": f"Bearer {_setting('OPERATOR_SIGNUP_MAIL_SENDGRID_KEY')}"})
    except net.LiveError as e:
        if e.status is None: return _not_accepted("sendgrid", "the provider did not answer; whether it took the message is unknown", unknown=True)
        return _not_accepted("sendgrid", f"the provider refused the message (HTTP {e.status})", config=e.status in (401, 403))
    if r.status_code != 202: return _not_accepted("sendgrid", f"unexpected provider answer (HTTP {r.status_code})", config=r.status_code in (401, 403))
    return {"provider": "sendgrid", "accepted": True, "delivered": False, "message_id": r.headers.get("x-message-id")}

def _send_smtp(to, msg):
    import smtplib, ssl
    from email.message import EmailMessage
    from email.utils import formataddr
    m = EmailMessage(); m["Subject"] = msg["subject"]; m["From"] = formataddr((msg["from_name"], _setting("OPERATOR_SIGNUP_MAIL_FROM"))); m["To"] = to
    m.set_content(msg["text"])
    if msg.get("html"): m.add_alternative(msg["html"], subtype="html")
    host, user, pw = _setting("OPERATOR_SIGNUP_MAIL_SMTP_HOST"), _setting("OPERATOR_SIGNUP_MAIL_SMTP_USER"), _setting("OPERATOR_SIGNUP_MAIL_SMTP_PASSWORD")
    port = int(_setting("OPERATOR_SIGNUP_MAIL_SMTP_PORT") or 587)
    try:
        ctx = ssl.create_default_context()
        s = smtplib.SMTP_SSL(host, port, timeout=30, context=ctx) if port == 465 else smtplib.SMTP(host, port, timeout=30)
        try:
            if port != 465: s.starttls(context=ctx)   # never sends the login or the token in the clear
            if user: s.login(user, pw)
            refused = s.send_message(m)
        finally:
            try: s.quit()
            except Exception: pass
    except smtplib.SMTPServerDisconnected as e:
        return _not_accepted("smtp", f"the mail server connection failed ({type(e).__name__}); whether it took the message is unknown", unknown=True)
    except smtplib.SMTPAuthenticationError as e:   # our login was refused: a settings problem, not this address
        return _not_accepted("smtp", f"the mail server refused our login ({type(e).__name__})", config=True)
    except smtplib.SMTPException as e:   # a subclass of OSError, so it has to come first
        return _not_accepted("smtp", f"the mail server refused the message ({type(e).__name__})")
    except OSError as e:
        return _not_accepted("smtp", f"the mail server connection failed ({type(e).__name__}); whether it took the message is unknown", unknown=True)
    if refused: return _not_accepted("smtp", "the mail server refused this recipient")
    return {"provider": "smtp", "accepted": True, "delivered": False, "message_id": m.get("Message-ID")}

def _default_provider(kind, to, token_or_link, tenant_hint=""):
    st = provider_status()
    if not st["configured"]:
        raise NotConfigured("OPERATOR_SIGNUP_MAIL=provider but these settings are missing: " + ", ".join(st["missing"]) + "; nothing was sent")
    msg = compose(kind, token_or_link)
    return (_send_sendgrid if st["provider"] == "sendgrid" else _send_smtp)(to, msg)

def _host(u):
    from urllib.parse import urlsplit
    try: return (urlsplit(str(u or "")).hostname or "").lower()
    except ValueError: return ""

def _env_base_ok(b):
    """OPERATOR_PUBLIC_URL counts for mail only when it is https and its host is the canonical one or an allowed host."""
    if not b.startswith("https://"): return False
    h = _host(b)
    if not h: return False
    if h == _host(config.CANONICAL_PUBLIC_URL): return True
    try:
        from . import oauth_connect
        return oauth_connect.host_allowed(h)
    except Exception: return False

def mail_base(request=None):
    """F-1: the absolute https origin for every platform mail link, or "" when there is none (then a real send is refused).
    OPERATOR_PUBLIC_URL when it is https on an allowed host; else in production the canonical constant (Render terminates TLS, so the
    request itself says http); else (dev and tests) the request base when it is https. Never reads or changes any env value beyond that."""
    env_b = (os.environ.get("OPERATOR_PUBLIC_URL") or "").strip().rstrip("/")
    if _env_base_ok(env_b): return env_b
    if is_production(): return config.CANONICAL_PUBLIC_URL
    try:
        from . import oauth_connect
        b = (oauth_connect.public_base(request) or "").rstrip("/")
    except Exception: b = ""
    return b if b.startswith("https://") and _host(b) else ""

def link_ok(link):
    """A link a real mail may carry: absolute https with a host, no whitespace; in production on the mail base's host only."""
    s = str(link or "")
    if not s.startswith("https://") or any(c.isspace() for c in s) or len(s) > 900: return False
    h = _host(s)
    if not h: return False
    return h == _host(mail_base()) if is_production() else True

def link_base_status():
    """Owner health line (F-1): whether mail links are absolute https, and the host. Never a token, never an env value beyond the host."""
    b = mail_base()
    return {"absolute_https": b.startswith("https://"), "host": _host(b) or None}

def link_for(kind, token, request=None):
    """The link the message carries: <mail_base>/?token=... When there is no https base the relative path comes back (the dev outbox only);
    send() refuses to hand a relative or http link to a real provider."""
    base = mail_base(request)
    path = f"/?token={token}"   # master I-1: the token rides in ?token= only; the door opens the verify step from it
    return (base + path) if base else path

def signin_link(request=None):
    """F-010: the plain sign-in page (no token) for the 'you already have an account' email."""
    base = mail_base(request)
    return (base + "/#/signin") if base else "/#/signin"

def compose(kind, link):
    """The authorised message text for a sign-up or reset link (addendum section 1: platform mail names the product exactly "MBang AI";
    it never uses a member's business name or a person's name as the sender, and never claims delivery). Plain text, no tracking."""
    if kind not in KINDS: raise ValueError("kind must be signup, reset or exists")
    b = config.PRODUCT_BRAND
    if kind == "exists":
        subject = f"You already have an {b} account"
        lines = ["Hi,", "", f"Someone (hopefully you) tried to create a new {b} account with this email address, but it already has one.",
                 "Sign in here, or choose \"Forgot password\" on that page if you need a new one:", "", str(link), "",
                 "If this wasn't you, ignore this email: nothing has changed.", "", f"{b}"]
    elif kind == "signup":
        subject = f"Finish creating your {b} account"
        lines = [f"Hi,", "", f"Someone (hopefully you) started creating an {b} account with this email address.",
                 "Open this link to finish. It works once and expires soon:", "", str(link), "",
                 "If this wasn't you, ignore this email and no account will be created.", "", f"{b}",
                 f"{b} is an AI assistant for coaching businesses. It drafts; nothing is sent from your account without your approval."]
    else:
        subject = f"Reset your {b} password"
        lines = [f"Hi,", "", f"Someone asked to reset the password for the {b} account linked to this email address.",
                 "Open this link to choose a new password. It works once and expires soon:", "", str(link), "",
                 "If this wasn't you, ignore this email: your password stays the same.", "", f"{b}"]
    return {"subject": subject, "text": chr(10).join(lines), "from_name": b, "html": _html(kind, link, b)}

def _operator_footer():
    """CM d2: the trader identity in the platform email footer, only once it is really set (never a placeholder)."""
    try:
        from . import legal
        d = legal.details(); ent = d.get("OPERATOR_LEGAL_ENTITY") or ""; addr = d.get("OPERATOR_LEGAL_ADDRESS") or ""
        if legal._is_placeholder(ent): return ""
        return f", operated by {ent}" + ("" if legal._is_placeholder(addr) else f", {addr}")
    except Exception: return ""

def _html(kind, link, b):
    """Master I-1: one clear button ("Finish creating your account" / "Choose a new password"); the plain link stays underneath for mail
    apps that block buttons. No images, no tracking pixels."""
    import html as H
    l = H.escape(str(link), quote=True)
    if kind == "exists":
        head, intro, btn, foot = (f"You already have an {b} account", f"Someone (hopefully you) tried to create a new {b} account with this email address, "
                                  "but it already has one. Sign in, or choose \"Forgot password\" on that page.", "Sign in",
                                  "If this wasn't you, ignore this email: nothing has changed.")
    elif kind == "signup":
        head, intro, btn, foot = (f"Finish creating your {b} account", f"Someone (hopefully you) started creating an {b} account with this email address. "
                                  "The button works once and expires soon.", "Finish creating your account", "If this wasn't you, ignore this email and no account will be created.")
    else:
        head, intro, btn, foot = (f"Reset your {b} password", f"Someone asked to reset the password for the {b} account linked to this email address. "
                                  "The button works once and expires soon.", "Choose a new password", "If this wasn't you, ignore this email: your password stays the same.")
    return ('<!doctype html><html><body style="margin:0;background:#f6f6f4;font-family:-apple-system,Segoe UI,Helvetica,Arial,sans-serif;color:#1a1a1a">'
            '<table role="presentation" width="100%" cellpadding="0" cellspacing="0"><tr><td align="center" style="padding:32px 16px">'
            '<table role="presentation" width="100%" style="max-width:520px;background:#fff;border-radius:12px;padding:28px"><tr><td>'
            f'<h1 style="font-size:20px;margin:0 0 12px">{H.escape(head)}</h1>'
            f'<p style="font-size:15px;line-height:1.5;margin:0 0 20px">{H.escape(intro)}</p>'
            # F-1: a bulletproof table-cell button (colour on the <td>, padding on the <a>), so the whole button is one real link
            '<table role="presentation" cellpadding="0" cellspacing="0" style="margin:0 0 24px"><tr>'
            '<td align="center" bgcolor="#1a1a1a" style="background:#1a1a1a;border-radius:8px">'
            f'<a href="{l}" target="_blank" rel="noopener" style="display:inline-block;padding:12px 20px;color:#ffffff;text-decoration:none;font-weight:600;font-size:15px;border-radius:8px">{H.escape(btn)}</a>'
            '</td></tr></table>'
            f'<p style="font-size:13px;line-height:1.5;color:#555;margin:0 0 8px">Button not working? Open this link:<br><a href="{l}" target="_blank" rel="noopener" style="word-break:break-all;color:#1a1a1a">{l}</a></p>'
            f'<p style="font-size:13px;line-height:1.5;color:#555;margin:16px 0 0">{H.escape(foot)}</p>'
            f'<p style="font-size:12px;color:#888;margin:20px 0 0">{H.escape(b + _operator_footer())}</p>'
            '</td></tr></table></td></tr></table></body></html>')

def _suppress_db():
    from . import db
    db.x("CREATE TABLE IF NOT EXISTS signup_mail_suppressed(email TEXT PRIMARY KEY, reason TEXT, at REAL)")
    return db

def suppressed(email):
    """The provider told us this address bounced or complained. A security email is still never sent to it twice."""
    r = _suppress_db().q("SELECT reason FROM signup_mail_suppressed WHERE email=?", (str(email or "").strip().lower(),), one=True)
    return r["reason"] if r else None

def verify_event_signature(public_key_b64, ts, raw: bytes, signature_b64):
    """SendGrid's signed Event Webhook: ECDSA P-256 with SHA-256 over <timestamp><raw body>. No key, no entry. Five-minute window."""
    import base64
    from cryptography.exceptions import InvalidSignature
    from cryptography.hazmat.primitives import hashes, serialization
    from cryptography.hazmat.primitives.asymmetric import ec
    if not public_key_b64 or not ts or not signature_b64: return False
    try:
        if abs(time.time() - float(ts)) > 300: return False
        key = serialization.load_der_public_key(base64.b64decode(public_key_b64))
        key.verify(base64.b64decode(signature_b64), str(ts).encode() + raw, ec.ECDSA(hashes.SHA256()))
        return True
    except (InvalidSignature, ValueError, TypeError): return False

STOP_EVENTS = {"bounce": "bounced", "blocked": "bounced", "dropped": "dropped", "spamreport": "complained"}
def record_events(events):
    """Applies a verified provider event batch. Only a hard outcome suppresses an address: a delivered or opened event changes nothing here."""
    n = 0; db = _suppress_db()
    for e in (events or [])[:1000]:
        reason = STOP_EVENTS.get(str((e or {}).get("event") or "").lower()); email = str((e or {}).get("email") or "").strip().lower()
        if not reason or "@" not in email: continue
        db.x("INSERT OR REPLACE INTO signup_mail_suppressed(email,reason,at) VALUES(?,?,?)", (email, reason, time.time())); n += 1
    return {"suppressed": n}

def send(kind, to, token_or_link, tenant_hint=""):
    """Hand a single-use token (or the link carrying it) to the configured transport. Returns a truthful delivery dict."""
    if kind not in KINDS: raise ValueError("kind must be signup, reset or exists")
    if not isinstance(to, str) or not re.match(r"^[^@\s]+@[^@\s]+\.[^@\s]+$", to): raise ValueError("bad recipient")
    why = suppressed(to)
    if why: return {"transport": transport(), "delivered": False, "reason": f"this address {why} before, so nothing was sent"}
    tr = transport()
    if tr == "off":
        return {"transport": "off", "delivered": False, "reason": "mail not configured"}
    if tr == "dev":
        if is_production(): return {"transport": "off", "delivered": False, "reason": "dev transport refused in production"}
        msg = compose(kind, token_or_link)
        line = {"label": "DEV ONLY - not delivered", "kind": kind, "to": to, "token_or_link": token_or_link, "tenant_hint": str(tenant_hint or "")[:80], "at": time.time(),
                "subject": msg["subject"], "from_name": msg["from_name"], "text": msg["text"]}
        with open(outbox_path(), "a", encoding="utf-8") as f: f.write(json.dumps(line) + "\n")
        return {"transport": "dev", "delivered": False, "outbox": str(outbox_path())}
    fn = _PROVIDER["fn"] or _default_provider
    if (fn is _default_provider or is_production()) and not link_ok(token_or_link):   # F-1: never a relative or http link in a real mail
        raise NotConfigured("no absolute https address for mail links on this server; nothing was sent")
    out = fn(kind, to, token_or_link, tenant_hint)
    if not isinstance(out, dict) or "delivered" not in out:
        raise NotConfigured("mail provider returned no delivery status; treating as not sent")
    return {"transport": "provider", **out}
