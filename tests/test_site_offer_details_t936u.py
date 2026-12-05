"""t936u (B): 'Build me a website for my demo coaching offer: Demo Fitness Coaching, 12-week programme for busy dads' built a page
with 'Your Main Service' / 'Your programme' placeholders. The page now uses the details in the ask (and the profile), the price card
carries the original ask to the 'yes' turn, and with no details anywhere it asks instead of building placeholder copy."""
import contextlib
import json
import re

import pytest

ASK = "Build me a website for my demo coaching offer (TEST DATA): Demo Fitness Coaching, 12-week programme for busy dads"
PLACEHOLDER = re.compile(r"your main service|your programme|the people you help|the result they come to you for", re.I)


@pytest.fixture(autouse=True)
def _no_leftover_turns():
    """Run-order flake: a turn run straight from a test stays on the live bus (keyed by workspace + message id) for 5 minutes. The next
    test file starts a fresh database where message ids restart, so its turn picked up THIS file's finished turn with the same id and
    reported this file's site link. Clear this file's finished turns after every test."""
    from operator_ai import agent
    yield
    with agent._BL:
        for k in [k for k, t in agent._BUS.items() if t.done]: agent._BUS.pop(k, None)


def test_facts_from_the_ask():
    from operator_ai import site_ask as S
    assert S.facts(ASK) == {"business_name": "Demo Fitness Coaching", "offer": "12-week programme", "avatar": "busy dads", "niche": "busy dads"}
    assert S.facts("Build me a website for Acme Fitness") == {"business_name": "Acme Fitness"}
    assert S.facts("Make me a booking page for my yoga studio called Calm Flow Yoga, beginner classes for new mums")["business_name"] == "Calm Flow Yoga"
    assert S.facts("build me a website") == {} and S.facts("yes") == {}
    md = S._md("website", S.merged({}, ASK), ASK)
    assert "Demo Fitness Coaching" in md and "12-week programme" in md and "busy dads" in md and not PLACEHOLDER.search(md)


def _setup(tmp_path, monkeypatch, paying, prof):
    monkeypatch.setenv("OPERATOR_DATA_DIR", str(tmp_path)); monkeypatch.setenv("OPERATOR_DRAFT_PREVIEW_OPEN", "1")
    from operator_ai import agent, db, threads, usage, member_context
    monkeypatch.setattr(agent, "_paying", lambda: paying)
    monkeypatch.setattr(usage, "billed", lambda *a, **k: contextlib.nullcontext())
    monkeypatch.setattr(member_context, "profile", lambda u: dict(prof))
    U = {"username": "qa-site-offer-t936u", "role": "client"}
    threads.init()

    def turn(tid, text):
        threads.add_message(tid, "user", text); mid = threads.add_message(tid, "assistant", "", meta={"agent": 1, "status": "running"})
        agent.run_turn(tid, mid, U, text)
        return db.q("SELECT text FROM messages WHERE id=?", (mid,), one=True)["text"]
    return U, threads, turn


def _site_copy(tmp_path, text):
    from operator_ai import sites
    slug = re.search(r"/s/([0-9a-f]+)/", text).group(1)
    return json.loads((sites.root() / slug / "site.json").read_text())


@pytest.mark.parametrize("paying", [True, False])   # member (quoted, then "yes") and owner/non-paying (builds straight away)
def test_website_uses_the_offer_in_the_ask(tmp_path, monkeypatch, paying):
    U, threads, turn = _setup(tmp_path, monkeypatch, paying, {})
    tid = threads.create(U, "QA TEST site offer")
    t = turn(tid, ASK)
    if paying:
        assert "Demo Fitness Coaching" in t and "credits" in t, t[:400]   # the quote names the offer it will build
        t = turn(tid, "yes")
    meta = _site_copy(tmp_path, t)
    blob = json.dumps(meta["copy"]) + meta["title"]
    assert meta["brand"] == "Demo Fitness Coaching", meta["brand"]
    assert "Demo Fitness Coaching" in meta["title"]
    assert "busy dads" in blob.lower(), blob[:600]
    assert not PLACEHOLDER.search(blob), PLACEHOLDER.search(blob).group(0)


def test_no_details_anywhere_asks_instead_of_placeholders(tmp_path, monkeypatch):
    U, threads, turn = _setup(tmp_path, monkeypatch, True, {})
    tid = threads.create(U, "QA TEST site none")
    t = turn(tid, "Build me a website")
    assert "/s/" not in t and "business name" in t.lower(), t[:300]


def test_profile_fills_what_the_ask_leaves_out(tmp_path, monkeypatch):
    U, threads, turn = _setup(tmp_path, monkeypatch, False, {"business_name": "Northside Physio (TEST)", "offer": "sports injury rehab", "niche": "weekend runners"})
    tid = threads.create(U, "QA TEST site profile")
    meta = _site_copy(tmp_path, turn(tid, "Build me a website"))
    blob = json.dumps(meta["copy"])
    assert "Northside Physio" in meta["brand"] and not PLACEHOLDER.search(blob)


# ---- t936u round 2: the details reply resumes the builder; the page copy check ----
@pytest.mark.parametrize("paying", [False, True])
def test_details_reply_resumes_the_website_build(tmp_path, monkeypatch, paying):
    U, threads, turn = _setup(tmp_path, monkeypatch, paying, {})
    tid = threads.create(U, "QA TEST site resume")
    t = turn(tid, "Build me a website")
    assert "business name" in t.lower() and "/s/" not in t
    t = turn(tid, "Acme Fitness (TEST DATA), 12-week programme for busy dads")
    if paying:
        assert "Acme Fitness" in t and "credits" in t, t[:300]
        t = turn(tid, "yes")
    meta = _site_copy(tmp_path, t)
    assert meta["brand"] == "Acme Fitness" and "busy dads" in json.dumps(meta["copy"]).lower()


