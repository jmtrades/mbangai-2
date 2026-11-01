"""Optional sign-in on mini-apps: off by default; invite codes; open sign-up; entries tagged per user; removed users lose access."""
import re
from fastapi.testclient import TestClient
from operator_ai import app as A, tools_builder, sites, app_logins

def _client(): return TestClient(A.app, follow_redirects=False)

def _app(kind="kpi"):
    return tools_builder.build({"username": "owner_t", "role": "owner"}, "build me a kpi tracker" if kind == "kpi" else "build me a client intake form", None, kind)

def test_off_by_default_and_invite_flow(tmp_path, monkeypatch):
    s = _app(); slug = s["slug"]; c = _client()
    assert s["login"]["mode"] == "off"
    assert c.get(f"/s/{slug}/app").status_code == 200                    # public when off
    m = sites._meta(slug); code = app_logins.add_user(m, "Sam Client")
    assert sites._meta(slug)["login"]["mode"] == "invite"
    r = c.get(f"/s/{slug}/app"); assert r.status_code == 303 and r.headers["location"].endswith("/login")
    assert "Access code" in c.get(f"/s/{slug}/login").text
    bad = c.post(f"/s/{slug}/login", data={"name": "Sam Client", "password": "nope"}); assert "match. Check them" in bad.text
    ok = c.post(f"/s/{slug}/login", data={"name": "sam client", "password": code}); assert ok.status_code == 303
    page = c.get(f"/s/{slug}/app"); assert page.status_code == 200 and "Signed in as" in page.text and "Save day to my account" in page.text
    tok = re.search(r"name='_who' value='([^']+)'", page.text).group(1)
    sub = c.post(f"/s/{slug}/submit", data={"_who": tok.replace("&#x27;", "'"), "_page": "app", "date": "2026-11-02", "leads": "7", "calls": "2", "sales": "1"})
    assert sub.status_code == 303 and sub.headers["location"].endswith("/app")
    again = c.get(f"/s/{slug}/app"); assert '"2026-11-02", 7, 2, 1' in again.text
    rows = (sites.root() / slug / "submissions.jsonl").read_text()
    assert '"user": "Sam Client"' in rows and code not in rows and code not in (sites.root() / slug / "site.json").read_text()
    app_logins.remove_user(sites._meta(slug), "Sam Client")
    assert c.get(f"/s/{slug}/app").status_code == 303                   # removed: signed cookie no longer works
    nope = _client().post(f"/s/{slug}/submit", data={"_page": "app", "leads": "1"}); assert nope.headers["location"].endswith("/login")

def test_open_signup(tmp_path):
    s = _app("intake"); slug = s["slug"]; c = _client()
    app_logins.set_mode(sites._meta(slug), "open")
    assert "Create a login" in c.get(f"/s/{slug}/login").text
    assert "8 characters" in c.post(f"/s/{slug}/signup", data={"name": "Ana", "email": "ana@example.com", "password": "short"}).text
    r = c.post(f"/s/{slug}/signup", data={"name": "Ana", "email": "ana@example.com", "password": "longenough1"}); assert r.status_code == 303
    assert "Signed in as" in c.get(f"/s/{slug}/app").text
    assert "taken" in _client().post(f"/s/{slug}/signup", data={"name": "ana", "email": "a2@example.com", "password": "longenough2"}).text
    assert app_logins.state(sites._meta(slug))["users"][0]["self"] is True
    assert "pw" not in str(sites.public(sites._meta(slug))["login"]) and "key" not in sites.public(sites._meta(slug))["login"]
