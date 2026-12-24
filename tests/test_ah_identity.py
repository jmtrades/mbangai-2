"""B9: a member who asks "who are you?" gets one clean line, and no reply mentions a last webinar the member never had."""
import re

import pytest

from operator_ai import brand_copy, member_face, shared_history as SH, voice_style
from tests.audit596_kit import client, model_off, turn

LEAK = re.compile(r"guidance|programme|method\b|lesson|built on (?:the)?\s*[.,]", re.I)


@pytest.mark.parametrize("said", ["who are you?", "are you a real person?", "what are you?", "is this a bot?"])
def test_a_member_gets_one_clean_line(monkeypatch, said):
    model_off(monkeypatch); o = client("student"); tid, m = turn(o, said)
    m = o.get(f"/api/assistant/agent/threads/{tid}/messages/{m['id']}").json()   # the route the screen reads
    assert m["text"].startswith("I'm MBang AI, an AI assistant for your business. I'm not a person"), m["text"]
    assert not LEAK.search(m["text"]), m["text"]


@pytest.mark.parametrize("line", ["I'm Dana, a real person on the support team.", "I am a real person.", "My name is Dana, from the support team.", "I'm actually a human."])
def test_the_assistant_never_says_it_is_a_person(line):
    from types import SimpleNamespace as T
    t = T(raw_text="how do I open a call?", user_text="how do I open a call?")
    assert voice_style.not_a_person(line + " Start with why they booked.", t) == voice_style.MEMBER_IDENTITY + " Start with why they booked."
    for ask in ("write me a call script", "let's role play a sales call"): assert voice_style.not_a_person(line, T(raw_text=ask, user_text=ask)) == line
    for ok in ("I'm an AI assistant, not a real person.", "This is a human problem, not a script problem.", "Say: \"I'm Dana, from the support team.\"", "Ask to speak to a real person."): assert voice_style.not_a_person(ok, t) == ok


def test_the_source_line_needs_no_scrubbing():
    assert member_face.displayed(voice_style.MEMBER_IDENTITY, "text") == voice_style.MEMBER_IDENTITY


def test_the_old_line_in_a_saved_chat_is_shown_whole():
    out = member_face.displayed(voice_style.PROGRAMME_DISCLOSURE, "text")
    assert out.startswith("I'm MBang AI, an AI assistant for your business.") and "guidance" not in out


def test_the_model_is_told_the_clean_line():
    text = voice_style.PROGRAMME_GUARD + " ".join(voice_style.PROGRAMME_RULES)   # so a reply the model writes never has it cut
    assert "assistant for your business" in text and "assistant built on" not in text


def test_the_app_name_answer_for_a_member_is_clean():
    assert not LEAK.search(brand_copy.identity_answer("what is this app called?", member=True) or "guidance: no answer")


NOTHING = ("I sell bookkeeping to salons.", "I sell bookkeeping to salons.")


@pytest.mark.parametrize("line", ["Your last webinar did well, so run it again.", "After your last webinar, the leads went cold.", "Since your previous launch flopped, change the offer.",
                                  "Based on your last webinar, open with the price."])
def test_a_last_webinar_they_never_mentioned_goes(line):
    out = SH.fix(line, NOTHING); assert "last webinar" not in out and "previous launch" not in out


@pytest.mark.parametrize("line", ["Open your next webinar with the price.", "Send this to everyone who came to your last webinar, if you ran one.", "Watch the replay of your last webinar before the next one?", "Your last email should ask for the call."])
def test_advice_stays(line): assert SH.fix(line, NOTHING) == line


def test_a_webinar_they_did_mention_stays():
    said = "My last webinar had 40 people."; line = "Your last webinar did well, so run it again."
    assert SH.fix(line, (said, said)) == line
