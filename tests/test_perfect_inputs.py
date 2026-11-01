"""perfect-v1: a new chat with a wrong-typed body is a 4xx and leaves NO empty thread behind."""
from tests.test_parity_v3 import client, _no_ai

def test_new_thread_bad_types_4xx_no_empty_thread(monkeypatch):
    _no_ai(monkeypatch); c = client("owner")
    n0 = len(c.get("/api/mbang/agent/threads").json()["items"])
    for body in ({"text": 123}, {"text": {"a": 1}}, {"text": ["x"]}, {"text": "hi", "attachments": "abc"}):
        r = c.post("/api/mbang/agent/threads", json=body)
        assert 400 <= r.status_code < 500, (body, r.status_code)
    assert len(c.get("/api/mbang/agent/threads").json()["items"]) == n0
    ok = c.post("/api/mbang/agent/threads", json={})          # the New chat button: empty body is fine
    assert ok.status_code == 200 and ok.json()["id"]
    tid = ok.json()["id"]
    assert 400 <= c.post(f"/api/mbang/agent/threads/{tid}/messages", json={"text": 5}).status_code < 500

def test_webinar_ops_input_checked_and_ai_flag(monkeypatch):
    import pytest
    from fastapi import HTTPException
    from operator_ai.app import _web_input
    assert _web_input({"title": " T ", "registrants": "140", "show_rate": "30", "length_min": 75}) == {"title": "T", "registrants": 140, "show_rate": 0.3, "length_min": 75}
    for bad in ({"registrants": "lots"}, {"title": 5}, {"show_rate": 7000}, {"days_left": True}, [1]):
        with pytest.raises(HTTPException) as e: _web_input(bad)
        assert e.value.status_code == 422
    _no_ai(monkeypatch); c = client("owner")
    assert c.post("/api/webinar", json={"text": 5, "registrants": "x"}).status_code == 422
    from operator_ai.agents import webinar_ops
    out = webinar_ops.run({"title": "DEMO t", "registrants": 10, "days_left": 2, "daily_registrations": 5, "show_rate": .3, "length_min": 60})
    assert out["ai"] is False and "template" in out["ai_note"] and out["pack"]["run_of_show"]


def test_roles_brief_parse_and_counts():
    from operator_ai.roles import core, copywriter as cw
    r = core.from_request("Brief: offer is a 6 week sales bootcamp for new closers, price £497, promise: book 10 calls a week")
    assert r == {"offer": "6 week sales bootcamp", "audience": "new closers", "price": "£497", "promise": "book 10 calls a week"}
    r = core.from_request("Offer: Leeds dental implants clinic. Audience: people over 50 missing teeth. Write 5 ads")
    assert r["offer"] == "Leeds dental implants clinic" and r["audience"] == "people over 50 missing teeth"
    assert core.from_request('three hooks for my offer "The Calm Closer" programme')["offer"] == "The Calm Closer"
    assert core.from_request("I sell a done-for-you LinkedIn ghostwriting service to B2B founders at £1500/month")["offer"] == "done-for-you LinkedIn ghostwriting service"
    assert core.from_request("write me hooks")["offer"] is None
    f = {"offer": "The Calm Closer", "niche": "new closers", "promise": "book 10 calls a week", "price": ""}
    import re
    for kind, req, want, rx in (("hooks", "write me 10 hooks", 10, r"(?m)^- "), ("hooks", "three hooks", 3, r"(?m)^- "), ("hooks", "hooks please", 15, r"(?m)^- "),
                                ("hooks", "22 hooks", 22, r"(?m)^- "), ("ads", "write 5 ads", 5, r"(?m)^## Ad "), ("email", "a 7-email sequence", 7, r"(?m)^## Email "),
                                ("dm", "8 DM openers", 8, r"(?m)^- \*\*Opener")):
        n = cw.how_many(kind, req); assert n == want, (kind, req, n)
        assert len(re.findall(rx, cw._rules(kind, f, n))) == want, (kind, req)


def test_copywriter_write_respects_count_without_ai(monkeypatch):
    from operator_ai.roles import copywriter as cw, core
    monkeypatch.setattr(core, "ai_json", lambda *a, **k: None)
    monkeypatch.setattr(core, "profile", lambda u: {})
    monkeypatch.setattr(core, "ground", lambda *a, **k: [])
    kind, title, md, ev, ai = cw.write("write me 6 hooks for my 12-week fat loss coaching for busy mums", {"username": "demo_x"})
    assert kind == "hooks" and not ai and "12-week fat loss coaching" in md
    assert md.count("\n- **") == 6
    # AI returning too many hooks gets trimmed to the number asked for
    monkeypatch.setattr(core, "ai_json", lambda *a, **k: {"title": "t", "markdown": "intro line here\n" + "\n".join(f"- **Pain:** hook number {i} for busy mums who want results" for i in range(12))})
    kind, title, md, ev, ai = cw.write("write me 4 hooks", {"username": "demo_x"})
    assert ai and md.count("\n- **") == 4
