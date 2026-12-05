"""t937u: a plain page read costs up to 25 credits for the whole message (page visit included); web research is capped at 120;
a design review / screenshot keeps its own quote; the charge never goes above the quote."""
import pytest
from operator_ai import chat_quote, credits, usage, price_book

READ = "Summarise this page for me: https://en.wikipedia.org/wiki/Sales_funnel"


def test_caps():
    assert usage.page_read_cap() == 25.0 and usage.web_cap() == 120.0 and usage.chat_cap() == 30.0
    a = price_book.DEFAULT_BOOK["actions"]
    assert a["ad_review"]["credits"] == 100 and a["funnel_review"]["credits"] == 150 and a["funnel_build"]["credits"] == 1100


def test_plain_read_quote_is_25(monkeypatch):
    q = chat_quote.quote(READ)
    assert q["credits_max"] == 25 and q.get("plain_read") and "25" in q["label"] and q["asks_first"] is False, q


@pytest.mark.parametrize("t", ["Review my landing page https://example.com/x", "Take a screenshot of https://example.com", "What does https://example.com look like on mobile?",
                               "Audit this funnel https://example.com/f", "Summarise https://www.instagram.com/foo/", "Compare https://a.com and https://b.com"])
def test_other_asks_do_not_get_the_flat_read_price(t):
    assert not chat_quote.is_plain_read(t) and not chat_quote.quote(t).get("plain_read")


def test_flat_visit_is_not_metered_by_the_minute_and_is_limited(monkeypatch):
    box = {}
    tok = usage._ONE.set(box)
    try:
        assert usage.plain_read_take() is False          # not quoted as a plain read: metered as before
        usage.mark_plain_read()
        assert [usage.plain_read_take() for _ in range(4)] == [True, True, True, False]
    finally: usage._ONE.reset(tok)


def test_credits_payload_names_the_read_price():
    assert credits._rules("membership").get("read_max") == 25.0
