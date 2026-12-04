"""t918u: an in-process copy of the anonymous public landing (/) and pricing (/pricing) pages, gzip included, served by the outermost
ASGI layer so a repeat anonymous hit skips the ~15 middleware layers, the file read and gzip.

Only a response that is safe to share is stored:
- GET, exact path "/" or "/pricing", no query string, on the app's own host (never a funnel / member domain);
- the request carries no cookies and no x-session header (so nothing signed-in, no CSRF cookie, nothing personalised);
- the response is 200 text/html and sets no cookie.
A stored copy lives TTL_S seconds (default 60), so a price or copy change shows within a minute. Off with OPERATOR_PUBLIC_PAGE_CACHE=0.

Shared caches: the stored headers get
  Cache-Control: public, max-age=0, s-maxage=60, must-revalidate
  Cloudflare-CDN-Cache-Control: max-age=60
  Vary: Accept-Encoding, Cookie
so a CDN may keep a copy for 60 s but never mixes a signed-in visitor's response with an anonymous one (Vary: Cookie), and browsers
revalidate every time (max-age=0). Signed-in requests never reach this layer's cache: they pass through unchanged."""
import os, time

PATHS = ("/", "/pricing")
_STORE = {}   # (path, "gzip"|"identity") -> {"at": t, "status": int, "headers": [...], "body": bytes}


def _ttl():
    try: return float(os.environ.get("OPERATOR_PUBLIC_PAGE_CACHE_TTL_S", "60"))
    except ValueError: return 60.0


def enabled():
    if os.environ.get("PYTEST_CURRENT_TEST") and os.environ.get("OPERATOR_PUBLIC_PAGE_CACHE") != "1":
        return False   # tests change settings between requests on the same host; only this module's own tests switch it on
    return os.environ.get("OPERATOR_PUBLIC_PAGE_CACHE", "1") != "0"


def _h(scope, name):
    for k, v in scope.get("headers") or []:
        if k == name: return v.decode("latin-1")
    return ""


def _eligible_request(scope):
    if scope.get("type") != "http" or scope.get("method") != "GET": return False
    if (scope.get("path") or "") not in PATHS or scope.get("query_string"): return False
    if _h(scope, b"cookie") or _h(scope, b"x-session"): return False
    host = _h(scope, b"host").split(":")[0].lower()
    if host:
        try:
            from . import domain_routes as _dr
            if _dr.da.resolve_host(host): return False
        except Exception:
            pass
    return True


def _shareable_headers(hs):
    out = [(k, v) for k, v in hs if k.lower() not in (b"cache-control", b"vary", b"cloudflare-cdn-cache-control", b"date", b"server")]
    vary = [v for k, v in hs if k.lower() == b"vary"]
    vary_v = b"Accept-Encoding, Cookie"
    if vary and b"cookie" not in vary[0].lower():
        parts = [p.strip() for p in vary[0].split(b",") if p.strip() and p.strip().lower() != b"accept-encoding"]
        vary_v = b", ".join([b"Accept-Encoding", b"Cookie"] + parts)
    out += [(b"cache-control", b"public, max-age=0, s-maxage=60, must-revalidate"),
            (b"cloudflare-cdn-cache-control", b"max-age=60"), (b"vary", vary_v)]
    return out


class PublicPageCache:
    def __init__(self, app): self.app = app

    async def __call__(self, scope, receive, send):
        if not enabled() or not _eligible_request(scope):
            return await self.app(scope, receive, send)
        enc = "gzip" if "gzip" in _h(scope, b"accept-encoding").lower() else "identity"
        # the host is part of the key: the landing is indexable on mbangai.com only (robots meta differs on other hosts)
        key = (scope["path"], enc, _h(scope, b"host").lower(), scope.get("scheme"))
        hit = _STORE.get(key)
        now = time.time()
        if hit and now - hit["at"] < _ttl():
            await send({"type": "http.response.start", "status": hit["status"], "headers": hit["headers"] + [(b"x-page-cache", b"hit")]})
            await send({"type": "http.response.body", "body": hit["body"]})
            return
        cap = {"start": None, "body": bytearray(), "store": True}

        async def _send(msg):
            if msg["type"] == "http.response.start":
                hs = list(msg.get("headers") or [])
                ct = next((v for k, v in hs if k.lower() == b"content-type"), b"").decode("latin-1").lower()
                ce = next((v for k, v in hs if k.lower() == b"content-encoding"), b"").decode("latin-1").lower()
                if msg["status"] != 200 or not ct.startswith("text/html") or any(k.lower() == b"set-cookie" for k, _ in hs) \
                        or (ce or "identity") != enc:
                    cap["store"] = False
                cap["start"] = msg
                if cap["store"]:
                    return   # hold until the body is complete so content-length can be set on the stored copy
            elif msg["type"] == "http.response.body" and cap["store"]:
                cap["body"] += msg.get("body", b"")
                if msg.get("more_body"): return
                start = cap["start"]
                hs = _shareable_headers([(k, v) for k, v in start.get("headers") or [] if k.lower() != b"content-length"])
                hs.append((b"content-length", str(len(cap["body"])).encode()))
                _STORE[key] = {"at": time.time(), "status": start["status"], "headers": hs, "body": bytes(cap["body"])}
                await send({"type": "http.response.start", "status": start["status"], "headers": hs + [(b"x-page-cache", b"miss")]})
                await send({"type": "http.response.body", "body": bytes(cap["body"])})
                return
            await send(msg)
        await self.app(scope, receive, _send)


def install(app):
    build = app.build_middleware_stack
    if getattr(build, "_public_page_cache", False): return app
    def build_cached(): return PublicPageCache(build())
    build_cached._public_page_cache = True
    app.build_middleware_stack = build_cached
    return app


def clear():
    _STORE.clear()
