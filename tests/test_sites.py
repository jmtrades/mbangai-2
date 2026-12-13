from fastapi import FastAPI
from fastapi.testclient import TestClient
from operator_ai import sites


def _site(monkeypatch, kind, md="# Plan\n- Costs £3,000 and you make $10k\n- The full step by step framework for coaches"):
    monkeypatch.setattr(sites.llm, "budget_zero", lambda: True)
    return sites.build(kind, {"username": "t_sites"}, md, "Webinar plan & script")


def test_webinar_pages_render_submit_and_strip_money(monkeypatch):
    s = _site(monkeypatch, "webinar")
    app = FastAPI(); app.include_router(sites.router); c = TestClient(app)
    for p in s["pages"]:
        r = c.get(p["url"]); assert r.status_code == 200
        if p["key"] in ("register", "apply"): assert "<form" in r.text
        assert "£" not in r.text and "$10k" not in r.text
    reg = c.get(f"/s/{s['slug']}/register").text
    assert "Save my free seat" in reg
    r = c.post(f"/s/{s['slug']}/submit", data={"name": "A", "email": "bad", "_page": "register"}, follow_redirects=False)
    assert r.status_code == 303 and r.headers["location"].endswith("?e=email")
    r = c.post(f"/s/{s['slug']}/submit", data={"name": "A", "email": "a@example.com", "_page": "register"}, follow_redirects=False)
    assert r.status_code == 303 and r.headers["location"].endswith("/confirm")
    assert sites._count(s["slug"]) == 1
    assert c.post(f"/s/{s['slug']}/submit", data={"name": "B", "email": "b@example.com", "website": "x"}, follow_redirects=False).status_code == 303
    assert sites._count(s["slug"]) == 1   # honeypot stores nothing


def test_webinar_cta_is_a_seat_not_a_sale(monkeypatch):
    monkeypatch.setattr(sites.llm, "budget_zero", lambda: True)
    c, ai = sites.copy_for("webinar", "", {"offer": "Northside Reset"}, {}, "Webinar plan")
    assert "seat" in c["cta"].lower() and c["brand"] == "Northside Reset"


def test_site_subs_missing_file_is_empty_without_a_swallowed_log(monkeypatch, tmp_path):
    """A site with no submissions.jsonl yet is an empty list, not a logged FileNotFoundError."""
    from operator_ai import swallowed
    slug = "abcd1234efgh"
    monkeypatch.setattr(sites, "root", lambda: tmp_path)
    monkeypatch.setattr(sites, "_own", lambda s, u: {"slug": s})
    monkeypatch.setattr(sites, "public", lambda m: {"slug": m["slug"]})
    before = swallowed.counts().get("sites.site_subs", 0)
    out = sites.site_subs(slug, {"username": "owner"})
    assert out["submissions"] == [] and swallowed.counts().get("sites.site_subs", 0) == before
    d = tmp_path / slug
    d.mkdir()
    (d / "submissions.jsonl").write_text('{"email":"a@b.c"}\n{"email":"c@d.e"}\n', encoding="utf-8")
    out = sites.site_subs(slug, {"username": "owner"})
    assert [r["email"] for r in out["submissions"]] == ["c@d.e", "a@b.c"]
    assert swallowed.counts().get("sites.site_subs", 0) == before


def test_when_parsing_and_default():
    import datetime as dt
    now = dt.datetime(2026, 10, 31, 14, 0, tzinfo=sites.UK)   # a Saturday
    d = sites.parse_when("build me a webinar funnel", now)
    assert d["picked"] is False and d["label"] == "Thursday 5 November · 7pm UK time"
    assert sites.parse_when("webinar next tuesday 8pm", now)["label"] == "Tuesday 3 November · 8pm UK time"
    assert sites.parse_when("on 12 November at 19:30", now)["label"] == "Thursday 12 November · 7:30pm UK time"
    assert sites.parse_when("tomorrow 7:30pm", now)["picked"] is True


def test_when_shows_on_page_and_is_editable(monkeypatch):
    monkeypatch.setattr(sites.llm, "budget_zero", lambda: True)
    s = sites.build("webinar", {"username": "t_sites"}, "", "Webinar plan", ask="webinar on Friday at 6pm")
    app = FastAPI(); app.include_router(sites.router); c = TestClient(app)
    reg = c.get(f"/s/{s['slug']}/register").text
    assert s["when"]["picked"] and "Friday" in reg and "6pm UK time" in reg and "set before going live" not in reg
    u = {"username": "t_sites", "role": "owner"}
    monkeypatch.setattr(sites, "_own", lambda slug, user: sites._meta(slug))
    out = sites.site_when(s["slug"], {"when": "2099-01-08T19:30"}, u)
    assert out["when"]["label"].endswith("7:30pm UK time") and "7:30pm UK time" in c.get(f"/s/{s['slug']}/confirm").text
