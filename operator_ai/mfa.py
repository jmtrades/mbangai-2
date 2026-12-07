"""Master e3 (GA-14) / addendum c87a9f85: two-factor sign-in for every member and the owner.

TOTP (RFC 6238: HMAC-SHA1, 30-second steps, 6 digits, standard library only) plus 10 one-time recovery codes.
  * The shared secret is sealed with the workspace vault key (connections._seal: AES-256-GCM, tenant as associated data); recovery
    codes are stored only as salted hashes. Neither is ever returned again after enrolment.
  * Sign-in: a correct password on an account with two-factor on gets no session until a current code (or an unused recovery code)
    is given. Wrong codes count as failed sign-ins, so the existing per-username / per-IP lockout applies (auth.throttled).
  * A code is accepted once: the last used time step is stored, so a code seen over someone's shoulder can't be replayed.
  * required(u): the gate later switches (live standing approval d4, write-scope ad accounts, payout / billing email) call before
    they turn on. Nothing here sends anything or calls a provider.
"""
from __future__ import annotations

import base64
import hashlib
import hmac
import json
import secrets
import struct
import time
import urllib.parse

from fastapi import APIRouter, Body, Depends, HTTPException

from . import auth, db

STEP, DIGITS, WINDOW, N_RECOVERY = 30, 6, 1, 10
ISSUER = "MBang AI"
NEED_CODE = "Enter the 6-digit code from your authenticator app (or a recovery code)."
WRONG_CODE = "That code didn't match. Enter the newest 6-digit code from your authenticator app (or a recovery code)."   # keeps "6-digit code": the sign-in forms key off it
NEED_MFA = "Turn on two-factor sign-in first (Settings, Security)."

router = APIRouter()
auth.ACCESS["security"] = set(auth.ROLES)


# ---------------------------------------------------------------- TOTP
def new_secret():
    return base64.b32encode(secrets.token_bytes(20)).decode().rstrip("=")


def _key(secret):
    s = secret.upper().replace(" ", "")
    return base64.b32decode(s + "=" * (-len(s) % 8))


def code_at(secret, step):
    h = hmac.new(_key(secret), struct.pack(">Q", int(step)), hashlib.sha1).digest()
    o = h[-1] & 0x0F
    return str((struct.unpack(">I", h[o:o + 4])[0] & 0x7FFFFFFF) % (10 ** DIGITS)).zfill(DIGITS)


