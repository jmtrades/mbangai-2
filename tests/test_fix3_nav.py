"""fix3 #2: chat 'take me to X' must navigate (not run a builder or answer a coaching question), and refuse plainly when the role lacks the screen."""
import pytest
from operator_ai import nav_intent, auth

@pytest.mark.parametrize("q,href", [
    ("take me to my funnels", "#/agent?lib"), ("open my funnels", "#/agent?lib"), ("go to settings", "#/settings"),
    ("open the webinar screen", "#/webinar"), ("where are my deliverables?", "#/deliverables"), ("show me my leads", "#/leads"),
    ("take me back to the dashboard", "#/start"), ("open approvals", "#/queue"),
])
def test_nav_matches(q, href):
    m = nav_intent.match(q)
    assert m and m["href"] == href, (q, m)

@pytest.mark.parametrize("q", ["build my funnel", "make me a landing page for my dental clinic", "write a webinar script",
                               "how do I price my offer?", "what should I post on facebook this week to get leads for my clinic and grow"])
def test_not_nav(q):
    assert nav_intent.match(q) is None

class T:
    def __init__(self): self.ev, self.text = [], ""
    def emit(self, e): self.ev.append(e)
    def say(self, s): self.text += s

def test_turn_allowed_emits_auto_nav(monkeypatch):
    monkeypatch.setattr(auth, "allowed", lambda u, f: True)
    t = T(); assert nav_intent.turn(t, "take me to my funnels", {"role": "owner"})
    card = [e for e in t.ev if e.get("kind") == "nav"][0]
    assert card["href"] == "#/agent?lib" and card["auto"] and t.text.startswith("Opening")

def test_turn_disallowed_is_done_in_chat_not_dead_end(monkeypatch):   # t210u
    monkeypatch.setattr(auth, "allowed", lambda u, f: False)
    t = T(); r = nav_intent.turn(t, "open the audit log", {"role": "member"})
    assert isinstance(r, str) and "Do it for me here" in r and not t.ev and "isn't" not in t.text

def test_turn_disallowed_uses_clear_alias(monkeypatch):
    monkeypatch.setattr(auth, "allowed", lambda u, f: f == "leads")
    t = T(); assert nav_intent.turn(t, "take me to the CRM", {"role": "member"}) is True
    assert [e for e in t.ev if e.get("kind") == "nav"][0]["href"] == "#/leads"

@pytest.mark.parametrize("q,thing", [("take me to my content calendar", "content calendar"), ("open the referral programme", "referral programme"),
                                     ("show me my quiz funnel", "quiz funnel")])
def test_unknown_screen_becomes_a_do_it_request(monkeypatch, q, thing):
    monkeypatch.setattr(auth, "allowed", lambda u, f: True)
    t = T(); r = nav_intent.turn(t, q, {"role": "member"})
    assert isinstance(r, str) and f"'{thing}'" in r and "build it now" in r

@pytest.mark.parametrize("q", ["show me how to price my offer", "hello", "build me a content calendar", "open it"])
def test_unknown_leaves_other_messages_alone(q):
    assert nav_intent.unknown(q) is None

def test_planner_never_says_not_here():
    from operator_ai import agent
    assert "isn't here" in agent._system(False) and "DO it with the tools" in agent._system(False)

def test_do_instead_text_is_not_a_status_question():
    from operator_ai import office_chat
    t = nav_intent.do_instead("content calendar")
    assert nav_intent.is_do_instead(t) and not office_chat.R_WAITING.search(t)

def test_do_instead_skips_canned_role_templates():
    from operator_ai.roles import chat as rc
    assert rc.route(nav_intent.do_instead("content calendar"), None, {"username": "x", "role": "member"}) is None

def test_role_facts_use_get_started_business(monkeypatch):
    from operator_ai.roles import core
    from operator_ai import settings
    monkeypatch.setattr(core, "profile", lambda u: {})
    monkeypatch.setattr(settings, "get", lambda k, d=None: {"name": "DEMO Clinic", "icp": "nervous patients", "offer": "calm check-up"} if k == "business" else d)
    f = core.facts("x", "make me a content calendar")
    assert f["niche"] == "nervous patients" and f["offer"] == "calm check-up"
