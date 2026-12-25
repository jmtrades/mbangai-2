"""B3: a set-up card opens only when a funnel or a webinar is asked for, closes when it isn't wanted, and no ad points at a made-up page."""
import pytest

from operator_ai import agent_exec, build_intent, db, meta_ads, vslfunnel as V, webinarrun as W
from operator_ai.areas import google_ads, tiktok_ads
from tests.audit596_kit import client, me, model, turn

NOT_A_FUNNEL = [
    "just give me a headline for my VSL funnel page", "rate Acme offer on his VSL page, I want it blunt", "rate the offer on their VSL page, I want it blunt",
    "I just want the copy for the VSL page", "give me a headline for the VSL", "Give me 5 headlines for my VSL funnel", "I need a hook for my VSL page",
    "run it backwards for me: my VSL page gets 500 views and I want 10 sales", "what do you think of my VSL page?", "do the maths on my VSL page, 500 views and 12 calls",
    "don't build a VSL funnel, just write the words", "no, I don't want a VSL funnel", "stop building VSL funnels", "should I build a VSL funnel?", "do I need a VSL funnel?",
    "make the headline on my VSL page shorter", "make my VSL page headline shorter", "make my VSL page better", "I want feedback on my VSL page", "I need help with my VSL page",
    "can you give me three titles for the VSL page", "I built a VSL funnel last month and it got 40 calls", "before I build a VSL funnel, what should my offer be"]
A_FUNNEL = [
    "Build my VSL funnel", "Can you build my VSL funnel?", "i need a vsl funnel", "I need a video sales letter funnel for my coaching", "Build me a VSL funnel", "build my vsl",
    "create a high-converting VSL funnel for my £3k course for new dads", "I want a VSL funnel", "make a landing page for my VSL", "please set up a VSL page for me",
    "build my VSL funnel with a strong headline and simple copy", "I have no funnel. Build me a VSL funnel", "I want you to build a VSL funnel for my gym", "VSL funnel for my coaching",
    "ok let's go, build me a VSL funnel", "launch my VSL funnel"]
NOT_A_WEBINAR = [
    "just give me a title for my webinar", "rate my webinar offer, I want it blunt", "I just want the copy for the webinar page", "give me a headline for the masterclass registration page",
    "I need a hook for my webinar", "don't build a webinar, just write the invite email", "should I run a webinar?", "I need help with my webinar numbers", "do the maths on my webinar, 249 signed up and 35 came",
    "I ran a webinar last week and 22 of 35 stayed"]
A_WEBINAR = [
    "run a webinar for me", "set up my masterclass", "I need a webinar to sell my coaching", "Build my webinar", "Plan a webinar for my dog training offer", "Can you run my webinar next Thursday?",
    "I want a webinar", "My show-up rate is 22%, build me a webinar that fixes it", "host my webinar for me", "create a webinar about fat loss for dads", "make me a webinar with a good title"]


@pytest.mark.parametrize("said", NOT_A_FUNNEL)
def test_a_line_an_opinion_or_a_sum_is_not_a_funnel_build(said): assert not V.wants_funnel(said)


@pytest.mark.parametrize("said", A_FUNNEL)
def test_a_funnel_asked_for_is_still_a_build(said): assert V.wants_funnel(said)


@pytest.mark.parametrize("said", NOT_A_WEBINAR)
def test_a_line_an_opinion_or_a_sum_is_not_a_webinar_build(said): assert not W.wants_webinar(said)


@pytest.mark.parametrize("said", A_WEBINAR)
def test_a_webinar_asked_for_is_still_a_build(said): assert W.wants_webinar(said)


@pytest.mark.parametrize("said,what", [
    ("no", "stop"), ("no thanks", "stop"), ("stop", "stop"), ("cancel", "stop"), ("never mind", "stop"), ("I don't want a funnel", "stop"), ("no funnel", "stop"), ("stop, thanks", "stop"),
    ("no, just the headline", "other"), ("I just want the copy", "other"), ("only the hook please", "other"), ("rate this offer, blunt", "other"), ("run it backwards for me", "other"),
    ("stop, write me a short reply to a lead who went quiet", "other"),
    ("busy dads over 35", ""), ("£3,000", ""), ("not yet", ""), ("a 12-week coaching programme", ""), ("they lose 10 kg and keep it off", ""), ("it's £997 for busy dads", ""), ("just dads", ""),
    ("No booking link yet", ""), ("my offer is copywriting for coaches", ""), ("I help coaches write better emails", "")])
