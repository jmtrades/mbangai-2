"""Opus master fix v5, P1-1: a named item is found however its label is written, and only that item changes. Offline."""
import json

import pytest
from operator_ai import item_edit as E, llm, mbang, member_method
from tests.test_chat_media_edits import chat, post  # noqa: F401

SETS = {
    "bold colon inside": "**Hook 1:** First line.\n**Hook 2:** Second line.\n**Hook 3:** Third line.",
    "bold colon outside": "**Hook 1**: First line.\n\n**Hook 2**: Second line.\n\n**Hook 3**: Third line.",
    "em dash": "**Hook 1** \u2014 First line.\n**Hook 2** \u2014 Second line.\n**Hook 3** \u2014 Third line.",
    "en dash": "Hook 1 \u2013 First line.\nHook 2 \u2013 Second line.\nHook 3 \u2013 Third line.",
    "heading": "### Hook 1\nFirst line.\n\n### Hook 2\nSecond line.\n\n### Hook 3\nThird line.",
    "bold alone": "**Hook 1**\nFirst line.\n\n**Hook 2**\nSecond line.\n\n**Hook 3**\nThird line.",
    "hash": "Hook #1: First line.\nHook #2: Second line.\nHook #3: Third line.",
    "number first": "1) Hook: First line.\n2) Hook: Second line.\n3) Hook: Third line.",
    "bullets": "- Hook 1 - First line.\n- Hook 2 - Second line.\n- Hook 3 - Third line.",
    "words": "**Hook One:** First line.\n**Hook Two:** Second line.\n**Hook Three:** Third line.",
    "plain list": "1. First line.\n2. Second line.\n3. Third line."}


@pytest.mark.parametrize("name", list(SETS))
def test_every_label_style_is_found_and_the_rest_is_untouched(name):
    text = "Here are three hooks for your offer:\n\n" + SETS[name] + "\n\nNext steps: pick one and film it."
    its = E.items(text, "hook")
    assert [x[0] for x in its] == [1, 2, 3] and E.body(text, its[1]) == "Second line." and E.body(text, its[2]) == "Third line."
    out = E.put(text, its[1], "Brand new words.")
    assert "Second line." not in out and out.count("(changed)") == 1
    assert [E.body(out, x) for x in E.items(out, "hook")] == ["First line.", "Brand new words.", "Third line."]
    clean = E.put(text, its[1], "Brand new words.", mark=False)
    assert clean == text.replace("Second line.", "Brand new words.")


@pytest.mark.parametrize("text,kind,n", [
    ("Rewrite ONLY Hook 2 to be punchier and more specific", "hook", 2), ("make hook two shorter", "hook", 2), ("Can you rewrite the second hook?", "hook", 2), ("Please shorten Hook #3", "hook", 3),
    ("change subject line 2 so it asks a question", "subject", 2), ("Edit email 3, it's too long", "email", 3), ("Rewrite headline 1", "headline", 1), ("tighten slide 4", "slide", 4),
    ("make caption 2 funnier", "caption", 2), ("improve ad 1", "ad", 1), ("Rewrite version 2", "version", 2), ("make post 3 a bit shorter", "post", 3)])
def test_the_named_item_is_read(text, kind, n): assert E.asked(text) == {"kind": kind, "n": n}


@pytest.mark.parametrize("text", ["Make post 2 a carousel", "make ad 2 into a video", "Write 3 hooks", "Rewrite hooks 2 and 3", "Rewrite hook 2 and 3", "make me ads", "Rewrite my hook", "What is hook 2 about?", "change my offer to 2 payments"])
def test_other_asks_are_left_alone(text): assert E.asked(text) is None


