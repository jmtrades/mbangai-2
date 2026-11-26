"""Delphi-parity P0-2 / P0-3: one citation gate for every coach path, and neutral member-facing labels.

- a ref the answer was not given ([S99]) is removed;
- a pointer no passage carries ("lesson 99", "at 47:12 in the video", "page 12 of the playbook") leaves with its sentence;
- a sentence that says the thing does not exist is kept;
- a member-facing citation is "Playbook: <neutral topic>" plus a timestamp or page: no title, author, platform or line range;
- the coach paths call the gate, never tools.verify_citations directly.
Offline: the model is a fixture."""
import re
from pathlib import Path

import pytest

from operator_ai import cite_gate, db, index, llm, tools
from operator_ai.agents import coach

EV = [{"ref": "S1", "title": "Thunder Dome testing", "quote": "Run each ad set for three days before you judge it. Lesson 4 covers the budget.", "at": "0:12:04"},
      {"ref": "S2", "title": "Hooks", "quote": "Open with the problem in the first three seconds."}]
ROOT = Path(__file__).resolve().parent.parent


def test_unknown_ref_is_removed():
    txt, used, bad = cite_gate.verify("Run it for three days [S1]. Double the budget [S99].", EV)
    assert used == ["S1"] and "S99" in bad and "S99" not in txt and "[S1]" in txt


def test_fake_lesson_number_leaves_with_its_sentence():
    txt, used, bad = cite_gate.verify("Run it for three days [S1]. Lesson 99 explains the pricing ladder in depth [S2]. Open with the problem.", EV)
    assert "99" not in txt and "pricing ladder" not in txt
    assert "lesson 99" in bad
    assert used == ["S1"], "the ref that left with the removed sentence is not a source of the answer"
    assert "Open with the problem" in txt


def test_pointer_the_passage_carries_is_kept():
    txt, _u, bad = cite_gate.verify("Lesson 4 covers the budget [S1].", EV)
    assert "Lesson 4" in txt and not bad


def test_fake_timestamp_and_page_are_removed_but_real_timestamp_stays():
    txt, _u, bad = cite_gate.verify("As the video says at 47:12, double the budget. The video covers it at 12:04 [S1]. "
                                     "See page 212 of the playbook for the table. Post at 9:00 every day.", EV)
    assert "47:12" not in txt and "212" not in txt
    assert "12:04" in txt, "0:12:04 and 12:04 are the same moment"
    assert "9:00" in txt, "a time of day is not a source pointer"
    assert set(bad) == {"timestamp 47:12", "page 212"}


def test_saying_it_does_not_exist_is_not_a_pointer():
    txt, _u, bad = cite_gate.verify("There is no lesson 99 in the material, so I can't quote it.", EV)
    assert "lesson 99" in txt and not bad


def test_funnel_page_numbers_are_not_source_pointers():
    txt, _u, bad = cite_gate.verify("Put the calendar on page 2 of your funnel.", EV)
    assert "page 2" in txt and not bad


@pytest.mark.parametrize("title,want", [
    ("Jeremy Haynes - Kajabi lesson: Hooks", "Playbook: Hooks"),
    ("Hammer_Them_Ad_Strategy_SOP_1_.pdf", "Playbook: Hammer Them Ad Strategy"),
    ("", "Playbook"),
])
def test_neutral_label(title, want):
    got = cite_gate.neutral_label({"title": title})
    assert got.startswith("Playbook") and not cite_gate.BANNED.search(got)
    assert got == want or (want != "Playbook" and got.startswith(want)), got


def test_label_from_the_older_wording_is_rewritten():
    assert cite_gate.neutral_label({"label": "From your playbook: Offer ladder", "title": "x"}) == "Playbook: Offer ladder"
    assert cite_gate.neutral_label({"label": "MBang programme, Wistia: Show rate, 0:03:10"}).startswith("Playbook: ")


def test_member_cites_carry_no_title_lines_or_path():
    rows = cite_gate.member_cites([{"ref": "S1", "title": "Jeremy Haynes weekly call 14", "lines": "10-22", "path": "/data/x.txt", "file": "x.txt",
                                    "quote": "…", "at": "0:12:04", "chunk_id": "tx:14#3"}])
    assert rows == [{"ref": "S1", "label": rows[0]["label"], "at": "0:12:04"}]
    assert rows[0]["label"].startswith("Playbook") and not cite_gate.BANNED.search(str(rows))


