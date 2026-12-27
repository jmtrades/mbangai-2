"""PR 61, section D: a cold DM or email is written with the model, and still comes back as a ready-made draft when the model can't answer."""
import re

import pytest
from operator_ai import agent, copy_desk, connections, fallback, llm, off_topic, outreach_template as T
from tests.test_chat_media_edits import chat, post  # noqa: F401

SCRIPT = "Write me a cold outreach DM script with an opener and two follow-ups for coaches who want to grow"
PRICED = "Write a cold DM for a UK dental implant clinic charging \u00a34,500 per implant"
EMAIL = "write me a cold email for gym owners"
MARKS = re.compile(r"\[\s*(?:rewrite|cut|slot|add proof|claim removed)\b|_From your programme", re.I)
FAILED = re.compile(r"couldn.t complete this answer", re.I)
DRAFT = ("**Opener**\nHi [first name], I help clinics that charge \u00a34,500 per implant fill quiet weeks. Is that something you're working on?\n\n"
         "**Follow-up 1 (day 3)**\nI wrote a short note on what I'd look at first. Want it?\n\n**Follow-up 2 (day 7)**\nIf now isn't the time, just say and I'll leave it there.")


@pytest.fixture
def voids(monkeypatch):
    n = []; real = fallback.void_charge
    monkeypatch.setattr(fallback, "void_charge", lambda: n.append(1) or real())
    return n


def _model(monkeypatch, reply):
    """A stand-in writer. reply None: the model is off. An exception: it is on and fails."""
    on = reply is not None
    if not on: monkeypatch.setattr(connections, "connection_state", lambda *a, **k: "not_configured")
    monkeypatch.setattr(llm, "available", lambda *a, **k: on); monkeypatch.setattr(llm, "_proxied", lambda *a, **k: False)
    if on: monkeypatch.setattr(llm, "real_available", lambda *a, **k: True)
    def fake(*a, **k):
        if isinstance(reply, Exception): raise reply
        return ({"text": reply, "answer": reply} if k.get("json_mode") else reply), {}
    monkeypatch.setattr(llm, "chat", fake)


@pytest.mark.parametrize("ask", [SCRIPT, PRICED, EMAIL])
def test_with_the_model_on_the_script_comes_back(chat, monkeypatch, voids, ask):  # noqa: F811
    _model(monkeypatch, DRAFT)
    _, m = post(chat, ask, [])
    assert "Opener" in m["text"] and len(re.findall(r"Follow-up \d", m["text"])) == 2
    assert "\u00a34,500 per implant" in m["text"] and not MARKS.search(m["text"]) and not FAILED.search(m["text"])
    assert not voids


@pytest.mark.parametrize("why", ["off", "failing"])
@pytest.mark.parametrize("ask", [SCRIPT, PRICED, EMAIL])
def test_without_the_model_the_ready_made_draft_comes_back_free(chat, monkeypatch, voids, ask, why):  # noqa: F811
    _model(monkeypatch, None if why == "off" else llm.LLMError("down"))
    _, m = post(chat, ask, [])
    t = m["text"]
    assert not FAILED.search(t) and not MARKS.search(t), t
    assert "**Opener**" in t and len(re.findall(r"\*\*Follow-up \d", t)) == 2
    assert "Nothing has been sent" in t and "cost no credits" in t and voids
    if ask == PRICED: assert "At \u00a34,500 per implant" in t and "UK dental implant clinics" in t
    if ask == EMAIL: assert "**Subject:**" in t and "gym owners" in t
    if ask == SCRIPT: assert "coaches who want to grow" in t
    assert not any(e.get("t") in ("card", "deliverable") for e in m["meta"]["events"])   # words only: nothing is queued


def test_a_reply_that_is_not_usable_is_not_charged(chat, monkeypatch, voids):  # noqa: F811
    _model(monkeypatch, "Subject: hello\nThis is an email, not a DM.")
    _, m = post(chat, PRICED, [])
    assert "This is an email" not in m["text"] and "**Opener**" in m["text"] and voids


