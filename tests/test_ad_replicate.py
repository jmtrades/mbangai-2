"""Replicate a winning ad: every input mode, no crash when the Ad Library can't be read, no trademark or income claim copied across."""
import re

from operator_ai import ad_replicate as R, agent, ads_intent

BANNED = re.compile(r"higgsfield|kling|\bsora\b|\bveo\b|seedance|nano\s*banana|\bflux\b|runway|gpt-image|openai|anthropic|\bclaude\b|\bxai\b|\bgrok\b|\bhaynes\b", re.I)
USER = {"username": "member", "role": "member"}


class Rec:
    def __init__(self, body, headline="Still stuck?", advertiser="AcmeFit"):
        self.body, self.headline, self.advertiser = body, headline, advertiser


def test_library_hosts_and_junk_do_not_crash():
    hosts = (
        "https://www.facebook.com", "https://facebook.com", "https://m.facebook.com", "https://web.facebook.com",
        "https://fb.com", "https://www.fb.com", "https://meta.com", "https://www.meta.com",
    )
    for host in hosts:
        p = R.parse(host + "/ads/library/?id=123456789#frag")
        assert p["ad_ids"] == ["123456789"], host
        p = R.parse(host + "/ads/library/?view_all_page_id=42&foo=1")
        assert p["page_ids"] == ["42"], host
    assert R.parse("https://www.facebook.com/ads/library/?id=")["ad_ids"] == []
    assert R.parse("https://www.facebook.com/ads/library/?id=abc")["ad_ids"] == []
    assert R.parse("https://www.tiktok.com/creativecenter/topads/123")["tiktok"]
    assert R.parse(None)["ad_ids"] == []
    huge = "a" * 50000 + " https://facebook.com/ads/library/?id=55"
    assert R.parse(huge)["ad_ids"] == [] or R.parse(huge)["ad_ids"] == ["55"]
    assert R.parse("https://facebook.com/ads/library/?id=55\x00&x=1")["ad_ids"] == ["55"]
    assert R.wants("research winning ads in my niche") is False
    assert R.wants("Replicate a winning ad") is True
    assert R.route("https://fathom.video/share/abc replicate this ad") is None
    plan = R.route("https://www.facebook.com/ads/library/?id=99")
    assert plan[0]["calls"][0]["tool"] == "replicate_ad"
    assert ads_intent.wants("Replicate a winning ad") is False


def test_library_without_token_asks_for_the_creative_once():
    out = R.replicate("Look: https://fb.com/ads/library/?id=555 https://www.meta.com/ads/library/?view_all_page_id=9", USER, fetch=lambda url: (_ for _ in ()).throw(AssertionError(url)))
    assert out["status"] == "need_input"
    assert out["ad_ids"] == ["555"] and out["page_ids"] == ["9"]
    assert "screenshot" in out["prompt"].lower() and "paste" in out["prompt"].lower()
    assert BANNED.search(out["prompt"]) is None


def test_library_with_copy_or_screenshot_replicates_without_the_api():
    text = (
        "Replicate this ad https://m.facebook.com/ads/library/?id=555\n\n"
        "Still stuck doing it all yourself? AcmeFit clients make $10k a month. \"I made $40k.\" Book a call."
    )
    out = R.replicate(text, USER, lookup=lambda ids, pages: [])
    assert out["status"] == "ok"
    blob = R.say(out).lower()
    assert "acmefit" not in blob and "$" not in blob
    assert len(out["package"]["hooks"]) == 3
    assert out["package"]["headline"] and out["package"]["cta"] and out["package"]["frames"]
    shot = R.replicate("Replicate this ad https://facebook.com/ads/library/?id=1\n[Attached image: ad.png]", USER)
    assert shot["status"] == "ok"


def test_official_record_is_adapted_not_copied():
    def lookup(ids, pages):
        assert ids == ["77"]
        return [Rec("AcmeFit: our students earn $20k a month. Guaranteed. Book now.")]
    out = R.replicate("https://www.facebook.com/ads/library/?id=77", USER, lookup=lookup)
    assert out["status"] == "ok"
    assert set(out["breakdown"]) >= {"hook", "angle", "emotion", "visual", "cta"}
    said = R.say(out)
    assert "AcmeFit" not in said and "$" not in said and "guaranteed" not in said.lower()
    assert BANNED.search(said) is None


