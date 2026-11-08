"""Viewer / control authorisation for the member computer beside chat (addendum section 9).

The sign-in cookie alone never opens a screen. Frames need a SHORT-LIVED viewer token minted for exactly one
(tenant, member, session, sign-in session, session epoch) and expiring after VIEW_TTL_S; control additionally needs the student's
lease (browser_session). Every state-changing or token-minting request must come from this app's own origin (Origin, else Referer)
when the request is authenticated by the cookie (a cross-site page can make the browser send the cookie; it can't forge Origin).
Requests authenticated by an explicit X-Session header (API clients) can't be forged cross-site and skip the origin rule.

Tokens: base64url(JSON payload) "." base64url(HMAC-SHA256). The key is 32 random bytes in DATA_DIR/run/viewer_token.key (0600),
shared by every worker on the box; deleting it revokes every outstanding token. Payload carries only ids, hashes and times, never
the sign-in token itself (its sha256 prefix binds the viewer token to that sign-in)."""
from __future__ import annotations
import base64, hashlib, hmac, json, os, secrets, threading, time, urllib.parse

VIEW_TTL_S = float(os.environ.get("OPERATOR_VIEWER_TOKEN_TTL_S", "90"))
_KEY: dict = {}; _KL = threading.Lock()


class ViewerTokenError(Exception):
    def __init__(self, code, msg):
        super().__init__(msg); self.code, self.msg = code, msg


def _key() -> bytes:
    from .. import config
    f = config.DATA_DIR / "run" / "viewer_token.key"
    with _KL:
        k = _KEY.get(str(f))
        if k and f.exists(): return k
        f.parent.mkdir(parents=True, exist_ok=True)
        if not f.exists():
            fd = os.open(str(f), os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
            try: os.write(fd, secrets.token_bytes(32))
            finally: os.close(fd)
        k = f.read_bytes()
        if len(k) < 32: raise ViewerTokenError("key_unavailable", "viewer key unreadable")
        _KEY[str(f)] = k; return k


def _b64(b: bytes) -> str: return base64.urlsafe_b64encode(b).decode().rstrip("=")
def _unb64(s: str) -> bytes: return base64.urlsafe_b64decode(s + "=" * (-len(s) % 4))
def auth_hash(auth_session) -> str: return hashlib.sha256(str(auth_session or "").encode()).hexdigest()[:32]


def mint(kind, tenant, username, sid, auth_session, epoch=0, ttl_s=None, now=None):
    now = now or time.time(); exp = now + float(ttl_s or VIEW_TTL_S)
    p = {"k": kind, "t": tenant, "u": username, "s": sid, "a": auth_hash(auth_session), "e": int(epoch), "x": round(exp, 3), "n": secrets.token_hex(6)}
    body = _b64(json.dumps(p, separators=(",", ":"), sort_keys=True).encode())
    sig = _b64(hmac.new(_key(), body.encode(), hashlib.sha256).digest())
    return f"{body}.{sig}", exp


def verify(token, kind, tenant, username, sid, auth_session, epoch=0, now=None) -> dict:
    """Raises ViewerTokenError(code) unless the token was minted by this server for exactly this kind/tenant/member/session/sign-in/epoch
    and has not expired. Codes: missing, malformed, bad_signature, expired, wrong_scope, revoked."""
    if not token or not isinstance(token, str) or len(token) > 2000: raise ViewerTokenError("missing", "A viewer token is required.")
    try: body, sig = token.split(".", 1)
    except ValueError: raise ViewerTokenError("malformed", "Bad viewer token.")
    want = _b64(hmac.new(_key(), body.encode(), hashlib.sha256).digest())
    if not hmac.compare_digest(want, sig): raise ViewerTokenError("bad_signature", "Bad viewer token.")
    try: p = json.loads(_unb64(body))
    except Exception: raise ViewerTokenError("malformed", "Bad viewer token.")
    if (now or time.time()) > float(p.get("x") or 0): raise ViewerTokenError("expired", "The viewer token expired; the pane gets a new one.")
    if p.get("k") != kind or p.get("t") != tenant or p.get("u") != username or p.get("s") != sid or not hmac.compare_digest(str(p.get("a")), auth_hash(auth_session)):
        raise ViewerTokenError("wrong_scope", "That viewer token is for another screen or sign-in.")
    if int(p.get("e", -1)) != int(epoch): raise ViewerTokenError("revoked", "That viewer token was revoked.")
    return p


# ------------------------------------------------------------------ origin check (CSRF / cross-site control)
def _origin_of(u):
    try:
        s = urllib.parse.urlsplit(u)
        return f"{s.scheme}://{s.netloc}".lower() if s.scheme and s.netloc else None
    except Exception: return None


def allowed_origins(request) -> set:
    h = request.headers
    host = h.get("x-forwarded-host") or h.get("host") or request.url.netloc
    schemes = {request.url.scheme, (h.get("x-forwarded-proto") or "").split(",")[0].strip()} - {""}
    out = {f"{sc}://{host}".lower() for sc in schemes}
    for o in (os.environ.get("OPERATOR_ALLOWED_ORIGINS") or "").split(","):
        o = o.strip().rstrip("/").lower()
        if o: out.add(o)
    return out


def origin_check(request) -> tuple[bool, str]:
    """(ok, why). Cookie-authenticated requests must carry this app's own Origin (or, without Origin, Referer)."""
    if request.headers.get("x-session") and not request.cookies.get("opai_session"): return True, "header_auth"
    allowed = allowed_origins(request)
    o = request.headers.get("origin")
    if o is not None:
        return (o.strip().rstrip("/").lower() in allowed, "origin")
    r = request.headers.get("referer")
    if r: return (_origin_of(r) in allowed, "referer")
    return False, "missing"
