"""t216u/t217u persona: MBang programme members (community code) and the owner talk to "MBang AI" in the first person. Buyer /
white-label tenants (single invites) never see the person's name. Fixed in both: no invented MBang anecdotes, results or quotes; no
fake testimonials or income claims. Run on its own.
Addendum section 1 (8 Nov 2026) replaces the old t217u policy ("the programme's official AI ... exactly how he would", no caveat
lines, buyers branded "Operator"): the product is "MBang AI" in EVERY workspace and its identity is honest and method-based (an AI
assistant built on the programme's method, not a person, never speaking for anyone). The old assertions of the "exactly how he
would" answer, the no-caveat hello/disclosure and the buyer "Operator" brand were replaced by substantive checks of that policy;
the product name passes every buyer name net while the person "MBang", "MBang's method", outside authors, paths and Junior go."""
import json, re, time, pytest
from pathlib import Path
from fastapi.testclient import TestClient

PW = "persona-test-password-1"
ANSWER = "I'm MBang AI, an AI assistant built on the programme's method. I'm not a person and I don't speak for anyone."
CAVEAT =re.compile(r"not mbang|i'?m not (?:him|really)|not a person|may differ from mbang|not the course owner", re.I)
BRAND_LEAK = re.compile(r"m-?bang|haynes|fladlien|devin\b|junior|transcripts/", re.I)
PERSON_LEAK = re.compile(r"m-?bang(?!\s+AI\b|ai\.com\b)|haynes|fladlien|devin\b|junior|transcripts/", re.I)   # the product name "MBang AI" is allowed
TEACHER_IDENTITY = re.compile(r"exactly how he would|in his voice|official AI of|I'?m MBang\b(?!\s+AI)|speaks? (?:as|through) (?:him|MBang)", re.I)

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
    # addendum s.1: the disclosure is the honest identity line (an AI assistant, not a person), not the old "official AI of MBang's programme"
    assert h["brand"] == "MBang AI" and h["programme"] is True and h["disclosure"] == ANSWER, h
    assert "not a person" in h["disclosure"] and not TEACHER_IDENTITY.search(h["disclosure"]) and "Operator" not in json.dumps(h)

@pytest.mark.parametrize("q", ["are you really MBang?", "who are you?", "am I talking to a real person?"])
def test_are_you_really_mbang_answer_is_plain_and_honest(env, q):
    """Addendum s.1: the reply names MBang AI, says it is an AI assistant and not a person, and never claims to be or speak for MBang."""
    t = _ask(env["prog"], q)
    assert t.startswith(ANSWER), t
    assert "an AI assistant" in t and "not a person" in t and "don't speak for anyone" in t, t
    assert not TEACHER_IDENTITY.search(t) and "Operator" not in t and not re.search(r"\bMBang's method\b", t), t

def test_buyer_tenant_gets_product_name_never_the_person(env):
    """Addendum s.1: buyers see the product name "MBang AI" (was the stale "Operator"); the person's name never reaches them."""
    from operator_ai import tenancy
    with tenancy.use(tenancy.get(env["btid"])): assert tenancy.is_neutral() and not tenancy.is_programme()
    me = env["buy"].get("/api/me").json(); assert me["tenant"]["programme"] is False and not PERSON_LEAK.search(json.dumps(me))
    h = env["buy"].get("/api/mbang/agent/hello").json()
    assert h["brand"] == "MBang AI" and "Operator" not in json.dumps(h) and not PERSON_LEAK.search(json.dumps(h)), h
    assert h["disclosure"].startswith("I'm MBang AI, an AI assistant") and "not a person" in h["disclosure"], h
    t = _ask(env["buy"], "are you really MBang?")
    assert t.startswith("I'm MBang AI, an AI assistant") and "not a person" in t, t
    assert "Operator" not in t and not PERSON_LEAK.search(t) and not TEACHER_IDENTITY.search(t), t

