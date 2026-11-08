"""Package 14: value-led follow-up, persisted lifecycle, cleaner role and reactivation (controlled, offline, DEMO fixtures only).

Each test binds its own workspace DB file, so every assertion is about exactly the leads written here. Nothing is sent: every draft
is a queue row in 'pending' (or 'blocked_guardrail'). Teaching basis: course/transcripts/1ipku3qx11.txt (cleaner role)."""
import importlib, json, time
import pytest
from operator_ai import db, lead_followups as LF, growth_systems as G, mbang, workers

DAY = 86400
NOW = time.time()

@pytest.fixture
def ws(tmp_path):
    p = tmp_path / "p14_ws.db"
    with db.use(p):
        db.init(); mbang.init(); workers.init(); LF._init(); G._init()
        yield p

def lead(name, email, days_old=10, status="new", answers=None, tier="warm"):
    return db.x("INSERT INTO leads(name,email,source,message,answers,score,tier,status,created,demo) VALUES(?,?,?,?,?,?,?,?,?,1)",
                (f"{name} (DEMO)", email, "qa", "", json.dumps(answers or {"bottleneck": "no-shows"}), 60, tier, status, NOW - days_old * DAY))

def asset(owner="owner", title="DEMO No-show fix: the three-step confirmation sequence", skill="copy", n=1):
    body = "# " + title + "\n\nA DEMO walkthrough of the confirmation, reminder and reschedule messages that cut no-shows for a coaching calendar, with timings."
    return [db.x("INSERT INTO deliverables(owner,skill,title,request,markdown,sources,meta,run_id,created,demo) VALUES(?,?,?,?,?,?,?,?,?,1)",
                 (owner, skill, f"{title} {i}" if n > 1 else title, "r", body, "[]", "{}", None, NOW - 5 * DAY + i)) for i in range(n)]

def fu_rows(lid=None):
    rows = db.q("SELECT * FROM queue WHERE agent='sales' AND (kind LIKE 'follow-up%' OR kind LIKE 'reactivation%') ORDER BY id")
    return [r for r in rows if lid is None or json.loads(r["meta"]).get("lead_id") == lid]

# ------------------------------------------------------------------ value-led: a real asset or a hold, never an empty chaser
def test_no_asset_means_held_with_reason_not_an_empty_chaser(ws):
    lid = lead("Ola Old", "ola@example.com")
    out = LF.sweep(3, NOW, owner="owner")
    assert out["drafted"] == 0 and fu_rows() == []
    assert out["held"] == [{"lead_id": lid, "reason": "no_asset"}] and out["skipped"]["no_asset"] == 1
    assert "no real asset" in LF.state(lid)["note"] and LF.state(lid)["status"] == "open"
    asset()   # the member builds something: the next sweep offers exactly that, and no draft anywhere says 'just checking'
    out = LF.sweep(3, NOW, owner="owner")
    assert out["drafted"] == 1
    r = fu_rows(lid)[0]; m = json.loads(r["meta"])
    assert r["status"] in db.OPEN and "DEMO No-show fix" in r["body"] and "just checking" not in r["body"].lower()
    assert m["asset_key"] == "deliverable:%d" % db.q("SELECT id FROM deliverables", one=True)["id"] and m["asset_kind"] == "deliverable"
    assert "attached" not in r["body"].lower()   # offered on reply, never claimed as attached
    assert LF.state(lid)["last_sent_key"] == m["asset_key"]

def test_each_followup_adds_a_different_asset_and_holds_when_exhausted(ws):
    lid = lead("Rae Repeat", "rae@example.com", days_old=30); ids = asset(n=2)
    def send_latest():   # the owner approves and a delivery record is written (what safe_deliver does) 10 days ago
        r = fu_rows(lid)[-1]; m = json.loads(r["meta"]); m["delivery"] = {"ok": True, "at": NOW - 10 * DAY, "text": "DEMO fake delivery"}
        db.x("UPDATE queue SET status='approved', decided=?, meta=? WHERE id=?", (NOW - 10 * DAY, json.dumps(m), r["id"]))
    assert LF.sweep(3, NOW - 12 * DAY, owner="owner")["drafted"] == 1; send_latest()
    assert LF.sweep(3, NOW - 6 * DAY, owner="owner")["drafted"] == 1; send_latest()
    keys = [json.loads(r["meta"])["asset_key"] for r in fu_rows(lid)]
    assert len(set(keys)) == 2 and set(keys) == {f"deliverable:{i}" for i in ids}
    out = LF.sweep(3, NOW, owner="owner")
    assert out["drafted"] == 0 and out["held"] == [{"lead_id": lid, "reason": "no_asset"}]   # nothing real left to add: hold, don't chase
    assert len(fu_rows(lid)) == 2