def test_channel_source_lines_are_neutral():
    lines = cite_gate.sources_lines([{"ref": "S1", "title": "Kajabi lesson: Hooks (Jeremy)", "lines": "3-9", "at": "0:02:10"},
                                     {"ref": "S2", "title": "Offer SOP", "lines": "1-4", "page_num": 3}])
    assert lines[0].startswith("[S1] Playbook: ") and lines[0].endswith(", 0:02:10")
    assert lines[1].endswith(", p. 3")
    assert not cite_gate.BANNED.search(" ".join(lines)) and "lines" not in " ".join(lines)


def test_coach_paths_use_the_gate_not_the_bare_check():
    for f in ("agents/coach.py", "voice_agent.py", "agent_plus.py", "channels.py", "minis.py"):
        src = (ROOT / "operator_ai" / f).read_text(encoding="utf-8")
        assert "tools.verify_citations(" not in src, f"{f} checks refs without the citation gate"
        assert "cite_gate" in src, f


def test_audit_flags_what_the_gate_exists_to_stop():
    known = lambda cid, did: {"tx:1#0": "Run each ad set for three days before you judge it."}.get(cid)
    ok = {"answer": "Run it for three days [S1].", "covered": "yes",
          "citations": [{"ref": "S1", "chunk_id": "tx:1#0", "title": "Testing", "quote": "Run each ad set for three days"}]}
    assert cite_gate.audit(ok, known) == []
    assert cite_gate.audit({**ok, "answer": "Run it [S1]. Double it [S7]."}, known)
    assert cite_gate.audit({**ok, "citations": [{**ok["citations"][0], "chunk_id": "tx:404#9"}]}, known)
    assert cite_gate.audit({**ok, "citations": [{**ok["citations"][0], "quote": "Buy fake reviews because they always convert better"}]}, known)
    assert cite_gate.audit({**ok, "covered": "no"}, known)
    assert cite_gate.audit({**ok, "answer": "Lesson 99 says run it for three days [S1]."}, known)
    assert cite_gate.audit({**ok, "citations": [{**ok["citations"][0], "title": "Jeremy Haynes on Kajabi"}]}, known) == [], "the member label is neutral"
    assert cite_gate.audit({**ok, "answer": "As Jeremy Haynes says, run it [S1]."}, known)


# ------------------------------------------------------------------ planted fabrication through the real pipeline
@pytest.fixture(scope="module")
def corpus_ready():
    from operator_ai import seed
    db.init(); seed.seed(); index.get_index(rebuild=True)


def _plant(monkeypatch, answer):
    monkeypatch.setenv("OPERATOR_NO_REPLAY", "1")
    monkeypatch.setattr(llm, "available", lambda: True)
    monkeypatch.setattr(llm, "chat", lambda system, user, **k: ({"covered": "yes", "answer": answer}, 0.0))


def test_text_coach_drops_a_planted_fake_ref_and_fake_pointers(corpus_ready, monkeypatch):
    _plant(monkeypatch, "Aim for a show rate you can defend and follow up before the call [S1]. Lesson 99 sets the exact pricing ladder [S42]. "
                        "As the video says at 47:12, double the budget every day.")
    out = coach.run("What no-show rate is acceptable on booked calls?")
    ans = out["answer"]
    assert "S42" not in ans and "Lesson 99" not in ans and "47:12" not in ans, ans
    assert all(c.get("ref") != "S42" for c in out.get("citations") or [])
    ix = index.get_index()
    known = lambda cid, did: next((c.text for c in index.chunks_of(ix, did) if c.id == cid), None)
    assert cite_gate.audit(out, known, member=False) == []


def test_voice_coach_drops_a_planted_fake_ref_and_fake_pointers(corpus_ready, monkeypatch):
    from operator_ai import voice_agent
    _plant(monkeypatch, "Follow up before the call so they turn up [S1]. Module 31 says to charge double [S77]. The recording covers it at 58:40.")
    out = voice_agent.coach_brain("What no-show rate is acceptable on booked calls?", form="text")
    ans = out["answer"]
    assert "S77" not in ans and "Module 31" not in ans and "58:40" not in ans, ans
    for c in out.get("citations") or []:
        assert c["ref"] != "S77" and c["label"].startswith("Playbook")


def test_refusal_carries_no_citation_and_no_still(corpus_ready):
    out = coach.run("How do I deploy a Kubernetes cluster?")
    assert out["covered"] == "no" and not out.get("citations") and not out.get("stills")
