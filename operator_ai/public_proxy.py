"""Locked public front door for the REAL owner instance (:8850). Run on 127.0.0.1:8860 behind a tunnel (scripts/public_prod.sh).
It forwards to the existing owner app, so there is ONE app process and ONE writer on the owner DB (no duplicate scheduler/workers).

What it enforces (the owner app is unchanged):
- Nothing but the sign-in page, its static assets, /api/me, login/logout, /health, /ready, /healthz, /readyz and /robots.txt works without a valid
  REAL (non-demo) owner session. Every other path (course KB, sources, corpus, live data, settings, AI) needs that session,
  checked against the owner app's /api/me and cached briefly.
- Sign-in for the allow-listed real owner username(s) (OPERATOR_PUBLIC_LOGIN_USERS, default owner-live) AND for buyers' own
  isolated workspaces (session token "T.<tenant>.", checked against /api/me; the app binds only that tenant's database and a
  deny-by-default path allowlist). Invite sign-up, access requests, team join codes and the labelled sample are rate-limited per IP. The demo
  role-switcher, API docs, MCP, tenant portals, the classic UI, payments, lead-magnet minis and inbound webhooks are 404.
  Webhooks can be opened later with OPERATOR_PUBLIC_ALLOW_WEBHOOKS=1 once the Meta/Twilio/Telegram keys exist.
- Rate limits: per client IP requests/minute, failed sign-ins per IP and globally (kept under the app's own 8/15 min lockout),
  transcript-window reads per IP per hour, request body size.
- Session cookies are forced Secure; HSTS, nosniff, frame-deny, no-referrer and noindex headers; no Server header.
"""
import asyncio
import hashlib, json, os, re, time, threading
from http.cookiejar import CookieJar, DefaultCookiePolicy
from collections import defaultdict, deque
import httpx

UP = os.environ.get("OPERATOR_PUBLIC_UPSTREAM", "http://127.0.0.1:8850").rstrip("/")
LOGIN_USERS = {u.strip().lower() for u in os.environ.get("OPERATOR_PUBLIC_LOGIN_USERS", "owner-live").split(",") if u.strip()}
RPM = int(os.environ.get("OPERATOR_PUBLIC_RPM", "900"))   # per IP: a venue/office wifi or mobile CGNAT puts many members behind one IP (chat polls ~25/min each)
LOGIN_FAILS_IP = int(os.environ.get("OPERATOR_PUBLIC_LOGIN_FAILS_IP", "40"))   # per IP / 15 min; shared wifi must not lock a room out after 5 typos
LOGIN_FAILS_GLOBAL, LOGIN_WINDOW = 6, 900   # owner-name failures (any IP) stay strict
SOURCE_PER_HOUR = int(os.environ.get("OPERATOR_PUBLIC_SOURCE_PER_HOUR", "300"))
MAX_JSON = int(os.environ.get("OPERATOR_PUBLIC_MAX_JSON", str(2 * 1024 * 1024)))
MAX_BODY = int(os.environ.get("OPERATOR_PUBLIC_MAX_BODY", str(25 * 1024 * 1024)))
ALLOW_WEBHOOKS = os.environ.get("OPERATOR_PUBLIC_ALLOW_WEBHOOKS", "0") == "1"
SESSION_CACHE_S = 30
STALE_OK_S = 600   # how long a verified session is trusted while the app is too busy to re-check it (the app still checks every request itself)
BUYER_PUBLIC = ("/api/signup", "/api/signup/request", "/api/signup/start", "/api/signup/verify", "/api/join", "/api/auth/sample", "/api/auth/reset", "/api/auth/reset/start", "/api/auth/reset/verify", "/api/auth/link/check", "/api/auth/google/start", "/api/auth/google/callback")   # /api/auth/sample: only with OPERATOR_PUBLIC_SAMPLE=1 (ux1)   # + email-free password reset (recovery code)   # buyer front door: invite sign-up, access request, team join, sample
GOOGLE_PUBLIC = ("/api/auth/google/start", "/api/auth/google/callback")   # F-011: GET redirects, rate-limited like the other buyer doors
TRUST_CF = os.environ.get("OPERATOR_PUBLIC_TRUST_CF", "") == "1"   # off: no Cloudflare tunnel can reach the edge from this box
BUYER_PER_HOUR = int(os.environ.get("OPERATOR_PUBLIC_BUYER_PER_HOUR", "200"))   # per IP; the app also caps sign-ups at 150/IP/h