def test_what_a_message_says_to_an_open_card(said, what): assert build_intent.leaves(said) == what


class Turn:
    def __init__(self): self.said, self.events, self.steps = [], [], []
    def say(self, x, **k): self.said.append(x)
    def emit(self, e): self.events.append(e)
    def step(self, *a, **k): self.steps.append((a, k))
    def cards(self): return [e for e in self.events if e.get("t") == "card" or e.get("kind")]


@pytest.mark.parametrize("mod,ask,topic", [(V, "build my VSL funnel", "vsl"), (W, "host my webinar for me", "webinar")])
def test_the_card_closes_on_a_no_and_is_never_shown_twice_for_nothing(monkeypatch, mod, ask, topic):
    monkeypatch.setattr(mod, "prefill", lambda u, t="": {})
    user = {"username": f"b3-{topic}", "role": "mbang"}
    with db.use(db.DB):
        for i, (said, handled) in enumerate([("no", True), ("no, just the headline", False), ("rate this offer for me, be blunt", False)]):
            tid = f"b3-{topic}-{i}"; t = Turn()
            assert mod.chat_turn(t, tid, user, ask) is True and t.cards() and mod._pending(tid) is not None
            t = Turn()
            assert mod.chat_turn(t, tid, user, said) is handled and not t.cards() and mod._pending(tid) is None
        tid = f"b3-{topic}-again"
        mod.chat_turn(Turn(), tid, user, ask); t = Turn()
        assert mod.chat_turn(t, tid, user, ask) is True and not t.cards() and "still open" in " ".join(t.said)


def test_a_headline_for_the_page_is_answered_in_the_chat(monkeypatch):
    o = client("student"); model(monkeypatch, reply="Lose 10 kg without giving up weekends.")
    _, m = turn(o, "just give me a headline for my VSL funnel page")
    assert "Let's build your VSL funnel" not in m["text"] and m["text"].strip()
    with db.use(db.DB): assert not db.q("SELECT 1 FROM vsl_intake WHERE username=?", (me(o)["username"],))


def test_no_ad_plan_points_at_a_made_up_page(monkeypatch):
    user = {"username": "b3-ads", "role": "owner"}
    with db.use(db.DB):
        monkeypatch.setattr(meta_ads, "mode", lambda: "practice"); monkeypatch.setattr("operator_ai.sites.landing_url", lambda u: "")
        spec = meta_ads.build_spec(user, "run my ads for £20 a day", [], {})
        assert "example.com" not in str(spec) and spec["link"] == ""      # practice: no page is shown as no page, and the member is asked for it
        assert any("landing page link" in p for p in meta_ads.problems({**spec, "mode": "live"}))
        typed = meta_ads.build_spec(user, "run them to https://example.com/offer", [], {})   # a test link they typed: fine where nothing runs, refused on a live account
        assert any("landing page link" in p for p in meta_ads.problems({**typed, "mode": "live"}))
        assert not any("landing page link" in p for p in meta_ads.build_spec(user, "run them to https://acmecoaching.co.uk/offer", [], {})["problems"])
        monkeypatch.setattr(agent_exec, "gads_copy", lambda u, t: ("Acme", ["One", "Two", "Three"], ["First line", "Second line"], ["coach"], {}))
        g = agent_exec.gads_spec(user, "run google ads")
        assert "example.com" not in str(g) and g["final_url"] == "" and any("landing page" in e for e in google_ads.validate({**g, "practice": False}))
        t = Turn(); t.tid = None; monkeypatch.setattr(agent_exec, "action_card", lambda *a, **k: None)
        monkeypatch.setattr(agent_exec.hub, "propose", lambda *a, **k: {"status": "awaiting", "id": "x", "auto": False, "summary": {"text": "Google Ads launch"}})
        agent_exec.propose_and_report(t, "s", user, "google_ads", "launch", g, "Google Ads launch")
        assert "What's the https:// link?" in t.said[-1]
    assert any("landing page" in e for e in tiktok_ads.validate({"landing_url": "https://example.com/your-landing-page"}))
    assert any("landing page" in e for e in tiktok_ads.validate_hook_test({"landing_url": "https://example.com/your-landing-page"}))
    from operator_ai.cta_dest import page_ok
    assert page_ok("https://example.com/my-test", True) and page_ok("https://example.com/my-test", approved=True) and not page_ok("https://example.com/my-test")
    for filler in ("https://example.com/your-landing-page", "https://example.com", "http://acme.co.uk"): assert not page_ok(filler, True) and not page_ok(filler, approved=True)
    assert not page_ok("", approved=True)
