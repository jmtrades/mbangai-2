"""Locked public front door (operator_ai/public_proxy.py) against a fake owner app: nothing but sign-in works without a real
owner session, blocked surfaces are 404, only the allow-listed owner can sign in, and no visitor ever inherits a session."""
import asyncio, json
import httpx
from operator_ai import public_proxy as pp

TOK = {"good": {"username": "owner-live", "demo": 0}, "demo": {"username": "owner-live", "demo": 1},
       "T.acme-1a2b.r1": {"username": "acme-boss", "demo": 0}, "T.acme-1a2b.r2": {"username": "owner-live", "demo": 0}}

async def fake(scope, receive, send):
    h = {k.decode(): v.decode() for k, v in scope["headers"]}
    body = b""
    while True:
        m = await receive(); body += m.get("body", b"")
        if not m.get("more_body"): break
    tok = h.get("x-session") or (h.get("cookie", "").split("opai_session=")[1].split(";")[0] if "opai_session=" in h.get("cookie", "") else None)
    status, hdrs, out = 200, [(b"content-type", b"application/json")], {}
    p = scope["path"]
    if p == "/api/me":
        out = {"user": TOK.get(tok)}
        if tok and tok.startswith("T.") and TOK.get(tok): out["tenant"] = {"id": tok.split(".")[1]}
    elif p == "/api/auth/login":
        d = json.loads(body); t = {"right": "good", "demo-only": "demo", "buyer-pw": "T.acme-1a2b.r1", "fake-owner": "T.acme-1a2b.r2"}.get(d.get("password"))
        if t: hdrs.append((b"set-cookie", f"opai_session={t}; HttpOnly; Path=/; SameSite=lax".encode())); out = {"ok": True}
        else: status, out = 401, {"detail": "bad"}
    else: out = {"path": p, "seen_session": tok}
    await send({"type": "http.response.start", "status": status, "headers": hdrs})
    await send({"type": "http.response.body", "body": json.dumps(out).encode()})

def run(coro): return asyncio.run(coro)

async def _client():
    pp.client = httpx.AsyncClient(transport=httpx.ASGITransport(app=fake), base_url="http://up", cookies=pp._NOJAR)
    pp._fails_ip.clear(); pp._fails_all.clear(); pp._sess.clear(); pp._hits.clear()
    return httpx.AsyncClient(transport=httpx.ASGITransport(app=pp.app, client=("127.0.0.1", 1)), base_url="http://pub")

def test_locked_surface_and_blocks():
    async def go():
        c = await _client()
        for p in ["/api/corpus", "/api/source?path=x", "/api/kb", "/api/live/summary", "/api/config"]:
            assert (await c.get(p)).status_code == 401, p
        for p in ["/docs", "/openapi.json", "/mcp", "/t/x/", "/classic/", "/mini/x", "/api/channels/whatsapp/webhook"]:
            assert (await c.get(p)).status_code == 404, p
        assert (await c.post("/api/auth/demo", json={"role": "owner"})).status_code == 404
        r = await c.get("/"); assert r.headers["strict-transport-security"] and r.headers["x-frame-options"] == "DENY"
        assert (await c.get("/robots.txt")).text.startswith("User-agent: *")
    run(go())

def test_login_only_real_owner_and_no_session_leak():
    async def go():
        c = await _client()
        assert (await c.post("/api/auth/login", json={"username": "audit-owner", "password": "right"})).status_code == 401
        assert (await c.post("/api/auth/login", json={"username": "owner-live", "password": "demo-only"})).status_code == 401   # demo user
        r = await c.post("/api/auth/login", json={"username": "owner-live", "password": "right"})
        assert r.status_code == 200 and "Secure" in r.headers["set-cookie"]
        assert (await c.get("/api/corpus", headers={"x-session": "good"})).json()["seen_session"] == "good"
        assert (await c.get("/api/corpus", headers={"x-session": "demo"})).status_code == 401
        fresh = httpx.AsyncClient(transport=httpx.ASGITransport(app=pp.app, client=("127.0.0.1", 1)), base_url="http://pub")
        assert (await fresh.get("/api/me")).json()["user"] is None          # the proxy never remembers a session
        assert (await fresh.get("/api/corpus")).status_code == 401
    run(go())

def test_failed_login_throttle():
    async def go():
        c = await _client()
        codes = [(await c.post("/api/auth/login", json={"username": "owner-live", "password": "x"}, headers={"x-forwarded-for": "9.9.9.9"})).status_code for _ in range(7)]
        assert codes[:5] == [401] * 5 and codes[-1] == 429
    run(go())

def test_buyer_workspace_sessions_and_public_buyer_doors():
    async def go():
        c = await _client(); pp._buyer.clear()
        r = await c.post("/api/auth/login", json={"username": "acme-boss", "password": "buyer-pw"})
        assert r.status_code == 200
        assert (await c.get("/api/students", headers={"x-session": "T.acme-1a2b.r1"})).json()["seen_session"] == "T.acme-1a2b.r1"
        assert (await c.get("/api/students", headers={"x-session": "T.other-9z9z.r1"})).status_code == 401      # tenant id must match
        assert (await c.post("/api/auth/login", json={"username": "owner-live", "password": "fake-owner"})).status_code == 401  # owner name -> never a tenant
        assert (await c.post("/api/auth/login", json={"username": "sample-owner", "password": "buyer-pw"})).status_code == 401
        for p in ("/api/signup", "/api/signup/request", "/api/signup/start", "/api/signup/verify", "/api/join", "/api/auth/reset", "/api/auth/reset/start", "/api/auth/reset/verify"):
            assert (await c.post(p, json={})).status_code == 200, p                                           # reaches the app (which validates)
        assert (await c.post("/api/auth/sample", json={})).status_code == 404                                # ux1: no sample look-inside on the public door
        for p in ("/t/acme-1a2b/api/me", "/docs", "/mcp"):
            assert (await c.get(p, headers={"x-session": "T.acme-1a2b.r1"})).status_code == 404
        pp.BUYER_PER_HOUR = 3; pp._buyer.clear()
        codes = [(await c.post("/api/join", json={"accept_terms": True, }, headers={"x-forwarded-for": "8.8.4.4"})).status_code for _ in range(4)]
        assert codes == [200, 200, 200, 429]
        pp.BUYER_PER_HOUR = 60
    run(go())

