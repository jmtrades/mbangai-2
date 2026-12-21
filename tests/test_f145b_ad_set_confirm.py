"""F-145 (b): an in-house ad set that costs 100+ credits (3 images + a motion ad x 60 = 240) shows a cost card first. Nothing renders and
nothing is held until the member taps Go ahead; Cancel leaves nothing behind; a short balance parks it (nothing started)."""
import pytest
from operator_ai import agent, paused_builds, credits, mbang, full_build, workers, creative_jobs

class Turn:
    tid = "th1"; mid = 7
    def __init__(self): self.cards, self.steps = [], []
    def step(self, sid, **k): self.steps.append(k)
    def emit(self, ev): self.cards.append(ev); return {"at": 1.0}

PKG = [{"angle": a, "hook": f"Hook {a} that works.", "headline": f"Headline {a}", "aspect": "4:5"} for a in ("Pain", "Plan", "Proof")] + [{"kind": "video", "angle": "Motion", "hook": "Motion hook.", "headline": "Motion"}]

@pytest.fixture
def env(monkeypatch):
    from operator_ai import db
    db.init()   # the audit table (resume_one audits 'build_resumed_done')
    started, ran = [], []
    monkeypatch.setattr(agent, "_render_credits", lambda: 60.0)
    monkeypatch.setattr(agent, "client", lambda: True)
    monkeypatch.setattr(mbang, "deliverable", lambda did: {"meta": {"ad_package": {"dir": "k"}}})
    monkeypatch.setattr(full_build, "ad_package", lambda key: [dict(x) for x in PKG])
    monkeypatch.setattr(workers, "get_profile", lambda u: {"data": {"offer": "Piano Plan", "niche": "piano teachers"}})
    def start(kind, asp, prompt, **k):
        started.append(kind); return {"id": f"j{len(started)}", "status": "queued", "source": "inhouse", "kind": kind}
    monkeypatch.setattr(creative_jobs, "start", start)
    monkeypatch.setattr(creative_jobs, "run_inhouse", lambda jid: ran.append(jid))
    monkeypatch.setattr(agent, "_watch_creative", lambda *a, **k: None)
    bal = {"v": 1000.0}
    monkeypatch.setattr(credits, "balance", lambda: {"charged": True, "balance": bal["v"]})
    # 20 Dec: the confirmed set is delivered to the chat that asked, so the chat (and a reply in it) has to exist
    from operator_ai import threads
    threads.init(); user = {"username": "mia@shop.example", "role": "student"}
    tid = threads.create(user, "Ads", source=agent.SOURCE); threads.add_message(tid, "assistant", "Here is your ad set.", meta={"events": []})
    monkeypatch.setattr(Turn, "tid", tid)
    return {"started": started, "ran": ran, "bal": bal, "user": {"username": "mia@shop.example", "role": "student"}}

def test_card_first_nothing_rendered(env):
    t = Turn(); out = agent._render_ad_set(t, "s1", "d1", env["user"])
    assert out["awaiting_confirm"] and out["credits"] == 240.0 and env["started"] == []
    card = [c for c in t.cards if c.get("kind") == "cost_confirm"][0]
    assert card["credits"] == 240.0 and card["action"] == "ad_set_render" and card["label"] == "ad set" and card["balance_after"] == 760.0
    assert paused_builds.get(card["id"])["status"] == "confirm"
    # asking again reuses the same open card (never two charges for one ad set)
    assert agent._render_ad_set(Turn(), "s2", "d1", env["user"])["id"] == card["id"]

def test_cancel_is_clean(env):
    t = Turn(); out = agent._render_ad_set(t, "s1", "d2", env["user"])
    r = paused_builds.cancel(out["id"], env["user"])
    assert r["status"] == "cancelled" and env["started"] == [] and env["ran"] == []
    assert paused_builds.confirm(out["id"], env["user"], background=False)["status"] == "cancelled" and env["started"] == []   # a late tap does nothing

def test_go_ahead_renders_once(env):
    out = agent._render_ad_set(Turn(), "s1", "d3", env["user"])
    r = paused_builds.confirm(out["id"], env["user"], background=False)
    assert r["status"] == "done", paused_builds.get(out["id"])["error"] and env["started"] == ["image", "image", "image", "video"] and env["ran"] == ["j1", "j2", "j3", "j4"]
    paused_builds.confirm(out["id"], env["user"], background=False)
    assert len(env["started"]) == 4   # a second tap never renders again

def test_short_balance_parks_without_starting(env):
    env["bal"]["v"] = 100.0
    out = agent._render_ad_set(Turn(), "s1", "d4", env["user"])
    r = paused_builds.confirm(out["id"], env["user"], background=False)
    assert r["status"] == "paused_for_credits" and env["started"] == []

def test_under_threshold_renders_straight_away(env, monkeypatch):
    monkeypatch.setattr(agent, "_render_credits", lambda: 20.0)   # 4 x 20 = 80 < 100
    assert agent._render_ad_set(Turn(), "s1", "d5", env["user"]) == 4 and env["started"] == ["image", "image", "image", "video"]

def test_someone_elses_card_is_not_theirs(env):
    out = agent._render_ad_set(Turn(), "s1", "d6", env["user"])
    assert paused_builds.confirm(out["id"], {"username": "other@shop.example", "role": "student"}, background=False) is None
    assert paused_builds.cancel(out["id"], {"username": "other@shop.example", "role": "student"}) is None and env["started"] == []


def test_only_the_three_requested_static_placements_are_confirmed(env, monkeypatch):
    from operator_ai import creative_requests
    text = "make 3 static ads in 4:5"
    user = env["user"]
    plan, _ = agent.plan(text, None, user)
    call, = plan["calls"]
    assert call["tool"] == "build" and call["skill"] == "ads"
    turn = Turn()
    placements = []
    start = creative_jobs.start
    def capture(kind, asp, *args, **kw):
        placements.append(asp)
        return start(kind, asp, *args, **kw)
    monkeypatch.setattr(creative_jobs, "start", capture)
    out = agent._render_ad_set(turn, "s1", "d7", user, stills=creative_requests.static_spec(call["request"]))
    assert out["credits"] == 180 and not env["started"]
    assert "3 static ads in 4:5" in turn.cards[0]["what"]
    assert paused_builds.confirm(out["id"], user, background=False)["status"] == "done"
    assert env["started"] == ["image"] * 3 and placements == ["4:5"] * 3
