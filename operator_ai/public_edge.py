"""Stress test 12 Nov 2026 (C5/C6): the public host (Render serves the app directly, not through public_proxy.py) now gets
the same edge rules the proxy gave the old tunnel set-up:
  - /docs, /redoc and /openapi.json are 404 on the public host (OPERATOR_PUBLIC_DOCS=1 re-opens them; local dev keeps them)
  - HSTS on every HTTPS answer, nosniff by default
  - a branded HTML 404 for browser visits to unknown pages, and friendly redirects for the obvious ones (/login, /signup, /pricing)
"""
import os
from starlette.responses import HTMLResponse, JSONResponse, RedirectResponse

DOCS = ("/docs", "/docs/oauth2-redirect", "/redoc", "/openapi.json")
REDIRECTS = {"/login": "/#/signin", "/signin": "/#/signin", "/sign-in": "/#/signin", "/signup": "/#/signup", "/sign-up": "/#/signup",
             "/register": "/#/signup", "/reset": "/#/reset", "/forgot-password": "/#/reset", "/terms": "/#/terms", "/privacy": "/#/privacy"}
API_PREFIX = ("/api/", "/s/", "/t/", "/w/", "/mcp", "/preview/", "/media/", "/assets/")
HSTS = "max-age=31536000"
HSTS_INCLUDE_SUBDOMAINS = False   # 29 Nov release: plain HSTS on mbangai.com; includeSubDomains stays off until every subdomain is confirmed on HTTPS
HSTS_SUBDOMAINS_ENV = "OPERATOR_HSTS_INCLUDE_SUBDOMAINS"   # the on switch: 1/true/on/yes adds includeSubDomains without a deploy


def hsts_subdomains(env=None):
    """True when includeSubDomains is sent: off unless the env name says 1/true/on/yes (or the code constant is turned on,
    in which case 0/false/off/no is the off switch)."""
    v = ((os.environ if env is None else env).get(HSTS_SUBDOMAINS_ENV) or "").strip().lower()
    if HSTS_INCLUDE_SUBDOMAINS: return v not in ("0", "false", "off", "no")
    return v in ("1", "true", "on", "yes")


def hsts():
    """The Strict-Transport-Security value: max-age plus includeSubDomains (see hsts_subdomains).
    `preload` is never added here: that is a separate, hard-to-undo decision for Junior."""
    return HSTS + ("; includeSubDomains" if hsts_subdomains() else "")


HEALTH = ("/health", "/healthz", "/ready", "/readyz", "/api/health")
# F-102 carry-over: the short probe body is built here, outside app._security_mw, so it sets the same headers itself.
PROBE_HEADERS = {"Content-Security-Policy": "default-src 'none'; frame-ancestors 'none'", "X-Frame-Options": "SAMEORIGIN",
                 "Referrer-Policy": "strict-origin-when-cross-origin", "Permissions-Policy": "camera=(), microphone=(self), geolocation=()"}


def _user(request):
    """The signed-in user, looked up in the database the session belongs to. This middleware runs outside app._bind_db, so the
    real DB is bound here; a session in the separate demo/sample DB (db.split()) used to read as signed out (/api/config 401)."""
    from . import auth, db
    try: u = auth.current(request)
    except Exception: u = None
    if u: return u
    try:
        if not db.split() or not (request.cookies.get("opai_session") or request.headers.get("x-session")): return None
        with db.use(db.DEMO_DB):
            return auth.current(request)
    except Exception:
        return None


def _signed_in(request):
    t = request.cookies.get("opai_session") or request.headers.get("x-session") or ""
    if isinstance(t, str) and t.startswith("T."): return True   # a member workspace session (bound and checked by the app itself)
    return bool(_user(request))


def _platform_owner(request):
    u = _user(request)
    return bool(u) and u.get("role") == "owner" and not u.get("demo")


def _short(path, resp):
    """Load-balancer probe body: up/ready and the deployed commit (so a deploy can be verified). No model, ledger, budget,
    chunk counts, env, flags, secret names or scorecard."""
    import json as _j
    try:
        raw = bytes(resp.body) if hasattr(resp, "body") else b""
        if raw[:2] == b"\x1f\x8b":   # the inner app gzips; read the commit from the decompressed body
            import gzip as _gz; raw = _gz.decompress(raw)
        body = _j.loads(raw) if raw else {}
    except Exception: body = {}
    ok = 200 <= resp.status_code < 300
    if path in ("/health", "/healthz"):
        out = {"ok": ok}
        sha = str(body.get("sha") or body.get("commit") or "")[:40] if isinstance(body, dict) else ""
        if sha: out["sha"] = sha
        return out
    if path == "/api/health": return {"ok": ok}
    out = {"ready": ok}
    code = body.get("status") if isinstance(body, dict) and not ok else None
    if path == "/ready" and code in READY_STATUS:   # audit 596 items 15/24/28: WHY it is not ready, as a fixed phrase (no sizes, names or paths)
        out["status"] = code; out["reason"] = READY_STATUS[code]
    return out


READY_STATUS = {"building_index": "building index", "index_failed": "index failed to build", "storage_low": "storage low",
                "test_switch_on": "test switch on in production"}


def public_host():
    return bool(os.environ.get("RENDER")) or os.environ.get("OPERATOR_PUBLIC_EDGE") == "1"


