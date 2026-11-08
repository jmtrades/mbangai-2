"""Mail boundary for sign-up verification and password-reset links (P18). The ONLY place a verification token leaves the process.

Transports (env OPERATOR_SIGNUP_MAIL, default "off"):
  off       nothing is sent. Returns {"transport": "off", "delivered": False, "reason": "mail not configured"}. The caller still answers
            the visitor neutrally and leaves the owner an in-app notice that mail is not configured.
  dev       local development and tests only: appends one labelled JSON line to <OPERATOR_DATA_DIR>/outbox/signup_mail.jsonl and
            returns {"transport": "dev", "delivered": False}. Nothing leaves the machine. Refused in production.
  provider  a real, verified provider. NOT wired here: send() raises NotConfigured so no caller can ever believe a message went out.
            A later package may register one with set_provider(fn); the function must return a truthful {"delivered": bool, ...}.

Rules: the token is never logged (the outbox line in dev mode is the one deliberate exception, and it is labelled DEV); callers store
only its sha256; delivered=True is never fabricated."""
import json, os, re, time
from pathlib import Path
from . import config

KINDS = ("signup", "reset")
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

def dev_tokens_visible():
    """Only a non-production process with the dev transport may echo a token in an API response (labelled dev)."""
    return transport() == "dev" and not is_production()

def outbox_path() -> Path:
    d = Path(config.DATA_DIR) / "outbox"; d.mkdir(parents=True, exist_ok=True)
    return d / "signup_mail.jsonl"

def set_provider(fn):
    """Register a verified provider callable(kind, to, token_or_link, tenant_hint) -> {"delivered": bool, ...}. None unregisters."""
    _PROVIDER["fn"] = fn

def link_for(kind, token, request=None):
    """The link the message carries. Public base from OPERATOR_PUBLIC_URL / tunnel when known; else a relative path the door understands."""
    base = ""
    try:
        from . import oauth_connect
        base = (oauth_connect.public_base(request) or "").rstrip("/")
    except Exception: base = ""
    path = f"/?token={token}#/verify"
    return (base + path) if base.startswith("https://") else path

def compose(kind, link):
    """The authorised message text for a sign-up or reset link (addendum section 1: platform mail names the product exactly "MBang AI";
    it never uses a member's business name or a person's name as the sender, and never claims delivery). Plain text, no tracking."""
    if kind not in KINDS: raise ValueError("kind must be signup or reset")
    b = config.PRODUCT_BRAND
    if kind == "signup":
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
    return {"subject": subject, "text": chr(10).join(lines), "from_name": b}

def send(kind, to, token_or_link, tenant_hint=""):
    """Hand a single-use token (or the link carrying it) to the configured transport. Returns a truthful delivery dict."""
    if kind not in KINDS: raise ValueError("kind must be signup or reset")
    if not isinstance(to, str) or not re.match(r"^[^@\s]+@[^@\s]+\.[^@\s]+$", to): raise ValueError("bad recipient")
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
    fn = _PROVIDER["fn"]
    if fn is None:
        raise NotConfigured("OPERATOR_SIGNUP_MAIL=provider but no verified mail provider is wired; nothing was sent")
    out = fn(kind, to, token_or_link, tenant_hint)
    if not isinstance(out, dict) or "delivered" not in out:
        raise NotConfigured("mail provider returned no delivery status; treating as not sent")
    return {"transport": "provider", **out}
