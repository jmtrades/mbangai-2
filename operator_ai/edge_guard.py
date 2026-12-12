"""G1 + G9 (CLAUDE_ADDENDUM_GAPS section 1): how member-published pages are served, and HEAD on the public pages.

G1. A member page that can run inline or third-party script (the funnel engine's register/confirm pages load the member's own pixel
and Google Tag Manager container, and a GTM container can run any "Custom HTML" tag) must never run as the app's own origin, where
`fetch('/api/...')` would carry a signed-in visitor's session. Two serving modes:

  * B (default, no setting needed): on the app host every member-page HTML answer whose Content-Security-Policy lets script run is
    given a CSP `sandbox` WITHOUT allow-same-origin. The page gets an opaque origin: no app cookies, no storage, and its fetches to the
    app are cross-origin requests that carry no credentials. The page's own public endpoints (form posts, the webinar room) answer
    those opaque-origin calls with `Access-Control-Allow-Origin: *` and never with credentials. Pages whose CSP allows no script
    (or only the app's own 'self'/nonce scripts) are left as they are: there is nothing member-authored to run.
  * A (OPERATOR_PAGES_ORIGIN=https://<separate registrable domain>, pointed at this same service): a visitor WITHOUT an app session
    asking for a member page on the app host is sent (308) to the same path on the pages domain, which never receives the app cookie.
    That host serves member pages and their assets only (anything else is a 404, so nobody can sign in there). Pixels and GTM run
    normally there. A signed-in owner/member previewing on the app host keeps the sandboxed copy (mode B), so drafts still preview.

G9. HEAD on `/` and the public marketing/legal pages answers like GET without a body (link previewers and uptime checks use HEAD)."""
import os, re
from urllib.parse import urlsplit

MEMBER_PREFIXES = ("/s/", "/d/", "/w/", "/p/", "/a/")   # sites, domain funnels, webinar rooms, member computers (/p/ is already sandboxed)
PAGES_HOST_ALLOWED = MEMBER_PREFIXES + ("/fx/", "/static/", "/assets/", "/media/")
PAGES_HOST_EXACT = ("/favicon.ico", "/robots.txt", "/health", "/healthz", "/icon.svg", "/apple-touch-icon.png",
                    "/apple-touch-icon-precomposed.png")
SANDBOX = "sandbox allow-scripts allow-forms allow-popups allow-popups-to-escape-sandbox allow-modals"
_SAFE_SCRIPT = {"'none'", "'self'", "'strict-dynamic'", "'report-sample'"}
SESSION_COOKIES = ("opai_session",)


def pages_origin():
    """OPERATOR_PAGES_ORIGIN as 'https://host[:port]' (no path), or '' when unset/invalid (then mode B everywhere)."""
    v = (os.environ.get("OPERATOR_PAGES_ORIGIN") or "").strip().rstrip("/")
    if not v: return ""
    u = urlsplit(v)
    if u.scheme not in ("https", "http") or not u.hostname or u.path not in ("", "/") or u.query or u.username: return ""
    if u.scheme == "http" and u.hostname not in ("localhost", "127.0.0.1"): return ""   # plain http only for a local test
    return f"{u.scheme}://{u.netloc.lower()}"


def pages_host():
    o = pages_origin()
    return urlsplit(o).netloc.lower() if o else ""


def mode():
    """'separate-origin' when OPERATOR_PAGES_ORIGIN is set, else 'sandbox' (the safe default)."""
    return "separate-origin" if pages_origin() else "sandbox"


def is_member_path(path):
    return isinstance(path, str) and path.startswith(MEMBER_PREFIXES)


def _directives(csp):
    out = {}
    for part in (csp or "").split(";"):
        bits = part.strip().split()
        if bits: out.setdefault(bits[0].lower(), bits[1:])
    return out


def script_capable(csp):
    """True when this CSP lets anything other than the app's own scripts run: no CSP at all, no script-src/default-src, or a source
    list with 'unsafe-inline', 'unsafe-eval', a host, a scheme, '*', data: ... A page limited to 'none', 'self' or a nonce/hash runs
    only scripts the app itself wrote."""
    d = _directives(csp)
    src = d.get("script-src-elem", d.get("script-src", d.get("default-src")))
    if src is None: return True
    for t in src:
        tl = t.lower()
        if tl in _SAFE_SCRIPT or tl.startswith(("'nonce-", "'sha256-", "'sha384-", "'sha512-")): continue
        return True
    return False


def sandboxed(csp):
    """True when the CSP carries a sandbox directive without allow-same-origin (an opaque origin)."""
    d = _directives(csp)
    return "sandbox" in d and "allow-same-origin" not in [t.lower() for t in d["sandbox"]]


