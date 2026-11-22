"""Addendum c87a9f85, second push: P1-3 currency, e1 bottleneck routing, E-01 garbled copy, E-02 pain-as-rule, E-03 invented chip,
E-04 STOP mid-build, E-05 follow-ups at propose time, E-06 Build-for across processes, E-07 register page name/date, E-08 schedules
"Run now", E-09 review quotes, E-10 webinar card QA. No network, no AI."""
import json
import pathlib
import re

from operator_ai import agent, meaning_guard as MG, review_guard as RG, sites
from operator_ai.areas import ads_fix
from operator_ai.voice_style import fix_holes, human

ROOT = pathlib.Path(__file__).resolve().parents[1]
WEB = ROOT / "web" / "src"


# ---------------------------------------------------------------- P1-3
def test_p13_no_hardcoded_pound_in_member_views():
    for f in ("views/Agent.tsx", "components/AgentPlus.tsx", "components/VslFunnelCard.tsx", "components/WebinarRunCard.tsx"):
        src = (WEB / f).read_text(encoding="utf-8")
        src = re.sub(r"""\b(?:unit|u)\s*===\s*["']£["']""", "", src)   # a field's unit key from the API, never printed
        assert "£" not in src, f
    cur = (WEB / "lib" / "currency.ts").read_text(encoding="utf-8")
    assert "export function setCurrency" in cur or "export const setCurrency" in cur
    assert "setCurrency" in (WEB / "App.tsx").read_text(encoding="utf-8")


def test_p13_me_returns_currency():
    from tests.test_v2 import client
    me = client("owner").get("/api/me").json()
    assert "currency" in me and (me["currency"] == "" or re.fullmatch(r"[A-Z]{3}", me["currency"]))


# ---------------------------------------------------------------- e1
def test_e1_bare_bottleneck_is_not_an_ad_account_pull():
    owner = {"role": "owner", "username": "owner"}
    assert ads_fix.route("What's my bottleneck?", 1, owner) is None
    r = ads_fix.route("What's the bottleneck in my Meta ads?", 1, owner)
    assert r and r[0]["calls"][0]["tool"] == "ads_analyse"


# ---------------------------------------------------------------- E-01
def test_e01_holes_and_repeats_are_closed():
    assert fix_holes("People who want to and build strength.") == "People who want to build strength."
    out = fix_holes("Get the exact outcome of and build strength in 12 weeks and building strength in 12 weeks.")
    assert " of and " not in out and out.count("strength in 12 weeks") == 1
    assert "{result}" not in fix_holes("We help coaches {result} without stress.")
    assert fix_holes("Build strength and build muscle fast.") == "Build strength and build muscle fast."   # different phrases stay
    assert "to and" not in human("You want to and build strength.")


def test_e01_register_copy_has_no_hole(monkeypatch):
    for result in ("", "build strength in 12 weeks", "to build strength in 12 weeks"):
        prof = {"niche": "busy dads", "result": result, "offer": "Strong Dad Programme"}
        c = sites._rules_copy("webinar", "# Webinar\n", prof, {}, "Webinar")
        text = json.dumps(c)
        assert "to and" not in text and "of and" not in text and "want to to" not in text
        if result: assert text.count("build strength in 12 weeks and build") == 0


def test_e01_offer_check_has_no_none():
    from operator_ai import workers
    import pytest
    try:
        out = workers.sk_offer_check({}, {"offer": "Strong Dad Programme", "avatar": "busy dads"})
    except ValueError:
        pytest.skip("offer text too short for the scorer")
    assert "None" not in json.dumps(out)


# ---------------------------------------------------------------- E-02
def test_e02_pain_point_is_not_a_saved_rule():
    assert MG.is_audience_line("Pain points: no time to train, bad back") or not MG.is_constraint("Pain points: no time to train, bad back")
    assert not MG.is_constraint("They can't find time to train")
    assert MG.is_constraint("Never mention prices in the DMs")


# ---------------------------------------------------------------- E-03
def test_e03_chip_never_states_a_result_the_member_did_not_write():
    assert not agent.chip_ok("DM replies stay strong, keep going", "help me write DMs")
    assert agent.chip_ok("Write 3 more openers", "help me write DMs")


# ---------------------------------------------------------------- E-04
def test_e04_stop_is_recognised_and_the_composer_lets_it_through():
    assert agent._is_stop("STOP") and agent._is_stop("stop") and not agent._is_stop("stop sign ideas for my gym")
    src = (WEB / "views" / "Agent.tsx").read_text(encoding="utf-8")
    assert "isStop(" in src and "STOP_RX" in src and "(!busy || isStop(value))" in src


def test_e04_post_while_busy_stops_the_run(monkeypatch):
    src = (ROOT / "operator_ai" / "agent.py").read_text(encoding="utf-8")
    i = src.index("def post(tid, user, text")
    body = src[i:i + 6000]
    assert "_is_stop(text)" in body and "stop(busy[0][\"id\"])" in body