def test_unrelated_reply_after_the_details_question_is_not_a_build(tmp_path, monkeypatch):
    U, threads, turn = _setup(tmp_path, monkeypatch, False, {})
    tid = threads.create(U, "QA TEST site resume no")
    turn(tid, "Build me a website")
    t = turn(tid, "how do I price my coaching offer?")
    assert "/s/" not in t


def test_copy_check_repairs_dropped_words_and_drops_unstated_claims(monkeypatch):
    from operator_ai import sites, llm
    fake = {"brand": "Demo Fitness Coaching", "headline": "Join our 12-week programme", "sub": "A simple, proven way to get fit without giving up family time.",
            "bullets": ["Build sustainable fitness habits", "Create simple nutrition plans", "Learn how to stay consistent", "Train at home with no equipment"],
            "faq": [{"q": "Do I need any special equipment?", "a": "No. We design the plan using what you have at home or at a local gym."},
                    {"q": "How much time does it take?", "a": "It fits around your week as a busy dad."},
                    {"q": "What happens after I book?", "a": "We talk it through and decide together if it's a fit."}]}
    monkeypatch.setattr(llm, "budget_zero", lambda: False); monkeypatch.setattr(llm, "available", lambda: True)
    monkeypatch.setattr(llm, "chat", lambda *a, **k: (dict(fake), None))
    md = "# Demo Fitness Coaching\n\n## Offer\n12-week programme\n\n## Who we help\nbusy dads\n"
    c, ai = sites.copy_for("vsl", md, {}, {"brand": "Demo Fitness Coaching", "offer": "12-week programme"}, "Website: Demo Fitness Coaching", "Build me a website")
    blob = json.dumps(c)
    assert ai and "simple, way" not in blob and "A simple way" in c["sub"], c["sub"]
    assert "nutrition" not in blob.lower() and "equipment" not in blob.lower() and "gym" not in blob.lower(), blob[:500]
    assert "12-week programme" in c["headline"] and len(c["bullets"]) >= 2 and len(c["faq"]) >= 2


def test_copy_check_keeps_details_the_member_gave():
    from operator_ai import sites
    brief = "Bright Smile Dental, teeth whitening for nervous patients, open 6 days a week, payment plans, free consult on Zoom"
    assert sites.unstated("Free consult on Zoom, 6 days a week", brief) == []
    assert sites.unstated("Money-back guarantee and lifetime access", brief) == ["Money-back", "guarantee", "lifetime"] or sites.unstated("Money-back guarantee and lifetime access", brief)


# ---- t936u round 3: headings, repeated CTA, chat link, feature claims ----
def test_built_pages_heading_steps_and_link(tmp_path, monkeypatch):
    from fastapi.testclient import TestClient
    from operator_ai.app import app
    U, threads, turn = _setup(tmp_path, monkeypatch, False, {})
    tid = threads.create(U, "QA TEST site r3")
    t = turn(tid, ASK)
    assert re.search(r"\[Open the preview\]\((?:https://[^)]*)?/s/[0-9a-f]{12}/\w+\)", t), t[:300]
    assert not re.search(r"(?m)^\s*/s/[0-9a-f]{12}/\w+\s*$", t)          # no bare path on its own line
    slug = re.search(r"/s/([0-9a-f]{12})/", t).group(1)
    cl = TestClient(app)
    land = cl.get(f"/s/{slug}/landing").text
    assert '<span class="nw">12-week</span>' in land
    body = re.sub(r"<[^>]+>", " ", land)
    assert body.count("Book a call") <= 3, body.count("Book a call")
    assert "We&#39;ll confirm your call time by email" in cl.get(f"/s/{slug}/confirm").text
    meta = _site_copy(tmp_path, t)
    assert not any(h.strip().lower().startswith("book") for h in meta["copy"]["how"]), meta["copy"]["how"]
    for page in meta["pages"][1:]:
        r = cl.get(f"/s/{slug}/{page}"); assert r.status_code == 200 and "Demo Fitness Coaching" in r.text, page


def test_feature_claims_like_weekly_support_are_unstated():
    from operator_ai import sites
    assert set(sites.unstated("Get support and accountability each week", ASK)) >= {"support", "accountability"}
    assert sites.unstated("Weekly check-ins with your coach", "Weekly check-ins included") == []


def test_outcome_tiles_do_not_repeat_the_steps_and_thank_you_says_email():
    from operator_ai import sites
    out = {"how": ["Tell us where you are now and what you want to change", "We plan your 12-week programme around your week", "You start with a clear plan"],
           "bullets": ["Tell us where you are now", "We plan your 12-week programme", "Start with a clear plan around your week"], "steps": ["x y z"]}
    sites._outcome_bullets(out, {"offer": "12-week programme", "avatar": "busy dads"}, {}, ASK)
    assert len(out["bullets"]) == 3 and out["bullets"][0].lower().startswith("a 12-week programme made for busy dads"), out["bullets"]
    assert not any(sites.unstated(b, ASK) for b in out["bullets"])
    good = {"how": ["a b c d e", "f g h i j", "k l m n o"], "bullets": ["Weekly workouts you can do", "Simple meal ideas", "A progress tracker"]}
    sites._outcome_bullets(good, {"offer": "x"}, {}, "weekly workouts meal ideas progress tracker"); assert good["bullets"][0] == "Weekly workouts you can do"
