"""Locked public front door (operator_ai/public_proxy.py) against a fake owner app: nothing but sign-in works without a real
owner session, blocked surfaces are 404, only the allow-listed owner can sign in, and no visitor ever inherits a session."""
import asyncio, json
import httpx
from operator_ai import public_proxy as pp

TOK = {"good": {"username": "owner-live", "demo": 0}, "demo": {"username": "owner-live", "demo": 1}}

async def fake(scope, receive, send):
    h = {k.decode(): v.decode() for k, v in scope["headers"]}
    body = b""
    while True:
        m = await receive(); body += m.get("body", b"")
        if not m.get("more_body"): break
    tok = h.get("x-session") or (h.get("cookie", "").split("opai_session=")[1].split(";")[0] if "opai_session=" in h.get("cookie", "") else None)
    status, hdrs, out = 200, [(b"content-type", b"application/json")], {}
    p = scope["path"]
    if p == "/api/me": out = {"user": TOK.get(tok)}
    elif p == "/api/auth/login":
        d = json.loads(body); t = {"right": "good", "demo-only": "demo"}.get(d.get("password"))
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