# ux1 access lockdown: a visitor without a valid session only ever gets the public door bundle (web/door.html: landing, sign-in,
# sign-up, invite join, reset, waitlist, legal). "/" and /preview/ serve door.html to them, /preview/assets/* is limited to the
# files listed in web/dist/door-assets.json (written at build time), media to the landing artwork, and /api/me says nothing beyond
# "not signed in". The labelled sample workspace is off on the public door unless OPERATOR_PUBLIC_SAMPLE=1.
from pathlib import Path
WEB_DIST = Path(os.environ.get("OPERATOR_WEB_DIST") or Path(__file__).resolve().parent.parent / "web" / "dist")
PUBLIC_SAMPLE = os.environ.get("OPERATOR_PUBLIC_SAMPLE", "0") == "1"
PUBLIC_BRAND = os.environ.get("OPERATOR_PUBLIC_BRAND", "neutral")      # "owner" shows the owner brand on the landing page
DOOR_PAGES = ("/", "/preview", "/preview/", "/preview/index.html", "/preview/door.html")
DOOR_MEDIA = re.compile(r"^/preview/media/(hero-light|coach-mark)\.(avif|webp)$")
DOOR_STATIC = re.compile(r"^/preview/(icon\.svg|icon-maskable\.svg|brand-mark\.(?:png|svg)|manifest\.webmanifest|theme-init\.js|door-route\.js|sw\.js|favicon\.ico)$|^/favicon\.ico$")
ANON_ME = {"user": None, "features": []}
_door = {"mt": None, "set": frozenset()}
def door_assets():
    """Asset file names the public door may load (mtime-cached; empty if the build predates ux1)."""
    f = WEB_DIST / "door-assets.json"
    try: mt = f.stat().st_mtime
    except OSError: return frozenset()
    if _door["mt"] != mt:
        try: _door["set"] = frozenset(json.loads(f.read_text()).get("assets") or ())
        except Exception: _door["set"] = frozenset()
        _door["mt"] = mt
    return _door["set"]
def _door_built(): return bool(door_assets()) and (WEB_DIST / "door.html").is_file()
SAMPLE_TOKEN = "T.sample-studio."

BLOCK = ("/docs", "/redoc", "/openapi.json", "/api/auth/demo", "/mcp", "/api/mcp", "/classic", "/api/payments", "/mini", "/api/mini/")  # "/api/mini/" not "/api/mini": the owner's own /api/minis list stays reachable
SITE_RE = re.compile(r"^/s/[A-Za-z0-9_-]{6,64}(/[\w.-]{0,40})?/?$")   # built funnel previews: unguessable slug, shareable without sign-in (forms only store entries)
PREVIEW_RE = re.compile(r"^/p/[A-Za-z0-9]{12,24}(?:/(?:(?!\.)[\w.@~+-]{1,80}/){0,8}(?:(?!\.)[\w.@~+-]{1,80})?)?$")   # no dot-leading segments: no .., no dotfiles
APP_METHODS = ("POST", "PUT", "PATCH", "DELETE", "OPTIONS")   # grokparity2-v1: a member's running app (/p/<token>/) takes its own forms/API calls; sandboxed, no session forwarded
APP_WRITES_PER_MIN = int(os.environ.get("OPERATOR_PUBLIC_APP_WPM", "120"))
WEBINAR_RE = re.compile(r"^/w/[a-z0-9]{14}/(room|event\.ics|chat|ping|offer|me)$")   # evergreen webinar room (webinar_system.py): unguessable id; POSTs only record chat/attendance
WEBHOOK_RE = re.compile(r"^(/api/channels/[a-z]+/webhook|/t/[^/]+/webhooks/)")
OPEN_GET = re.compile(r"^(/|/preview/?|/preview/door\.html|/preview/assets/.+|/preview/media/.+|/preview/[\w.-]+\.(js|css|svg|png|ico|avif|webp|webmanifest|txt)|/favicon\.ico|/api/me)$")
HOP = {"connection", "keep-alive", "proxy-authenticate", "proxy-authorization", "te", "trailers", "transfer-encoding", "upgrade",
       "host", "content-length", "server", "date"}
