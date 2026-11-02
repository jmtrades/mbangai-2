"""perfect-v1 (t208u): every built piece can be customised with AI by instruction (new version kept), rewritten, or rebuilt on the method;
no silent template when the AI is off; chat 'make the webinar more aggressive on the offer' revises the saved webinar."""
from operator_ai import mbang, llm, db, agent
from tests.test_parity_v3 import client, wait, _no_ai

MD = "# DEMO webinar\n\n## Offer stack\n\nYou get the core programme.\n\n## Close\n\nBook a call if it fits.\n"

def _seed(owner="owner"):
    mbang.init()
    return mbang.save(owner, "webinar", "DEMO webinar", "build my webinar", MD, [], {"ai": True}, None, True)

def test_revise_edit_makes_new_version_and_keeps_original(monkeypatch):
    c = client("owner"); did = _seed(c.get("/api/auth/me").json().get("username", "owner"))
    monkeypatch.setattr(llm, "available", lambda: True)
    monkeypatch.setattr(llm, "chat", lambda *a, **k: ({"edits": [{"find": "You get the core programme.", "replace": "You get the core programme, plus weekly live calls."}], "summary": "offer sharper"}, {}))
    out = mbang.revise(did, "make the offer more aggressive", {"username": "owner", "role": "owner"}, "edit")
    nid = out["deliverables"][0]["id"]; new = mbang.deliverable(nid)
    assert nid != did and "weekly live calls" in new["markdown"] and new["meta"]["version"] == 2 and new["meta"]["root"] == did and new["meta"]["ai"] is True
    assert "core programme." in mbang.deliverable(did)["markdown"]          # the original is untouched
    vs = c.get(f"/api/mbang/deliverables/{nid}/versions").json()["items"]
    assert [v["id"] for v in vs][:1] == [did] and nid in [v["id"] for v in vs] and vs[-1]["instruction"].startswith("make the offer")

def test_revise_ai_off_changes_nothing(monkeypatch):
    _no_ai(monkeypatch); did = _seed()
    n0 = db.q("SELECT COUNT(*) n FROM deliverables", one=True)["n"]
    with llm.offline():
        out = mbang.revise(did, "make it punchier", {"username": "owner", "role": "owner"}, "edit")
    assert out["error"] == "ai_off" and "nothing was changed" in out["message"] and not out["deliverables"]
    assert db.q("SELECT COUNT(*) n FROM deliverables", one=True)["n"] == n0

def test_revise_endpoint_validates():
    c = client("owner"); did = _seed()
    assert c.post(f"/api/mbang/deliverables/{did}/revise", json={"instruction": "", "mode": "edit"}).status_code == 400
    assert c.post("/api/assistant/deliverables/99999999/revise", json={"instruction": "x"}).status_code == 404

def test_chat_revises_saved_webinar_across_threads():
    p = agent.plan_rules("make the webinar more aggressive on the offer", None, False)
    assert p["calls"][0] == {"tool": "edit", "instruction": "make the webinar more aggressive on the offer", "skill": "webinar"}
    p2 = agent.plan_rules("build me a new webinar for my offer", None, False)
    assert p2["calls"][0]["tool"] != "edit"

def _site(monkeypatch):
    from operator_ai import sites
    _no_ai(monkeypatch)
    with llm.offline():
        return sites.build("vsl", {"username": "owner", "role": "owner"}, MD, "DEMO VSL funnel")

def test_site_customise_by_instruction_keeps_versions(monkeypatch):
    from operator_ai import sites
    s = _site(monkeypatch); slug = s["slug"]; old = sites._meta(slug)["copy"]["headline"]
    monkeypatch.setattr(llm, "available", lambda: True); monkeypatch.setattr(llm, "budget_zero", lambda: False)
    seen = {}
    def fake(sys, user, **k): seen["u"] = user; return ({"headline": "DEMO: a sharper offer for busy dentists", "cta": "Apply now"}, 0.1)
    monkeypatch.setattr(llm, "chat", fake)
    c = client("owner")
    r = c.post(f"/api/mbang/sites/{slug}/customise", json={"instruction": "aim it at dentists, sharper offer"})
    assert r.status_code == 200, r.text
    m = sites._meta(slug)
    assert "dentists" in m["copy"]["headline"] and m["versions"][0]["copy"]["headline"] == old and "MEMBER INSTRUCTIONS" in seen["u"]
    assert r.json()["versions"] and r.json()["last_instruction"].startswith("aim it")
    assert c.post(f"/api/mbang/sites/{slug}/restore", json={"index": 0}).status_code == 200 and sites._meta(slug)["copy"]["headline"] == old

def test_site_customise_ai_off_changes_nothing(monkeypatch):
    from operator_ai import sites
    s = _site(monkeypatch); before = sites._meta(s["slug"])["copy"]
    with llm.offline():
        r = client("owner").post(f"/api/mbang/sites/{s['slug']}/customise", json={"instruction": "make it punchier"})
    assert r.status_code == 400 and "nothing was changed" in r.json()["detail"] and sites._meta(s["slug"])["copy"] == before

