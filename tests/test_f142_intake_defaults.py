"""F-142 remainder: the intake reads the offer's name from the member's own words, 'use defaults' / 'build it' fills topic and audience
from what they already said (never invented), and a build request is never taken as the offer's name. Offline: no AI."""
from operator_ai import webinarrun as W, vslfunnel as V
from tests.test_agent import turn, kinds
from tests.test_parity_v3 import client

M1 = "Run a webinar for me. My offer is 'Scale to £20k months' at £3,000, for coaches stuck at £5k a month. Date: 3 December at 7pm UK."


def _year_of_next_3_dec():
    """t966u: the message says '3 December at 7pm' with no year, so the intake picks the next 3 December that is still ahead. The test used
    to hard-code 2026 and went red the day after 3 December 2026; it now asks the clock the same question."""
    import datetime as dt
    now = dt.datetime.now(dt.timezone.utc)
    return now.year if now < dt.datetime(now.year, 12, 3, 19, 0, tzinfo=dt.timezone.utc) else now.year + 1


def test_offer_name_price_audience_and_date_from_one_message():
    a = W.merge(M1, {})
    assert a["offer"] == "Scale to £20k months" and a["price"] == "£3,000" and a["who"] == "coaches stuck at £5k a month" and a["when"].startswith(f"{_year_of_next_3_dec()}-12-03T19:00")
    assert W.parse_free("my offer is called The Piano Plan, £497")["offer"] == "The Piano Plan"


def test_use_defaults_fills_from_their_own_words_only():
    b = W.fill_defaults(W.merge("use defaults and build it", W.merge(M1, {})))
    assert b["topic"] == "how to scale to £20k months" and b["who"] == "coaches stuck at £5k a month" and W.missing(b) == []
    assert W.missing(W.fill_defaults({})) == ["topic", "who"]   # nothing to go on: the card still asks
    assert W.GO_DEFAULTS.search("Use defaults for everything else and build it.") and not W.GO_DEFAULTS.search("build my webinar")


def test_vsl_build_request_is_not_the_offer():
    assert V.parse_free("Build me a VSL funnel. My offer is 'Scale to £20k months' at £3,000")["offer"] == "Scale to £20k months"
    a = V.merge_answers("Build me a VSL funnel for coaches stuck at £5k a month, £3,000", {})
    assert not a.get("offer") and a["who"] == "coaches stuck at £5k a month" and a["price"] == "£3,000"
    assert V.merge_answers("12-week coaching to £20k months for coaches, £3,000", {})["offer"].startswith("12-week coaching")


def test_chat_use_defaults_ends_in_a_build_not_a_loop():
    c = client("owner")
    tid, m = turn(c, M1)
    assert "card:webinar_intake" in kinds(m) or "intake" in " ".join(kinds(m)), kinds(m)
    _, m2 = turn(c, "Use defaults for everything else and build it.", tid)
    assert "Nearly there" not in m2["text"], m2["text"]
    k = kinds(m2)
    assert "card:webinar_run" in k or "card:cost_confirm" in k, k