# 29 Nov release: plain HSTS; OPERATOR_HSTS_INCLUDE_SUBDOMAINS=1/true/on/yes adds includeSubDomains (read at start); never preload.
# Same rule as public_edge.hsts().
_HSTS = b"max-age=31536000" + (b"; includeSubDomains" if (os.environ.get("OPERATOR_HSTS_INCLUDE_SUBDOMAINS") or "").strip().lower() in ("1", "true", "on", "yes") else b"")
SEC = [(b"strict-transport-security", _HSTS), (b"x-content-type-options", b"nosniff"),
       (b"x-frame-options", b"DENY"), (b"referrer-policy", b"no-referrer"), (b"x-robots-tag", b"noindex, nofollow")]

_lock = threading.Lock()
_appw = defaultdict(deque)
_hits, _src, _fails_ip, _fails_all, _buyer = defaultdict(deque), defaultdict(deque), defaultdict(deque), deque(), defaultdict(deque)
_sess = {}   # sha256(token) -> (expires, ok)
# NO cookie jar: a shared client must never remember a Set-Cookie (it would sign every visitor in as the owner).
_NOJAR = CookieJar(policy=DefaultCookiePolicy(allowed_domains=[]))
client = httpx.AsyncClient(base_url=UP, cookies=_NOJAR, timeout=httpx.Timeout(300, connect=5, pool=30), follow_redirects=False,
                           limits=httpx.Limits(max_connections=int(os.environ.get("OPERATOR_PUBLIC_UPSTREAM_CONNS", "400")), max_keepalive_connections=64))   # 100+ members with open chat streams

# ---- multi-process app (ent-v1). OPERATOR_PUBLIC_UPSTREAMS="http://127.0.0.1:8850,http://127.0.0.1:8851,..." runs the app as N
# worker processes. Live chat turns stream from the memory of the process that started them, so every request of one member
# workspace goes to ONE fixed worker (sticky by the workspace id inside the "T.<workspace>." session token; crc32, stable across
# restarts). The owner, sign-in, sign-up and anything without a member token go to worker 0, which is also the only process
# that runs schedules/jobs (operator_ai/leader.py; worker 0 is started first so it takes the leader lock).
import zlib
_UPS = [u.strip().rstrip("/") for u in os.environ.get("OPERATOR_PUBLIC_UPSTREAMS", "").split(",") if u.strip()]
_EXTRA = [httpx.AsyncClient(base_url=u, cookies=_NOJAR, timeout=httpx.Timeout(300, connect=5, pool=30), follow_redirects=False,
                            limits=httpx.Limits(max_connections=int(os.environ.get("OPERATOR_PUBLIC_UPSTREAM_CONNS", "400")), max_keepalive_connections=64))
          for u in _UPS[1:]]
if _UPS: UP = _UPS[0]; client = httpx.AsyncClient(base_url=UP, cookies=_NOJAR, timeout=httpx.Timeout(300, connect=5, pool=30), follow_redirects=False,
                                                   limits=httpx.Limits(max_connections=int(os.environ.get("OPERATOR_PUBLIC_UPSTREAM_CONNS", "400")), max_keepalive_connections=64))
def worker_index(token, n=None):
    n = (1 + len(_EXTRA)) if n is None else n
    if n <= 1 or not isinstance(token, str) or not token.startswith("T."): return 0
    parts = token.split(".", 2)
    if len(parts) != 3 or not parts[1]: return 0
    return zlib.crc32(parts[1].encode()) % n
def _up(token):
    i = worker_index(token)
    return client if i == 0 else _EXTRA[i - 1]

# hardening2: a worker that is dead, frozen (SIGSTOP / swapped out) or restarting no longer takes its members down with it.
# A background check marks a worker down after DOWN_AFTER failed /health probes; while down its members are served by the next
# healthy worker (all workers share the same databases; only an in-flight chat stream is tied to one process). A connect error
# on a request fails over at once (the body is buffered, so nothing was half-sent).
HC_EVERY, HC_TIMEOUT, DOWN_AFTER = float(os.environ.get("OPERATOR_PUBLIC_HC_S", "3")), float(os.environ.get("OPERATOR_PUBLIC_HC_TIMEOUT", "4")), 2
_hc = {"fails": defaultdict(int), "down": set(), "task": None}
def _clients(): return [client, *_EXTRA]
def _pick(token, avoid=()):
    cs = _clients(); n = len(cs); i = worker_index(token, n)
    for k in range(n):
        j = (i + k) % n
        if j not in _hc["down"] and j not in avoid: return j, cs[j]
    return i, cs[i]                                  # everything looks down: try the member's own worker anyway
