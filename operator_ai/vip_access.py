"""Complimentary full access and the owner's Google sign-in (Junior, 11 Dec 2026).

1. VIP_UNLIMITED_EMAILS: a member workspace whose sign-in email is on this list is treated as a paid member without a Whop purchase
   (paywall.tenant_paid -> True, so the programme voice applies too) and never runs short of credits (credits._charged keeps its
   wallet topped up with a labelled complimentary grant; usage is still recorded in the ledger). It stays an ordinary member
   ("client") workspace: no platform-owner console, no owner data.
2. OWNER_GOOGLE_EMAIL: the platform owner's own Google address may use "Continue with Google" to reach the platform owner account
   (google_signin.callback). Exact address only (case-insensitive), Google-verified only, first Google account (sub) pinned, and an
   owner account with two-factor on is still refused (it signs in with its password and code, as before).

Nothing here sends anything to anyone."""
import threading, time

VIP_UNLIMITED_EMAILS = frozenset({
    "growthconsultantmbang@gmail.com",
    # Test account for signed-in live checks. Revert this line when that testing is done.
    "growthops+realtest20261212@mail.grokbot.com",
})
OWNER_GOOGLE_EMAIL = "jmtrades1990@gmail.com"

TTL_S = 30.0
_LOCK = threading.Lock()
_CACHE: dict = {}


def norm(email):
    return str(email or "").strip().lower()


def is_vip_email(email):
    return norm(email) in VIP_UNLIMITED_EMAILS


def is_owner_google_email(email):
    return bool(email) and norm(email) == OWNER_GOOGLE_EMAIL


def invalidate():
    with _LOCK: _CACHE.clear()


def vip_tids():
    """The workspace ids the VIP addresses sign in to (registry `logins`), cached for TTL_S. A failed read counts as none (no free access
    is ever granted on an error)."""
    now = time.time()
    with _LOCK:
        hit = _CACHE.get("tids")
        if hit and hit[1] > now: return hit[0]
    out = set()
    try:
        from . import tenancy
        for e in VIP_UNLIMITED_EMAILS:
            r = tenancy.reg_exec("SELECT tid FROM logins WHERE username=?", (e,), one=True)
            if r and r.get("tid"): out.add(str(r["tid"]))
    except Exception:
        return frozenset()
    out = frozenset(out)
    with _LOCK: _CACHE["tids"] = (out, now + TTL_S)
    return out


def is_vip_tenant(t):
    """True for an active member (client) workspace that belongs to a VIP address. Never for the owner workspace."""
    if not t or not isinstance(t, dict) or t.get("kind") != "client": return False
    tid = str(t.get("id") or "")
    return bool(tid) and tid in vip_tids()
