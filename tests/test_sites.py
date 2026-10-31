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