async def _hc_loop():
    while True:
        await asyncio.sleep(HC_EVERY)
        async def one(j, c):
            try: ok = (await c.get("/health", timeout=HC_TIMEOUT)).status_code == 200
            except Exception: ok = False
            if ok: _hc["fails"][j] = 0; _hc["down"].discard(j)
            else:
                _hc["fails"][j] += 1
                if _hc["fails"][j] >= DOWN_AFTER: _hc["down"].add(j)
        try: await asyncio.gather(*[one(j, c) for j, c in enumerate(_clients())])
        except Exception: pass
def _ensure_hc():
    if len(_clients()) > 1 and (_hc["task"] is None or _hc["task"].done()):
        try: _hc["task"] = asyncio.get_running_loop().create_task(_hc_loop())
        except RuntimeError: pass

def _prune(q, window, now):
    while q and now - q[0] > window: q.popleft()
    return q

def _ip(scope, h):
    peer = (scope.get("client") or ("?",))[0]
    if peer in ("127.0.0.1", "::1"):
        # CF-Connecting-IP is only trustworthy when a Cloudflare tunnel is the sole local client; ngrok and Tailscale Funnel pass
        # client-supplied headers through (checked 1 Nov 2026), so trusting it there would let anyone pick their own rate-limit bucket.
        if TRUST_CF and h.get("cf-connecting-ip"): return h["cf-connecting-ip"].strip()[:64]
        if h.get("x-forwarded-for"): return h["x-forwarded-for"].split(",")[-1].strip()[:64]   # rightmost = added by the tunnel edge
    return peer

_REPLAY_RE = re.compile(r"^/api/mbang/agent/threads(?:/\d+/messages)?/?$")
_CID_BODY = re.compile(rb'"client_id"\s*:\s*"[A-Za-z0-9_-]{8,64}"')
def _replay_safe(method, path, body):
    """hardening3: a write the app dedupes, so sending it again after a dead worker can't double it: a chat send with a client id."""
    return method == "POST" and bool(_REPLAY_RE.match(path or "")) and bool(body) and bool(_CID_BODY.search(body if isinstance(body, bytes) else str(body).encode()))

def _cookie(h, name):
    for part in h.get("cookie", "").split(";"):
        k, _, v = part.strip().partition("=")
        if k == name: return v
    return None

async def _real_session(token):
    if not token or len(token) > 200: return False
    if token.startswith(SAMPLE_TOKEN) and not PUBLIC_SAMPLE: return False   # ux1: no look inside the app without membership
    k, now = hashlib.sha256(token.encode()).hexdigest(), time.time()
    hit = _sess.get(k)
    if hit and hit[0] > now: return hit[1]
    try:
        wi, up = _pick(token)
        try: r = await up.get("/api/me", headers={"x-session": token}, timeout=10)
        except (httpx.ConnectError, httpx.ConnectTimeout):
            _hc["down"].add(wi); _hc["fails"][wi] = DOWN_AFTER
            r = await _pick(token, avoid=(wi,))[1].get("/api/me", headers={"x-session": token}, timeout=10)
        if r.status_code >= 500: raise RuntimeError(r.status_code)
        u = (r.json() or {}).get("user") if r.status_code == 200 else None
        ok = bool(u) and not u.get("demo", 1) and str(u.get("username", "")).lower() in LOGIN_USERS and not token.startswith("T.")
        if not ok and token.startswith("T.") and r.status_code == 200:      # a buyer's own isolated workspace (the app binds ONLY that tenant)
            ten = (r.json() or {}).get("tenant") or {}
            ok = bool(u) and not u.get("demo", 1) and bool(ten.get("id")) and token.startswith(f"T.{ten['id']}.")
    except Exception:   # app slow or restarting: we could not check. Never cache that as "signed out" (it logged members out under load).
        return True if (hit and hit[1] and now - hit[0] < STALE_OK_S) else None   # a session verified in the last few minutes stays in; else "busy"
    if len(_sess) > 5000: _sess.clear()
    _sess[k] = (now + SESSION_CACHE_S, ok); return ok

async def _send(send, status, body, ctype=b"application/json", extra=()):
    if isinstance(body, (dict, list)): body = json.dumps(body).encode()
    elif isinstance(body, str): body = body.encode()
    await send({"type": "http.response.start", "status": status,
                "headers": [(b"content-type", ctype), (b"cache-control", b"no-store"), *SEC, *extra]})
    await send({"type": "http.response.body", "body": body})

