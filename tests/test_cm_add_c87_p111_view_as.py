"""Master P1-11 (O13): owner "view as member" is read-only, short-lived and audited; a member workspace's own owner can't start it."""
import pathlib

from operator_ai import db, tenancy, view_as

ROOT = pathlib.Path(__file__).resolve().parents[1]
TID = "p111-viewas"


def _ten():
    if not tenancy.get(TID): tenancy.provision(TID, "P111 Coaching Co", kind="client", owner_username="p111-u", owner_password="pw-long-enough-1")
    return tenancy.get(TID)


def _audits(action):
    return db.q("SELECT * FROM audit WHERE action=? AND target=?", (action, f"tenant:{TID}"))


def test_token_rules():
    assert view_as.parts("T.ws1.V2000000000.abc") == ("ws1", 2000000000)
    assert view_as.parts("T.ws1.abcdef") is None and view_as.parts("plain") is None
    assert view_as.expired("T.ws1.V100.abc", now=101) and not view_as.expired("T.ws1.V100.abc", now=99)
    assert view_as.blocked("T.ws1.V1.abc", "POST", "/api/profile") and not view_as.blocked("T.ws1.V1.abc", "GET", "/api/profile")
    assert not view_as.blocked("T.ws1.V1.abc", "POST", "/api/owner/view-as/end") and not view_as.blocked("T.ws1.abc", "POST", "/api/profile")


def test_owner_views_read_only_and_audited_then_ends():
    from tests.test_v2 import client
    t = _ten()
    with tenancy.use(t):
        before = db.q("SELECT last_login FROM users WHERE username='p111-u'", one=True)["last_login"]
    c = client("owner")
    r = c.post(f"/api/owner/view-as/{TID}")
    assert r.status_code == 200 and r.json()["read_only"]
    assert f"opai_session=T.{TID}.V" in r.headers.get("set-cookie", "")
    me = c.get("/api/me").json()
    assert me["view_as"]["name"] == "P111 Coaching Co" and me["view_as"]["read_only"]
    w = c.put("/api/profile", json={"data": {"offer": "changed"}})
    assert w.status_code == 403 and "read-only" in w.json()["detail"]
    assert c.post("/api/agent/threads", json={}).status_code == 403
    with tenancy.use(t):
        assert db.q("SELECT 1 FROM audit WHERE action='view_as_start' AND target=?", (f"tenant:{TID}",), one=True)
        assert db.q("SELECT last_login FROM users WHERE username='p111-u'", one=True)["last_login"] == before   # the member's sign-in untouched
    assert _audits("view_as_start")
    e = c.post("/api/owner/view-as/end")
    assert e.status_code == 200 and e.json()["ended"]
    assert _audits("view_as_end")
    assert "view_as" not in c.get("/api/me").json()


def test_member_workspace_owner_cannot_view_as():
    from tests.test_v2 import client
    _ten()
    from operator_ai import auth
    t = tenancy.get(TID)
    with tenancy.use(t):
        u = db.q("SELECT * FROM users WHERE username='p111-u'", one=True)
        tok = auth._session(u, prefix=f"T.{TID}.")
    c = client(None)
    r = c.post(f"/api/owner/view-as/{TID}", headers={"x-session": tok})
    assert r.status_code == 403


def test_banner_and_members_button():
    app = (ROOT / "web" / "src" / "App.tsx").read_text(encoding="utf-8")
    assert 'data-testid="view-as-banner"' in app and "(read-only)." in app and "/api/owner/view-as/end" in app
    m = (ROOT / "web" / "src" / "views" / "Members.tsx").read_text(encoding="utf-8")
    assert "/api/owner/view-as/${tid}" in m
