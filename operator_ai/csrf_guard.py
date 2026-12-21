"""Launch day P0-09: CSRF guard for every state-changing request that rides on a session cookie.

A browser attaches the session cookie to any request aimed at the app, also one started by another site. So a write
(POST / PUT / PATCH / DELETE) under /api/, /t/ or /mcp that carries a session cookie is let through only when BOTH hold:
  1. it comes from the app: the Origin header (or, without one, the Referer) is the app's own origin or one of ALLOWED_ORIGINS,
     and Sec-Fetch-Site does not say cross-site. A browser always sends Origin on a cross-site write, so a request with neither
     Origin nor Referer is not a browser's cross-site request; the token below still has to be right.
  2. it carries the double-submit token: the value of the opai_csrf cookie, echoed in the X-CSRF-Token header. Another site can
     make the browser send the cookie, but it can neither read it nor set that header.
Anything else is answered 403 {"code": "csrf"} before the route runs.

Not checked here, on purpose:
  - reads (GET / HEAD / OPTIONS);
  - requests without a session cookie: anonymous forms, sign-in and sign-up, clients that send the session in x-session or a
    bearer token. There is no ambient login for another site to use;
  - EXEMPT paths: signed webhooks and provider callbacks (judged by their own signature check only) and the public endpoints
    that outside pages post to by design (chat widget, lead-magnet mini, the unsubscribe link in an email).

The token cookie is handed out with the session: on the answer that sets a session cookie, and on the first request that has a
session but no token yet. It is readable by the app's own script (not HttpOnly), SameSite=Lax, Secure wherever the session is."""
import hmac
import re
import secrets
from urllib.parse import urlsplit

from starlette.responses import JSONResponse

COOKIE = "opai_csrf"
HEADER = "x-csrf-token"
TTL = 30 * 86400
MIN_LEN = 32
ALLOWED_ORIGINS = ("https://mbangai.com", "https://www.mbangai.com")
UNSAFE = ("POST", "PUT", "PATCH", "DELETE")
GUARDED = ("/api/", "/t/", "/mcp")
OWN_SOURCE_CHECK = ("/api/browser/",)
SESSION_COOKIES = ("opai_session",)
SESSION_COOKIE_PREFIXES = ("opai_t_",)
EXEMPT = re.compile(
    r"^(?:/api/billing/stripe/webhook|/api/payments/mock/webhook|/api/higgsfield/webhook|/api/mail/events/[^/]+"
    r"|/api/channels/[a-z0-9_-]+/(?:webhook(?:/[^/]+)?|inbound|events)|/api/webhooks/.+"
    r"|/t/[^/]+/webhooks/.+|/api/public/.+|/api/widget/.+|/api/mini/.+)$")
# security-audit S-04: /api/growth/followup/<sid>/webhook was exempt, but it is the signed-in member's SETTINGS route (it sets where
# lead rows are delivered), not an inbound webhook, so it now needs the token like every other session write.
REFUSED = "This request didn't come from the app, so it was refused. Refresh the page and try again."
_HEADERS = {"Cache-Control": "no-store", "Content-Security-Policy": "default-src 'none'; frame-ancestors 'none'",
            "X-Frame-Options": "SAMEORIGIN", "Referrer-Policy": "strict-origin-when-cross-origin", "X-Content-Type-Options": "nosniff"}


def has_session_cookie(cookies):
    return any(k in SESSION_COOKIES or k.startswith(SESSION_COOKIE_PREFIXES) for k in cookies)


def _own_origin(request):
    host = (request.headers.get("host") or "").strip().lower()
    if not host: return ""
    proto = (request.headers.get("x-forwarded-proto") or "").split(",")[0].strip().lower() or request.url.scheme
    return f"{proto}://{host}"


def _origin_of(url):
    try:
        u = urlsplit(url)
        return f"{u.scheme}://{u.netloc}".lower() if u.scheme and u.netloc else ""
    except Exception:
        return ""


def origin_ok(request):
    """True when the request names the app itself as its source, or names no source at all (not a browser's cross-site write)."""
    if (request.headers.get("sec-fetch-site") or "").strip().lower() == "cross-site": return False
    src = request.headers.get("origin")
    if src is None:
        ref = request.headers.get("referer")
        if ref is None: return True
        src = _origin_of(ref)
    src = src.strip().lower().rstrip("/")
    if not src or src == "null": return False
    return src in ALLOWED_ORIGINS or src == _own_origin(request)


def token_ok(request):
    c = request.cookies.get(COOKIE) or ""
    h = request.headers.get(HEADER) or ""
    return len(c) >= MIN_LEN and len(h) == len(c) and hmac.compare_digest(c.encode(), h.encode())


def guarded(request):
    """True when this request must pass the check."""
    if request.method.upper() not in UNSAFE: return False
    path = request.url.path
    if not path.startswith(GUARDED) or EXEMPT.match(path): return False
    return has_session_cookie(request.cookies)


def _sets_session(resp):
    for k, v in resp.headers.raw:
        if k.lower() != b"set-cookie": continue
        name, _, rest = v.decode("latin-1").partition("=")
        if (name in SESSION_COOKIES or name.startswith(SESSION_COOKIE_PREFIXES)) and rest.split(";")[0].strip('"'):
            if not re.search(r"max-age=0\b", rest, flags=re.I): return True
    return False


def _hand_out(request, resp):
    """Give the browser its token with the session. Never to an anonymous visitor."""
    if len(request.cookies.get(COOKIE) or "") >= MIN_LEN: return
    if not (has_session_cookie(request.cookies) or _sets_session(resp)): return
    from . import auth
    resp.set_cookie(COOKIE, secrets.token_urlsafe(32), max_age=TTL, path="/", httponly=False, samesite="lax", secure=auth.COOKIE_SECURE)


def arm_client(client):
    """For the repo's own tools that drive the app with a cookie session (gates, sweeps, smoke scripts): give an httpx / test
    client the token pair the web app would have, so its writes pass. Returns the client."""
    tok = secrets.token_urlsafe(32)
    client.cookies.set(COOKIE, tok)
    client.headers[HEADER] = tok
    return client


class _TokenMiddleware:
    """Skip response wrapping only when both original checks are no-ops."""

    def __init__(self, app, dispatch):
        from starlette.middleware.base import BaseHTTPMiddleware
        self.app = app
        self.checked = BaseHTTPMiddleware(app, dispatch=dispatch)

    async def __call__(self, scope, receive, send):
        if scope["type"] == "http" and scope["method"] in ("GET", "HEAD"):
            from starlette.requests import Request
            if len(Request(scope).cookies.get(COOKIE) or "") >= MIN_LEN:
                return await self.app(scope, receive, send)
        return await self.checked(scope, receive, send)


def install(app):
    async def _csrf_guard(request, call_next):
        # /api/browser/ routes run their own, stricter source check (a missing Origin is refused too) and answer with their own
        # error code, so the source half is left to them; the token is still required here.
        if guarded(request) and not (token_ok(request) and (origin_ok(request) or request.url.path.startswith(OWN_SOURCE_CHECK))):   # the request log (outside this) records the 403
            return JSONResponse({"detail": REFUSED, "code": "csrf"}, status_code=403, headers=_HEADERS)
        resp = await call_next(request)
        try: _hand_out(request, resp)
        except Exception: pass
        return resp
    app.add_middleware(_TokenMiddleware, dispatch=_csrf_guard)
