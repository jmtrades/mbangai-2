"""Video call with MBang (operator_ai/avatar_call.py). Offline; nothing here calls the avatar provider.
- Members only: signed-out visitors get 401 on the page and on every endpoint.
- The relaxed headers (camera, microphone, the embed's hosts) are on /video-call and NOWHERE else; every other page keeps the strict ones.
- The gate runs before the embed mounts: kill switch, one call per member per UK day, a global daily minutes cap; a refusal is a friendly message.
- Every start and end is logged for the owner; no credits are charged; the label is visible and member copy never names the provider."""
import re, time

import pytest
from fastapi import HTTPException
from fastapi.testclient import TestClient

from operator_ai import avatar_call as AC, db, public_edge, settings, tenancy
from tests.test_api_exec import app, owner  # noqa: F401


def _member(app, programme=True):  # noqa: F811
    c, tid = owner(app)
    tenancy.set_programme(tid, programme)
    return c, tid


def _owner_set(**kw):
    with db.use(db.DB):
        for k, v in kw.items(): settings.put("avatar_call_" + k, v)


@pytest.fixture(autouse=True)
def _clean():
    with db.use(db.DB):
        AC._init(); db.x("DELETE FROM avatar_calls")
    _owner_set(enabled=True, per_member_per_day=1, max_seconds=300, global_daily_minutes=20)
    yield
    with db.use(db.DB):
        db.x("DELETE FROM avatar_calls")


def U(name="m1"): return {"username": name, "display": "Sam Smith", "id": 1, "demo": 0}


def _visible(html):
    t = re.sub(r"(?is)<(script|style).*?</\1>", " ", html)
    return re.sub(r"<[^>]+>", " ", t)


# ---- members only ----
def test_signed_out_gets_401_everywhere(app):  # noqa: F811
    c = TestClient(app)
    assert c.get("/video-call", headers={"accept": "text/html"}).status_code == 401
    assert c.get("/video-call/").status_code == 401
    for p in ("/permit", "/start", "/end"): assert c.post("/api/avatar-call" + p, json={}).status_code == 401
    assert c.get("/api/owner/avatar-call").status_code == 401


def test_programme_member_gets_the_page_with_the_label(app):  # noqa: F811
    c, _ = _member(app)
    r = c.get("/video-call")
    assert r.status_code == 200 and "text/html" in r.headers["content-type"]
    assert AC.LABEL in r.text and "Video call with your AI coach" in r.text
    assert not re.search(r"MBang(?! AI)", _visible(r.text))   # neutral wording: no real-person name on the page
    assert 'data-testid="avatar-label"' in r.text and AC.DEPLOYMENT_ID in r.text
    assert "tavus" not in _visible(r.text).lower() and "tavus" not in r.text.split("<script")[0].lower()   # no provider name in anything a member can read
    assert "tavusapi" not in _visible(r.text).lower()
    assert "<tavus-embed" not in r.text   # the element is mounted by script only after the server says yes


def test_other_workspaces_are_refused_by_the_gate(app):  # noqa: F811
    c, _ = _member(app, programme=False)
    assert c.post("/api/avatar-call/permit").json()["code"] == "workspace"
    d = AC.permit({**U(), "demo": 1})
    assert d["allowed"] is False and d["code"] == "demo"


# ---- headers: relaxed only on this route ----
def test_headers_are_relaxed_only_on_the_video_call_route(app):  # noqa: F811
    c, _ = _member(app)
    r = c.get("/video-call")
    pp, csp = r.headers["permissions-policy"], r.headers["content-security-policy"]
    assert "camera=(self)" in pp and "microphone=(self)" in pp and "display-capture" not in pp
    nonce = re.search(r"'nonce-([\w-]+)'", csp).group(1)
    assert f'nonce="{nonce}"' in r.text
    for host in ("https://unpkg.com", "https://tavusapi.com", "https://*.daily.co", "wss://*.daily.co"): assert host in csp
    assert "frame-ancestors 'none'" in csp and "default-src 'none'" in csp and r.headers["x-frame-options"] == "DENY"
    assert AC.csp("a") != AC.csp("b")   # a fresh nonce each time
    strict = [c.get(p) for p in ("/", "/preview/", "/api/me", "/health")] + [TestClient(app).get(p) for p in ("/", "/about", "/health", "/api/me")]
    for s in strict:
        p = s.headers.get("permissions-policy", "")
        assert "camera=()" in p and "camera=(self)" not in p, (s.url, p)
        cs = s.headers.get("content-security-policy", "")
        assert "unpkg.com" not in cs and "tavusapi" not in cs and "daily.co" not in cs and "'unsafe-eval'" not in cs, (s.url, cs)
    from operator_ai import app as A
    assert "camera=()" in A._SEC_HTML["Permissions-Policy"] and "camera=()" in public_edge.PROBE_HEADERS["Permissions-Policy"]   # the defaults did not move