def test_profile_assets_and_resource_links_count_but_socials_do_not(ws):
    workers.put_profile("owner", {"assets": "DEMO 12-minute pricing video, case study pack", "links": "https://instagram.com/demo https://demo.example/free-guide"}, "owner")
    a = LF.assets("owner")
    assert [x["kind"] for x in a] == ["profile_asset", "profile_asset", "link"] and a[2]["title"] == "https://demo.example/free-guide"
    lid = lead("Pru Profile", "pru@example.com", answers={"bottleneck": "pricing"})
    assert LF.sweep(3, NOW, owner="owner")["drafted"] == 1
    assert "pricing video" in fu_rows(lid)[0]["body"]   # the most relevant real item to what the lead said

# ------------------------------------------------------------------ no multiplication
def test_stale_pending_draft_of_any_age_blocks_a_new_one(ws):
    lid = lead("Stan Stale", "stan@example.com", days_old=40); asset(n=3)
    assert LF.sweep(3, NOW - 30 * DAY, owner="owner")["drafted"] == 1
    for t in (NOW - 20 * DAY, NOW - 10 * DAY, NOW):   # the owner never decided; weeks pass; the old pending draft still blocks
        out = LF.sweep(3, t, owner="owner")
        assert out["drafted"] == 0 and out["skipped"].get("followup_waiting") == 1
    assert len(fu_rows(lid)) == 1
    assert G.reactivation_sweep("cleo", NOW)["drafted"] == 0   # and no other path drafts around it either

def test_unknown_prior_send_is_held_and_reported_never_replayed(ws):
    lid = lead("Uma Unknown", "uma@example.com", days_old=30); asset(n=2)
    assert LF.sweep(3, NOW - 20 * DAY, owner="owner")["drafted"] == 1
    qid = fu_rows(lid)[0]["id"]
    db.x("UPDATE queue SET status='approved', decided=? WHERE id=?", (NOW - 19 * DAY, qid))   # approved, but no delivery record was ever written
    for _ in range(2):
        out = LF.sweep(3, NOW, owner="owner")
        assert out["drafted"] == 0 and out["held"] == [{"lead_id": lid, "reason": "unknown_prior_send", "queue_ids": [qid]}]
    assert len(fu_rows(lid)) == 1 and "unknown prior send" in LF.state(lid)["note"]
    assert db.q("SELECT COUNT(*) n FROM audit WHERE action='followup_held_unknown_send'", one=True)["n"] >= 1
    G.assign_cleaner("cleo", older_than_days=7, now=NOW)   # the cleaner path cannot replay it either
    out = G.reactivation_sweep("cleo", NOW)
    assert out["drafted"] == 0 and len(fu_rows(lid)) == 1

# ------------------------------------------------------------------ lifecycle survives restarts
def test_lifecycle_persists_across_restart(ws):
    asset(n=3)
    a = lead("Rep Lied", "rep@example.com"); b = lead("Opt Out", "opt@example.com"); c = lead("Ope N", "open@example.com")
    LF.set_state(a, "replied", note="replied by phone"); LF.set_state(b, "opted_out", note="asked to stop")
    before = {k: dict(LF.state(k)) for k in (a, b)}
    importlib.reload(LF)   # a scheduler restart: new module state, same workspace DB
    for k in (a, b): assert dict(LF.state(k)) == before[k]
    out = LF.sweep(3, NOW, owner="owner")
    assert out["drafted"] == 1 and {json.loads(r["meta"])["lead_id"] for r in fu_rows()} == {c}
    assert {h["reason"] for h in out["held"]} == {"lifecycle:replied", "opted_out"}
    assert LF.lifecycle(db.q("SELECT * FROM leads WHERE id=?", (c,), one=True)) == "open"
    db.x("UPDATE leads SET status='booked' WHERE id=?", (c,))   # a booking on the lead row wins and is persisted
    assert LF.lifecycle(db.q("SELECT * FROM leads WHERE id=?", (c,), one=True)) == "booked" and LF.state(c)["status"] == "booked"
    with pytest.raises(ValueError): LF.set_state(c, "sent")

