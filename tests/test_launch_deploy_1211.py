"""t1052u/t1057u (11 Dec, live launch): "run my whole launch" builds the full launch (not webinar-only); "deploy the webinar" publishes for real."""
from operator_ai import agent, webinarrun as W

FULL = {"offer", "funnel", "vsl", "webinar", "ads", "copy", "outreach", "sales_call"}

def test_whole_launch_is_full_multi_asset():
    for t in ["run my whole launch", "build my entire launch", "do my full launch", "run my launch", "Run my whole launch please", "build my complete launch"]:
        assert agent.launch_ask(t), t
        p = agent.plan_rules(t, None, False)
        assert p.get("launch") and {c["skill"] for c in p["calls"]} == FULL, t
        assert p["calls"][0]["skill"] == "offer"
        assert len({c["request"] for c in p["calls"]}) == len(FULL)   # every piece has its own brief

def test_whole_launch_never_opens_the_webinar_intake():
    for t in ["run my whole launch", "build my entire launch", "run my launch"]:
        assert not W.wants_webinar(t) and not W.wants_deploy(t)

def test_webinar_asks_still_go_to_the_webinar_builder():
    for t in ["build a webinar", "create my webinar", "build my launch webinar"]:
        assert not agent.launch_ask(t), t
        assert W.wants_webinar(t), t

def test_deploy_phrases():
    for t in ["deploy the webinar", "publish the webinar", "make the webinar live", "deploy my webinar funnel", "publish my webinar", "go live with my webinar", "Deploy the webinar now"]:
        assert W.wants_deploy(t), t
    for t in ["build a webinar", "how do I publish my webinar?", "run my whole launch", "make a webinar", "launch a webinar"]:
        assert not W.wants_deploy(t), t

class Turn:
    def __init__(self): self.said, self.cards, self.steps = [], [], []
    def say(self, x): self.said.append(x)
    def emit(self, x): self.cards.append(x)
    def step(self, *a, **k): self.steps.append((a, k))

def test_deploy_publishes_and_returns_live_url_and_leads(monkeypatch):
    m = {"slug": "dads-webinar", "thread_id": "t1"}
    calls = []
    monkeypatch.setattr(W, "_latest", lambda u, tid=None: m)
    def pub(slug, u):
        calls.append(slug); return {"live_url": "https://mbangai.com/s/dads-webinar/register", "event": {"starts_label": "Thu 7pm"}}
    monkeypatch.setattr(W, "request_publish", pub)
    tr = Turn()
    assert W.publish_turn(tr, "t1", {"username": "u"}, "deploy the webinar") is True
    assert calls == ["dads-webinar"]
    out = " ".join(tr.said)
    assert "https://mbangai.com/s/dads-webinar/register" in out and "Leads" in out

def test_deploy_blocked_says_exact_missing_item(monkeypatch):
    m = {"slug": "x", "thread_id": "t1"}
    monkeypatch.setattr(W, "_latest", lambda u, tid=None: m)
    def pub(slug, u): raise W.HTTPException(400, "Not ready to go live yet: add your offer price. Fix the items in the card first.")
    monkeypatch.setattr(W, "request_publish", pub)
    monkeypatch.setattr(W, "load", lambda s: m); monkeypatch.setattr(W, "state", lambda mm, u=None: {"slug": "x"})
    tr = Turn()
    assert W.publish_turn(tr, "t1", {"username": "u"}, "publish the webinar")
    assert "add your offer price" in tr.said[-1]

def test_deploy_already_live(monkeypatch):
    m = {"slug": "x", "thread_id": "t1", "published": {"url": "https://mbangai.com/s/x/register"}}
    monkeypatch.setattr(W, "_latest", lambda u, tid=None: m)
    monkeypatch.setattr(W, "state", lambda mm, u=None: {"slug": "x"})
    tr = Turn()
    assert W.publish_turn(tr, "t1", {"username": "u"}, "make the webinar live")
    assert "https://mbangai.com/s/x/register" in tr.said[-1]

def test_deploy_with_no_webinar_opens_setup(monkeypatch):
    monkeypatch.setattr(W, "_latest", lambda u, tid=None: None)
    seen = {}
    monkeypatch.setattr(W, "chat_turn", lambda turn, tid, user, text, force=False: seen.update(force=force) or True)
    assert W.publish_turn(Turn(), "t1", {"username": "u"}, "deploy the webinar") and seen["force"]
