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

def test_turn_disallowed_does_not_move(monkeypatch):
    monkeypatch.setattr(auth, "allowed", lambda u, f: False)
    t = T(); assert nav_intent.turn(t, "open the audit log", {"role": "member"})
    card = [e for e in t.ev if e.get("kind") == "nav"][0]
    assert card["auto"] is False and card["href"] == "#/start" and "isn't part of your workspace" in t.text
