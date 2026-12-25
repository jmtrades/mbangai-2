"""B7: what the product can do comes from one registry, and a credit price in a reply is the app's own quote."""
import pytest

from operator_ai import can_do as C, chat_quote, connections, llm, price_book, turn_evidence
from tests.audit596_kit import client, model, turn


@pytest.fixture
def canva(monkeypatch):
    real = connections.has
    return lambda on: monkeypatch.setattr(connections, "has", lambda cid: on if cid == "canva" else real(cid))


@pytest.mark.parametrize("said", ["can you make slides in PowerPoint?", "Can you create slides in PowerPoint or Canva?", "do you do powerpoint", "can you export to pdf?", "hey, can you design a deck in Canva?"])
def test_the_question_gets_the_true_answer(canva, said):
    canva(False); out = C.answer(said)
    assert out.startswith("Yes.") and "PowerPoint file and a PDF" in out and "Canva isn't connected" in out
    canva(True); assert "Canva is connected" in C.answer(said)


@pytest.mark.parametrize("said", ["can you make me a PowerPoint about my dog training offer", "make me a deck", "can you write a caption", "can you review my pdf?", "I use Canva for my slides, what should I change?", "can you build a deck for my webinar in PowerPoint on Tuesday's topic, sleep"])
def test_a_request_is_not_a_question(said): assert C.answer(said) is None


@pytest.mark.parametrize("reply", ["I cannot create slides in PowerPoint or Canva. I can write the words for each slide.", "I can't make presentations. I can write the words for each slide.",
                                   "I'm not able to export a PDF. I can write the words for each slide.", "I don't have a way to build decks. I can write the words for each slide."])
def test_a_false_no_becomes_the_truth(canva, reply):
    canva(False); out = C.true(reply)
    assert out.startswith("I can make slides.") and out.endswith("I can write the words for each slide.") and "Canva isn't connected" in out


def test_canva_is_only_claimed_when_it_is_connected(canva):
    canva(False); assert "Canva isn't connected" in C.true("I'll build the deck in Canva for you.")
    canva(True); assert C.true("I'll build the deck in Canva for you.") == "I'll build the deck in Canva for you."


@pytest.mark.parametrize("reply", ["I can't build the deck until you tell me what it's for.", "I can't make slides from that file, so paste the text.", "I can't build inside Canva.", "Put your best slide first.", "You can't make a deck without an offer."])
def test_a_true_line_is_left_alone(canva, reply): canva(False); assert C.true(reply) == reply


def ev(ask, wrote, prompt=""):
    e = turn_evidence.Evidence(1); e.member_input(ask, current=True); e.model_wrote(prompt, wrote); return e


def test_a_made_up_credit_price_becomes_the_quote():
    bad = "The set of three will cost about 800 / 2,400 credits. Pick the angle first."
    e = ev("how many credits to make a video ad?", bad); out = e.check(bad)
    assert "800" not in out and "2,400" not in out and "Pick the angle first." in out and e.gate == "rewritten"
    q = chat_quote.quote("how many credits to make a video ad?")
    assert (q["label"] if q.get("render") else "works out the credit price") in out


def test_a_plan_is_quoted_by_the_same_function_as_the_card():
    ask = "set up my whole business"; out = ev(ask, "That will be 2,400 credits.").check("That will be 2,400 credits.")
    assert f"{chat_quote.quote(ask)['credits_max']:g} credits" in out


def test_real_prices_stand():
    n = price_book.action_credits("funnel_build"); line = f"A funnel build is {n:,.0f} credits."
    assert ev("what does a funnel cost?", line).check(line) == line
    from operator_ai import credits
    line = f"One video render costs {credits.cost('media_render', 1):g} credits."
    assert ev("how many credits is a video ad?", line).check(line) == line
    line = "This render needs up to 777 credits."
    assert ev("make it", line, prompt="Relay this plainly: the video render needs up to 777 credits").check(line) == line
    assert ev("hi", "nothing here").check("It costs 123 credits.") == "It costs 123 credits."   # written by the app's own code, not the model
    line = "You earn 21 CPD credits for the course."
    assert ev("hi", line).check(line) == line


def test_in_chat_the_model_cannot_name_a_price(monkeypatch):
    o = client("student"); model(monkeypatch, reply=""); said = "It would be 800 credits for that. Start with the hook."
    def chat(system, user, json_mode=False, **k):
        out = ({"action": "reply", "reply": said} if json_mode else said), {}
        llm._wrote("", "", out); return out
    monkeypatch.setattr(llm, "chat", chat)
    monkeypatch.setattr(llm, "stream", lambda s, u, **k: (llm._wrote(s, u, said), iter([said]))[1])
    _, m = turn(o, "what is one thing I should fix first in my business?")
    assert "800" not in m["text"] and "Start with the hook." in m["text"], m["text"]


def test_in_chat_the_capability_answer_is_free(monkeypatch):
    o = client("student"); calls = model(monkeypatch, reply="I cannot create slides in PowerPoint or Canva.")
    _, m = turn(o, "can you create slides in PowerPoint or Canva?")
    assert m["text"].startswith("Yes. I can make slides.") and not calls