def test_an_email_keeps_its_own_lines_and_the_closing_note_is_not_part_of_it():
    text = "**Email 1**\nSubject: Hi\n\nBody one.\n\nMore one.\n\n**Email 2**\nSubject: Yo\n\nBody two.\n\nNext steps\nLoad them."
    its = E.items(text, "email")
    assert E.body(text, its[0]) == "Subject: Hi\n\nBody one.\n\nMore one." and E.body(text, its[1]) == "Subject: Yo\n\nBody two."
    assert E.put(text, its[1], "Subject: New\n\nNew two.", mark=False).endswith("New two.\n\nNext steps\nLoad them.")


@pytest.fixture
def writer(monkeypatch):
    seen = []
    monkeypatch.setattr(llm, "available", lambda *a, **k: True); monkeypatch.setattr(member_method, "writer_notes", lambda *a, **k: ())
    def chat_(notes, system, user, **k):
        seen.append(json.loads(user)); return {"text": "Hook 2: Stop guessing. Start booking."}, {}
    monkeypatch.setattr(member_method, "writer_chat", chat_)
    return seen


def _seed(monkeypatch, rows):
    from operator_ai import agent
    monkeypatch.setattr(agent, "_prior_turns", lambda tid, limit=8: rows[-limit:])


HOOKS = "Three hooks:\n\n**Hook 1** \u2014 Tired of empty calendars?\n**Hook 2** \u2014 Your leads are waiting.\n**Hook 3** \u2014 Read this first."


def test_the_live_ask_changes_hook_two_only(chat, writer, monkeypatch):
    _seed(monkeypatch, [{"role": "user", "text": "3 hooks", "deliverables": []}, {"role": "assistant", "text": HOOKS, "deliverables": []},
                        {"role": "user", "text": "thanks", "deliverables": []}, {"role": "assistant", "text": "Any time. What's next?", "deliverables": []}])
    _, m = post(chat, "Rewrite ONLY Hook 2 to be punchier", [])
    t = m["text"]
    assert "Stop guessing. Start booking." in t and "Your leads are waiting." not in t and "Tired of empty calendars?" in t and "Read this first." in t and "(changed)" in t
    assert "couldn't identify" not in t and writer[0]["item"] == "Your leads are waiting."


def test_a_hook_in_a_saved_piece_makes_a_new_version(chat, writer, monkeypatch):
    did = mbang.save("owner", "ads", "Hook bank", "hooks", "# Hook bank\n\n### Hook 1\nTired of empty calendars?\n\n### Hook 2\nYour leads are waiting.\n\n### Hook 3\nRead this first.", [], {}, None, False)
    _seed(monkeypatch, [{"role": "assistant", "text": "Your hook bank is ready.", "deliverables": [{"id": did}]}])
    _, m = post(chat, "Rewrite only hook 2 to be punchier", [])
    new = m["meta"]["deliverables"][-1]
    md = mbang.deliverable(new["id"])["markdown"]
    assert new["id"] != did and "Stop guessing. Start booking." in md and "(changed)" not in md and "Tired of empty calendars?" in md
    assert "Your leads are waiting." in mbang.deliverable(did)["markdown"] and "kept the original" in m["text"]


def test_a_missing_number_gets_an_honest_count(chat, writer, monkeypatch):
    _seed(monkeypatch, [{"role": "assistant", "text": HOOKS, "deliverables": []}])
    _, m = post(chat, "Rewrite hook 9", [])
    assert "There are 3 hooks" in m["text"] and not writer


def test_a_rewrite_with_a_new_number_is_not_used(monkeypatch, writer):
    monkeypatch.setattr(member_method, "writer_chat", lambda *a, **k: ({"text": "Book 47 calls this week."}, {}))
    assert E.write("Rewrite hook 2", "Your leads are waiting.", HOOKS, "hook") == ""


def test_no_writer_changes_nothing(chat, monkeypatch):
    monkeypatch.setattr(llm, "available", lambda *a, **k: False); monkeypatch.setattr(llm, "_proxied", lambda *a, **k: False)
    _seed(monkeypatch, [{"role": "assistant", "text": HOOKS, "deliverables": []}])
    _, m = post(chat, "Rewrite hook 2", [])
    assert "nothing has changed" in m["text"]
