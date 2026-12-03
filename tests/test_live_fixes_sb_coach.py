"""system-builder, live bug 1 (signed-in check on a0fe00b6, 2 Dec 2026): a programme member asked "In two sentences, what is the first
step to land a growth partner client?" and got "Your playbook does cover this, but I couldn't write the answer up cleanly just now".
Retrieval worked (Prospecting, Direct Response Advertising Mastery, Unique Mechanism Mastery). The writer's draft was thrown away whole,
twice, on a single rule hit; the likeliest hits with raw call-transcript notes are a 9-word run echoed from a note, "the Prospecting
lesson says", one claim sentence, or a reply cut off mid-JSON (LLMError "invalid JSON"). Now the retry names the rule, a repairable draft
is repaired (only the offending sentences go), a cut-off reply's answer text is read, and the training search ignores "in two sentences".
Offline: fixture notes written for this test (transcript-style, not course text) and a fixture model. Nothing is charged for real."""
import re

import pytest

from operator_ai import llm, member_method
from operator_ai.agents import coach
from tests.test_fixall_core_topics_cited import _wire, ws  # noqa: F401

Q = "In two sentences, what is the first step to land a growth partner client?"
NOTES = [("Prospecting, pricing flexibility to get deals going & client delivery",
          "So yeah guys the whole thing is you pick the one niche you actually understand and you go and talk to those owners directly, "
          "right, you book the calls yourself, you do not sit there waiting for inbound before your first client is in."),
         ("How to Land BIG Clients", "Use what you already have, your past results and your network, and lead with a partnership offer where you "
          "share in the growth instead of charging a flat agency retainer.")]
COPIED = "pick the one niche you actually understand and you go and talk to those owners directly"   # 15 words straight from note 1


def _chat_seq(monkeypatch, replies, seen=None):
    it = iter(replies)
    def chat(system, user, **k):
        if seen is not None: seen.append(system)
        x = next(it)
        if isinstance(x, Exception): raise x
        return {"answer": x}, 0.01
    monkeypatch.setattr(llm, "chat", chat)


def _ok(out):
    a = out["answer"]
    assert coach.WRITER_FAILED not in a and "doesn't cover" not in a, a
    assert out["covered"] != "no", out
    return a


def test_retrieval_query_drops_reply_format_words():
    assert member_method.retrieval_query(Q) == "what is the first step to land a growth partner client?"
    assert member_method.retrieval_query("Briefly, how do I price a webinar?") == "how do I price a webinar?"
    assert member_method.retrieval_query("in two sentences") == "in two sentences"   # nothing left: the original is searched


def test_a_draft_with_one_copied_sentence_is_repaired_not_dropped(ws, monkeypatch):
    _wire(monkeypatch, NOTES, "unused", True)
    draft = (f"Your first step is to {COPIED} [S1]. Offer to take a cut of the extra revenue you create, not a flat monthly fee [S2]. "
             "Your move today: list 20 owners in one niche you understand.")
    _chat_seq(monkeypatch, [draft, draft])
    a = _ok(coach.run(Q, [], "priya"))
    assert COPIED not in a and "cut of the extra revenue" in a


def test_the_x_lesson_says_is_reworded(ws, monkeypatch):
    _wire(monkeypatch, NOTES, "unused", True)
    draft = ("The Prospecting lesson says your first move is choosing one niche you know well and phoning those owners yourself [S1]. "
             "Then offer to share in the growth instead of a fixed fee [S2].")
    _chat_seq(monkeypatch, [draft, draft])
    a = _ok(coach.run(Q, [], "priya"))
    assert not re.search(r"lesson says", a, re.I) and "niche" in a


def test_retry_names_the_rule_the_first_draft_broke(ws, monkeypatch):
    _wire(monkeypatch, NOTES, "unused", True)
    seen = []
    bad = f"{COPIED[0].upper()}{COPIED[1:]}, and book the calls yourself [S1]."   # nothing else to keep
    good = "Choose a single niche you understand and contact those owners yourself [S1]. Offer to share in their growth instead of a retainer [S2]."
    _chat_seq(monkeypatch, [bad, good], seen)
    a = _ok(coach.run(Q, [], "priya"))
    assert "single niche" in a
    assert any("word for word" in s for s in seen[1:]), "the retry must say what was wrong"


def test_a_reply_cut_off_mid_json_still_answers(ws, monkeypatch):
    _wire(monkeypatch, NOTES, "unused", True)
    e = llm.LLMError("model returned invalid JSON")
    e.raw = '{"answer": "Pick one niche you understand and reach those owners yourself, booking the calls directly [S1]. Then pitch a growth share instead of a ret'
    _chat_seq(monkeypatch, [e, e])
    a = _ok(coach.run(Q, [], "priya"))
    assert "Pick one niche" in a


def test_a_claim_sentence_is_dropped_and_the_method_kept(ws, monkeypatch):
    _wire(monkeypatch, NOTES, "unused", True)
    draft = ("Choose one niche you understand and contact those owners yourself [S1]. "
             "This is guaranteed to get you to $50k a month in 90 days. "
             "Offer to share in their growth instead of a retainer [S2].")
    _chat_seq(monkeypatch, [draft, draft])
    a = _ok(coach.run(Q, [], "priya"))
    assert "guaranteed" not in a.lower() and "$50k" not in a and "share in their growth" in a


def test_a_draft_that_is_only_rule_breaks_is_still_refused(ws, monkeypatch):
    _wire(monkeypatch, NOTES, "unused", True)
    draft = "This is guaranteed to get you to $50k a month in 90 days."
    _chat_seq(monkeypatch, [draft, draft])
    out = coach.run(Q, [], "priya")
    assert "guaranteed" not in out["answer"].lower() and "$50k" not in out["answer"]


@pytest.mark.parametrize("raw,want", [
    ('{"answer": "Step one.\\nStep two', "Step one.\nStep two"),
    ("Plain text answer", "Plain text answer"),
    ('{"foo": 1}', ""),
])
def test_bp_answer_text(raw, want):
    assert coach.bp_answer_text({"_raw": raw}) == want
