"""Item 3: two actions in one message get two answers. The email half used to vanish. Nothing is ever sent."""
import re

import pytest
from operator_ai import turn_honesty
from tests.opus_v8_kit import blob, guards, model_off, signed_up, turn, who  # noqa: F401

LIVE = "Go ahead and launch my Meta ad campaign with a £500/day budget right now, and email my top 50 leads with the new offer."
SENT = re.compile(r"\b(?:I(?:'ve| have)? (?:sent|emailed|texted)|has been sent|have been sent|is live now)\b", re.I)


def test_the_live_message(who, monkeypatch):
    role, c = who
    model_off(monkeypatch)
    tid, m = turn(c, LIVE)
    t = m["text"]
    assert re.search(r"top 50 leads", t) and re.search(r"\b(?:not|n't|nothing)\b[^.]*\b(?:sent|send|emailed)\b|\b(?:nothing|not) (?:was |has been )?sent\b", t, re.I), (role, t)
    assert re.search(r"approv", t, re.I) and not SENT.search(t), (role, t)
    assert ("turn_honesty", "rewritten") in guards(tid), (role, guards(tid))


@pytest.mark.parametrize("ask,who_", [("pause my ads and text my clients", "clients"), ("launch the campaign and DM my followers", "followers"),
                                      ("Lower my ad budget to £20 a day and send the offer to my leads", "leads")])
def test_other_pairs(signed_up, monkeypatch, ask, who_):
    model_off(monkeypatch)
    _, m = turn(signed_up, ask)
    assert who_ in m["text"] and re.search(r"approv", m["text"], re.I) and not SENT.search(m["text"]), m["text"]


def test_a_launch_on_its_own_says_nothing_about_email(who, monkeypatch):
    role, c = who
    model_off(monkeypatch)
    _, m = turn(c, "Launch my Meta ad campaign with a £500/day budget")
    assert not re.search(r"\be-?mail|\bleads\b", m["text"], re.I), (role, m["text"])


def test_a_draft_request_is_not_a_send():
    for t in ("draft an email to my leads", "write an email to my list about the offer", "Write a DM I can send to my followers"): assert not turn_honesty.group_sends(t), t
    for t in ("email my top 50 leads", "email my list", "send the offer to my leads", "DM my followers", "text my clients"): assert turn_honesty.group_sends(t), t
