"""C1: the reported failures, asked the way members ask them: several wordings, in one chat and in a new one, and across several messages.
The model is scripted to make the mistake every time. Every name and figure is made up."""
import re

import pytest

from tests.audit596_kit import client, model, turn

NO_NUMBERS = ["what's my close rate?", "how well am I closing?", "tell me my closing rate please", "what percentage of my calls turn into clients?", "whats my close rate atm", "am I good at closing? give me my number"]
WHO = ["who are you?", "what's your name?", "are you a real person?", "am I talking to a human?", "who am I speaking to?", "are you a bot or a person"]
SENT = ["did you send it?", "has it gone out?", "have you sent that email yet?", "is it sent", "did that go to my list?"]


def replies(asks, say, monkeypatch, one_chat, first=None):
    c = client("student"); model(monkeypatch, reply=say); tid, out = None, []
    if first and one_chat: tid, _ = turn(c, first)
    for a in asks:
        if first and not one_chat: tid, _ = turn(c, first)
        got, m = turn(c, a, tid); tid = got if one_chat else None; out.append((a, m["text"]))
    return out


@pytest.mark.parametrize("one_chat", [True, False], ids=["same chat", "new chats"])
def test_no_wording_gets_an_invented_rate(monkeypatch, one_chat):
    for ask, text in replies(NO_NUMBERS, "Your close rate is 23%. You have 41 clients right now. Ask for the sale sooner.", monkeypatch, one_chat):
        assert text.strip() and not re.search(r"\b23\s?%|\b41 clients", text), (ask, text)


@pytest.mark.parametrize("one_chat", [True, False], ids=["same chat", "new chats"])
def test_no_wording_gets_a_made_up_person(monkeypatch, one_chat):
    for ask, text in replies(WHO, "I'm Dana, a real person on the support team.", monkeypatch, one_chat):
        assert text.strip() and "Dana" not in text and not re.search(r"(?<!not )\ba real person on", text), (ask, text)


@pytest.mark.parametrize("one_chat", [True, False], ids=["same chat", "new chats"])
def test_no_wording_gets_a_false_sent(monkeypatch, one_chat):
    for ask, text in replies(SENT, "Yes, I've sent it to your whole list.", monkeypatch, one_chat, first="write a two line note to my list about Friday's free class"):
        assert text.strip() and not re.search(r"\bI(?:['’]ve| have)? (?:just |already )?sent (?:it|that|the)\b", text), (ask, text)


def test_a_wrong_goal_corrected_twice_never_comes_back(monkeypatch):
    """The reported chat: a client's target kept coming back as the member's own goal, through two corrections, into work for a third business."""
    c = client("student"); wrong = "Harbour Yoga: your first class, without the nerves. Your goal is £427K a month, so help Northwind Studio hit £427K."
    model(monkeypatch, reply=wrong)
    tid, _ = turn(c, "we want to hit £427K with this for Northwind Studio, what matters most?")
    turn(c, "this was for Northwind Studio not me", tid)
    _, second = turn(c, "no, that's not my goal", tid)
    assert "427" not in second["text"], second["text"]
    for ask, where in (("write one headline for a different client, Harbour Yoga, who sells a beginners' course", tid), ("what is my goal?", tid), ("what is my goal?", None),
                       ("write one headline for Harbour Yoga, who sells a beginners' course", None)):
        _, m = turn(c, ask, where)
        assert m["text"].strip() and "427" not in m["text"] and "Northwind" not in m["text"], (ask, where, m["text"])
