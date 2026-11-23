"""CLAUDE_JUNIOR_ITEMS_d108d5db JI-04 (NJ-LIA, LB-12): found leads are only SUGGESTED until a member approves each one, unless the owner
turns on "Add found leads automatically" (workspace setting lead_search_auto_add, default OFF, Junior's sign-off). Suggested leads are
never picked up by outreach, goal steps or Autopilot; approving one re-runs the do-not-contact check (fail-closed) and records source,
found_at and basis; unused suggestions are purged after OPERATOR_SUGGESTED_LEAD_DAYS (default 90). Privacy carries the Art. 14 notice."""
import json, os, time, uuid
import pytest
from fastapi.testclient import TestClient
from operator_ai import app as A, tenancy, db, lead_search, prospect_finder, erasure, goals, threads, legal, lead_followups
from tests.exec_fakes import tenant as _tenant, OWNER

PW = "correct-horse-battery-1"
ROWS = [{"name": f"Coach {i} | Online Fitness Coach", "handle": f"coach{i}", "platform": "instagram", "url": f"https://instagram.com/coach{i}",
         "fit": 70, "niche_match": True, "reasons": ["online fitness coach"]} for i in range(3)]
PROFILE = {"offer": "12-week strength coaching for busy parents", "audience": "online fitness coaches", "what_you_sell": "coaching",
           "who_for": "online fitness coaches", "avatar": "online fitness coaches"}   # complete enough to draft openers (outreach_loop.member_voice)


@pytest.fixture
def ws(monkeypatch):
    with db.use(db.DB): db.init()
    t = f"ji4{uuid.uuid4().hex[:8]}"
    tenancy.provision(t, "JI4 Co (TEST DELETE ME)", "client", owner_username="boss", owner_password=PW)
    monkeypatch.setattr(prospect_finder, "find", lambda icp, plats, limit=10, enrich_pages=False, search=None: [dict(r) for r in ROWS])
    from operator_ai import member_context
    monkeypatch.setattr(member_context, "profile", lambda *a, **k: PROFILE)
    with tenancy.use(t):
        yield t


def _find(): return lead_search.find("find 3 online fitness coaches", n=3, user={"username": "boss"}, save=True, search_fn=lambda *a, **k: [])


def test_default_is_off_and_find_inserts_suggested_only_with_no_openers(ws):
    assert lead_search.auto_add() is False
    out = _find()
    st = {r["status"] for r in db.q("SELECT status FROM leads")}
    assert st == {"suggested"}, st
    assert out["openers"] == [] and not db.q("SELECT 1 FROM queue WHERE json_extract(meta,'$.lead_search')=1")
    assert "Suggested leads" in out["message"]


def test_outreach_and_follow_ups_never_pick_up_suggested_leads(ws):
    _find()
    ids = {r["id"] for r in db.q("SELECT id FROM leads WHERE status='suggested'")}
    assert ids
    assert not ids & {r["id"] for r in lead_followups.open_leads()}
    assert not ids & {r["id"] for r in lead_search.outreach_leads()}


def test_approving_runs_the_do_not_contact_check_fail_closed_and_records_the_basis(ws, monkeypatch):
    _find()
    rows = db.q("SELECT id, answers FROM leads WHERE status='suggested' ORDER BY id")
    erasure.suppress_profile(ROWS[1]["url"], "test: asked to stop")
    ok = lead_search.approve(rows[0]["id"], "boss")
    assert ok["status"] == "new", ok
    p = json.loads(db.q("SELECT answers FROM leads WHERE id=?", (rows[0]["id"],), one=True)["answers"])["prospect"]
    assert p["source_url"] == ROWS[0]["url"] and p["found_at"] and p["basis"] and p.get("approved_by") == "boss"
    no = lead_search.approve(rows[1]["id"], "boss")   # erased since it was suggested: refused, marked do not contact
    assert no["status"] == "do_not_contact", no
    monkeypatch.setattr(erasure, "is_profile_erased", lambda *a, **k: (_ for _ in ()).throw(RuntimeError("db down")))
    down = lead_search.approve(rows[2]["id"], "boss")   # can't check -> stays suggested (fail-closed)
    assert down["status"] == "suggested" and down.get("error"), down


def test_suggested_leads_are_purged_after_90_days(ws, monkeypatch):
    _find()
    old = db.q("SELECT id FROM leads ORDER BY id", one=True)["id"]
    db.x("UPDATE leads SET created=? WHERE id=?", (time.time() - 91 * 86400, old))
    n = lead_search.purge_suggested()
    assert n == 1 and not db.q("SELECT 1 FROM leads WHERE id=?", (old,))
    assert db.q("SELECT COUNT(*) n FROM leads WHERE status='suggested'", one=True)["n"] == 2
    monkeypatch.setenv("OPERATOR_SUGGESTED_LEAD_DAYS", "1")
    db.x("UPDATE leads SET created=?", (time.time() - 2 * 86400,))
    assert lead_search.purge_suggested() == 2


def test_turning_auto_add_on_restores_direct_insert_and_the_checks_still_run(ws, monkeypatch):
    monkeypatch.setattr(lead_search, "auto_add", lambda: True)
    erasure.suppress_profile(ROWS[0]["url"], "test: erased")
    out = _find()
    rows = db.q("SELECT name, status FROM leads ORDER BY id")
    assert [r["status"] for r in rows] == ["new", "new"] and not any(r["name"].startswith("Coach 0") for r in rows), rows
    assert len(out["openers"]) == 2


def test_the_goal_path_inserts_suggested_only_by_default(monkeypatch):
    monkeypatch.setattr(goals, "_search", lambda q, n=5: [])
    monkeypatch.setattr(goals, "BACKOFF", lambda t: 0)
    monkeypatch.setattr(goals, "_web", lambda *a, **k: (_ for _ in ()).throw(RuntimeError("no browser")))
    monkeypatch.setattr(lead_search, "connected", lambda: True)
    monkeypatch.setattr(lead_search, "find", lambda text, n=None, user=None, save=True, **k: {
        "connected": True, "rows": [dict(r) for r in ROWS], "saved": [], "openers": [], "message": "", "label": lead_search.LABEL, "provider": "fake"})
    from operator_ai import paused_builds
    monkeypatch.setattr(paused_builds, "needs_confirm", lambda action: 0.0)
    goals._INFLIGHT.clear()
    with tenancy.use(_tenant(fund=True)):
        threads.init(); th = threads.create(OWNER, "goal")
        r = goals.drive(goals.start(OWNER, "Get me 3 booked calls from fitness coaches", thread_id=th)["id"])
        st = {x["status"] for x in db.q("SELECT status FROM leads WHERE source LIKE ?", (f"goal {r['id']}%",))}
        assert st == {"suggested"}, st
        assert not (goals.board(r["id"], "openers") or []), "a goal must not draft openers for suggested leads"


def test_scheduled_refresh_uses_the_same_insert_path():
    import inspect
    from operator_ai import lead_search as L
    src = inspect.getsource(L)
    assert src.count("INSERT INTO leads") == 1   # _save_lead is the only insert: every path (find, goal, refresh) gets the setting


def test_privacy_has_the_lead_search_notice(monkeypatch):
    monkeypatch.setattr(legal, "_env", lambda k, d="": os.environ.get(k, d))
    with db.use(db.DB): db.init()
    t = TestClient(A.app).get("/privacy").text
    assert "<h2>Lead search</h2>" in t
    assert ("We use only public business information (such as a business name, public profile and public contact route), note where and when it "
            "was found, and let members choose whether to contact a business.") in t
    assert "we stop all contact from every MBang AI workspace as soon as someone asks. To object, email" in t