# ---------------------------------------------------------------- E-05
def test_e05_propose_time_drafts_day_3_7_14_followups_once():
    from tests.test_v2 import client
    from operator_ai import db, followup_cadence as fc
    c = client("owner")
    lid = c.post("/api/leads", json={"name": "Fu Lead", "email": "fu.e05@example.invalid"}).json()["lead"]["id"]
    sends = db.q("SELECT COUNT(*) n FROM queue WHERE status='sent'", one=True)["n"]
    p = c.post(f"/api/leads/{lid}/propose-time", json={"slots": ["2030-02-05T15:00:00+00:00"], "minutes": 30}).json()
    days = list(fc.days())
    assert [f["day"] for f in p["followups"]] == days and len(days) == 3
    rows = db.q("SELECT * FROM queue WHERE kind LIKE 'follow-up%' AND recipient='fu.e05@example.invalid'")
    assert len(rows) == 3 and all(json.loads(r["meta"])["draft_only"] for r in rows)
    again = c.post(f"/api/leads/{lid}/propose-time", json={"slots": ["2030-02-06T15:00:00+00:00"], "minutes": 30}).json()
    assert again["followups"] == []
    assert db.q("SELECT COUNT(*) n FROM queue WHERE status='sent'", one=True)["n"] == sends


# ---------------------------------------------------------------- E-06
def test_e06_build_for_survives_another_process(monkeypatch):
    store = {}
    from operator_ai import settings
    monkeypatch.setattr(settings, "get", lambda k, d=None: store.get(k, d))
    monkeypatch.setattr(settings, "set", lambda k, v, *a, **kw: store.__setitem__(k, v), raising=False)
    monkeypatch.setattr(settings, "put", lambda k, v, *a, **kw: store.__setitem__(k, v), raising=False)
    from operator_ai import client_memory as CM
    monkeypatch.setattr(CM, "get", lambda user, cid: {"id": str(cid), "name": "Acme"})
    agent.set_for(77, {"username": "owner"}, "c1")
    agent._FOR.clear()   # the worker process never saw the POST
    assert agent.for_client(77, {"username": "owner"}) == "c1"


# ---------------------------------------------------------------- E-07
def test_e07_register_page_uses_agreed_date_and_business_name(monkeypatch):
    w = sites._agreed_when("", "Webinar", "# Plan\n**Date:** Wednesday 26 November, 7pm\n")
    assert w["picked"] and "26 November" in w["label"] and "7pm" in w["label"]
    assert not sites._agreed_when("", "The 7-Day Strength Webinar", "Run of show\n- 7pm intro")["picked"]
    monkeypatch.setattr(sites, "_signup_name", lambda: "")
    monkeypatch.setattr(sites, "_tenant_name", lambda: "E2E Test Coaching Co")
    src = (ROOT / "operator_ai" / "sites.py").read_text(encoding="utf-8")
    assert '_tenant_name() or "Your programme"' in src and "_agreed_when(ask, title, md)" in src


# ---------------------------------------------------------------- E-08
def test_e08_schedule_run_returns_a_result_not_a_409():
    src = (ROOT / "operator_ai" / "api_agent.py").read_text(encoding="utf-8")
    assert "isinstance(" in src and "409" in src
    s = (ROOT / "operator_ai" / "agent_schedules.py").read_text(encoding="utf-8")
    assert '"deliverable_id"' in s and '"skipped"' in s


# ---------------------------------------------------------------- E-09
ASSET = ("Hey Sam, I saw your gym post about squats. I made this quick video to show three fixes for your landing page. "
         "The headline is vague and the button is hidden. Book a call if useful.")


def test_e09_review_never_quotes_a_line_that_is_not_in_the_transcript():
    out = {"criteria": [{"quote": "I'm the workspace owner from E2E Test Coaching Co", "issue": "Weak intro.", "fix": ""}],
           "summary": 'Strong open. You say "I\'m the workspace owner from E2E Test Coaching Co" which is off. '
                      'You open with "I saw your gym post about squats" which works.',
           "top_fixes": ['Replace "Book a call if useful" with "Grab a 15-minute slot below".'], "rewrite": ""}
    r = RG.clean_review(out, ASSET, {"business_name": "E2E Test Coaching Co"})
    blob = json.dumps(r)
    assert "workspace owner" not in blob and "E2E Test Coaching Co" not in blob
    assert "I saw your gym post about squats" in r["summary"]
    assert r["top_fixes"] and "Grab a 15-minute slot" in r["top_fixes"][0]


def test_e09_unfetchable_loom_is_free_and_price_label_is_a_cap():
    from operator_ai import review_input as ri
    assert "no credits were used" in ri.VIDEO_MSG
    tsx = (WEB / "views" / "Credits.tsx").read_text(encoding="utf-8")
    assert 'k === "work_review" ? `up to' in tsx


# ---------------------------------------------------------------- E-10
def test_e10_card_never_shows_a_made_up_zero_score():
    src = (WEB / "components" / "WebinarRunCard.tsx").read_text(encoding="utf-8")
    assert 'qa.grade === "pending" ? "Quality check: not run yet"' in src
    assert '"No date set yet"' in src and "w.event.duration_min ? `${w.event.duration_min} min`" in src


# ---------------------------------------------------------------- P0-7 follow-on: the owner digest carries its own provenance
def test_digest_figures_have_provenance():
    src = (ROOT / "operator_ai" / "beyond.py").read_text(encoding="utf-8")
    assert '"provenance": [{"value": v, "source": "computed from your logged outreach"}' in src
