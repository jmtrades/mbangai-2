"""8 Dec 2026 (test hygiene 6a): a chat send with one very long unbroken string took 90 s.

chat_quote.is_plain_read and chat_quote.asks_browse blank out email addresses first. EMAIL_ADDR.sub is quadratic on a long run with no
"@": 120,000 characters took about 45 s a call, and POST /api/mbang/agent/threads asks four times. That is what pushed
tests/test_addendum_g_reviews_credits.py (wrong-shaped JSON to every member route, one case with 120,000-character strings) over the
gate's 300 s a file, on b03ed11a too. chat_quote.no_emails gives the same text in one pass.
CONTROLLED: pure functions, no network, no AI."""
import random
import time

import pytest

from operator_ai import chat_quote as Q


def test_no_emails_is_exactly_the_old_substitution():
    cases = ["email test-lead@example.com please", "a.b+c@x-y.co.uk and z@q.io!", "no at here", "x@y", "..a@b.c..", "foo@@bar@baz.com",
             "@handle and me@site.org", "x" * 500 + "@a.b " + "y" * 50, "one.two@three.four.five, six@seven.eight",
             "bx +1-@.a_\n+a@1-x.-b.1x.@a.b.@ax", "", None]      # the last real one: two addresses with nothing between them
    rnd = random.Random(8122026)
    cases += ["".join(rnd.choice("ab.x+-_@ \n@1") for _ in range(rnd.randint(0, 40))) for _ in range(20000)]
    for c in cases:
        assert Q.no_emails(c) == Q.EMAIL_ADDR.sub(" ", c or ""), repr(c)


LONG = {"unbroken": "x" * 120000, "one_address": "x" * 60000 + " me@site.example " + "y" * 60000, "words": "word " * 24000, "many_ats": "a@" * 60000,
        "dots_then_at": ".-+" * 40000 + "@"}


@pytest.mark.parametrize("name", list(LONG))
def test_a_very_long_message_is_checked_in_well_under_a_second(name):
    text = LONG[name]
    s = time.perf_counter()
    Q.is_plain_read(text); Q.asks_browse(text); Q.no_emails(text)
    took = time.perf_counter() - s
    assert took < 2.0, f"{took:.2f}s for {len(text):,} characters (it was about 90 s)"      # measured: about 0.02 s


def test_the_answers_did_not_change():
    assert Q.asks_browse("check my site example.com") and Q.asks_browse("look at https://example.com/pricing")
    assert not Q.asks_browse("email test-lead@example.com")                    # v4 N-5: an address is not a site to open
    assert Q.is_plain_read("summarise https://example.com/blog/post for me")
    assert Q.is_plain_read("summarise https://example.com/blog/post and email it to me@site.com")       # the address is not a second site
    assert not Q.is_plain_read("summarise https://example.com/blog/post and compare it with rival.com")
    assert not Q.is_plain_read("review the design of https://example.com")
