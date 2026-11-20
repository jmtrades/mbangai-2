"""AI departments builder (25 Oct): pick a business -> 5 departments / 10 agents -> run one agent on DEMO data.
Rules drafts always pass the guardrails, the AI pass has a hard deadline with a labelled fallback, nothing is ever sent,
fictional businesses and reset exist only in the pitch demo workspace, and no banned names appear. Run this file on its own."""
import json, re, time
from pathlib import Path
import pytest
from fastapi.testclient import TestClient
BANNED = re.compile(r"haynes|fladlien|\bdevin\b|m\s?-?bang|megalodon", re.I)
DEPTS = ["ads", "webinars", "sales", "content", "support"]

@pytest.fixture(scope="module")
def env():
    from operator_ai import db
    db.DEMO_DB = Path(db.DB).with_name("builder_demo.db")
    from operator_ai.app import app
    from operator_ai import auth
    TestClient(app).__enter__()
    with db.use(db.DB): auth.create_user("builder-owner", "owner", "Owner", pw="test-only-pw", demo=False)
    o = TestClient(app); o.__enter__(); assert o.post("/api/auth/login", json={"username": "builder-owner", "password": "test-only-pw"}).status_code == 200
    d = TestClient(app); d.__enter__(); assert d.post("/api/auth/demo", json={"role": "owner"}).status_code == 200
    s = TestClient(app); s.__enter__(); assert s.post("/api/auth/demo", json={"role": "student"}).status_code == 200
    yield {"o": o, "d": d, "s": s}
    from operator_ai import jobs
    jobs._stop.set(); [w.join(5) for w in jobs._workers]   # stop the demo job workers before interpreter shutdown

def _run(c, bid, agent):
    r = c.post(f"/api/builder/build/{bid}/agents/{agent}/run"); assert r.status_code == 200, r.text
    rid = r.json()["run_id"]
    for _ in range(200):
        j = c.get(f"/api/runs/{rid}").json()
        if j.get("status") in ("done", "error"): return j
        time.sleep(0.05)
    raise AssertionError("run did not finish")

def test_catalogue_presets_demo_only_and_access(env):
    cat = env["d"].get("/api/builder").json()
    assert [p["key"] for p in cat["presets"]] == ["physio", "books", "strength"] and all(p["name"].endswith("(DEMO)") for p in cat["presets"])
    assert cat["ai"]["on"] is False                                       # tests run with AI disabled -> labelled
    real = env["o"].get("/api/builder").json(); assert real["presets"] == [] and real["demo"] is False
    assert env["o"].post("/api/builder/build", json={"preset": "physio"}).status_code == 400   # fictional businesses never in the real workspace
    assert env["o"].post("/api/builder/reset").status_code == 403
    assert env["s"].get("/api/builder").status_code == 403

@pytest.mark.parametrize("preset", ["physio", "books", "strength"])
def test_every_agent_runs_on_demo_data_and_nothing_is_sent(env, preset):
    from operator_ai import db
    d = env["d"]; b = d.post("/api/builder/build", json={"preset": preset}).json()
    assert [x["key"] for x in b["departments"]] == DEPTS and b["agents"] == 10 and b["business"]["name"].endswith("(DEMO)")
    for dep in b["departments"]:
        for ag in dep["agents"]:
            j = _run(d, b["id"], ag["key"]); assert j["status"] == "done", j
            out = j["output"]; assert out["sent"] == 0 and out["demo"] is True and out["ai"]["used"] is False and out["ai"]["reason"]
            assert out["assets"] and all(a["source"] == "rules" for a in out["assets"])
            for a in out["assets"]:
                assert a["queue_status"] in ("pending",), (ag["key"], a["title"], a["review"])
                assert not BANNED.search(a["title"] + a["body"]), a["title"]
    with db.use(db.DEMO_DB):
        rows = db.q("SELECT status, meta FROM queue WHERE agent LIKE 'dept_%'")
        assert rows and all(json.loads(r["meta"])["transport"] == "none (approval only)" for r in rows)
    with db.use(db.DB): assert db.q("SELECT COUNT(*) n FROM queue WHERE agent LIKE 'dept_%'", one=True)["n"] == 0