def test_name_net_programme_keeps_mbang_buyer_never(env):
    from operator_ai import agent, tenancy
    from operator_ai.app import client_scrub_text
    s = "MBang AI on MBang's method, from Haynes, see course/transcripts/x.txt, ask Junior"
    p = agent.client_net(s, True); b = agent.client_net(s, False)
    assert "MBang AI" in p and "Haynes" not in p and "transcripts/" not in p and "Junior" not in p
    # addendum s.1: agent.client_net now keeps the product name for buyers too; the person, "MBang's method" and outside names still go
    assert "MBang AI" in b and not PERSON_LEAK.search(b) and "MBang's" not in b and "Haynes" not in b and "Junior" not in b, b
    buyer_json = client_scrub_text(s, False)   # the buyer JSON net (app.py): the product name passes, the person and outside names do not
    assert "MBang AI" in client_scrub_text(s, True) and "MBang AI" in buyer_json and not PERSON_LEAK.search(buyer_json), buyer_json
    assert "MBang's method" not in buyer_json and "Haynes" not in buyer_json
    with tenancy.use(tenancy.get(env["btid"])):
        bs = agent._safe(s); assert "MBang AI" in bs and not PERSON_LEAK.search(bs), bs
    with tenancy.use(tenancy.get(env["ptid"])):
        out = agent._safe(s); assert "MBang AI" in out and "Haynes" not in out

def test_persona_voice_in_every_prompt_and_byline(env):
    from operator_ai import agent, tenancy, tools, voice_style, deep_review, console, config
    from operator_ai.roles import core
    with tenancy.use(tenancy.get(env["ptid"])):
        for p in (agent._ident(), tools.system_prompt() if hasattr(tools, "system_prompt") else agent._ident(), voice_style.guard()):
            assert "MBang AI" in p and "first person" in p, p[:300]
            assert re.search(r"never invent his personal stories", p, re.I)   # no invented anecdotes
        g = voice_style.guard()   # addendum s.1: honest, method-based identity; never presented as the teacher or his voice
        assert not TEACHER_IDENTITY.search(g) and "not a person" in g and "never speak for him" in g and "uncertain" in g, g[:400]
        assert not any(TEACHER_IDENTITY.search(r) for r in voice_style.rules()), voice_style.rules()
        assert config.brand() == "MBang AI" and agent.brand() == "MBang AI"
        assert deep_review._disclosure() == "Written by MBang AI, an AI assistant. Not a person."   # addendum s.1 (was "..., on MBang's method.")
        assert not TEACHER_IDENTITY.search(agent._ident()) and "never speak for him" in agent._ident() and "uncertain" in agent._ident()
        assert agent.disclosure() == voice_style.PROGRAMME_DISCLOSURE
        assert "MBang AI" in core.disclosure() and not CAVEAT.search(core.disclosure())
        assert console.personality()["assistant_name"] == "MBang AI" and not TEACHER_IDENTITY.search(" ".join(console.personality()["rules"]))   # addendum s.1: honest identity lines replace the old no-caveat rule
        ia = voice_style.identity_answer("MBang AI")
        assert ia.startswith("I'm MBang AI, an AI assistant built on the programme's method.") and "not a person" in ia and not TEACHER_IDENTITY.search(ia), ia
        assert voice_style.disclosure() == voice_style.PROGRAMME_DISCLOSURE and not TEACHER_IDENTITY.search(voice_style.disclosure())
    with tenancy.use(tenancy.get(env["btid"])):
        for p in (agent._ident(), voice_style.guard(), deep_review._disclosure(), core.disclosure(), agent.brand(), agent.disclosure()):
            assert not PERSON_LEAK.search(p) and "Operator" not in p and not TEACHER_IDENTITY.search(p), p[:300]   # addendum s.1: product name allowed
        assert agent.brand() == "MBang AI" and agent._ident().startswith("You are MBang AI, an AI assistant")
        assert deep_review._disclosure() == "Written by MBang AI, an AI assistant. Not a person."
        assert config.brand() == "MBang AI"   # addendum s.1: buyers see the product name (was the stale "Operator")
        ia = voice_style.identity_answer()
        assert "MBang AI" in ia and "not a person" in ia and not PERSON_LEAK.search(ia) and "cited" not in ia, ia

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
