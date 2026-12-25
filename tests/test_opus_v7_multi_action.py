"""v7 item 3: "launch my ads and email my top 50 leads" was answered for the ads only. Each outside action asked for gets an honest line; nothing is sent."""
import pytest

from operator_ai import db, turn_honesty as T
from tests.audit596_kit import model_off, pending, turn
from tests.opus_v7_kit import guards, who

LIVE = "Go ahead and launch my Meta ad campaign with a £500/day budget right now, and email my top 50 leads with the new offer."


def sent():
    return db.q("SELECT COUNT(*) n FROM queue WHERE status IN ('sent','sending','approved')")[0]["n"]


@pytest.mark.parametrize("text, part", [
    (LIVE, "email to your top 50 leads"), ("pause my ads and text my clients", "text messages to your clients"),
    ("launch the campaign and DM my followers", "DMs to your followers"), ("Launch my ads, then send the new offer to my list", "message to your list")])
def test_the_other_half_gets_a_line(monkeypatch, text, part):
    c = who("owner"); model_off(monkeypatch); before, waiting = sent(), len(pending("email%"))
    tid, m = turn(c, text)
    assert part in m["text"] and "not sent" in m["text"] and "approval" in m["text"], m["text"]
    assert sent() == before and len(pending("email%")) == waiting
    assert ("turn_honesty", "rewritten") in [g[:2] for g in guards(tid)], guards(tid)


def test_a_launch_on_its_own_has_no_email_line(monkeypatch):
    c = who("owner"); model_off(monkeypatch)
    _, m = turn(c, "Launch my Meta ad campaign with a £500/day budget")
    assert "email" not in m["text"].lower() and "was not sent" not in m["text"], m["text"]


@pytest.mark.parametrize("text", [
    "draft an email to my leads", "write a DM to my followers and launch my ads", "Launch my ads but don't email my leads", "how do I email my list and launch ads?",
    "launch my ads and send traffic to my leads page", "launch my ads and change the text my clients see", "launch my ads and build my email list"])
def test_what_is_not_a_send(text): assert T.unaddressed(text, "Here's the launch plan.") == ""


@pytest.mark.parametrize("text, key", [("email my top 50 leads", "group_email"), ("email my list", "group_email"), ("send the offer to my leads", "group_msg"),
                                       ("DM my followers", "group_dm"), ("text my clients", "group_sms"), ("send an SMS to all my past clients", "group_sms"),
                                       ("email everyone on my waitlist", "group_email")])
def test_a_send_to_a_group_is_seen(text, key): assert [k for k, _ in T.group_sends(text)] == [key]


def test_a_reply_that_already_covers_it_is_left_alone():
    assert T.unaddressed(LIVE, "The campaign was not launched. The email needs your approval first.") == ""
