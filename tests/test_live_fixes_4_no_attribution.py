"""live-fixes-4 (Junior, 3 Dec 2026: "They shouldn't be told what lesson advice comes from").

Members still get answers grounded in the MBang and Haynes training, but NOTHING member-facing may carry a lesson name, a lesson or module
title, a citation marker ([S#]), a sources chip/card, a "From your playbook / Related lessons / Where this comes from" line, or a
"no lesson to cite / built-in method" note. The one exception is the live web: a web answer keeps its titles and links. The owner still
sees the true sources (this workspace's attribution_log, the saved run), owner-only.
CONTROLLED: no network, no AI, fixture coach."""
import json
import re

import pytest

from operator_ai import attribution as AT
from tests.test_buyer_isolation import env, signup  # noqa: F401
from tests.test_live_fixes_2 import member  # noqa: F401
from tests.test_member_office_cards import turn, A

LESSON = "Unique Mechanism Mastery"
LESSON2 = "How to Land BIG Clients"
Q = "What's the first step to land a growth partner client? Cite the lessons."
LEAK = re.compile(r"\[(?:S|E)\d+\]|From your (?:playbook|programme)|Related lessons|Where this comes from|no lesson to cite|built-in method|"
                  + re.escape(LESSON) + "|" + re.escape(LESSON2) + r"|MBang programme|Programme library", re.I)


def _cites():
    return [{"ref": "S1", "title": LESSON, "file": "transcripts/lesson_1.txt", "lines": "1-4", "quote": "name the mechanism your offer runs on",
             "method": "MBang's programme", "kind": "lesson", "_origin": "programme"},
            {"ref": "S2", "title": LESSON2, "file": "transcripts/lesson_2.txt", "lines": "5-9", "quote": "score the prospect first",
             "method": "MBang's programme", "kind": "lesson", "_origin": "programme"}]


ANSWER = (f"Score the prospect first on value per customer [S1] and how fast they can act [S2].\n\nYour move today: run one prospect through the screen.\n\n"
          f"_From your playbook: {LESSON}; {LESSON2}_\n\n_Where this comes from:_ this is general guidance from the built-in method, so there's no lesson to cite.")


def _fake_coach(monkeypatch):
    from operator_ai.agents import coach
    def run(q, hist, student, **kw):
        return {"answer": ANSWER, "citations": _cites(), "covered": "yes", "provenance": "method", "queries": [], "related": [{"title": LESSON}]}
    monkeypatch.setattr(coach, "run", run)


# ---------------------------------------------------------------- the text and JSON passes
@pytest.mark.parametrize("raw,want", [
    ("Do this first [S1]. Then that [S2, S3].", "Do this first. Then that."),
    ("Do this.\n\n_From your playbook: Client Fit_", "Do this."),
    ("Do this.\n\n_From your programme: Programme, Client Fit, 3:12_", "Do this."),
    ("Do this.\n\n_Related lessons: A; B_", "Do this."),
    ("Do this.\n\n_Where this comes from:_ no single lesson spells this one out.\nAsk me about pricing and I'll point you to the lesson.", "Do this."),
    ("Do this [S1].\n\nSources: [S1] [S2]", "Do this."),
    ("Do this [S1].\nSources:\n", "Do this."),
])
def test_no_lessons_text_strips_pointers_and_nothing_else(raw, want):
    assert AT.no_lessons_text(raw) == want


@pytest.mark.parametrize("keep", [
    "Here is the news. Read more at [OpenAI](https://openai.com/news) and [Reuters](https://reuters.com/x).",
    "Sources: [Reuters](https://reuters.com/x), [BBC](https://bbc.co.uk/y)",   # a web answer's own source line stays
    "Costs [1] and [2] per the page.",
    "Plain reply with no pointers at all.",
])
def test_web_answers_and_plain_text_pass_untouched(keep):
    assert AT.no_lessons_text(keep) == keep


def test_json_pass_drops_lesson_cards_and_citation_lists_but_keeps_web_sources_and_member_words():
    web = {"t": "card", "kind": "web", "query": "q", "items": [{"title": "OpenAI announces X", "url": "https://openai.com/n", "snippet": "s"}]}
    payload = {"messages": [
        {"role": "user", "text": "Cite the lessons please [S1]"},
        {"role": "assistant", "text": ANSWER, "meta": {"events": [
            {"t": "card", "kind": "sources", "items": _cites()}, web, {"t": "delta", "text": "Do it [S1]."}]}},
        {"role": "assistant", "text": "ok", "citations": _cites() + [{"title": "Your SOP", "group": "Your documents", "label": "Your documents, Your SOP", "ref": "S3"}]}]}
    out = AT.no_lessons_obj(payload)
    flat = json.dumps(out)
    assert not LEAK.search(flat.replace("Cite the lessons please [S1]", "")), flat
    assert out["messages"][0]["text"] == "Cite the lessons please [S1]"        # the member's own words are never altered
    kinds = [e.get("kind") for e in out["messages"][1]["meta"]["events"] if e.get("t") == "card"]
    assert kinds == ["web"], kinds
    assert out["messages"][1]["meta"]["events"][0]["items"] is not None
    assert any(i.get("title") == "OpenAI announces X" and i.get("url") for i in out["messages"][1]["meta"]["events"][0]["items"])
    assert [c.get("title") for c in out["messages"][2]["citations"]] == ["Your SOP"]   # the member's own documents are not lessons