# ------------------------------------------------------------------ suppression in every path
def test_opted_out_cancelled_and_never_contact_are_suppressed_everywhere(ws, monkeypatch):
    from operator_ai.live.gcal import NEVER_INVITE
    from operator_ai import settings
    asset(n=4)
    o = lead("Opt Out", "optout@example.com", days_old=40, status="do_not_contact")
    k = lead("Can Celled", "cancel@example.com", days_old=40, status="cancelled")
    n = lead("Nev Er", sorted(NEVER_INVITE)[0], days_old=40)
    u = lead("Un Sub", "unsub@example.com", days_old=40); settings.put("ex_email_suppress", ["unsub@example.com"], "owner")
    s = lead("State Opt", "stateopt@example.com", days_old=40); LF.set_state(s, "opted_out")
    ok = lead("Fine Lead", "fine@example.com", days_old=40)
    out = LF.sweep(3, NOW, owner="owner")
    assert out["drafted"] == 1 and {json.loads(r["meta"])["lead_id"] for r in fu_rows()} == {ok}
    # o is closed by status, never even checked; the suppression list is part of never_contact (action_safety), so u reads as never_contact
    assert {h["lead_id"]: h["reason"] for h in out["held"]} == {k: "opted_out", n: "never_contact", u: "never_contact", s: "opted_out"}
    # cleaner path: none of them is neglected, none can be assigned, none gets a reactivation draft
    db.decide(fu_rows(ok)[0]["id"], "rejected", "owner")   # the owner rejects it; a month later nobody has touched 'ok' again
    got = G.assign_cleaner("cleo", older_than_days=7, now=NOW + 30 * DAY)
    assert got["assigned"] == [ok] and got["skipped"] == {"opted_out": 2, "never_contact": 2}   # k and s; n and u. o is closed by status
    LF.set_state(ok, "cleaner", owner="cleo"); db.x("UPDATE leads SET status='unsubscribed' WHERE id=?", (ok,))   # opts out AFTER the transfer
    assert G.reactivation_sweep("cleo", NOW)["drafted"] == 0 and len(fu_rows(ok)) == 1
    # growth_systems enrolment path (follow-up system steps) stops too
    G.build_followup({"username": "owner", "role": "owner", "id": 1}, "Build me a follow-up system")
    e = G.enroll({"id": s, "name": "State Opt", "email": "stateopt@example.com", "source": "t"})
    assert e and e["queued"] == []   # step 1 is not even queued for an opted-out lead
    G.tick(NOW + 2 * DAY)
    assert db.q("SELECT status FROM followup_enrollments WHERE email='stateopt@example.com'", one=True)["status"] == "stopped"
    assert db.q("SELECT COUNT(*) n FROM queue WHERE recipient IN ('stateopt@example.com','optout@example.com','cancel@example.com','unsub@example.com')", one=True)["n"] == 0