def test_another_writing_ask_says_it_failed_and_is_free(chat, monkeypatch, voids):  # noqa: F811
    _model(monkeypatch, llm.LLMError("down"))
    _, m = post(chat, "Give me 5 hooks for my coaching ad", [])
    assert FAILED.search(m["text"]) and voids


@pytest.mark.parametrize("ask, has", [
    ("draft a cold email to roofers offering a free audit", "I'm offering roofers a free audit."),
    ("write a cold DM for a coach who wants to grow", "I help businesses like yours with"),
    ("Write a cold DM for coaches making $10k a month", "coaches making $10k a month"),
    ("write a cold DM for my website package", "with my website package"),
    ("write a cold DM for dentists. My offer is \u00a32,000", "It's \u00a32,000."),
    ("write a cold DM for dentists with a \u20ac99 starter call", "\u20ac99"),
    ("write a cold DM for a bakery", "I help bakeries with")])
def test_the_template_uses_the_words_and_figures_typed(monkeypatch, ask, has):
    monkeypatch.setattr(copy_desk, "facts", lambda *a: dict.fromkeys(("business", "offer", "buyer", "result", "link", "sender"), ""))
    out = T.write("cold email" if "email" in ask else "direct messages", ask, None)
    assert has in out, out


def test_the_template_counts_and_the_profile(monkeypatch):
    monkeypatch.setattr(copy_desk, "facts", lambda *a: {"business": "Peak Studio", "offer": "done-for-you websites", "buyer": "gym owners", "result": "", "link": "", "sender": "Sam"})
    three = T.write("direct messages", "write 3 cold DMs for estate agents", None)
    assert all(f"**Message {i}**" in three for i in (1, 2, 3)) and "Follow-up" not in three
    mail = T.write("cold email", "write me a cold email with 4 follow-ups", None)
    assert "I help gym owners with done-for-you websites." in mail and mail.count("**Follow-up") == 4 and "\n\nSam" in mail
    assert not T.fits("direct messages", "write a DM sequence for people who downloaded my guide")


# ------------------------------------------------------------------ translate
@pytest.mark.parametrize("member", [False, True])
def test_translate_with_no_draft_is_never_off_topic(chat, monkeypatch, member):  # noqa: F811
    _model(monkeypatch, None)
    if member: monkeypatch.setattr(agent, "client", lambda: True)
    monkeypatch.setattr(off_topic, "reply", lambda *a, **k: pytest.fail("off-topic refusal"))
    _, m = post(chat, "translate to Spanish", [])
    assert "don't have a draft in this chat" in m["text"] and "translate this to Spanish:" in m["text"]


def test_translate_after_a_draft_with_the_model_off_says_try_again(chat, monkeypatch, voids):  # noqa: F811
    _model(monkeypatch, None)
    tid, _ = post(chat, EMAIL, [])
    voids.clear()
    _, m = post(chat, "translate to Spanish", [], tid)
    assert "couldn't translate your last draft into Spanish" in m["text"] and "nothing was charged" in m["text"] and voids


def test_translate_pasted_words(chat, monkeypatch):  # noqa: F811
    _model(monkeypatch, "Hola, ayudo a los gimnasios a llenar sus clases.")
    _, m = post(chat, "translate this to Spanish: Hi, I help gyms fill their classes.", [])
    assert "Here it is in Spanish." in m["text"] and "Hola, ayudo a los gimnasios" in m["text"]


def test_a_failure_line_is_never_the_draft(monkeypatch):
    rows = [{"role": "assistant", "text": "I couldn\u2019t complete this answer. Please retry the same request. I haven\u2019t started any other task."}]
    monkeypatch.setattr(agent, "_prior_turns", lambda *a: rows)
    assert copy_desk._last_draft(type("T", (), {"tid": 1})(), {"username": "x"}) == ("", None)
