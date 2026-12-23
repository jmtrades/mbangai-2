"""Opus master fix v5, P0-5: a few pasted lines of a call are coached; full transcripts keep consent and the scorecard. Offline."""
import json

import pytest
from operator_ai import agent, call_excerpt as cx, call_review, db, llm
from tests.test_chat_media_edits import chat, post  # noqa: F401

LABELLED = ("Critique this sales call:\nRep: So the programme is $5,000, are you ready to go ahead?\nProspect: I need to think about it.\n"
            "Rep: No worries, take your time.\nProspect: Ok, thanks.")
UNLABELLED = "Review this call:\nHow long has your calendar been empty?\nAbout three months, it's hurting us.\nOk, I'll send you some info and you can let me know."
FIFTY = ("Give me feedback on my sales call: So what made you book today? Well, leads have dried up and I'm worried about payroll. Right, our package is $3,000 a month and it covers ads and "
         "follow up. That sounds like a lot of money, I'd have to ask my wife. Sure, call me when you've spoken.")
INLINE = "What did I do wrong on this sales call? Me: 'It's 2k'. Them: 'That's too expensive'. Me: 'Ok I can do 1k'."
CLEAN = "\n".join(["Closer: What made you book the call today?", "Prospect: Our leads have dried up and I am worried about the next quarter.",
                   "Closer: How long has that been going on for you?", "Prospect: About three months now, and payroll is getting tight.",
                   "Closer: What have you tried so far to fix it?", "Prospect: We ran some ads ourselves but nobody showed up to the calls.",
                   "Closer: If we fixed the show rate, what would that be worth to you each month?", "Prospect: Probably ten thousand a month at least.",
                   "Closer: The programme is three thousand, shall we get you started today?", "Prospect: I need to think about it and talk to my partner first."])


@pytest.fixture(autouse=True)
def offline(monkeypatch):
    monkeypatch.setattr(llm, "available", lambda *a, **k: False); monkeypatch.setattr(llm, "_proxied", lambda *a, **k: False)


def _stored():
    try: return db.q("SELECT COUNT(*) n FROM calls", (), one=True)["n"]
    except Exception: return 0


@pytest.mark.parametrize("msg", [LABELLED, UNLABELLED, FIFTY, INLINE])
def test_an_excerpt_gets_a_critique_and_no_error(chat, monkeypatch, msg):
    monkeypatch.setattr(call_review, "review", lambda *a, **k: pytest.fail("an excerpt is never scored"))
    r = post(chat, msg, [])[1]; text = r["text"]
    for want in ("**What went well**", "**What to change, line by line**", "**Say instead:**", "**Practise this**", "Paste the full transcript (80+ words"): assert want in text, want
    steps = [e for e in r["meta"]["events"] if e.get("t") == "step"]
    assert steps and not any(e.get("status") == "error" or "didn't finish" in str(e.get("label")) for e in steps)
    assert not any(e.get("kind") == "call" for e in r["meta"]["events"]) and "/10" not in text


@pytest.mark.parametrize("msg", [LABELLED, UNLABELLED, FIFTY, INLINE])
def test_every_quote_is_really_in_the_paste(msg):
    ex = cx.body(msg); d = cx._plain(ex)
    assert ex and d["lines"]
    for x in d["lines"]: assert cx._norm(x["said"]) in cx._norm(ex)


@pytest.mark.parametrize("msg", ["review my sales call", "Review my sales call. I think I talked too much and they said they need to think about it",
                                 "Yes, everyone agreed on the recording", "review my landing page: Book a call", "Critique this call https://fathom.video/share/abc"])
def test_no_pasted_lines_is_not_an_excerpt(msg):
    assert cx.body(msg) == ""


def test_a_made_up_quote_or_score_is_not_used(monkeypatch):
    ex = cx.body(LABELLED)
    ok = {"well": ["You asked for the sale."], "lines": [{"said": "No worries, take your time.", "change": "It ends the call.", "better": "What part do you want to think through?"}], "practise": "Say it ten times."}
    assert cx._usable(json.loads(json.dumps(ok)), ex)
    assert not cx._usable({**ok, "lines": [{**ok["lines"][0], "said": "I promise you will win"}]}, ex)
    assert not cx._usable({**ok, "practise": "You scored 4/10"}, ex)


def test_a_full_transcript_is_scored_after_consent(chat):
    tid, r = post(chat, "Review my sales call\n" + CLEAN, [])
    assert "did everyone on this call agree" in r["text"] + json.dumps(r["meta"])
    r = post(chat, "Yes, everyone agreed on the recording", [], tid)[1]
    assert any(e.get("kind") == "call" and e.get("overall") is not None for e in r["meta"]["events"])


def test_a_long_paste_with_no_speakers_is_coached_not_failed(chat):
    prose = "Review this sales call, everyone agreed to be recorded:\n" + "\n".join(x.split(": ", 1)[1] for x in CLEAN.splitlines())
    r = post(chat, prose, [])[1]
    assert "**What to change, line by line**" in r["text"] and "didn't finish" not in json.dumps(r["meta"])


def test_corrupt_text_says_so(chat):
    bad = "Review my sales call, everyone agreed to be recorded:\n" + " ".join("#$%^ 0x9f @@!! ||~~ 123" for _ in range(40))
    r = post(chat, bad, [])[1]
    assert "looks corrupt" in r["text"]


def test_stored_reviews_stay_strict():
    with pytest.raises(ValueError, match="80\\+ words"): call_review.check_transcript(cx.body(LABELLED))
