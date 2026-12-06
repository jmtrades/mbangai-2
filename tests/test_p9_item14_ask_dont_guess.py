"""P9 #14: ask, don't guess; and stay relevant. A member build missing a required fact asks ONE question (never a generic asset), the
reply is saved to their profile and the build resumes; a question about a different channel/business isn't forced into the profile;
generic filler literals are gone from member builder defaults. Offline, no AI."""
import pytest
from operator_ai import tenancy, workers, member_context as MC, agent
from tests.exec_fakes import tenant, OWNER
from tests.test_agent_exec import T as _T


class T(_T):
    def question(self, text, options): self.said.append(text); self.events.append({"t": "question", "text": text, "options": options})


@pytest.fixture
def member(monkeypatch):
    t = tenant()
    monkeypatch.setattr(agent, "client", lambda: True)
    with tenancy.use(t):
        workers.init(); agent._ASK.clear(); yield t


def test_missing_avatar_gives_a_question_card_not_an_ad(member, monkeypatch):
    workers.put_profile(OWNER["username"], {"offer": "6-week back pain programme"}, "test", demo=True)
    called = []
    monkeypatch.setattr(agent, "_tail", lambda *a, **k: called.append(1) or ({"deliverables": []}, None))
    t = T("make me an ad", 801)
    out = agent.t_build(t, "s1", {"skill": "ads", "request": "make me an ad"}, OWNER)
    q = [e for e in t.events if e["t"] == "question"]
    assert q and "Who exactly is this for?" in q[0]["text"] and out["question"]["field"] == "avatar" and out["deliverables"] == [] and not called


def test_the_answer_is_saved_to_the_profile_and_the_build_resumes(member, monkeypatch):
    workers.put_profile(OWNER["username"], {"offer": "6-week back pain programme"}, "test", demo=True)
    monkeypatch.setattr(agent, "_tail", lambda *a, **k: ({"deliverables": []}, None))
    agent.t_build(T("make me an ad", 802), "s1", {"skill": "ads", "request": "make me an ad"}, OWNER)
    call = agent.take_answer(802, "desk workers in Leeds with back pain", OWNER)
    assert call == {"tool": "build", "skill": "ads", "request": "make me an ad", "answered": True}
    d = workers.get_profile(OWNER["username"])["data"]
    assert d["avatar"] == "desk workers in Leeds with back pain" and d["_prov"]["avatar"] == "chat:answer"
    assert MC.get(OWNER, "ad")["missing"] == [] and 802 not in agent._ASK


def test_a_new_request_instead_of_an_answer_drops_the_pending_question(member, monkeypatch):
    workers.put_profile(OWNER["username"], {"offer": "Tutoring"}, "test", demo=True)
    monkeypatch.setattr(agent, "_tail", lambda *a, **k: ({"deliverables": []}, None))
    agent.t_build(T("write hooks", 803), "s1", {"skill": "content", "request": "write hooks"}, OWNER)
    assert agent.take_answer(803, "how do I price my tutoring?", OWNER) is None and 803 not in agent._ASK
    assert "avatar" not in workers.get_profile(OWNER["username"])["data"]


def test_a_long_request_that_carries_its_own_facts_builds_without_asking(member):
    workers.put_profile(OWNER["username"], {"offer": "Tutoring"}, "test", demo=True)
    req = "write three ads for my Spanish tutoring for busy adult professionals in Madrid who freeze up in meetings and want to speak with confidence"
    assert agent._needs_fact(T(req, 804), "ads", req, OWNER, {}) is None
    assert agent._needs_fact(T("make ads", 804), "ads", "make ads", OWNER, {})["field"] == "avatar"
    assert agent._needs_fact(T("make ads", 804), "ads", "make ads", OWNER, {"answered": True}) is None


def test_pmax_for_b2b_saas_is_not_forced_into_a_physio_instagram_profile(monkeypatch):
    from operator_ai import settings
    from operator_ai.agents import coach
    monkeypatch.setattr(settings, "get", lambda k, d=None: {"name": "Northside Physio", "offer": "back pain programme", "icp": "desk workers",
                                                            "audience": "Instagram"} if k == "business" else d)
    off = coach._client_business("How do I structure a Google Performance Max campaign for a B2B SaaS product?")
    assert "not used for this question" in off and "back pain" not in off and "Instagram" not in off.split("(", 1)[0]
    on = coach._client_business("How many Instagram reels should I post a week?")
    assert "back pain programme" in on and "not used" not in on
    r = MC.relevance("Google PMax for B2B SaaS", {"channels": "Instagram", "niche": "physio"})
    assert r["off_profile"] and "google" in r["asked"] and r["mine"] == ["meta"]


def test_no_generic_filler_in_member_builder_defaults():
    from operator_ai import creative_brief as CB, growth_systems as GS
    import inspect
    for mod in (CB, GS):
        src = inspect.getsource(mod)
        assert '"people like you"' not in src and 'or "this"' not in src, mod.__name__
    from operator_ai.funnel_engine import generate
    assert "people like you" not in inspect.getsource(generate)


def test_t976u_the_question_ends_the_turn_so_nothing_claims_a_build(member, monkeypatch):
    """t976u live: after the question the reply writer said "Here's your 2 ad images built" with nothing built. The question is final."""
    workers.put_profile(OWNER["username"], {"offer": "6-week back pain programme"}, "test", demo=True)
    monkeypatch.setattr(agent, "_tail", lambda *a, **k: ({"deliverables": []}, None))
    out = agent.t_build(T("make me 2 ad images", 804), "s1", {"skill": "ads", "request": "make me 2 ad images"}, OWNER)
    assert out["final"] is True and out["deliverables"] == []