def test_landing_page_extracts_structure_and_ssrf_never_fetches():
    def fetch(url):
        assert url.startswith("https://lp.example.com/")
        return {"title": "AcmeFit — Still stuck at $10k?", "text": "A 4.9 star row, then a quote: \"I made $40k\". Book a call.",
                "meta": {"og:title": "AcmeFit", "og:site_name": "AcmeFit"}, "has_video": False}
    out = R.replicate("Replicate this ad https://lp.example.com/offer", USER, fetch=fetch)
    assert out["status"] == "ok" and "AcmeFit" not in R.say(out) and "$" not in R.say(out)
    fetched = []
    blocked = R.replicate("Replicate this ad http://127.0.0.1/latest/meta-data", USER, fetch=lambda u: fetched.append(u))
    assert blocked["status"] == "blocked" and fetched == []
    assert "public page" in blocked["prompt"].lower()


def test_video_script_and_generation_respect_quota(monkeypatch):
    text = "Replicate this ad and generate a studio video.\nStill doing the calls yourself? The programme is a weekly coaching group for founders. See if it fits."
    calls = []
    out = R.replicate(
        text, USER,
        image_start=lambda **kw: calls.append(("image", kw)) or {"id": "ad-1", "status": "queued", "message": "Making it in-house…"},
        video_start=lambda **kw: calls.append(("video", kw)) or {"status": "needs_choice", "message": "You've used your Video Ads for this month.", "choice": {"buy_url": "/checkout/whop?video=1"}},
    )
    assert out["status"] == "ok" and out["package"]["script"]["lines"]
    assert [c[0] for c in calls] == ["image", "video"]
    said = R.say(out)
    assert "Video Ad" in said and BANNED.search(said) is None
    from operator_ai import creative_jobs as cj, studio_video as SV, media_providers as M
    monkeypatch.setattr(cj, "_tenant_id", lambda: "tid-rep")
    monkeypatch.setattr(SV, "is_paid", lambda tid: True)
    from operator_ai import media_credits as MC
    monkeypatch.setattr(MC, "gate", lambda need: {"status": "needs_credits", "message": "Buy more credits to continue. Nothing was charged.", "choice": {"buy_url": "#/credits"}})
    empty = R._default_video(kind="video", prompt="a calm still", user="u")
    assert empty["status"] == "needs_credits" and "credits" in empty["message"].lower()
    monkeypatch.setattr(MC, "gate", lambda need: None)
    monkeypatch.setattr(M, "configured", lambda: False)
    off = R._default_video(kind="video", prompt="a calm still", user="u")
    assert off["status"] == "needs_key" and BANNED.search(off["message"]) is None


def test_chat_route_is_the_replicate_tool_not_generic_ads():
    plan, how = agent.plan("Replicate a winning ad", None, USER)
    assert how == "replicate" and plan["calls"][0]["tool"] == "replicate_ad"
    plan, how = agent.plan("https://www.facebook.com/ads/library/?id=123456789", None, USER)
    assert plan["calls"][0]["tool"] == "replicate_ad"
    assert agent.TOOLS["replicate_ad"] is R.t_replicate_ad


def test_tool_speaks_the_one_step_prompt_without_a_network_call():
    class Turn:
        user_text = "Replicate a winning ad"
        tid = None
        events = []
        said = ""
        def step(self, *a, **k): pass
        def say(self, t): self.said = t
        def emit(self, e): self.events.append(e)
    turn = Turn()
    got = R.t_replicate_ad(turn, "s", {}, USER)
    assert got["status"] == "need_input"
    assert "screenshot" in turn.said.lower()
    assert BANNED.search(turn.said) is None


def test_member_ui_exposes_the_chip_and_recovery_guard():
    agent_src = open("web/src/views/Agent.tsx").read()
    door = open("web/src/door/Door.tsx").read()
    buyer = open("web/src/components/buyer.tsx").read()
    assert 'title: "Replicate a winning ad"' in agent_src
    assert "Paste a Meta Ad Library link or ad screenshot" in agent_src
    assert "replicate-winning-ad" in agent_src
    assert "Copy recovery code" in door and "beforeunload" in door and 'location.assign("/membership")' in door
    assert 'data-testid="recovery-saved"' in door and "I've saved my recovery code" in door
    assert "Copy recovery code" in buyer and "beforeunload" in buyer and 'data-testid="recovery-saved"' in buyer