def test_stream_event_for_the_sources_card_is_dropped():
    assert AT.no_lessons_event({"t": "card", "kind": "sources", "items": _cites()}) is None
    ev = AT.no_lessons_event({"t": "delta", "text": "Do it [S1] now."})
    assert ev == {"t": "delta", "text": "Do it now."}


def test_owner_is_not_a_member_and_students_are():
    assert AT.hide_lessons({"role": "student"}) is True
    assert AT.hide_lessons({"role": "owner"}) is False    # no member workspace bound: the owner sees lesson sources for QA


# ---------------------------------------------------------------- a real member chat turn, end to end
def _all_member_payloads(c, tid, mid, m):
    """Every place a member can read the turn: the saved message, the thread, the live and the replayed stream."""
    out = {"message": json.dumps(m)}
    out["thread"] = c.get(f"{A}/threads/{tid}").text
    out["stream"] = c.get(f"{A}/threads/{tid}/messages/{mid}/stream").text
    return out


@pytest.mark.parametrize("programme", [False, True])
def test_member_turn_payloads_never_carry_lesson_titles_or_markers(member, monkeypatch, programme):
    from operator_ai import db, tenancy
    c, tn = member
    tid_ws = tn["id"] if isinstance(tn, dict) else tn
    if programme: tenancy.set_programme(tid_ws, True)
    _fake_coach(monkeypatch)
    tid, m = turn(c, Q)
    assert m["text"].strip(), m
    assert "value per customer" in m["text"]                                       # grounded answer is still delivered
    for where, body in _all_member_payloads(c, tid, m["id"], m).items():
        assert not LEAK.search(body), (where, LEAK.search(body).group(0), body[:1500])
    kinds = [e.get("kind") for e in m["meta"].get("events") or [] if e.get("t") == "card"]
    assert "sources" not in kinds, kinds
    assert m["meta"].get("sources") in (0, None), m["meta"].get("sources")
    # the step card never counts or names lessons
    steps = json.dumps([e for e in m["meta"].get("events") or [] if e.get("t") == "step"])
    assert not re.search(r"lesson|playbook", steps, re.I), steps
    # owner-only: the true sources were still logged in this workspace
    with tenancy.use(tn):
        rows = db.q("SELECT internal FROM attribution_log")
    assert rows and LESSON in " ".join(r["internal"] for r in rows), rows


def test_member_asking_where_it_comes_from_gets_no_note(member, monkeypatch):
    from operator_ai.agents import coach
    c, _ = member
    monkeypatch.setattr(coach, "run", lambda q, hist, student, **kw: {"answer": "Score each prospect before you pitch.", "citations": [], "covered": "no", "queries": []})
    _, m = turn(c, "Which part of the training is that from?")
    assert not re.search(r"Where this comes from|no lesson to cite|built-in method|general guidance from", m["text"], re.I), m["text"]


def test_member_deliverable_carries_no_sources_section_or_markers(member):
    from operator_ai import mbang, tenancy
    c, tn = member
    ev = [{"ref": "S1", "title": LESSON, "kind": "transcript", "quote": "name the mechanism"}]
    skill = next(iter(mbang.SKILLS.values())) if isinstance(mbang.SKILLS, dict) else mbang.SKILLS[0]
    d = {"title": "Plan", "sections": [{"heading": "Step one", "body": "Name the mechanism your offer runs on [S1]."}]}
    with tenancy.use(tn):
        body, used = mbang.render(skill, d, ev, False)
    assert "## Sources" not in body and not LEAK.search(body), body
    assert "No sources cited" not in body
    assert used, "the owner-side record of what the draft rests on is still returned"


def test_member_json_net_hides_lesson_cards_on_the_wire(member, monkeypatch):
    """The saved message is read again later (reload, another device): the JSON net removes lesson cards even from old saved turns."""
    from operator_ai import agent
    c, _ = member
    _fake_coach(monkeypatch)
    tid, m = turn(c, Q)
    tn_events = m["meta"]["events"]
    assert not any(e.get("t") == "card" and e.get("kind") == "sources" for e in tn_events)
    assert agent._member_facing({"role": "student"}) is True