async def _read_body(receive):
    chunks, n = [], 0
    while True:
        m = await receive()
        if m["type"] == "http.disconnect": return None
        b = m.get("body", b""); n += len(b)
        if n > MAX_BODY: return False
        chunks.append(b)
        if not m.get("more_body"): return b"".join(chunks)

async def app(scope, receive, send):
    if scope["type"] == "lifespan":
        while True:
            m = await receive()
            if m["type"] == "lifespan.startup": await send({"type": "lifespan.startup.complete"})
            elif m["type"] == "lifespan.shutdown":
                await client.aclose()
                for c in _EXTRA: await c.aclose()
                await send({"type": "lifespan.shutdown.complete"}); return
    if scope["type"] != "http": return
    h = {k.decode().lower(): v.decode("latin-1") for k, v in scope["headers"]}
    path, method, now = scope["path"], scope["method"], time.time()
    ip = _ip(scope, h)
    static = method == "GET" and (path == "/" or path.startswith(("/assets/", "/preview/")) or path.endswith((".js", ".css", ".png", ".svg", ".ico", ".woff2", ".webp", ".jpg", ".webmanifest")))
    with _lock:   # app-shell assets don't count toward the per-IP request budget: one page load fetches dozens of chunks
        q = _prune(_hits[ip], 60, now)
        if static: pass
        elif len(q) >= RPM: return await _send(send, 429, {"detail": "Busy for a moment: too many requests in the last minute. Try again shortly."}, extra=[(b"retry-after", b"5")])
        else: q.append(now)
        if len(_hits) > 20000: _hits.clear()
    if path == "/robots.txt": return await _send(send, 200, "User-agent: *\nDisallow: /\n", b"text/plain")
    if path == "/api/door":   # tells the sign-in page it is on the locked public door (hides the pitch-demo panel and the classic link)
        own = PUBLIC_BRAND == "owner"   # the door bundle carries no brand name of its own; it shows this one
        from .commas_billing import public_offer
        return await _send(send, 200, {"public": True, **public_offer(), "brand": "owner" if own else "neutral", "name": "MBang AI"})   # addendum s.1: one product name on every door
    if path in ("/healthz", "/readyz"):   # ent-v1: every app worker, without exposing any detail beyond up/ready counts
        async def _one(c):
            try: return (await c.get(path, timeout=5)).status_code == 200
            except Exception: return False
        res = await asyncio.gather(*[_one(c) for c in [client, *_EXTRA]])
        ok = res[0] and (path == "/healthz" or sum(res) * 2 > len(res))
        return await _send(send, 200 if ok else 503, {"ok": ok, "workers": len(res), "workers_ok": sum(res)})
    if path in ("/health", "/ready"):
        try: ok = (await client.get("/api/me", timeout=5)).status_code == 200
        except Exception: ok = False
        return await _send(send, 200 if ok else 503, {"ok": ok, "ready": ok})
    if ".." in path or "\x00" in path: return await _send(send, 404, {"detail": "Not Found"})
    is_hook = bool(WEBHOOK_RE.match(path))
    if path.startswith(BLOCK) or (is_hook and not ALLOW_WEBHOOKS) or (path.startswith("/t/") and not is_hook):
        return await _send(send, 404, {"detail": "Not Found"})
    body = await _read_body(receive)
    if body is None: return
    if body is False: return await _send(send, 413, {"detail": "Request too large"})
    if body and method in ("POST", "PUT", "PATCH"):   # ent-v1: write endpoints take small JSON; uploads use multipart (MAX_BODY)
        ct = next((v.decode("latin-1").lower() for k, v in scope.get("headers") or [] if k == b"content-type"), "")
        if "json" in ct:
            if len(body) > MAX_JSON: return await _send(send, 413, {"detail": "That's too much text for one request. Please send it in smaller parts."})
            try: json.loads(body)
            except Exception: return await _send(send, 400, {"detail": "The request was not valid JSON."})

    if path == "/api/auth/sample" and not PUBLIC_SAMPLE: return await _send(send, 404, {"detail": "Not Found"})
    if method in ("GET", "HEAD"):   # ux1 access lockdown (see DOOR_PAGES above)
        tok0 = _cookie(h, "opai_session") or h.get("x-session")
        if path == "/api/me":
            sv0 = await _real_session(tok0) if tok0 else False
            if sv0 is False: return await _send(send, 200, ANON_ME)
        elif path in DOOR_PAGES:
            sv0 = await _real_session(tok0) if tok0 else False
            if not sv0 and _door_built(): path = "/preview/door.html"
            elif path == "/preview/door.html": path = "/preview/index.html" if sv0 else path
        elif path.startswith("/preview/") and not DOOR_STATIC.match(path):
            name = path[len("/preview/assets/"):] if path.startswith("/preview/assets/") else None
            if not ((name is not None and name in door_assets()) or DOOR_MEDIA.match(path)):
                sv0 = await _real_session(tok0) if tok0 else False
                if sv0 is None: return await _send(send, 503, {"detail": "Busy right now. Try again in a few seconds."}, extra=[(b"retry-after", b"5")])
                if not sv0:
                    if "text/html" in h.get("accept", "") and not path.startswith(("/preview/assets/", "/preview/media/")):
                        return await _send(send, 302, b"", b"text/plain", extra=[(b"location", b"/")])
                    return await _send(send, 404, {"detail": "Not Found"})

    login = path == "/api/auth/login" and method == "POST"
    user = ""
    if login:
        try: user = str(json.loads(body or b"{}").get("username", "")).strip().lower()
        except Exception: user = ""
        is_owner = user in LOGIN_USERS
        with _lock:   # per-IP limit for everyone; the global limit guards only the owner account(s) so buyers can't lock the owner out
            if len(_prune(_fails_ip[ip], LOGIN_WINDOW, now)) >= LOGIN_FAILS_IP or (is_owner and len(_prune(_fails_all, LOGIN_WINDOW, now)) >= LOGIN_FAILS_GLOBAL):
                return await _send(send, 429, {"detail": "Too many failed sign-ins. Try again in 15 minutes."}, extra=[(b"retry-after", b"900")])
        if not user or user.startswith(("demo", "sample")):
            with _lock: _fails_ip[ip].append(now)
            return await _send(send, 401, {"detail": "Wrong username or password"})
    elif (method == "POST" and path in BUYER_PUBLIC and not path.startswith("/api/auth/google/")) or (method == "GET" and path in GOOGLE_PUBLIC):
        with _lock:
            q = _prune(_buyer[ip], 3600, now)
            if len(q) >= BUYER_PER_HOUR: return await _send(send, 429, {"detail": "Too many attempts from this connection. Try again later."}, extra=[(b"retry-after", b"3600")])
            q.append(now)
    elif method in APP_METHODS and PREVIEW_RE.match(path):
        with _lock:
            q = _prune(_appw[ip], 60, now)
            if len(q) >= APP_WRITES_PER_MIN: return await _send(send, 429, {"detail": "Too many requests to this app. Try again shortly."}, extra=[(b"retry-after", b"10")])
            q.append(now)
            if len(_appw) > 20000: _appw.clear()
    elif is_hook or (path == "/api/auth/logout" and method == "POST") or (method in ("GET", "HEAD") and (OPEN_GET.match(path) or SITE_RE.match(path) or PREVIEW_RE.match(path))) \
            or (method == "POST" and SITE_RE.match(path) and path.rstrip("/").endswith("/submit")) \
            or (method in ("GET", "HEAD", "POST") and WEBINAR_RE.match(path)):
        pass
    else:
        token = _cookie(h, "opai_session") or h.get("x-session")
        sv = await _real_session(token)
        if sv is None: return await _send(send, 503, {"detail": "Busy right now. Try again in a few seconds."}, extra=[(b"retry-after", b"5")])
        if not sv:
            if method == "GET" and not path.startswith("/api/") and "text/html" in h.get("accept", ""):
                return await _send(send, 302, b"", b"text/plain", extra=[(b"location", b"/")])
            return await _send(send, 401, {"detail": "Sign in required"})
        if path.startswith("/api/source"):
            with _lock:
                q = _prune(_src[ip], 3600, now)
                if len(q) >= SOURCE_PER_HOUR: return await _send(send, 429, {"detail": "Too many source reads"})
                q.append(now)

    if path == "/api/auth/logout" and method == "POST":   # ux1: a signed-out token must stop opening the app shell at once
        t0 = _cookie(h, "opai_session") or h.get("x-session")
        if t0: _sess.pop(hashlib.sha256(t0.encode()).hexdigest(), None)
    fwd = [(k, v) for k, v in h.items() if k not in HOP and not k.startswith(("cf-", "x-forwarded", "x-real-ip"))]
    fwd.append(("x-forwarded-for", ip))        # the app's own per-connection limits (sign-up, join) key on the real client, not the tunnel
    fwd = [(k, v) for k, v in fwd if k != "x-mbang-public-host"]
    if path.startswith("/p/") and h.get("host"): fwd.append(("x-mbang-public-host", h["host"][:120]))   # gp2: a member app's CSP names the host the visitor used
    qs = scope.get("query_string", b"").decode("latin-1")
    _ensure_hc()
    try:
        tok = None if login else (_cookie(h, "opai_session") or h.get("x-session"))
        wi, up = (0, client) if login and 0 not in _hc["down"] else _pick(tok)
        try:
            r = await up.send(up.build_request(method, path + ("?" + qs if qs else ""), headers=fwd, content=body), stream=True)
        except (httpx.ConnectError, httpx.ConnectTimeout):   # that worker is gone: mark it and serve from a healthy one
            _hc["down"].add(wi); _hc["fails"][wi] = DOWN_AFTER
            wi, up = _pick(tok, avoid=(wi,))
            r = await up.send(up.build_request(method, path + ("?" + qs if qs else ""), headers=fwd, content=body), stream=True)
        except (httpx.ReadError, httpx.RemoteProtocolError, httpx.WriteError):
            if not (method in ("GET", "HEAD") or _replay_safe(method, path, body)): raise   # not safe to resend: the outer handlers answer, as before
            # hardening2: the worker died mid-request. A read (GET/HEAD) is safe to ask again on a healthy worker; a write is not
            # (it may have half-run), so it still gets the plain "restarting, try again" answer. hardening3: a chat send that carries a
            # client message id is safe too: the app dedupes on that id, so a resend returns the first send, never a second one.
            _hc["down"].add(wi); _hc["fails"][wi] = DOWN_AFTER
            wi, up = _pick(tok, avoid=(wi,))
            r = await up.send(up.build_request(method, path + ("?" + qs if qs else ""), headers=fwd, content=body), stream=True)
    except httpx.PoolTimeout:
        return await _send(send, 503, {"detail": "Busy right now: lots of people are signing in. Try again in a few seconds."}, extra=[(b"retry-after", b"10")])
    except Exception:
        if method in ("GET", "HEAD") or _replay_safe(method, path, body):   # hardening3: the app UI resends these by itself
            return await _send(send, 503, {"detail": "The app is restarting. Trying again in a moment.", "retry": True, "code": "restarting"}, extra=[(b"retry-after", b"2")])
        return await _send(send, 503, {"detail": "The app restarted while saving that, so it may not have gone through. Check, then try again in a few seconds.",
                                       "retry": False, "code": "restarting"}, extra=[(b"retry-after", b"5")])
    if login:
        ok = r.status_code == 200
        if ok:
            m = re.search(r"opai_session=([^;]+)", r.headers.get("set-cookie", ""))
            sv = await _real_session(m.group(1)) if m else False
            if sv is None:
                await r.aclose(); return await _send(send, 503, {"detail": "Busy right now. Try again in a few seconds."}, extra=[(b"retry-after", b"5")])
            ok = bool(m) and sv and (m.group(1).startswith("T.") != (user in LOGIN_USERS))   # owner names -> owner DB only
        if not ok:
            await r.aclose()
            with _lock:
                _fails_ip[ip].append(now)
                if user in LOGIN_USERS: _fails_all.append(now)
            return await _send(send, 401, {"detail": "Wrong username or password"})
    out = []
    for k, v in r.headers.multi_items():
        kl = k.lower()
        if kl in HOP or kl in {s[0].decode() for s in SEC}: continue
        if kl == "set-cookie" and "secure" not in v.lower(): v += "; Secure"
        out.append((kl.encode(), v.encode("latin-1")))
    sec = [(k, b"SAMEORIGIN") if k == b"x-frame-options" else (k, v) for k, v in SEC] if path.startswith("/s/") else SEC   # the chat card previews pages in a same-origin iframe
    await send({"type": "http.response.start", "status": r.status_code, "headers": out + sec})
    try:
        async for chunk in r.aiter_raw():
            await send({"type": "http.response.body", "body": chunk, "more_body": True})
    finally:
        await r.aclose()
    await send({"type": "http.response.body", "body": b""})