def test_queue_draft_customise(monkeypatch):
    db.init() if hasattr(db, "init") else None
    qid = db.enqueue(None, "sales", "reply", "instagram (mock)", "DEMO lead", "", "Hi {first name}, thanks for the message. Want the link?", {}, True)
    c = client("owner"); st0 = db.q("SELECT status FROM queue WHERE id=?", (qid,), one=True)["status"]
    with llm.offline():
        assert c.post(f"/api/queue/{qid}/revise", json={"instruction": "warmer"}).status_code == 503
    monkeypatch.setattr(llm, "available", lambda: True); monkeypatch.setattr(llm, "budget_zero", lambda: False)
    monkeypatch.setattr(llm, "chat", lambda *a, **k: ({"body": "Hi {first name}, really glad you reached out. Want me to send the link?", "summary": "warmer"}, 0.1))
    r = c.post(f"/api/queue/{qid}/revise", json={"instruction": "warmer"})
    assert r.status_code == 200, r.text
    row = r.json(); assert "glad you reached out" in row["body"] and row["status"] == st0 and row["meta"]["versions"][0]["body"].startswith("Hi {first name}, thanks")
    assert c.post(f"/api/queue/{qid}/revise", json={"instruction": ""}).status_code == 400

def test_webinar_ops_fallback_says_instructions_not_applied(monkeypatch):
    from operator_ai.agents import webinar_ops
    import inspect
    src = inspect.getsource(webinar_ops)
    assert "your instructions were NOT applied" in src and "MEMBER INSTRUCTIONS" in src

def test_plan_new_chat_revises_saved_piece_and_page_goes_to_funnel():
    p, how = agent.plan("make the webinar more aggressive on the offer", None, {"username": "owner", "role": "owner"})
    assert how == "fast" and p["calls"][0]["tool"] == "edit" and p["calls"][0]["skill"] == "webinar"
    p, _ = agent.plan("make the webinar page more aggressive", None, {"username": "owner", "role": "owner"})
    assert not (p.get("calls") and p["calls"][0].get("tool") == "edit" and p["calls"][0].get("skill") == "webinar")
    from operator_ai.areas import publish_site as ps
    assert ps.R_BROAD.search("make the page more aggressive on the offer") and not ps.R_BROAD.search("make the webinar more aggressive")

def test_email_sequence_without_recipients_writes_a_draft_piece():
    import inspect
    from operator_ai.areas import email_send
    src = inspect.getsource(email_send)
    # t214 round 3: the emails are drafted directly and saved as an email_sequence piece (the old page-builder path made funnels)
    assert "No recipients named, so writing the sequence as a draft" in src and '"email_sequence", f"{n}-email sequence (draft)"' in src and "Nothing has been sent or queued" in src

def test_revise_edit_llm_error_falls_back_to_full_rewrite(monkeypatch):
    """A long piece + broad instruction can break the targeted-edit JSON: write a full new version instead of 'nothing changed'."""
    c = client("owner"); did = _seed()
    monkeypatch.setattr(llm, "available", lambda: True)
    def boom(*a, **k): raise llm.LLMError("truncated json")
    monkeypatch.setattr(llm, "chat", boom)
    seen = {}
    def fake_ask(text, user, skills, started=None):
        seen["text"] = text
        nid = mbang.save("owner", "webinar", "DEMO webinar", "build my webinar", MD + "\nMore aggressive offer.\n", [], {"ai": True}, None, True)
        return {"deliverables": [{"id": nid, "skill": "webinar", "title": "DEMO webinar"}], "ai": True}
    monkeypatch.setattr(mbang, "ask", fake_ask)
    out = mbang.revise(did, "make the offer more aggressive", {"username": "owner", "role": "owner"}, "edit")
    assert out.get("redirect") == "rewrite" and out["deliverables"] and "make the offer more aggressive" in seen["text"]

def test_scrub_keeps_own_tunnel_links():
    from operator_ai.runtime import scrub
    host = "m" + "bang-ai.tail0000.ts.net"
    out = scrub(f"Live at https://{host}/s/abc/register. Built on M" + "Bang's method.")
    assert f"https://{host}/s/abc/register" in out and "Bang's method" not in out

def test_agent_safe_and_response_scrub_keep_own_tunnel_links(monkeypatch):
    from operator_ai import app as appmod
    host = "m" + "bang-ai.tail0000.ts.net"
    monkeypatch.setattr(agent, "client", lambda: True)
    out = agent.safe(f"Live at https://{host}/s/abc/register\n\nOpen it. M" + "Bang said so.")
    assert f"https://{host}/s/abc/register" in out and "Bang said" not in out
    j = appmod.client_scrub_text('{"url":"https://' + host + '/s/abc/watch","t":"M' + 'Bang\'s plan"}')
    assert host in j and "Bang's" not in j