def now_code(secret, now=None):
    return code_at(secret, int((now if now is not None else time.time()) // STEP))


def match_step(secret, code, now=None):
    """The time step a code belongs to (within +-WINDOW steps), or None."""
    c = "".join(ch for ch in str(code or "") if ch.isdigit())
    if len(c) != DIGITS: return None
    t = int((now if now is not None else time.time()) // STEP)
    for s in range(t - WINDOW, t + WINDOW + 1):
        if hmac.compare_digest(code_at(secret, s), c): return s
    return None


def otpauth_uri(secret, account):
    label = urllib.parse.quote(f"{ISSUER}:{account}")
    return f"otpauth://totp/{label}?secret={secret}&issuer={urllib.parse.quote(ISSUER)}&algorithm=SHA1&digits={DIGITS}&period={STEP}"


# ---------------------------------------------------------------- storage
def init():
    db.x("CREATE TABLE IF NOT EXISTS mfa(user_id INTEGER PRIMARY KEY, secret TEXT, enabled INTEGER DEFAULT 0, recovery TEXT DEFAULT '[]', "
         "created REAL, last_step INTEGER DEFAULT 0)")


def _seal(secret):
    from . import connections
    return connections._seal({"totp": secret}).decode()


def _unseal(blob):
    from . import connections
    return connections._open(blob.encode())["totp"]


def _hash_rc(code, salt):
    return hashlib.sha256((salt + ":" + code.replace("-", "").lower()).encode()).hexdigest()


def _row(uid):
    init()
    return db.q("SELECT * FROM mfa WHERE user_id=?", (uid,), one=True)


def enabled(u):
    r = _row(u["id"]) if u and u.get("id") is not None else None
    return bool(r and r["enabled"])


def required(u, what="this"):
    """Raise 403 unless this account has two-factor on. For the switches master e3 gates (d4 standing approval, write-scope ad
    accounts, payout / billing email)."""
    if not enabled(u): raise HTTPException(403, NEED_MFA)
    return True


def start(u):
    """A fresh secret, waiting for the first code. Replaces an unconfirmed one; refused while two-factor is already on."""
    init()
    r = _row(u["id"])
    if r and r["enabled"]: raise ValueError("Two-factor sign-in is already on. Turn it off first to set up a new app.")
    s = new_secret()
    db.x("INSERT OR REPLACE INTO mfa(user_id, secret, enabled, recovery, created, last_step) VALUES(?,?,0,'[]',?,0)", (u["id"], _seal(s), time.time()))
    return {"secret": s, "uri": otpauth_uri(s, u.get("username") or "account")}


def confirm(u, code):
    """The first code from the app turns two-factor on and returns the 10 recovery codes (shown once)."""
    r = _row(u["id"])
    if not r: raise ValueError("Start the setup first.")
    if r["enabled"]: raise ValueError("Two-factor sign-in is already on.")
    st = match_step(_unseal(r["secret"]), code)
    if st is None: raise ValueError("That code didn't match. Check the time on your phone and try the newest code.")
    salt = secrets.token_hex(8)
    codes = ["-".join([secrets.token_hex(2), secrets.token_hex(2)]) for _ in range(N_RECOVERY)]
    rec = {"salt": salt, "hashes": [_hash_rc(c, salt) for c in codes]}
    db.x("UPDATE mfa SET enabled=1, recovery=?, last_step=? WHERE user_id=?", (json.dumps(rec), st, u["id"]))
    db.audit(u.get("username") or "", "mfa_enabled", f"user:{u['id']}", "authenticator app")
    return {"enabled": True, "recovery_codes": codes}


def verify(u, code, now=None):
    """True for a current TOTP code not used before, or an unused recovery code (which is then spent)."""
    r = _row(u["id"])
    if not r or not r["enabled"] or not code: return False
    c = str(code).strip()
    st = match_step(_unseal(r["secret"]), c, now)
    if st is not None:
        if st <= int(r["last_step"] or 0): return False   # a code works once
        db.x("UPDATE mfa SET last_step=? WHERE user_id=? AND last_step<?", (st, u["id"], st))
        return True
    try: rec = json.loads(r["recovery"] or "{}")
    except ValueError: rec = {}
    if not isinstance(rec, dict) or not rec.get("hashes"): return False
    h = _hash_rc(c, rec["salt"])
    if h not in rec["hashes"]: return False
    rec["hashes"] = [x for x in rec["hashes"] if x != h]
    db.x("UPDATE mfa SET recovery=? WHERE user_id=?", (json.dumps(rec), u["id"]))
    db.audit(u.get("username") or "", "mfa_recovery_code_used", f"user:{u['id']}", f"{len(rec['hashes'])} left")
    return True


def disable(u, code):
    if not verify(u, code): raise ValueError("That code didn't match.")
    db.x("DELETE FROM mfa WHERE user_id=?", (u["id"],))
    db.audit(u.get("username") or "", "mfa_disabled", f"user:{u['id']}", "")
    return {"enabled": False}


def status(u):
    r = _row(u["id"])
    left = 0
    if r and r["enabled"]:
        try: left = len(json.loads(r["recovery"] or "{}").get("hashes") or [])
        except (ValueError, AttributeError): left = 0
    return {"enabled": bool(r and r["enabled"]), "pending": bool(r and not r["enabled"]), "recovery_left": left}


def gate_login(username, password, code):
    """auth.check + the second factor. -> (user row or None, needs_code: bool)."""
    u = auth.check(username, password)
    if not u: return None, False
    if not enabled(u): return u, False
    if not code: return None, True
    return (u, False) if verify(u, code) else (None, True)


# ---------------------------------------------------------------- routes (Settings -> Security)
_ME = auth.require("security")   # every signed-in role (auth.ACCESS["security"] = all roles)


def _v(fn, *a):
    try: return fn(*a)
    except ValueError as e: raise HTTPException(400, str(e))


@router.get("/api/security/mfa")
def mfa_status(u=Depends(_ME)):
    return status(u)


@router.post("/api/security/mfa/start")
def mfa_start(u=Depends(_ME)):
    return _v(start, u)


@router.post("/api/security/mfa/confirm")
def mfa_confirm(p: dict = Body(...), u=Depends(_ME)):
    return _v(confirm, u, str(p.get("code") or ""))


@router.post("/api/security/mfa/disable")
def mfa_disable(p: dict = Body(...), u=Depends(_ME)):
    return _v(disable, u, str(p.get("code") or ""))


_NAME_RX = __import__("re").compile(r"^[^\W\d_][^\W\d_ .'-]*(?:[ .'-]+[^\W\d_]+)*\.?$", __import__("re").UNICODE)


@router.get("/api/me/name")
def get_display_name(u=Depends(_ME)):
    """JI-11: the signed-in user's own name (what the greeting uses)."""
    r = db.q("SELECT display FROM users WHERE username=?", (u["username"],), one=True)
    from . import office
    name = (r or {}).get("display") or ""
    return {"name": name, "greeting_name": office.given_name({**u, "display": name})}


@router.post("/api/me/name")
def set_display_name(p: dict = Body(...), u=Depends(_ME)):
    """c87 P2-5 / JI-11: the name the app greets you with ("Good morning, Junior."). Letters, spaces, hyphens and apostrophes; 1-60
    characters; only your own (naming another user is 403); audited. Invalid -> 422."""
    if p.get("username") not in (None, "", u["username"]): raise HTTPException(403, "You can only change your own name.")
    raw = str(p.get("name") or "")
    name = " ".join(raw.split())
    if not name or len(name) > 60 or not _NAME_RX.match(name): raise HTTPException(422, "Use your name: letters, spaces, hyphens or apostrophes, up to 60 characters.")
    db.x("UPDATE users SET display=? WHERE username=?", (name, u["username"]))
    db.audit(u["username"], "display_name_changed", f"user:{u['username']}", "")
    from . import office
    return {"ok": True, "display": name, "greeting_name": office.given_name({**u, "display": name})}