# ------------------------------------------------------------------ cleaner role (transcript 1ipku3qx11)
def test_cleaner_assignment_records_transfer_and_excludes_fresh_and_never_contact(ws):
    from operator_ai.live.gcal import NEVER_INVITE
    asset(n=4)
    fresh = lead("Fresh Lead", "fresh@example.com", days_old=5)
    worked = lead("Worked Lead", "worked@example.com", days_old=40)
    old = lead("Old Lead", "old@example.com", days_old=40)
    older = lead("Older Lead", "older@example.com", days_old=60)
    nev = lead("Never Lead", sorted(NEVER_INVITE)[0], days_old=60)
    rep = lead("Replied Lead", "rep@example.com", days_old=60, status="replied")
    # the closer worked 'worked' last week: a draft exists, approved and delivered
    assert LF.draft(db.q("SELECT * FROM leads WHERE id=?", (worked,), one=True), 3, NOW - 6 * DAY, owner="owner")["queue_id"]
    r = fu_rows(worked)[0]; m = json.loads(r["meta"]); m["delivery"] = {"ok": True, "at": NOW - 6 * DAY}
    db.x("UPDATE queue SET status='approved', decided=?, meta=? WHERE id=?", (NOW - 6 * DAY, json.dumps(m), r["id"]))
    got = G.assign_cleaner("cleo", older_than_days=21, now=NOW, by="owner")
    assert sorted(got["assigned"]) == sorted([old, older])
    assert got["skipped"] == {"fresh": 1, "owner_active": 1, "never_contact": 1}   # 'rep' is closed by status and never a candidate
    for t in got["transfers"]:
        assert t["from_owner"] and t["to_cleaner"] == "cleo" and t["transferred_at"] == NOW and "no owner activity for 21+ days" in t["reason"]
    rows = G.transfers("cleo")
    assert len(rows) == 2 and all(r["commission"].endswith("to cleo") and r["from_owner"] for r in rows)
    assert {LF.state(i)["status"] for i in (old, older)} == {"cleaner"} and {LF.state(i)["owner"] for i in (old, older)} == {"cleo"}
    assert LF.state(fresh) is None, LF.state(fresh)   # untouched fresh lead: no lifecycle row at all; it stays with the active setters/closers
    assert G.assign_cleaner("cleo", older_than_days=21, now=NOW)["assigned"] == []   # idempotent: already owned
    # the daily sweep leaves the cleaner's leads alone; the cleaner's reactivation sweep drafts for them (queue only)
    out = LF.sweep(3, NOW, owner="owner")
    assert out["skipped"].get("cleaner_owned") == 2 and all(json.loads(r["meta"])["lead_id"] not in (old, older) for r in fu_rows())
    re = G.reactivation_sweep("cleo", NOW)
    assert re["drafted"] == 2 and all(r["status"] in db.OPEN and r["kind"].startswith("reactivation") and json.loads(r["meta"])["cleaner"] == "cleo" for r in fu_rows(old) + fu_rows(older))
    assert db.q("SELECT COUNT(*) n FROM queue WHERE status='sent'", one=True)["n"] == 0
    # measured progression: re-engaged and booked after the transfer
    G.record_lead_outcome(old, "replied", by="cleo"); G.record_lead_outcome(older, "booked", by="cleo")
    p = G.cleaner_progress("cleo")
    assert p["assigned"] == 2 and p["drafted"] == 2 and p["re_engaged"] == 2 and p["booked"] == 1 and p["open"] == 0
    assert G.reactivation_sweep("cleo", NOW + DAY)["drafted"] == 0   # replied/booked leads are not chased again

def test_a_date_filter_alone_is_not_ownership(ws):
    asset(); old = lead("Old Lead", "old@example.com", days_old=40)
    assert G.neglected_leads(21, NOW)[0][0]["id"] == old   # the filter finds it ...
    assert G.transfers() == [] and (LF.state(old) or {}).get("status") != "cleaner"   # ... but nothing owns it until a transfer is recorded
    assert G.reactivation_sweep("cleo", NOW)["checked"] == 0
    with pytest.raises(ValueError): G.assign_cleaner("", 21, NOW)

# ------------------------------------------------------------------ isolation
def test_two_members_leads_and_lifecycles_are_isolated(tmp_path):
    p1, p2 = tmp_path / "m1.db", tmp_path / "m2.db"
    with db.use(p1):
        db.init(); mbang.init(); LF._init(); asset(owner="m1")
        a = lead("Member One Lead", "one@example.com", days_old=30)
        LF.set_state(a, "opted_out")
        G.assign_cleaner("cleo1", 7, NOW)
    with db.use(p2):
        db.init(); mbang.init(); LF._init(); asset(owner="m2")
        b = lead("Member Two Lead", "two@example.com", days_old=30)
        assert LF.state(a) is None and LF.state(b) is None               # member one's opted_out row is not here (even though the ids coincide)
        with db.use(p1): assert LF.state(a)["status"] == "opted_out"     # ... it still exists where it was written
        assert G.transfers() == [] and LF.assets("m1") == []           # neither are their transfers or assets
        out = LF.sweep(3, NOW, owner="m2")
        assert out["checked"] == 1 and out["drafted"] == 1 and {r["recipient"] for r in fu_rows()} == {"two@example.com"}
    with db.use(p1):
        assert LF.state(a)["status"] == "opted_out" and fu_rows() == [] and G.transfers() == []
        assert LF.sweep(3, NOW, owner="m1")["drafted"] == 0
