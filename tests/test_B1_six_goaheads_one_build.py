"""v4 B1 (26afd53e live, P0-01 / LT-40): every SECOND go-ahead rebuilt and charged ~30.

Live, one chat: build, then "ok do it" (0, link), "yes please" (29, rebuilt), "yes" (0), "Great, go ahead." (30, rebuilt), "Build it." (0),
"go for it" (30, rebuilt). The go-ahead reply as saved on live did not start with "That's already done" (the whole-reply pass rewrote
its opening) and its meta had no deliverables, so the next go-ahead stopped at it, found nothing and fell through to a rebuild.

Fix under test: the go-ahead reply's meta carries `goahead_ref: true` plus the found deliverables (`deliverables_ref`), and the
look-back reads that meta, never the reply's text. Six different go-aheads in a row through the real run_turn = 1 build, 6 x 0 builds,
the same deliverable id every time, even when the saved reply text has lost its opening line. CONTROLLED: no network, no AI."""
import json

import pytest

from operator_ai import agent, db, paused_builds, threads

U = {"username": "qa-b1", "role": "client"}
GOAHEADS = ["ok do it", "yes please", "yes", "Great, go ahead.", "Build it.", "go for it"]


@pytest.fixture(autouse=True)
def _quiet(monkeypatch):
    from operator_ai import sites
    monkeypatch.setattr(sites, "mine", lambda user: [])
    monkeypatch.setattr(paused_builds, "awaiting", lambda username=None, limit=20: [])


def _built_thread():
    threads.init()
    tid = threads.create(U, "QA TEST six go-aheads")
    threads.add_message(tid, "user", "Write a 3-email welcome sequence for new leads.")
    threads.add_message(tid, "assistant", "Here is your 3-email welcome sequence.", meta={"agent": 1, "status": "done",
                        "deliverables": [{"id": 6101, "skill": "email", "title": "QA TEST 3-email welcome sequence"}]})
    return tid


def _drop_opening(mid):
    """What live saved: the reply without its "That's already done:" opening line."""
    r = db.q("SELECT text FROM messages WHERE id=?", (mid,), one=True)
    lines = (r["text"] or "").splitlines()
    if lines and lines[0].startswith(agent.ALREADY_REPLY): db.x("UPDATE messages SET text=? WHERE id=?", ("\n".join(lines[1:]).lstrip(), mid))


def test_six_goaheads_in_a_row_one_build_same_id(monkeypatch):
    tid = _built_thread()
    fell_through = []
    from operator_ai import webinarrun
    def _probe(turn, tid_, user, text_, **kw):   # the first step after the go-ahead check: reaching it means a rebuild would start
        fell_through.append(text_); turn.say("REBUILT"); return True
    monkeypatch.setattr(webinarrun, "chat_turn", _probe)
    for text in GOAHEADS:
        threads.add_message(tid, "user", text)
        mid = threads.add_message(tid, "assistant", "", meta={"agent": 1, "status": "running"})
        agent.run_turn(tid, mid, U, text)
        assert not fell_through, f"{text!r} fell through to a rebuild after {fell_through}"
        saved = db.q("SELECT text FROM messages WHERE id=?", (mid,), one=True)["text"]
        assert "6101" in saved, (text, saved)
        meta = json.loads(db.q("SELECT meta FROM messages WHERE id=?", (mid,), one=True)["meta"] or "{}")
        assert meta.get("goahead_ref") is True, meta
        assert [d.get("id") for d in meta.get("deliverables_ref") or []] == [6101], meta
        assert not meta.get("deliverables"), "the go-ahead reply must not count as a new build (library, charge)"
        _drop_opening(mid)


def test_goahead_after_a_reply_that_lost_its_opening_and_has_no_flag_is_not_taken_as_fresh():
    """A saved go-ahead reply with the flag but empty deliverables_ref (nothing found then) still owns nothing: the look-back keeps going."""
    tid = _built_thread()
    threads.add_message(tid, "user", "ok do it")
    threads.add_message(tid, "assistant", "- QA TEST 3-email welcome sequence: [open it](#/deliverables?id=6101)\n\nI haven't written it again",
                        meta={"agent": 1, "status": "done", "goahead_ref": True, "deliverables_ref": []})
    out = agent._already_built(U, tid, "yes please")
    assert out and "6101" in out, out
