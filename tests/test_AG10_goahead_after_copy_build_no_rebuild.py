"""LAUNCH_MASTER P0-01 / AG-10b: "Yes, go ahead and build it" after a finished COPY build (sales copy, email sequence, content plan,
ad set) wrote it again and charged again: _already_built only looked at hosted sites. Every finished deliverable in the chat counts:
a bare go-ahead after it returns that deliverable (title + link), rebuilds nothing, charges nothing. CONTROLLED: no network, no AI."""
import pytest

from operator_ai import agent, paused_builds, threads

U = {"username": "qa-p001", "role": "client"}


@pytest.fixture(autouse=True)
def _quiet(monkeypatch):
    from operator_ai import sites
    monkeypatch.setattr(sites, "mine", lambda user: [])
    monkeypatch.setattr(paused_builds, "awaiting", lambda username=None, limit=20: [])


def _thread_with(deliv):
    threads.init()
    tid = threads.create(U, "QA TEST go-ahead")
    threads.add_message(tid, "user", "Use defaults.")
    threads.add_message(tid, "assistant", "Here it is.", meta={"agent": 1, "status": "done", "deliverables": [deliv]})
    return tid


@pytest.mark.parametrize("skill,title", [("copy", "QA TEST Sales copy"), ("email", "QA TEST Email sequence"),
                                         ("content", "QA TEST Content plan"), ("ads", "QA TEST Ad set")])
def test_AG10_goahead_after_copy_build_no_rebuild(skill, title):
    tid = _thread_with({"id": 4711, "skill": skill, "title": title})
    out = agent._already_built(U, tid, "Yes, go ahead and build it.")
    assert out, "a bare go-ahead after a finished deliverable must not rebuild"
    assert title in out and "4711" in out and "charged" in out.lower(), out


def test_AG10_goahead_after_copy_build_new_version_still_builds():
    tid = _thread_with({"id": 4712, "skill": "copy", "title": "QA TEST Sales copy"})
    for text in ("write it again", "make a new version", "redo the sales page for my new offer"):
        assert agent._already_built(U, tid, text) is None


def test_AG10_goahead_a_newer_question_or_card_owns_it(monkeypatch):
    tid = _thread_with({"id": 4713, "skill": "copy", "title": "QA TEST Sales copy"})
    # a later assistant turn without a deliverable (e.g. a new question or card) means the go-ahead is about that, not the old copy
    threads.add_message(tid, "assistant", "Want me to build the hosted funnel? Go ahead?", meta={"agent": 1, "status": "done", "deliverables": []})
    assert agent._already_built(U, tid, "yes go ahead") is None