def test_approving_a_builder_draft_never_sends(env):
    d = env["d"]; b = d.post("/api/builder/build", json={"preset": "physio"}).json(); j = _run(d, b["id"], "dm_setter")
    r = d.post(f"/api/queue/{j['output']['assets'][0]['queue_id']}/decide", json={"decision": "approved"}).json()
    assert r["delivery"].startswith("NOT SENT")

def test_support_escalations_are_marked(env):
    d = env["d"]; b = d.post("/api/builder/build", json={"preset": "books"}).json(); j = _run(d, b["id"], "support_agent")
    esc = [a for a in j["output"]["assets"] if a["escalate"]]; assert esc and all("ESCALATED" in a["body"] for a in esc)

def test_own_business_is_labelled_demo_and_banned_names_stripped(env):
    d = env["d"]; r = d.post("/api/builder/build", json={"business": {"name": "Harbour Yoga", "offer": "6-week mobility course", "audience": "desk workers"}})
    assert r.status_code == 200, r.text; b = r.json(); assert b["business"]["name"] == "Harbour Yoga (DEMO)" and b["agents"] == 10
    assert d.post("/api/builder/build", json={"business": {"name": ""}}).status_code == 400

def test_ai_pass_rewrites_then_guardrail_and_deadline_fall_back(env, monkeypatch):
    from operator_ai import departments, llm, db
    monkeypatch.setattr(departments, "ai_status", lambda: {"on": True, "why": "test"})
    d = env["d"]; b = d.post("/api/builder/build", json={"preset": "physio"}).json()
    good = {"items": [{"body": "Hi Priya, it is built for first-marathon runners and fits around your runs. What is your goal for the next three months?"},
                      {"body": "Happy to go through what's included on a short call. What would you most like to fix right now?"},
                      {"body": "We guarantee you will run 30 km pain free."}]}           # third is a guaranteed claim -> held -> rules draft
    monkeypatch.setattr(llm, "chat", lambda *a, **k: (good, 0.01))
    out = _run(d, b["id"], "dm_setter")["output"]
    assert out["ai"]["used"] is True and [a["source"] for a in out["assets"]] == ["ai", "ai", "rules"] and "guardrail" in out["assets"][2]["note"]
    assert all(a["queue_status"] == "pending" for a in out["assets"])
    monkeypatch.setattr(departments, "AI_DEADLINE", 0.3)
    monkeypatch.setattr(llm, "chat", lambda *a, **k: (time.sleep(2), (good, 2))[1])
    t = time.time(); out = _run(d, b["id"], "followup")["output"]
    assert time.time() - t < 2 and out["ai"]["used"] is False and "longer than" in out["ai"]["reason"] and all(a["source"] == "rules" for a in out["assets"])
    time.sleep(2)                                                      # let the abandoned call finish before the next step
    def boom(*a, **k): raise llm.LLMError("network down")
    monkeypatch.setattr(llm, "chat", boom)
    out = _run(d, b["id"], "support_agent")["output"]; assert out["ai"]["used"] is False and out["assets"]

def test_reset_is_demo_only_and_clears_undecided_drafts(env):
    from operator_ai import db
    d = env["d"]; r = d.post("/api/builder/reset"); assert r.status_code == 200, r.text
    assert d.get("/api/builder").json()["builds"] == []
    with db.use(db.DEMO_DB): assert db.q("SELECT COUNT(*) n FROM queue WHERE agent LIKE 'dept_%' AND status='pending'", one=True)["n"] == 0
    with db.use(db.DEMO_DB): assert db.q("SELECT COUNT(*) n FROM queue WHERE agent LIKE 'dept_%' AND status='approved'", one=True)["n"] >= 1   # decided history kept

def test_ui_and_api_strings_have_no_banned_names():
    root = Path(__file__).resolve().parent.parent
    for f in ["operator_ai/departments.py", "web/src/views/Builder.tsx"]:
        assert not BANNED.search((root / f).read_text(encoding="utf-8")), f
