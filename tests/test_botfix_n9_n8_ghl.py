"""N-9: 'Summarise my GoHighLevel week in three bullet points, plain English' -> exactly 3 bullets from GoHighLevel reads (not simplify).
N-8: 'Which deal should I focus on and why?' -> one named deal with 1-3 reasons from recorded facts. Stand-in GoHighLevel only."""
import re
import pytest
from operator_ai import exec_hub as hub
from tests import sbx_kit as K

@pytest.fixture
def env(monkeypatch, standins):
    K.sandbox_env(monkeypatch); K.real_owner(); K.connect_ghl()
    monkeypatch.setattr(hub, "SYNC", True)
    yield standins

def _gets(g, contains): return [r for r in g.requests if r["method"] == "GET" and contains in r["path"]]

def test_n9_week_in_three_bullets(env):
    g = env.ghl; o = K.real_owner()
    _, m = K.turn(o, "Summarise my GoHighLevel week in three bullet points, plain English")
    t = m["text"]
    bullets = [l for l in t.splitlines() if l.startswith("- ")]
    assert len(bullets) == 3, t
    assert _gets(g, "/calendars/events") and _gets(g, "/opportunities/search"), t
    assert "GoHighLevel (MBang AI Sandbox)" in t and "plain-language version" not in t.lower()
    assert bullets[0].startswith("- New contacts") and bullets[1].startswith("- Calls") and bullets[2].startswith("- Deals")

def test_n8_one_deal_with_reasons(env):
    g = env.ghl; o = K.real_owner()
    _, m = K.turn(o, "Which deal should I focus on and why?")
    t = m["text"]
    assert _gets(g, "/opportunities/search"), t
    names = {str(x.get("name")) for x in g.opps.values()}
    hit = re.search(r"focus on \*\*(.+?)\*\*", t); assert hit, t
    if names: assert hit.group(1) in names, (hit.group(1), names)
    assert "Why: " in t and "it's at " in t
