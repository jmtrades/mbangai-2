"""CLAUDE_CORRECTIONS_d108d5db item 3 (NEW-06, F-18): the goal path inserts found prospects through the same lead_search._save_lead as a
lead search, so the do-not-contact / erasure check (fail-closed) and the source / found_at / basis record apply; an erased profile returned
to a goal is never inserted or drafted; every goal opener ends with the opt-out line; a goal lead shows "Found on ..."."""
import json
import pytest
from operator_ai import tenancy, db, goals, prospect_scan, lead_search, erasure, threads
from tests.exec_fakes import tenant as _tenant, OWNER
pytestmark = pytest.mark.usefixtures("lead_auto_add_on")   # JI-04: these tests cover leads already in Leads (owner auto-add on); the default is tests/test_ji04_lead_auto_add_off.py

ROWS = [{"name": f"Coach {i}", "handle": f"coach{i}", "platform": "instagram", "url": f"https://instagram.com/coach{i}", "followers": "12k",
         "offer": "12-week programme", "fit": 70, "niche_match": True, "reasons": [f"online fitness coach, runs a free challenge #{i}"]} for i in range(3)]


@pytest.fixture(autouse=True)
def _mocks(monkeypatch):
    from operator_ai import paused_builds
    monkeypatch.setattr(paused_builds, "needs_confirm", lambda action: 0.0)
    monkeypatch.setattr(goals, "_search", lambda q, n=5: [{"title": f"R {q}", "url": "https://ex.org/1", "snippet": "s"}])
    monkeypatch.setattr(goals, "BACKOFF", lambda t: 0)
    monkeypatch.setattr(goals, "_web", lambda name, user, **a: (_ for _ in ()).throw(RuntimeError("no browser in tests")))
    monkeypatch.setattr(lead_search, "connected", lambda: True)
    monkeypatch.setattr(lead_search, "find", lambda text, n=None, user=None, save=True, **k: {
        "connected": True, "rows": [dict(r) for r in ROWS], "saved": [], "openers": [], "message": "", "label": lead_search.LABEL, "provider": "fake"})
    goals._INFLIGHT.clear()


def _drive():
    threads.init(); th = threads.create(OWNER, "goal")
    r = goals.start(OWNER, "Get me 3 booked calls from fitness coaches", thread_id=th)
    return goals.drive(r["id"])


def test_an_erased_profile_returned_to_a_goal_is_never_inserted_or_drafted():
    with tenancy.use(_tenant(fund=True)):
        erasure.suppress_profile("https://instagram.com/coach1", "test: erased")
        r = _drive()
        names = [x["name"] for x in db.q("SELECT name FROM leads WHERE source LIKE ?", (f"goal {r['id']}%",))]
        assert sorted(names) == ["Coach 0", "Coach 2"], names
        ops = goals.board(r["id"], "openers") or []
        assert ops and not any(o["name"] == "Coach 1" for o in ops), ops
        assert not db.q("SELECT 1 FROM queue WHERE recipient='Coach 1'")


def test_a_failed_suppression_check_fails_closed_on_the_goal_path(monkeypatch):
    def boom(*a, **k): raise RuntimeError("erasure store down")
    monkeypatch.setattr(erasure, "is_profile_erased", boom)
    with tenancy.use(_tenant(fund=True)):
        r = _drive()
        assert not db.q("SELECT 1 FROM leads WHERE source LIKE ?", (f"goal {r['id']}%",))
        p = [s for s in r["steps"] if s["tool"] == "prospects"][0]
        out = p["output"] if isinstance(p["output"], dict) else json.loads(p["output"] or "{}")
        assert out["found"] == 0 and "couldn't check the do-not-contact list" in out["note"], out


def test_every_goal_opener_ends_with_the_opt_out_line():
    with tenancy.use(_tenant(fund=True)):
        r = _drive()
        ops = goals.board(r["id"], "openers") or []
        assert ops
        for o in ops:
            assert o["body"].rstrip().endswith(lead_search.OPT_OUT), o["body"]


def test_a_goal_lead_carries_the_prospect_record_and_shows_found_on():
    with tenancy.use(_tenant(fund=True)):
        r = _drive()
        row = db.q("SELECT answers FROM leads WHERE source LIKE ? AND name='Coach 0'", (f"goal {r['id']}%",), one=True)
        a = json.loads(row["answers"])
        p = a["prospect"]
        assert p["basis"] == lead_search.BASIS and p["found_at"] > 0 and p["source_url"] == "https://instagram.com/coach0", p
        v = lead_search.lead_row_view(a)
        assert v["found_on"] == "Found on Instagram" and v["why"].startswith("online fitness coach"), v
        assert a.get("platform") == "instagram" and a.get("url") == "https://instagram.com/coach0"   # old goal keys kept
