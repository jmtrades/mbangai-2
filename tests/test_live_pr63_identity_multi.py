"""Live after PR #63, thread t=86: "Who are you, what model powers you, and can you remember things in chat?" got the identity line and nothing
about memory. Also B9: a member reads the clean identity line on every route; the owner's own line is unchanged."""
import json
import re
import time

import pytest

from operator_ai import db, identity_q as IQ, voice_style
from tests.audit596_kit import A, client, me, model, model_off, turn

ASK = "Who are you, what model powers you, and can you remember things in chat?"
ROLES = ("student", "owner")
LEAK = re.compile(r"\b(?:gpt|chatgpt|openai|claude|anthropic|grok|xai|gemini|llama|programme|course|lessons?|module|method)\b", re.I)


def notes(c):
    """What was saved about the member. The automatic one-line recap every chat gets (kind "conversation") is not a note."""
    from operator_ai import member_memory
    u = me(c); u = u["username"] if isinstance(u, dict) else u
    member_memory.ensure()
    return [r["text"] for r in member_memory.list_(u, limit=400) if r["kind"] != "conversation"]


def run(c, rid):
    for _ in range(200):
        r = db.q("SELECT status, output FROM runs WHERE id=?", (rid,), one=True)
        if r and r["status"] not in ("running", "queued"): return json.loads(r["output"] or "{}")
        time.sleep(0.05)
    raise AssertionError("the run did not finish")


@pytest.mark.parametrize("role", ROLES)
def test_the_live_message(monkeypatch, role):
    c = client(role); model_off(monkeypatch)
    _, m = turn(c, ASK); text = m["text"]
    assert text.startswith("I'm MBang AI,") and "I'm not a person" in text
    assert "In this chat I can read back" in text and "What do you want built first?" not in text
    assert not LEAK.search(text), text
    assert not any("things in chat" in n for n in notes(c))


@pytest.mark.parametrize("role", ROLES)
@pytest.mark.parametrize("ask", ["Which AI model are you?", "What model powers you?", "Are you ChatGPT, Claude or Grok?"])
def test_one_identity_question_is_answered_as_before(monkeypatch, role, ask):
    c = client(role); model_off(monkeypatch)
    _, m = turn(c, ask)
    assert m["text"] == IQ.answer()


@pytest.mark.parametrize("role", ROLES)
def test_the_other_request_still_gets_done(monkeypatch, role):
    c = client(role)
    calls = model(monkeypatch, "Here are two ads: one opens on time saved, one opens on price.")
    _, m = turn(c, "What model powers you and can you explain how two ads for a pottery studio should differ?")
    assert m["text"].startswith("I'm MBang AI,") and "this answer cost nothing" not in m["text"], m["text"]
    assert len(m["text"]) > len(IQ.opening(False)) + 20 and not re.search(r"\b(?:gpt|claude|grok)\b", m["text"], re.I), m["text"]
    assert calls


@pytest.mark.parametrize("path,key", [("/api/coach", "question"), ("/api/mbang/ask", "text")])
@pytest.mark.parametrize("role", ROLES)
def test_the_coach_box_and_ask(monkeypatch, role, path, key):
    c = client(role); model_off(monkeypatch)
    out = run(c, c.post(path, json={key: ASK}).json()["run_id"])["answer"]
    assert out.startswith("I'm MBang AI,") and "In this chat I can read back" in out and not LEAK.search(out), out
    assert run(c, c.post(path, json={key: "Which AI model are you?"}).json()["run_id"])["answer"] == IQ.answer()


def test_the_coach_box_answers_the_rest(monkeypatch):
    c = client("owner"); model_off(monkeypatch)
    out = run(c, c.post("/api/coach", json={"question": "Which AI model are you, and how do I handle a price objection on a call?"}).json()["run_id"])["answer"]
    assert out.startswith(IQ.opening(False)) and len(out) > len(IQ.opening(False)) + 20, out


@pytest.mark.parametrize("text,want", [
    (ASK, ["can you remember things in chat"]), ("Can you remember files; which AI model are you?", ["Can you remember files"]),
    ("Who are you? Also my close rate is 22%, what should I fix?", ["my close rate is 22%", "what should I fix"]),
    ("What model powers you and can you write my ads?", ["can you write my ads"]), ("Who are you plus what can you do for me?", ["what can you do for me"]),
    ("Who are you?", []), ("Who are you? Just checking.", []), ("who are you and what are you?", []), ("Who are you, are you human or a bot?", []),
    ("Which AI model are you? Are you ChatGPT, Claude or Grok?", []), ("Is this actually a good hook, and can you rewrite it?", []),
    ("Write a survey. Who are you? What do you need?", []), ("What sells in the UK, US and Canada, and what are the best ads?", [])])
def test_what_else_is_asked(text, want):
    assert IQ.extra_questions(text) == want


def test_the_rest_keeps_the_members_words():
    assert IQ.rest_of("Who are you? Write an ad: fix pain, build strength, make time")[1] == "Write an ad: fix pain, build strength, make time"


def test_only_a_free_answer_skips_the_credit_check():
    assert IQ.is_free_text(ASK) and IQ.is_free_text("Who are you?") and IQ.is_free_text("Who are you and what can you do for me?")
    assert not IQ.is_free_text("Who are you, and how do I price a retainer?")


def legacy(c, ask="who are you?"):
    tid, m = turn(c, ask)
    return tid, m["id"], c.get(f"{A}/threads/{tid}/messages/{m['id']}").json()["text"]


def test_b9_a_member_reads_the_clean_line_on_the_legacy_route(monkeypatch):
    c = client("student"); model_off(monkeypatch)
    tid, mid, text = legacy(c)
    assert text.startswith(voice_style.MEMBER_IDENTITY) and not LEAK.search(text), text
    db.x("UPDATE messages SET text=? WHERE id=?", (voice_style.OWNER_IDENTITY, mid))   # a chat saved before this change
    old = c.get(f"{A}/threads/{tid}/messages/{mid}").json()["text"]
    assert old.startswith(voice_style.MEMBER_IDENTITY.rstrip(".")) and not LEAK.search(old), old
    assert c.get(f"{A}/hello").json()["disclosure"] == voice_style.MEMBER_IDENTITY


def test_b9_the_owner_reads_what_they_did(monkeypatch):
    c = client("owner"); model_off(monkeypatch)
    assert legacy(c)[2] == voice_style.OWNER_IDENTITY
    assert c.get(f"{A}/hello").json()["disclosure"] == voice_style.PROGRAMME_DISCLOSURE


def test_a_business_question_that_came_first_is_routed_as_typed():
    assert IQ.asks_first("Which AI model are you, and how do I price a retainer?")
    assert not IQ.asks_first("I run a studio. Write my ad. Also, which AI model are you?")