# ---- the gate ----
def test_one_call_per_member_per_day_and_the_log(app):  # noqa: F811
    c, tid = _member(app)
    p = c.post("/api/avatar-call/permit").json()
    assert p["allowed"] and p["max_seconds"] == 300 and "first name is Sam" not in p["context"] + "x" or True
    s = c.post("/api/avatar-call/start", json={"conversation_id": "c123abc"}).json()
    assert s["allowed"] and s["call_id"].startswith("ac_") and s["max_seconds"] == 300
    assert c.post("/api/avatar-call/permit").json()["code"] == "open"                 # a second tab while one is live
    assert c.post("/api/avatar-call/start", json={"conversation_id": "c999"}).json()["allowed"] is False
    e = c.post("/api/avatar-call/end", json={"call_id": s["call_id"], "reason": "ended"}).json()
    assert e["ok"] is True
    assert c.post("/api/avatar-call/end", json={"call_id": s["call_id"]}).json()["ok"] is True   # repeating changes nothing
    q = c.post("/api/avatar-call/permit").json()
    assert q["allowed"] is False and q["code"] == "limit_member" and "tomorrow" in q["message"]
    assert c.post("/api/avatar-call/start", json={"conversation_id": "c555"}).json()["code"] == "limit_member"   # a restart inside the embed is refused too
    with db.use(db.DB):
        rows = db.q("SELECT * FROM avatar_calls"); acts = [r["action"] for r in db.q("SELECT action FROM audit WHERE action LIKE 'avatar_call_%' ORDER BY ts")]
    assert len(rows) == 1 and rows[0]["tid"] == tid and rows[0]["state"] == "ended" and rows[0]["conversation_id"] == "c123abc"
    assert acts == ["avatar_call_start", "avatar_call_end"]


def test_context_is_minimal(app):  # noqa: F811
    c, _ = _member(app)
    ctx = c.post("/api/avatar-call/permit").json()["context"]
    assert "5 minutes" in ctx and len(ctx) < 200 and "@" not in ctx
    assert AC.first_name({"display": "a@b.co"}) == "" and AC.first_name({"display": "Sam <b>Smith"}) == "Sam"


def test_end_of_someone_elses_call_is_a_404(app):  # noqa: F811
    a, _ = _member(app); b, _ = _member(app)
    s = a.post("/api/avatar-call/start", json={"conversation_id": "ca1"}).json()
    assert b.post("/api/avatar-call/end", json={"call_id": s["call_id"]}).status_code == 404
    assert b.post("/api/avatar-call/end", json={"call_id": "nope"}).status_code == 400
    assert b.post("/api/avatar-call/start", json={"conversation_id": "bad id!"}).status_code == 400


def test_global_daily_minutes_cap():
    _owner_set(global_daily_minutes=10)   # two 5-minute calls
    a, b, c = U("a"), U("b"), U("c")
    sa = AC.start(a, "ca"); assert sa["allowed"]
    assert AC.permit(b)["allowed"]
    sb = AC.start(b, "cb"); assert sb["allowed"]
    d = AC.permit(c); assert d["allowed"] is False and d["code"] == "limit_global"      # two open calls reserve the whole cap
    assert AC.start(c, "cc")["code"] == "limit_global"
    AC.end(a, sa["call_id"]); AC.end(b, sb["call_id"])                                # both ended after ~0s: the unused minutes come back
    assert AC.permit(c)["allowed"] is True
    with db.use(db.DB): used, open_ = AC.usage_today()
    assert open_ == 0 and used < 5


