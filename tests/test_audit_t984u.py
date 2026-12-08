"""t984u audit fixes: legal wording without placeholders, dark 404, shared-IP sign-in lock, pricing button box."""
import re
from operator_ai import legal, public_edge, public_style, auth


def test_terms_and_dpa_read_cleanly_without_a_legal_entity():
    # no entity / address configured: no fragment like "details on request (contact ...)" in the middle of the agreement sentence
    sent = f"between you and {legal._party()}{legal._addr_clause()} for use of MBang AI."
    assert "details on request" not in sent and "address:" not in sent
    assert "the operator of MBang AI, Junior Martin and Ramsey Elkhatib" in sent
    assert "Junior Martin and Ramsey Elkhatib" in legal.OPERATED_BY


def test_404_page_matches_the_dark_site():
    h = public_edge._html_404("MBang AI")
    assert "#030303" in h and "#fbfaf7" not in h and "color-scheme" in h


def test_pricing_buttons_cannot_overflow_a_phone_screen():
    css = public_style.LEGAL_CSS
    assert re.search(r"a\.btn,a\.b\{[^}]*box-sizing:border-box;max-width:100%", css)


def test_known_device_ignores_the_shared_ip_bucket(monkeypatch):
    monkeypatch.setattr(auth, "device_known", lambda u, t: t == "known-device-token-0123456789")
    auth._FAILS.clear()
    for i in range(auth.FAIL_LIMIT_IP):
        auth.note_failure("203.0.113.50", f"other{i}")
    assert auth.throttled("203.0.113.50", "member-x") > 0                                   # a stranger on the shared address waits
    assert auth.throttled("203.0.113.50", "member-x", "known-device-token-0123456789") == 0  # the member's own known device does not
    auth._FAILS.clear()


def test_write_sequence_is_not_webinar_triage():
    from operator_ai import webinar_ops as w
    assert not w.wants_triage("write a 5 email follow-up sequence for people who booked a call but didnt show")
    assert w.wants_triage("triage my no-shows")
    assert w.wants_triage("draft follow-ups for my no-shows")


def test_what_is_autopilot_regex():
    from operator_ai import operator_brain as ob
    for t in ["what is autopilot", "What's Autopilot?", "explain autopilot", "what does autopilot do", "whats auto-pilot"]:
        assert ob._EXPLAIN.match(t), t
    for t in ["what is autopilot doing", "stop autopilot", "how do I stop my ads from fatiguing", "what is autopilot mode in a Tesla for my gym"]:
        assert not ob._EXPLAIN.match(t), t


def test_app_questions_are_not_web_lookups_and_plan_price_is_fixed():
    from operator_ai import agent_deep_research as adr, office_chat as oc, control_intent as ci
    assert not adr.needs_web("how much is the plan")
    assert not adr.needs_web("is autopilot on right now")
    assert oc.R_PLAN_PRICE.match("how much is the plan") and oc.R_PLAN_PRICE.match("What's the price of the membership?")
    assert not oc.R_PLAN_PRICE.match("how much is a good price for my coaching plan")
    assert ci.parse("is autopilot on right now") and ci.parse("is autopilot on right now")["op"] == "status"


def test_topup_chat_never_shows_the_internal_pound_prices():
    import types
    from operator_ai import office_chat as oc
    said = []
    turn = types.SimpleNamespace(step=lambda *a, **k: None, say=lambda t: said.append(t), emit=lambda *a, **k: None)
    oc.topup_turn(turn, {"username": "x"})
    assert "£" not in " ".join(said)


def test_challenge_day_count_is_read_from_a_write_ask():
    from operator_ai import challenge_build as cb
    assert cb.days_in("write me a 3 day challenge outline") == 3
    assert cb.days_in("write me a seven-day challenge") == 7
    assert cb.days_in("write me a challenge") is None


def test_refund_question_is_about_the_membership():
    from operator_ai import office_chat as oc
    for t in ["can i get a refund", "I want a refund", "what's the refund policy", "how do i get a refund?"]:
        assert oc.R_REFUND.match(t), t
    assert not oc.R_REFUND.match("write a refund policy for my clients")


def test_fallback_clean_all_totals_include_runs(monkeypatch):
    from operator_ai import outbound_filter as of, agent_schedules as asch
    monkeypatch.setattr(asch, "_contexts", lambda: iter([("db", None)]))
    monkeypatch.setattr(of, "clean_existing", lambda: {"deliverables": 1, "queue": 0, "refunded": 0, "runs": 2})
    import contextlib
    from operator_ai import db
    monkeypatch.setattr(db, "use", lambda c: contextlib.nullcontext())
    assert of.clean_all() == {"deliverables": 1, "queue": 0, "refunded": 0, "runs": 2}


def test_mark_test_requests():
    from operator_ai import buyer
    rows = buyer._mark_test_requests([{"name": "DELETE ME", "business": "x", "email": "a@b.c"}, {"name": "Sam Lee", "business": "Gym", "email": "s@g.co"}])
    assert [r["test"] for r in rows] == [True, False]


def test_public_error_page_is_dark():
    from operator_ai import public_site as ps
    import inspect
    src = inspect.getsource(ps)
    assert "color:#ebe6da;background:#030303" in src


def test_lesson_quote_rule():
    from operator_ai import agent
    for t in ["quote lesson 3 for me", "read me lesson 12", "show module 4", "can you quote lesson 3 please"]:
        assert agent._LESSON_QUOTE.match(t), t
    assert not agent._LESSON_QUOTE.match("what does the course say about hooks")