def _html_404(brand):
    b = (brand or "").replace("<", "").replace(">", "")
    return ("<!doctype html><html lang=\"en-GB\"><head><meta charset=\"utf-8\"><meta name=\"viewport\" content=\"width=device-width, initial-scale=1\">"
            "<meta name=\"color-scheme\" content=\"dark\"><meta name=\"theme-color\" content=\"#030303\">"
            f"<meta name=\"robots\" content=\"noindex\"><title>Page not found · {b}</title></head>"
            "<body style=\"font-family:system-ui,-apple-system,Segoe UI,sans-serif;max-width:560px;margin:14vh auto;padding:0 20px;color:#ebe6da;background:#030303\">"
            f"<p style=\"font-weight:700;letter-spacing:.02em\">{b}</p><h1 style=\"font-weight:600;font-size:28px\">We couldn't find that page</h1>"
            "<p style=\"color:#b6afa1\">The link may be old or mistyped.</p><p><a href=\"/\" style=\"color:#ebe6da;text-decoration:underline\">Go to the home page</a> &nbsp;·&nbsp; "
            "<a href=\"/#/signin\" style=\"color:#ebe6da;text-decoration:underline\">Sign in</a></p></body></html>")


def _highlevel_navigation(request, response):
    """Handle a top-level connection link without changing the JSON API or replaying an OAuth callback."""
    if (request.method != "GET" or "text/html" not in request.headers.get("accept", "").lower()
            or request.headers.get("sec-fetch-mode", "navigate") != "navigate"):
        return None
    path = request.url.path
    start = path in ("/oauth/crm/start", "/api/oauth/leadconnector/start")
    callback = path in ("/oauth/crm/callback", "/api/oauth/callback/leadconnector")
    if not start and not callback:
        return None
    if response.status_code == 401:
        # A fixed marker only. Never bring a URL, old code, state or scope through sign-in.
        return RedirectResponse("/#/signin?connect=crm", 303,
                                headers={"Cache-Control": "no-store", "Referrer-Policy": "no-referrer"})
    if response.status_code in (400, 403, 404, 409):
        from .public_site import refusal_page
        if response.status_code in (403, 404):
            return refusal_page(response.status_code, "This connection needs the workspace owner",
                                "Ask the owner of this workspace to open Connections and connect the CRM. Demo accounts cannot connect real accounts.",
                                "/", "Go to your workspace")
        return refusal_page(response.status_code, "CRM setup needs attention",
                            "Check the app settings in Connections before trying again. No account was connected.",
                            "/#/connections", "Open Connections")
    return None


def install(app, brand=""):
    @app.middleware("http")
    async def _public_edge(request, call_next):
        path = request.url.path
        pub = public_host()
        if pub and path in DOCS and os.environ.get("OPERATOR_PUBLIC_DOCS") != "1":
            resp = HTMLResponse(_html_404(brand), status_code=404)
        elif path == "/api/config" and not _signed_in(request):   # launch v2 L5: rubrics/brand/ads mode are member data
            resp = JSONResponse({"detail": "Sign in first"}, status_code=401)
        elif pub and path in HEALTH and not _platform_owner(request):   # launch v2 L6: probes get a short body, detail is owner-only
            inner = await call_next(request)
            raw = b""
            try:
                async for chunk in inner.body_iterator: raw += chunk if isinstance(chunk, bytes) else str(chunk).encode()
            except AttributeError: raw = getattr(inner, "body", b"") or b""
            inner.body = raw
            resp = JSONResponse(_short(path, inner), status_code=inner.status_code, headers={"Cache-Control": "no-store", **PROBE_HEADERS})   # F-102: /health carries the 2xx headers too
        else:
            resp = await call_next(request)
            if resp.status_code in (400, 401, 403, 404, 409) and (page := _highlevel_navigation(request, resp)) is not None:
                resp = page
            elif resp.status_code == 404 and request.method in ("GET", "HEAD") and path.rstrip("/") in REDIRECTS:   # only where no real route answered
                resp = RedirectResponse(REDIRECTS[path.rstrip("/")], status_code=302)
            elif (resp.status_code == 401 and request.method in ("GET", "HEAD") and "text/html" in (request.headers.get("accept") or "")
                    and (path.startswith("/api/oauth/callback/") or (path.startswith("/oauth/") and path.endswith("/callback")) or path.endswith("/meta/oauth/callback"))):
                resp = RedirectResponse("/#/signin", status_code=303)   # t963u: a signed-out browser coming back from a provider gets the sign-in page, not raw JSON
            elif (resp.status_code == 404 and request.method in ("GET", "HEAD") and not path.startswith(API_PREFIX)
                    and "text/html" in (request.headers.get("accept") or "") and "json" in (resp.headers.get("content-type") or "")):
                resp = HTMLResponse(_html_404(brand), status_code=404)
        https = request.url.scheme == "https" or (request.headers.get("x-forwarded-proto") or "").split(",")[0].strip() == "https"
        if https or pub: resp.headers.setdefault("Strict-Transport-Security", hsts())
        resp.headers.setdefault("X-Content-Type-Options", "nosniff")
        from . import analytics as _an; _an.record(request, resp.status_code)   # JI-06: off unless OPERATOR_ANALYTICS=self; never touches resp
        return resp
