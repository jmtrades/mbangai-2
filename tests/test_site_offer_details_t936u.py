"""t936u (B): 'Build me a website for my demo coaching offer: Demo Fitness Coaching, 12-week programme for busy dads' built a page
with 'Your Main Service' / 'Your programme' placeholders. The page now uses the details in the ask (and the profile), the price card
carries the original ask to the 'yes' turn, and with no details anywhere it asks instead of building placeholder copy."""
import contextlib
import json
import re

import pytest

ASK = "Build me a website for my demo coaching offer (TEST DATA): Demo Fitness Coaching, 12-week programme for busy dads"
PLACEHOLDER = re.compile(r"your main service|your programme|the people you help|the result they come to you for", re.I)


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