def test_buyer_failures_dont_lock_the_owner_out():
    async def go():
        c = await _client()
        for i in range(8):
            await c.post("/api/auth/login", json={"username": f"buyer{i}", "password": "x"}, headers={"x-forwarded-for": f"7.7.7.{i}"})
        assert (await c.post("/api/auth/login", json={"username": "owner-live", "password": "right"}, headers={"x-forwarded-for": "6.6.6.6"})).status_code == 200
    run(go())

def test_static_assets_dont_eat_the_request_budget():
    async def go():
        old = pp.RPM; pp.RPM = 3; pp._hits.clear()
        try:
            c = await _client(); pp.RPM = 3
            if True:
                h = {"x-forwarded-for": "9.9.9.1"}
                for _ in range(6): assert (await c.get("/assets/x.js", headers=h)).status_code != 429
                codes = [(await c.get("/api/me", headers=h)).status_code for _ in range(4)]
                assert codes[-1] == 429 and 429 not in codes[:3]
        finally: pp.RPM = old; pp._hits.clear()
    run(go())

def test_slow_app_never_signs_a_member_out():
    """Under load /api/me can time out. That must not be cached as 'signed out' (it 401'd members mid-chat at 300 users):
    a session verified recently stays in; an unverified one gets 503 busy (retry), never 401."""
    async def go():
        c = await _client()
        assert (await c.get("/api/corpus", headers={"x-session": "good"})).status_code == 200      # verified, cached
        real = pp.client
        class Boom:
            def __getattr__(self, k): return getattr(real, k)
            async def get(self, *a, **k): raise httpx.ReadTimeout("slow")
        pp.client = Boom()
        k = __import__("hashlib").sha256(b"good").hexdigest(); pp._sess[k] = (__import__("time").time() - 1, True)   # cache just expired
        assert await pp._real_session("good") is True                                               # recently verified: still in
        assert await pp._real_session("never-seen") is None                                         # unknown: "busy", not "signed out"
        assert pp._sess.get(__import__("hashlib").sha256(b"never-seen").hexdigest()) is None        # and nothing cached
        pp._sess[k] = (__import__("time").time() - 10_000, True)
        assert await pp._real_session("good") is None                                               # verified too long ago: re-check
        pp.client = real
        assert (await c.get("/api/corpus", headers={"x-session": "demo"})).status_code == 401       # real "no" still 401
    run(go())


def test_cf_connecting_ip_not_trusted_by_default():
    # ngrok / Tailscale Funnel pass client headers through: a spoofed CF-Connecting-IP must not pick the rate-limit bucket
    from operator_ai import public_proxy as pp
    scope = {"client": ("127.0.0.1", 5555)}
    assert pp._ip(scope, {"cf-connecting-ip": "6.6.6.6", "x-forwarded-for": "1.2.3.4"}) == "1.2.3.4"
    assert pp._ip(scope, {"x-forwarded-for": "9.9.9.9, 1.2.3.4"}) == "1.2.3.4"   # rightmost = added by the tunnel
    assert pp._ip({"client": ("8.8.8.8", 1)}, {"x-forwarded-for": "1.2.3.4"}) == "8.8.8.8"


def test_public_base_is_the_configured_url_and_ignores_old_tunnel_files(tmp_path, monkeypatch):
    from operator_ai import oauth_connect as oc, config
    monkeypatch.setattr(config, "DATA_DIR", tmp_path); monkeypatch.delenv("OPERATOR_PUBLIC_URL", raising=False)
    (tmp_path / "public_prod").mkdir(); (tmp_path / "public_prod" / "url").write_text("https://a.ngrok-free.dev\n")
    monkeypatch.setattr(oc, "env", lambda n: "")
    assert oc.public_base(None) == "http://127.0.0.1:%d" % config.PORT and oc._bases() == set()
    monkeypatch.setattr(oc, "env", lambda n: "https://mbangai.com" if n == "OPERATOR_PUBLIC_URL" else "")
    assert oc.public_base(None) == "https://mbangai.com" and oc._bases() == {"https://mbangai.com"}


def test_community_invite_link_uses_public_base(tmp_path, monkeypatch):
    from operator_ai import oauth_connect as oc, config, buyer
    monkeypatch.setattr(config, "DATA_DIR", tmp_path); monkeypatch.setattr(oc, "env", lambda n: "")
    monkeypatch.setattr(buyer, "new_community_code", lambda *a, **k: "JOIN-test")
    assert buyer.community_create({}, {"username": "owner"})["link_url"] == ""     # no public base -> frontend falls back
    (tmp_path / "public_prod").mkdir(); (tmp_path / "public_prod" / "url").write_text("https://a.ngrok-free.dev\n")
    assert buyer.community_create({}, {"username": "owner"})["link_url"] == ""     # an old tunnel file is ignored
    monkeypatch.setattr(oc, "env", lambda n: "https://mbangai.com" if n == "OPERATOR_PUBLIC_URL" else "")
    r = buyer.community_create({}, {"username": "owner"})
    assert r["link_url"] == "https://mbangai.com/?invite=JOIN-test#/signup" and r["link_path"] == "/?invite=JOIN-test#/signup"