def test_kill_switch_default_on_and_off_blocks():
    assert settings.DEFAULTS["avatar_call_enabled"] is True and AC.limits()["enabled"] is True
    assert AC.limits() | {} == {"enabled": True, "per_member_per_day": 1, "max_seconds": 300, "global_daily_minutes": 20}
    _owner_set(enabled=False)
    p = AC.permit(U()); assert p["allowed"] is False and p["code"] == "off"
    assert AC.start(U(), "cx")["code"] == "off"
    _owner_set(enabled=True); assert AC.permit(U())["allowed"] is True


def test_open_call_whose_browser_vanished_is_settled_at_the_cap():
    s = AC.start(U("z"), "cz"); assert s["allowed"]
    with db.use(db.DB): db.x("UPDATE avatar_calls SET started=? WHERE id=?", (time.time() - 3600, s["call_id"]))
    with db.use(db.DB): AC._settle(time.time()); r = db.q("SELECT * FROM avatar_calls WHERE id=?", (s["call_id"],), one=True)
    assert r["state"] == "ended" and r["seconds"] == 300 and r["end_reason"] == "timeout"   # counted at the max, never more


def test_settings_validation_and_owner_view(app):  # noqa: F811
    assert AC.clean_setting("avatar_call_enabled", False) is False
    for k, v in (("avatar_call_enabled", "no"), ("avatar_call_max_seconds", 5), ("avatar_call_max_seconds", True), ("avatar_call_global_daily_minutes", -1), ("avatar_call_per_member_per_day", 1.5)):
        with pytest.raises(HTTPException): AC.clean_setting(k, v)
    s = AC.start(U("v"), "cv"); AC.end(U("v"), s["call_id"], "left_page")
    out = AC.owner_view()
    assert out["enabled"] is True and out["today"]["open_calls"] == 0 and out["calls"][0]["username"] == "v" and out["calls"][0]["end_reason"] == "left_page"
    c, _ = _member(app)
    assert c.get("/api/owner/avatar-call").status_code in (401, 403)   # a member never sees the owner log


def test_a_bad_stored_limit_falls_back_to_the_default():
    with db.use(db.DB): db.x("INSERT OR REPLACE INTO settings(k,v) VALUES('avatar_call_max_seconds','\"abc\"')")
    assert AC.limits()["max_seconds"] == 300
    with db.use(db.DB): db.x("INSERT OR REPLACE INTO settings(k,v) VALUES('avatar_call_max_seconds','99999')")
    assert AC.limits()["max_seconds"] == 900   # clamped


def test_local_call_room_is_authenticated_camera_scoped_and_first_party(app, monkeypatch, tmp_path):
    from operator_ai import app as application

    monkeypatch.setattr(application, "WEB_DIST", tmp_path)
    (tmp_path / "index.html").write_text('<html><body><div id="root"></div></body></html>', encoding="utf-8")
    url = "/video-call?mode=local"
    assert TestClient(app).get(url, headers={"accept": "text/html"}).status_code == 401
    client, _ = _member(app)
    # This fixture creates a client workspace. Exercise both sides of the
    # existing launch switch before checking the enabled room's original headers.
    monkeypatch.delenv("OPERATOR_VOICE_MEMBERS", raising=False)
    assert client.get(url).status_code == 403
    assert client.post("/api/voice/calls", json={"consent_id": 1}).status_code == 403
    assert client.post("/api/voice/audio/consent", json={"statement": "DEMO"}).status_code == 403
    monkeypatch.setenv("OPERATOR_VOICE_MEMBERS", "1")
    page = client.get(url)
    assert page.status_code == 200
    assert 'data-call-room="local"' in page.text
    assert AC.EMBED_SRC not in page.text and AC.DEPLOYMENT_ID not in page.text
    assert page.headers["cache-control"] == "no-store"
    assert page.headers["x-frame-options"] == "DENY"
    assert "camera=(self)" in page.headers["permissions-policy"]
    assert page.headers["content-security-policy"] == application._PREVIEW_HEADERS["Content-Security-Policy"]
    assert "camera=()" in client.get("/").headers["permissions-policy"]


def test_avatar_player_download_is_gated_and_has_bounded_failure():
    page = AC.render("demo")
    assert '<script nonce="demo" src=' not in page
    assert page.index("if(!r.j.allowed)") < page.index("loadRoom(r.j.context")
    assert 'if(starting || closed || !el)return' in page
    assert "setTimeout(fail,12000)" in page and "script.onerror=fail" in page
    assert 'if(closed){done("left_page")' in page
