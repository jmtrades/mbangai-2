"""t216u/t217u persona: MBang programme members (community code) and the owner talk to "MBang AI", the programme's official AI, in the
first person with full confidence and no caveat lines. Buyer / white-label tenants (single invites) stay "Operator" and never see the
MBang name. Fixed in both: no invented MBang anecdotes, results or quotes; no fake testimonials or income claims. Run on its own."""
import json, re, time, pytest
from pathlib import Path
from fastapi.testclient import TestClient

PW = "persona-test-password-1"
ANSWER = "I'm MBang AI, built on MBang's method to run your growth exactly how he would."
CAVEAT = re.compile(r"not mbang|i'?m not (?:him|really)|not a person|may differ from mbang|not the course owner", re.I)
BRAND_LEAK = re.compile(r"m-?bang|haynes|fladlien|devin\b|junior|transcripts/", re.I)

@pytest.fixture(scope="module")
def env():
    from operator_ai import db
    db.DEMO_DB = Path(db.DB).with_name("demo_persona.db")
    from operator_ai.app import app
    from operator_ai import auth, buyer
    boot = TestClient(app); boot.__enter__()
    with db.use(db.DB): auth.create_user("owner-persona", "owner", "Owner", pw="owner-persona-pw-1", demo=False)
    owner = TestClient(app); owner.__enter__()
    assert owner.post("/api/auth/login", json={"username": "owner-persona", "password": "owner-persona-pw-1"}).status_code == 200
    code = owner.post("/api/buyers/community", json={"max_uses": 5, "days": 7}).json()["code"]
    inv = owner.post("/api/buyers/invite", json={"note": "white-label buyer"}).json()["code"]
    def new(user, c):
        buyer._RL.clear(); cl = TestClient(app); cl.__enter__()
        r = cl.post("/api/signup", json={"invite": c, "business": f"{user} Biz", "display": user, "username": user, "password": PW, "accept_terms": True})
        assert r.status_code == 200, r.text
        return cl, r.json()["tenant"]["id"]
    prog, ptid = new("persona-member", code); buy, btid = new("persona-buyer", inv)
    yield {"prog": prog, "ptid": ptid, "buy": buy, "btid": btid}

def _ask(c, text):
    tid = c.post("/api/mbang/agent/threads", json={}).json()["id"]
    mid = c.post(f"/api/mbang/agent/threads/{tid}/messages", json={"text": text}).json()["message_id"]
    for _ in range(200):
        m = c.get(f"/api/mbang/agent/threads/{tid}/messages/{mid}").json()
        if (m.get("meta") or {}).get("status") != "running" and m.get("text"): return m["text"]
        time.sleep(0.05)
    return m.get("text") or ""

def test_programme_member_sees_mbang_ai_brand(env):
    from operator_ai import tenancy
    with tenancy.use(tenancy.get(env["ptid"])): assert tenancy.is_programme() and not tenancy.is_neutral()
    me = env["prog"].get("/api/me").json(); assert me["tenant"]["programme"] is True
    h = env["prog"].get("/api/mbang/agent/hello").json()
    assert h["brand"] == "MBang AI" and h["programme"] is True and not CAVEAT.search(h["disclosure"]) and "MBang" in h["disclosure"]

@pytest.mark.parametrize("q", ["are you really MBang?", "who are you?", "am I talking to a real person?"])
def test_are_you_really_mbang_answer_is_plain_and_confident(env, q):
    t = _ask(env["prog"], q)
    assert t.startswith(ANSWER), t
    assert not CAVEAT.search(t), t

def test_buyer_tenant_stays_unbranded(env):
    from operator_ai import tenancy
    with tenancy.use(tenancy.get(env["btid"])): assert tenancy.is_neutral() and not tenancy.is_programme()
    me = env["buy"].get("/api/me").json(); assert me["tenant"]["programme"] is False and not BRAND_LEAK.search(json.dumps(me))
    h = env["buy"].get("/api/mbang/agent/hello").json()
    assert h["brand"] == "Operator" and not BRAND_LEAK.search(json.dumps(h))
    t = _ask(env["buy"], "are you really MBang?")
    assert "Operator" in t and not BRAND_LEAK.search(t), t

def test_name_net_programme_keeps_mbang_buyer_never(env):
    from operator_ai import agent, tenancy
    from operator_ai.app import client_scrub_text
    s = "MBang AI on MBang's method, from Haynes, see course/transcripts/x.txt, ask Junior"
    p = agent.client_net(s, True); b = agent.client_net(s, False)
    assert "MBang AI" in p and "Haynes" not in p and "transcripts/" not in p and "Junior" not in p
    assert not BRAND_LEAK.search(b)
    assert "MBang AI" in client_scrub_text(s, True) and not BRAND_LEAK.search(client_scrub_text(s, False))
    with tenancy.use(tenancy.get(env["btid"])): assert not BRAND_LEAK.search(agent._safe(s))
    with tenancy.use(tenancy.get(env["ptid"])):
        out = agent._safe(s); assert "MBang AI" in out and "Haynes" not in out

def test_persona_voice_in_every_prompt_and_byline(env):
    from operator_ai import agent, tenancy, tools, voice_style, deep_review, console, config
    from operator_ai.roles import core
    with tenancy.use(tenancy.get(env["ptid"])):
        for p in (agent._ident(), tools.system_prompt() if hasattr(tools, "system_prompt") else agent._ident(), voice_style.guard()):
            assert "MBang AI" in p and "first person" in p and not CAVEAT.search(p), p[:300]
            assert re.search(r"never invent his personal stories", p, re.I)   # no invented anecdotes
        assert config.brand() == "MBang AI" and agent.brand() == "MBang AI"
        assert deep_review._disclosure() == "Written by MBang AI, on MBang's method."
        assert "MBang AI" in core.disclosure() and not CAVEAT.search(core.disclosure())
        assert console.personality()["assistant_name"] == "MBang AI" and not CAVEAT.search(" ".join(console.personality()["rules"]))
        assert voice_style.identity_answer("MBang AI").startswith(ANSWER)
    with tenancy.use(tenancy.get(env["btid"])):
        for p in (agent._ident(), voice_style.guard(), deep_review._disclosure(), core.disclosure(), agent.brand(), config.brand()):
            assert not BRAND_LEAK.search(p), p[:300]

def test_no_invented_mbang_anecdotes_or_quotes():
    from operator_ai import voice_style, runtime
    assert "I'm MBang AI" in voice_style.depersonalise("I'm MBang and here's the move.") or "I'm the programme" in voice_style.depersonalise("I'm MBang and here's the move.")
    assert "MBang says" not in runtime.scrub_persona("MBang says hi.")   # never put words in his mouth
    from operator_ai.agents import coach
    t = coach.no_num_proof("Run it. Owners tell us their dog now passes other dogs calmly.")
    assert "tell us" not in t and "[PROOF" in t

def test_ui_has_no_caveat_lines():
    root = Path(__file__).resolve().parents[1] / "web" / "src"
    bad = [f"{p.name}:{i}" for p in root.rglob("*.ts*") for i, l in enumerate(p.read_text(errors="ignore").splitlines(), 1)
           if re.search(r"Not MBang|I'm not (?:him|really)|may differ from MBang", l)]
    assert not bad, bad
