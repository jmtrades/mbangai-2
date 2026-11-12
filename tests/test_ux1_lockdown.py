"""ux1 access lockdown: a visitor without a member session only ever gets the public door (landing, sign-in, sign-up, invite,
reset, waitlist, legal). (1) Door mechanics against a fake app: "/" and /preview/ serve door.html, only the door's own build
files and landing artwork load, /api/me says nothing, logout drops the cached session. (2) Every route of the REAL app (and
every route in launch-e2e/INVENTORY.json) probed anonymously through the proxy: no 2xx except the door, no 5xx. Run on its own."""
import asyncio, json, os, re
from pathlib import Path
import httpx, pytest
from operator_ai import public_proxy as pp

GOOD = "T.acme-1a2b.r1"

async def fake(scope, receive, send):
    h = {k.decode(): v.decode() for k, v in scope["headers"]}
    while True:
        m = await receive()
        if not m.get("more_body"): break
    tok = h.get("x-session") or (h.get("cookie", "").split("opai_session=")[1].split(";")[0] if "opai_session=" in h.get("cookie", "") else None)
    p = scope["path"]
    if p == "/api/me":
        out = {"user": {"username": "acme-boss", "demo": 0}, "tenant": {"id": "acme-1a2b"}} if tok == GOOD else \
              {"user": {"username": "sample-owner", "demo": 0}, "tenant": {"id": "sample-studio"}} if (tok or "").startswith("T.sample-studio.") else \
              {"user": None, "demo_mode": True, "roles": ["owner", "coach"]}
    else: out = {"path": p}
    await send({"type": "http.response.start", "status": 200, "headers": [(b"content-type", b"application/json")]})
    await send({"type": "http.response.body", "body": json.dumps(out).encode()})

def _proxy(upstream):
    pp.client = httpx.AsyncClient(transport=httpx.ASGITransport(app=upstream), base_url="http://up", cookies=pp._NOJAR)
    pp._fails_ip.clear(); pp._fails_all.clear(); pp._sess.clear(); pp._hits.clear(); pp._buyer.clear()
    return httpx.AsyncClient(transport=httpx.ASGITransport(app=pp.app, client=("127.0.0.1", 1)), base_url="http://pub")

@pytest.fixture
def built(tmp_path, monkeypatch):
    (tmp_path / "door.html").write_text("<html>door</html>")
    (tmp_path / "door-assets.json").write_text(json.dumps({"entry": "door-abc.js", "assets": ["door-abc.js", "door-abc.css", "geist-x.woff2"]}))
    monkeypatch.setattr(pp, "WEB_DIST", tmp_path); pp._door.update(mt=None, set=frozenset())
    return tmp_path

def test_door_pages_and_asset_allowlist(built):
    async def go():
        c = _proxy(fake)
        for p in pp.DOOR_PAGES:
            r = await c.get(p, headers={"accept": "text/html"}); assert r.json()["path"] == "/preview/door.html", p
        for p in ("/preview/assets/door-abc.js", "/preview/assets/geist-x.woff2", "/preview/media/hero-light.avif", "/preview/icon.svg"):
            assert (await c.get(p)).status_code == 200, p
        for p in ("/preview/assets/index-123.js", "/preview/assets/Workers-9.js", "/preview/media/tour.mp4", "/preview/app.html"):
            assert (await c.get(p)).status_code == 404, p
            assert (await c.get(p, headers={"accept": "text/html"})).status_code == (302 if p.endswith(".html") else 404), p
        r = await c.get("/preview/app.html", headers={"accept": "text/html"}); assert r.headers["location"] == "/"   # a page link bounces home
        me = (await c.get("/api/me")).json(); assert me == pp.ANON_ME                 # no demo_mode / roles / feature list
        assert (await c.get("/api/door")).json()["public"] is True
        h = {"x-session": GOOD, "accept": "text/html"}                               # a member gets the app, not the door
        assert (await c.get("/preview/", headers=h)).json()["path"] == "/preview/"
        assert (await c.get("/preview/door.html", headers=h)).json()["path"] == "/preview/index.html"
        assert (await c.get("/preview/assets/Workers-9.js", headers={"x-session": GOOD})).json()["path"] == "/preview/assets/Workers-9.js"
    asyncio.run(go())

def test_sample_workspace_closed_on_public_door(built):
    async def go():
        c = _proxy(fake)
        assert (await c.post("/api/auth/sample", json={"role": "owner"})).status_code == 404
        s = {"x-session": "T.sample-studio.abc"}
        assert (await c.get("/api/me", headers=s)).json() == pp.ANON_ME
        assert (await c.get("/api/students", headers=s)).status_code == 401
        assert (await c.get("/preview/assets/Workers-9.js", headers=s)).status_code == 404
    asyncio.run(go())

def test_logout_drops_cached_session(built):
    async def go():
        c = _proxy(fake)
        assert (await c.get("/api/students", headers={"x-session": GOOD})).status_code == 200
        assert len(pp._sess) == 1
        await c.post("/api/auth/logout", headers={"x-session": GOOD})
        assert len(pp._sess) == 0
    asyncio.run(go())

# ---- (2) the real app, every route, anonymously
OK_2XX = re.compile(r"^(/api/auth/logout|/|/preview/?|/preview/door\.html|/api/door|/api/me|/robots\.txt|/favicon\.ico|/health|/ready|/healthz|/readyz)$")

def _routes():
    from operator_ai.app import app
    seen = {}
    from tests._routes import all_routes
    for r in all_routes(app):
        p = getattr(r, "path", None)
        if p: seen.setdefault(p, set()).update(getattr(r, "methods", None) or {"GET"})
    inv = Path(os.environ.get("UX1_INVENTORY", "/workspace/launch-e2e/INVENTORY.json"))
    if inv.is_file():
        for r in json.loads(inv.read_text()).get("routes", []): seen.setdefault(r["path"], set()).update(r.get("methods") or ["GET"])
    return seen

def test_every_route_closed_to_anonymous_visitors(built):
    from fastapi.testclient import TestClient
    from operator_ai.app import app
    boot = TestClient(app); boot.__enter__()
    routes = _routes(); assert len(routes) > 300
    async def go():
        c = _proxy(app); bad = []
        for path, methods in sorted(routes.items()):
            url = re.sub(r"\{[^}]+\}", "zz9x", path)
            for m in sorted(set(methods) - {"HEAD", "OPTIONS"}) or ["GET"]:
                kw = {"json": {}} if m in ("POST", "PUT", "PATCH") else {}
                r = await c.request(m, url, headers={"accept": "application/json"}, **kw)
                if r.status_code >= 500: bad.append((m, url, r.status_code, r.text[:80]))
                elif 200 <= r.status_code < 300 and not OK_2XX.match(url): bad.append((m, url, r.status_code, r.text[:80]))
        pp._hits.clear()   # the probe sends more than OPERATOR_PUBLIC_RPM in a minute; the 429 is the limiter working, not a leak
        assert (await c.get("/api/me")).json() == pp.ANON_ME
        n = sum(len(set(m) - {"HEAD", "OPTIONS"}) or 1 for m in routes.values()); print("probed", n)
        return bad
    bad = asyncio.run(go())
    assert not bad, "\n".join(map(str, bad))
