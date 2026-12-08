"""Live 300-question sample on b03ed11a (8 Dec 2026): 274/300. The failures that were routing or fixed-answer misses, pinned here.
CONTROLLED: model off, no network."""
import os, re, tempfile
import pytest
os.environ.setdefault("OPERATOR_DATA_DIR", tempfile.mkdtemp())
from operator_ai import agent as A, llm, connectors_q as CQ, control_intent as CI, job_noun as J, meaning_guard as G, office_chat as O
from operator_ai import operator_brain as B, parity_pack as P, state_answers as S, vslfunnel as V, webinar_ops as W

U = {"username": "live300", "role": "member"}


@pytest.fixture(autouse=True)
def _model_off(monkeypatch):
    monkeypatch.setattr(llm, "available", lambda: False)


def _plan(q):
    p, how = A.plan(q, None, U)
    return p, [c.get("tool") for c in (p.get("calls") or [])]


@pytest.mark.parametrize("q,plain", [("yo hw much is the plan thanks", "how much is the plan"), ("pls hw many credits do i have asap", "how many credits do i have"),
                                      ("ok is autopilot on right now for me", "is autopilot on right now"), ("wat can you do mate", "what can you do"),
                                      ("so what can you do cheers", "what can you do"), ("ok wat is autopilot for me", "what is autopilot")])
def test_plain_ask_drops_the_lead_in_the_typos_and_the_sign_off(q, plain):
    assert A.plain_ask(q) == plain


def test_plain_ask_leaves_pasted_and_long_text_alone():
    two = "review this ad pls\nStop scrolling. Thanks for watching mate"
    assert A.plain_ask(two).endswith("Thanks for watching mate")
    assert A.plain_ask("thanks mate") == "thanks mate"   # never emptied


def test_state_questions_reach_the_fixed_free_answers():
    assert O.R_PLAN_PRICE.match(A.plain_ask("yo hw much is the plan thanks"))
    assert O.R_CREDITS.search(A.plain_ask("hiya hw many credits do i have thanks"))
    assert B._EXPLAIN.match(A.plain_ask("ok wat is autopilot for me"))
    assert (CI.parse(A.plain_ask("ok is autopilot on right now for me")) or {}).get("op") == "status"
    for q in ("so what can you do cheers", "wat can you do mate"):
        p, tools = _plan(q)
        assert p["action"] == "reply" and "Build the pieces" in p["reply"] and not tools, (q, p)


def test_casual_wording_never_runs_a_control_command():
    """Only the free status READ takes the casual wording; pause / stop / resume still need the plain command."""
    assert (CI.parse(A.plain_ask("ok is autopilot on right now for me")) or {}).get("op") == "status"
    src = open(os.path.join(os.path.dirname(A.__file__), "agent.py"), encoding="utf-8").read()
    assert '(_ci.parse(plain_ask(text)) or {}).get("op") == "status"' in src


def test_is_my_app_connected_is_answered_from_connections():
    for q in ("pls is my tripe connected pls", "is my stripe connected", "is my calendar connected yet?"):
        p, tools = _plan(q)
        assert p["action"] == "reply" and not tools and re.search(r"connect", p["reply"], re.I), (q, p)
    assert not CQ.asks("how do i get connected with more prospects")


def test_world_clock_is_read_not_guessed():
    out = S.now_answer(A.plain_ask("hiya what time is it in new york mate"))
    assert out and re.search(r"\d{1,2}:\d{2} [AP]M in New York", out) and ("EST" in out or "EDT" in out)
    assert "won't guess" in S.now_answer("what time is it in atlantis")
    assert S.now_answer("what time is it in the UK for my webinar") is None
    assert S.now_answer("what time should i post") is None
    p, tools = _plan("hiya what time is it in new york mate")
    assert p["action"] == "reply" and not tools


def test_dressed_no_show_text_is_copy_not_webinar_triage():
    for q in ("hiya write a follow up text for no shows!!", "bro write a follow up text for no shows pls", "write a follow up text for no shows"):
        assert not W.wants_triage(q), q
    assert W.wants_triage("triage my no-shows") and W.wants_triage("draft a text for my webinar no shows")


def test_subject_lines_are_not_a_whole_email_sequence():
    for q in ("write 3 email subject lines for my launch", "right, write 3 email subject lines for my launch"):
        assert not J.is_written_sequence(q)
        p, tools = _plan(q)
        assert tools == ["build"], (q, p)
    assert J.is_written_sequence("write a 5 email nurture sequence")


def test_two_piece_asks_build_both_pieces():
    assert J.multi_piece("make an email sequence and a dm script") and J.multi_piece("write a vsl script and the follow up emails")
    assert not J.multi_piece("write a 5 email nurture sequence") and not J.multi_piece("write 3 emails for my launch and send them")
    for q in ("make an email sequence and a dm script pls", "right, make an email sequence and a dm script asap", "make an email sequence and a dm script for me"):
        p, tools = _plan(q)
        assert tools == ["build", "build"] and len({c["skill"] for c in p["calls"]}) == 2, (q, p)
    p, tools = _plan("quick one, write a vsl script and the follow up emails for me")
    assert "write_sequence" not in tools and "email_sequence" not in tools and tools, p


def test_a_question_about_vsls_never_opens_the_build_card():
    for q in ("need help: wat makes a good vsl!!", "need help: what makes a good vsl", "what makes a good vsl"):
        assert not V.wants_funnel(q), q
    assert V.wants_funnel("build my vsl funnel") and V.wants_funnel("i need a vsl funnel")


def test_a_bare_review_ask_is_not_read_as_pasted_details():
    assert A.given_details("need help: is my landing page copy any good today") == ""
    assert A.given_details("review my page: headline 'Get fit fast', a 12-field form and a button that says 'Submit'")


def test_what_feels_stuck_is_a_profile_fact_not_a_rule():
    stuck = "What feels stuck: People register for the webinar but don't show up"
    assert not G.is_constraint(stuck)
    out, hits = G.honour("1. Text the people who don't show up within five minutes.", [stuck])
    assert not hits and G.HONOUR_LEAD not in out
    assert G.is_constraint("I don't do cold calls") and G.is_constraint("never text leads")


def test_call_summary_has_no_keyword_list_or_speaker_names_as_themes():
    call = ("Rep: Hey Mike, thanks for jumping on. How's the barbershop going?\nMike: Busy but honestly leads have dried up.\nRep: What's the goal here?\n"
            "Mike: Double revenue ideally, we're stuck around 20k a month.\nRep: What have you tried so far?\nMike: Facebook ads, an agency, nothing stuck.\n"
            "Rep: No worries, I'll send you some info.\nMike: Sounds good Mike here will wait.")
    r = P.digest(call, "call")
    assert "mike" not in [t.lower() for t in r["themes"]] and "rep" not in [t.lower() for t in r["themes"]]
    assert "**Themes:**" not in P.digest_markdown(r)
    assert "**Themes:**" in P.digest_markdown({**r, "kind": "group"}) or not r["themes"]