def harden(csp):
    """The CSP with a sandbox directive (no allow-same-origin). An existing sandbox keeps its flags minus allow-same-origin."""
    parts = [p.strip() for p in (csp or "").split(";") if p.strip()]
    found = False
    for i, p in enumerate(parts):
        if p.split()[0].lower() == "sandbox":
            found = True; parts[i] = " ".join(t for t in p.split() if t.lower() != "allow-same-origin")
    if not found: parts.insert(0, SANDBOX)
    return "; ".join(parts)


def head_paths():
    from . import public_site
    return set(public_site.PUBLIC_PATHS) | {"/security", "/.well-known/security.txt", "/security.txt", "/robots.txt", "/sitemap.xml",
                                            "/favicon.ico", "/manifest.webmanifest", "/icon.svg", "/og-image.png",
                                            "/apple-touch-icon.png", "/apple-touch-icon-precomposed.png", "/checkout/whop/return"}


def _header(scope, name):
    for k, v in scope.get("headers") or []:
        if k == name: return v.decode("latin-1")
    return ""


def _has_session(scope):
    raw = _header(scope, b"cookie")
    return any(re.search(r"(?:^|;\s*)" + re.escape(c) + r"=[^;\s]", raw) for c in SESSION_COOKIES)


async def _plain(send, status, body=b"", headers=()):
    hs = [(b"content-length", str(len(body)).encode())] + list(headers)
    await send({"type": "http.response.start", "status": status, "headers": hs})
    await send({"type": "http.response.body", "body": body})


class EdgeGuard:
    """Pure-ASGI middleware (no body buffering): G1 serving modes + opaque-origin CORS for member pages, G9 HEAD -> GET."""
    def __init__(self, app): self.app = app

    async def __call__(self, scope, receive, send):
        if scope.get("type") != "http": return await self.app(scope, receive, send)
        path, method = scope.get("path") or "/", scope.get("method") or "GET"
        host = _header(scope, b"host").lower()
        ph = pages_host()
        on_pages = bool(ph) and host == ph
        member = is_member_path(path)
        if ph and not on_pages and member and method in ("GET", "HEAD") and not _has_session(scope):
            q = scope.get("query_string") or b""
            loc = pages_origin() + (scope.get("raw_path") or path.encode()).decode("latin-1") + ("?" + q.decode("latin-1") if q else "")
            return await _plain(send, 308, b"", [(b"location", loc.encode("latin-1")), (b"cache-control", b"no-store")])
        if on_pages and not (member or path.startswith(PAGES_HOST_ALLOWED) or path in PAGES_HOST_EXACT):
            return await _plain(send, 404, b"Not found", [(b"content-type", b"text/plain; charset=utf-8"), (b"x-robots-tag", b"noindex")])
        opaque = member and _header(scope, b"origin") == "null"
        if opaque and method == "OPTIONS":   # CORS preflight from a sandboxed member page (JSON form post, webinar room calls)
            return await _plain(send, 204, b"", [(b"access-control-allow-origin", b"*"), (b"access-control-allow-methods", b"GET, POST"),
                                                 (b"access-control-allow-headers", b"content-type"), (b"access-control-max-age", b"600"),
                                                 (b"vary", b"origin")])
        head = method == "HEAD" and path in head_paths()
        if head: scope = dict(scope, method="GET")
        sandbox_here = member and not on_pages

        async def _send(msg):
            if msg["type"] == "http.response.start" and (sandbox_here or opaque):
                hs = [(k, v) for k, v in msg.get("headers") or []]
                ct = next((v.decode("latin-1") for k, v in hs if k.lower() == b"content-type"), "")
                if sandbox_here and ct.lower().startswith("text/html"):
                    csp = next((v.decode("latin-1") for k, v in hs if k.lower() == b"content-security-policy"), None)
                    if (csp is None or script_capable(csp)) and not sandboxed(csp or ""):
                        hs = [(k, v) for k, v in hs if k.lower() != b"content-security-policy"] + [(b"content-security-policy", harden(csp).encode("latin-1"))]
                if opaque:   # an opaque-origin call carries no cookies; '*' never allows credentials
                    hs = [(k, v) for k, v in hs if k.lower() not in (b"access-control-allow-origin", b"access-control-allow-credentials")]
                    hs.append((b"access-control-allow-origin", b"*"))
                msg = {**msg, "headers": hs}
            elif msg["type"] == "http.response.body" and head:
                msg = {**msg, "body": b""}
            await send(msg)
        await self.app(scope, receive, _send)


def status():
    """For the owner health card / launch checks: which G1 serving mode is active (no secrets)."""
    return {"mode": mode(), "pages_origin": pages_origin() or None,
            "note": ("Member pages are served from the separate pages domain to visitors; signed-in previews are sandboxed."
                     if pages_origin() else "Member pages that run script are served sandboxed (opaque origin) on the app host.")}
