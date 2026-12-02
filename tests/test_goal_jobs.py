"""Independent autonomy review of cdf49f73 (items 1-4) for operator_ai/goal_engine.py + operator_ai/goal_jobs.py.

  1  every job has its OWN outcome and plan (ads launch, follow-ups, onboarding roadmap, accountability, fulfilment, reporting); a goal
     that mentions bookings or calls is never planned as qualification; a job with no plan (VSL, organic content) is refused with
     "not built" before any goal row exists. Each job is then run to its honest end state: success is only ever a read-back.
  2  every plan step cites chunk ids from the knowledge pack. verify_citations fails a missing id and a step with only artifact refs
     (flw_...). test_real_pack_* opens the REAL pack under data/ read-only (not a tmp store) and resolves every cited id in it.
  3  an open question is ONE clear, answerable question with how to answer it, and the plan is never empty (a labelled draft).
  4  send / spend gates are untouched: an ad launch creates nothing until the owner approves its spend card.

Offline: model off, DEMO / PRACTICE accounts only, no network, nothing sent."""
import json, os, time, uuid
from pathlib import Path
import pytest
from operator_ai import tenancy, db, goals, goal_engine as GE, goal_adapters as GA, goal_jobs as GJ, index, corpus
from tests.exec_fakes import tenant, OWNER
from tests.test_goal_scenarios import physio, pottery, adapter

QUAL_ONLY = {"qualify_design", "crm_mapping", "crm_field", "build_flow", "validate_flow", "prepare_slots", "await_go_live", "follow_updates"}
JOBS = {   # goal text (each one talks about bookings / calls / clients, which used to pull it onto the qualification plan) -> outcome, a step kind only that job has
    "ads_launch": ("Launch a £20/day Meta ads test to https://dadfit.example/apply to get more booked calls", "ads_card"),
    "followup_lifecycle": ("Follow up with my leads who haven't replied in 3 days so more of them book a call", "fu_sweep"),
    "onboarding_roadmap": ("Build my client onboarding roadmap so new clients book their kickoff call", "ob_roadmap"),
    "accountability": ("Hold me accountable every week on outreach and booked calls", "acct_status"),
    "fulfilment": ("Fulfilment plan for client Acme Physio so their appointments funnel gets delivered", "ful_state"),
    "reporting": ("Send me a weekly report on my KPIs: leads, booked calls and cash", "rep_deliver"),
}


@pytest.fixture(autouse=True)
def _clean():
    goals._INFLIGHT.clear(); GJ._CITES.clear()
    yield
    for n in list(GA._REG): GA.unregister(n)
    GJ._CITES.clear()


def kinds(v): return [s["kind"] for s in v["plan"]["steps"]]
def status(v): return {s["kind"]: s["status"] for s in v["plan"]["steps"]}
def crit(v): return {c["id"]: c for c in v["evaluation"]["criteria"]}


# ======================================================================================================== 1. one outcome + plan per job
@pytest.mark.parametrize("outcome", list(JOBS))
def test_each_job_gets_its_own_outcome_and_plan_never_the_qualification_template(outcome):
    text, own_kind = JOBS[outcome]
    with tenancy.use(tenant()):
        adapter("physio-J", physio())
        v = GE.intake(OWNER, {"outcome": text, "adapter": "physio-J"})
        assert v["outcome"] == outcome and v["plan"]["outcome"] == outcome and v["plan"]["outcome_label"] == GJ.OUTCOMES[outcome], (v["outcome"], v["questions"])
        ks = kinds(v)
        assert own_kind in ks and not (QUAL_ONLY & set(ks)), ks                      # this job's steps, none of qualification's
        assert {c["id"] for c in v["plan"]["success_criteria"]} == {c["id"] for c in GJ.criteria(outcome)}
        assert v["plan"]["strategy"]["chosen"] and v["plan"]["strategy"]["rejected"]
        assert any(b["boundary"] == "never" and "sending, publishing, booking or spending" in b["covers"] for b in v["plan"]["approval_boundaries"])


def test_job_words_win_over_result_words_and_the_two_original_outcomes_still_classify():
    assert GE._classify("Qualify my inbound enquiries and book assessments, then follow up")[0] == "inbound_qualification"
    assert GE._classify("book 10 discovery calls a month")[0] == "inbound_qualification"
    assert GE._classify("Run a webinar for my warm list, no paid ads")[0] == "webinar_funnel"
    assert GE._classify("Run paid ads to my booking page")[0] == "ads_launch"
    assert GE._classify("weekly report and follow-ups for my leads") == (None, ["followup_lifecycle", "reporting"])   # two jobs: one question, never a guess
    assert GE._classify("grow my business") == (None, "none")
    assert GE._classify("anything", "reporting") == ("reporting", None)              # an explicit, known outcome_type is honoured


@pytest.mark.parametrize("text,outcome,own_kind", [   # Linux review of b789e869, item 1: "enquir..." says who the job is for, it is not the qualification job
    ("Follow up people who enquired last month but never booked", "followup_lifecycle", "fu_sweep"),
    ("Follow up with everyone who enquired about my physio assessments", "followup_lifecycle", "fu_sweep"),
    ("Follow up with qualified leads who haven't replied", "followup_lifecycle", "fu_sweep"),
    ("Send me a weekly report of enquiries and bookings", "reporting", "rep_deliver"),
    ("Weekly report of inbound leads, enquiries and booked calls", "reporting", "rep_deliver"),
])
def test_a_named_job_keeps_its_own_outcome_when_the_goal_also_says_enquiries(text, outcome, own_kind):
    assert GE._classify(text) == (outcome, None)
    with tenancy.use(tenant()):
        adapter("physio-J", physio())
        v = GE.intake(OWNER, {"outcome": text, "adapter": "physio-J"})
        assert v["outcome"] == outcome and v["plan"]["outcome"] == outcome, (v["outcome"], v["questions"])
        assert own_kind in kinds(v) and not (QUAL_ONLY & set(kinds(v))), kinds(v)


def test_the_qualification_job_is_still_taken_when_it_is_named_and_an_unbuilt_job_is_never_run_as_qualification():
    assert GE._classify("Qualify my inbound enquiries and prepare assessment bookings") == ("inbound_qualification", None)
    assert GE._classify("Handle my inbound enquiries") == ("inbound_qualification", None)          # no other job named: enquiries alone still mean qualification
    assert GE._classify("Qualification of new enquiries, then a weekly report") == ("inbound_qualification", None)   # its plan carries its own evaluation
    with pytest.raises(GE.NotBuilt): GE._classify("Write me a VSL for people who enquired")


@pytest.mark.parametrize("text,word", [("Write and build me a VSL for my coaching offer to get more booked calls", "VSL"),
                                       ("Plan my organic content: 30 Instagram posts and reels", "organic content")])
def test_a_job_with_no_plan_is_refused_as_not_built_before_any_goal_row(text, word):
    with tenancy.use(tenant()):
        adapter("physio-J", physio()); GE.init()
        with pytest.raises(GE.NotBuilt) as e: GE.intake(OWNER, {"outcome": text, "adapter": "physio-J"})
        assert str(e.value).startswith("Not built:") and word in str(e.value) and "nothing was started" in str(e.value)
        assert db.q("SELECT COUNT(*) n FROM ge_goals", one=True)["n"] == 0 and db.q("SELECT COUNT(*) n FROM goal_runs", one=True)["n"] == 0
        with pytest.raises(GE.NotBuilt): GE.intake(OWNER, {"outcome": "Do it", "outcome_type": "vsl", "adapter": "physio-J"})
        with pytest.raises(GE.GoalError): GE.intake(OWNER, {"outcome": "Do it", "outcome_type": "made_up_job", "adapter": "physio-J"})
        assert db.q("SELECT COUNT(*) n FROM ge_goals", one=True)["n"] == 0
        # a built job that also names an unbuilt one: the built job runs, and the plan says plainly what it does NOT cover
        v = GE.intake(OWNER, {"outcome": "Launch £20/day Meta ads to https://x.example/a and write a VSL", "adapter": "physio-J"})
        assert v["outcome"] == "ads_launch" and v["plan"]["not_built"] and "VSL" in v["plan"]["not_built"][0]


# ======================================================================================================== each job run to its honest end
def test_reporting_runs_to_a_saved_report_read_back_with_sourced_numbers_and_nothing_sent():
    with tenancy.use(tenant()):
        adapter("physio-J", physio())
        v = GE.intake(OWNER, {"outcome": JOBS["reporting"][0], "adapter": "physio-J"}); gid = v["id"]
        assert not v["approvals_needed"]                                              # reading numbers and saving a report needs no approval
        GE.drive(gid); v = GE.view(OWNER, gid)
        assert v["status"] == "completed" and all(s == "done" for s in status(v).values()), (v["status"], status(v), v["evaluation"])
        assert all(c["met"] for c in crit(v).values())
        rows = db.q("SELECT * FROM deliverables WHERE owner='boss' AND skill='report'")
        assert len(rows) == 1 and v["evaluation"]["counts"]["deliverable_id"] == rows[0]["id"]
        nums = json.loads(rows[0]["meta"])["numbers"]
        assert nums and all(n.get("source") for n in nums)
        assert not db.q("SELECT id FROM queue WHERE status IN ('sent','delivered')")
        # a second goal the same week reuses the report: still one deliverable, never a duplicate
        g2 = GE.intake(OWNER, {"outcome": JOBS["reporting"][0], "adapter": "physio-J"})["id"]; GE.drive(g2)
        assert GE.view(OWNER, g2)["status"] == "completed" and len(db.q("SELECT id FROM deliverables WHERE owner='boss' AND skill='report'")) == 1


def test_followups_with_no_leads_is_incomplete_not_a_success_and_with_a_stale_lead_drafts_only():
    with tenancy.use(tenant()):
        adapter("physio-J", physio())
        gid = GE.intake(OWNER, {"outcome": JOBS["followup_lifecycle"][0], "adapter": "physio-J"})["id"]
        GE.drive(gid); v = GE.view(OWNER, gid)
        assert status(v)["fu_leads"] == "done" and status(v)["fu_sweep"] == "waiting_approval" and v["status"] in ("awaiting_approval", "waiting")
        assert db.q("SELECT COUNT(*) n FROM queue", one=True)["n"] == 0             # drafting acts for the member: it waits for the plan approval
        GE.approve_plan(OWNER, gid, 1); GE.drive(gid); v = GE.view(OWNER, gid)
        assert v["status"] == "incomplete" and crit(v)["d_leads"]["met"] is False and "0 open lead" in crit(v)["d_leads"]["evidence"]
        assert any("no open leads" in o for o in v["evaluation"]["remaining_obligations"])
        # one lead, first contact 6 days ago, and one real asset to offer
        from operator_ai import mbang
        mbang.init()
        lid = db.x("INSERT INTO leads(name,email,source,message,answers,score,tier,status,created,demo) VALUES(?,?,?,?,?,?,?,?,?,1)",
                   ("Demo Lead Old", "old@acme-leads.co.uk", "qa", "", json.dumps({"revenue": "10k"}), 60, "warm", "new", time.time() - 6 * 86400))
        mbang.save("boss", "webinar", "DEMO Calm pets training outline", "build my webinar", "# DEMO Calm pets training\n\nA 40-minute DEMO training with the week-one checklist.", [], {"demo": True}, None, True)
        g2 = GE.intake(OWNER, {"outcome": JOBS["followup_lifecycle"][0], "adapter": "physio-J"})["id"]
        GE.approve_plan(OWNER, g2, 1); GE.drive(g2); v = GE.view(OWNER, g2)
        c = v["evaluation"]["counts"]
        assert c["open_leads"] == 1 and c["checked"] == 1 and c["sent"] == 0 and c["drafted"] + c["held"] + sum(c["skipped"].values()) >= 1, c
        rows = [dict(r) for r in db.q("SELECT * FROM queue")]
        assert all(r["status"] in ("pending", "blocked_guardrail") for r in rows)     # drafts only
        assert crit(v)["d_pending"]["met"] and crit(v)["d_accounted"]["met"]
        if c["drafted"]:
            assert json.loads(rows[0]["meta"])["lead_id"] == lid and v["status"] == "completed"
            assert any("approve or edit 1 follow-up draft" in o for o in v["evaluation"]["remaining_obligations"])


def test_onboarding_roadmap_is_built_from_the_members_answers_and_missing_intake_is_not_a_success():
    from operator_ai import workers
    with tenancy.use(tenant()):
        adapter("physio-J", physio()); workers.init()
        gid = GE.intake(OWNER, {"outcome": JOBS["onboarding_roadmap"][0], "adapter": "physio-J"})["id"]
        GE.drive(gid); v = GE.view(OWNER, gid)
        assert status(v)["ob_roadmap"] == "done" and status(v)["ob_readback"] == "done"
        it = GE._item(gid, "ob:roadmap")
        assert it["roadmap"]["phases"] and GE._h(it["roadmap"]) == it["hash"] and (GE.artifact_dir(gid) / "roadmap.md").exists()
        assert crit(v)["d_roadmap"]["met"] and crit(v)["d_blocked"]["met"]
        assert it["roadmap"]["missing"] and crit(v)["d_intake"]["met"] is False and v["status"] == "incomplete"   # nothing answered yet: said, not hidden
        assert any(o.startswith("finish the intake") for o in v["evaluation"]["remaining_obligations"])
        assert all(p.get("blocked_reason") for p in it["roadmap"]["phases"] if p["status"] == "blocked")


def test_accountability_nudges_in_app_once_for_a_missed_week_and_completes_only_after_a_real_checkin():
    from operator_ai import member_journey as MJ, notifications, workers
    with tenancy.use(tenant()):
        adapter("physio-J", physio()); workers.init()
        gid = GE.intake(OWNER, {"outcome": JOBS["accountability"][0], "adapter": "physio-J"})["id"]
        GE.drive(gid); v = GE.view(OWNER, gid)
        assert v["status"] == "incomplete" and crit(v)["d_checked_in"]["met"] is False and crit(v)["d_nudge"]["met"] and crit(v)["d_no_record"]["met"]
        bell = [n for n in notifications.items("boss") if n.get("title") == GJ.NUDGE_TITLE]
        assert len(bell) == 1 and db.q("SELECT COUNT(*) n FROM queue", one=True)["n"] == 0      # in the app only; nothing queued to send
        g2 = GE.intake(OWNER, {"outcome": JOBS["accountability"][0], "adapter": "physio-J"})["id"]; GE.drive(g2)
        assert len([n for n in notifications.items("boss") if n.get("title") == GJ.NUDGE_TITLE]) == 1   # one nudge per week, not one per goal
        MJ.checkin("boss", {"outreach": 40, "conversations": 6, "booked": 2, "shown": 2, "closed": 1, "cash": 450, "mood": 4})
        g3 = GE.intake(OWNER, {"outcome": JOBS["accountability"][0], "adapter": "physio-J"})["id"]; GE.drive(g3); v = GE.view(OWNER, g3)
        assert crit(v)["d_checked_in"]["met"] and v["evaluation"]["counts"]["nudged"] is False and v["status"] == "completed", (v["status"], v["evaluation"])


def test_fulfilment_asks_whose_it_is_then_plans_and_never_calls_a_plan_done():
    from operator_ai import fulfilment_state as FS
    with tenancy.use(tenant()):
        adapter("physio-J", physio())
        v = GE.intake(OWNER, {"outcome": "Run fulfilment for my newest client", "adapter": "physio-J"}); gid = v["id"]
        assert v["status"] == "needs_input" and v["question"]["id"] == "q_client" and v["question"]["answer_with"] == "text"
        assert v["plan"]["state"] == "draft_needs_input" and "ful_state" in kinds(v)            # a draft of THIS job's plan, not an empty plan
        with pytest.raises(GE.GoalError): GE.answer(OWNER, gid, "q_client", text="  ")
        v = GE.answer(OWNER, gid, "q_client", text="Acme Physio")
        assert v["plan"]["version"] == 1 and v["plan"]["binding"]["client"] == "Acme Physio"
        GE.drive(gid); v = GE.view(OWNER, gid)
        tasks = FS.tasks_for("Acme Physio", OWNER)
        assert tasks and all(t["state"] == "planned" for t in tasks)
        assert v["status"] == "incomplete" and crit(v)["d_planned"]["met"] and crit(v)["d_done_rule"]["met"] and crit(v)["d_all_done"]["met"] is False
        assert "everything is plan" in crit(v)["d_all_done"]["evidence"]
        # a task marked done WITHOUT its artifact and read-back fails the state check: the goal can never report it as a result
        db.x("UPDATE ful_tasks SET state='done' WHERE id=?", (tasks[0]["id"],))
        g2 = GE.intake(OWNER, {"outcome": JOBS["fulfilment"][0], "adapter": "physio-J"})["id"]; GE.drive(g2); v = GE.view(OWNER, g2)
        assert status(v)["ful_state"] == "blocked" and crit(v)["d_done_rule"]["met"] is False and v["status"] in ("partial", "incomplete")
        assert len(FS.tasks_for("Acme Physio", OWNER)) == len(tasks)                              # the second goal did not plan the client twice


@pytest.fixture
def meta_practice(monkeypatch, tmp_path):
    """The PRACTICE Meta account behind a transport that fails anything else; launches run inline."""
    import httpx
    from operator_ai import meta_ads, meta_graph
    from operator_ai.live import net
    net.set_sleep(lambda s: None); monkeypatch.setattr(meta_ads, "SYNC", True)
    fake = meta_graph.PracticeGraph(); meta_graph._PRACTICE = fake
    net.set_transport(httpx.MockTransport(lambda r: httpx.Response(599)))
    imgs = []
    for i in range(2):
        p = tmp_path / f"pack{i}.png"; p.write_bytes(b"\x89PNG ad pack " + uuid.uuid4().bytes); imgs.append(str(p))
    yield {"fake": fake, "imgs": imgs}
    net.set_sleep(None); net.set_transport(None); meta_graph._PRACTICE = None


def test_ads_launch_asks_for_the_budget_holds_at_the_spend_card_and_launches_only_on_the_owners_tap(meta_practice, monkeypatch):
    from operator_ai import agent_meta as AM, meta_ads
    fake = meta_practice["fake"]
    pack = [{"kind": "image", "path": meta_practice["imgs"][i], "thumb": None, "headline": f"Strong in 20 minutes ({i + 1})", "text": "Book a free call",
             "cta": "BOOK_NOW", "preview_url": f"/api/assistant/creatives/pack{i}.png", "job": f"pack{i}"} for i in range(2)]
    with tenancy.use(tenant()):
        adapter("physio-J", physio())
        # no budget in the goal: ONE question, never a default spend
        v = GE.intake(OWNER, {"outcome": "Launch Meta ads to https://dadfit.example/apply", "adapter": "physio-J"}); gid = v["id"]
        assert v["status"] == "needs_input" and v["question"]["id"] == "q_ads_budget" and "ads_card" in kinds(v)
        with pytest.raises(GE.GoalError): GE.answer(OWNER, gid, "q_ads_budget", text="a sensible amount")
        v = GE.answer(OWNER, gid, "q_ads_budget", text="£20/day for 7 days")
        assert v["plan"]["version"] == 1 and v["plan"]["binding"]["ads_daily"] == 20.0 and v["plan"]["binding"]["ad_account_mode"] == "practice"
        # no finished creative: that branch stops, nothing is proposed, the goal is not a success
        monkeypatch.setattr(AM, "creative_inputs", lambda tid, user, job_ids=None, limit=4: [])
        GE.approve_plan(OWNER, gid, 1); GE.drive(gid); v = GE.view(OWNER, gid)
        assert status(v)["ads_creatives"] == "blocked" and status(v)["ads_card"] != "done" and v["status"] in ("partial", "incomplete")
        assert not db.q("SELECT name FROM sqlite_master WHERE name='meta_actions'") or db.q("SELECT COUNT(*) n FROM meta_actions", one=True)["n"] == 0
        assert fake.requests == [] and crit(v)["d_tap"]["met"] is False
        # with creatives: spec built, then the card step waits for the plan approval; approving the PLAN still launches nothing
        monkeypatch.setattr(AM, "creative_inputs", lambda tid, user, job_ids=None, limit=4: list(pack))
        g2 = GE.intake(OWNER, {"outcome": JOBS["ads_launch"][0], "adapter": "physio-J"})["id"]
        GE.drive(g2); v = GE.view(OWNER, g2)
        assert status(v)["ads_spec"] == "done" and status(v)["ads_card"] == "waiting_approval" and db.q("SELECT COUNT(*) n FROM meta_actions", one=True)["n"] == 0
        GE.approve_plan(OWNER, g2, 1); GE.drive(g2); v = GE.view(OWNER, g2)
        act = db.q("SELECT * FROM meta_actions", one=True)
        assert status(v)["ads_card"] == "done" and status(v)["ads_follow"] == "waiting_approval" and v["status"] == "awaiting_approval" and v["evaluation"] is None   # B-06b: the spend card is open
        assert act["status"] == "awaiting" and db.q("SELECT status FROM queue WHERE id=?", (act["qid"],), one=True)["status"] == "pending"
        summ = json.loads(act["summary"]); assert summ["daily_txt"] == "£20/day" and summ["max_total_txt"] and summ["end_txt"]
        assert fake.requests == []                                                    # the ad account is untouched: the spend gate held
        GE.drive(g2); assert db.q("SELECT COUNT(*) n FROM meta_actions", one=True)["n"] == 1   # re-running never queues a second card
        # the owner approves the spend card itself: one launch, built paused, then read back
        meta_ads.decide(act["id"], "approved", OWNER)
        assert db.q("SELECT status FROM meta_actions WHERE id=?", (act["id"],), one=True)["status"] == "done"
        GE.drive(g2, at=time.time() + 120); v = GE.view(OWNER, g2)
        camps = [x for x in fake.requests if x["method"] == "POST" and x["path"].endswith("campaigns")]
        assert len(camps) == 1 and camps[0]["args"]["status"] == "PAUSED"
        assert v["status"] == "completed" and all(c["met"] for c in crit(v).values()), (v["status"], v["evaluation"])
        assert crit(v)["d_tap"]["evidence"] == "approved by boss" and v["evaluation"]["counts"]["campaigns_read_back"] == 1


def test_a_rejected_spend_card_launches_nothing_and_the_goal_says_so(meta_practice, monkeypatch):
    from operator_ai import agent_meta as AM, meta_ads
    fake = meta_practice["fake"]
    pack = [{"kind": "image", "path": meta_practice["imgs"][0], "thumb": None, "headline": "Strong in 20 minutes", "text": "Book a free call", "cta": "BOOK_NOW",
             "preview_url": "/api/assistant/creatives/pack0.png", "job": "pack0"}]
    monkeypatch.setattr(AM, "creative_inputs", lambda tid, user, job_ids=None, limit=4: list(pack))
    with tenancy.use(tenant()):
        adapter("physio-J", physio())
        gid = GE.intake(OWNER, {"outcome": JOBS["ads_launch"][0], "adapter": "physio-J"})["id"]
        GE.approve_plan(OWNER, gid, 1); GE.drive(gid)
        act = db.q("SELECT * FROM meta_actions", one=True)
        meta_ads.decide(act["id"], "rejected", OWNER)
        GE.drive(gid, at=time.time() + 120); v = GE.view(OWNER, gid)
        assert fake.requests == [] and v["status"] == "incomplete" and crit(v)["d_tap"]["met"] is False and crit(v)["d_readback"]["met"] is False
        assert any("no ad was launched and nothing was spent" in o for o in v["evaluation"]["remaining_obligations"])


# ======================================================================================================== 3. webinar: one answerable question, never an empty plan
PW = "goal-jobs-test-password-1"
EP = "/api/mbang/goals/engine"

@pytest.fixture(scope="module")
def http():
    from fastapi.testclient import TestClient
    from operator_ai import buyer
    from operator_ai.app import app
    boot = TestClient(app); boot.__enter__()
    buyer._RL.clear()
    c = TestClient(app, raise_server_exceptions=False); c.__enter__()
    r = c.post("/api/signup", json={"invite": buyer.new_invite("goaljobs", 7, "test"), "business": "Clay Corner Pottery DEMO", "display": "Boss J",
                                    "username": "goaljobs-boss", "password": PW, "accept_terms": True})
    assert r.status_code == 200, r.text
    yield c


def test_http_webinar_without_a_date_returns_one_answerable_question_and_a_draft_plan(http):
    adapter("pottery-J", pottery())
    r = http.post(EP, json={"outcome": "Plan a webinar funnel for my beginners pottery course", "adapter": "pottery-J"}); assert r.status_code == 200, r.text
    v = r.json(); gid = v["id"]
    assert v["status"] == "needs_input" and v["outcome"] == "webinar_funnel" and len(v["questions"]) == 1
    q = v["question"]
    assert q["id"] == "q_event_start" and "date, time and time zone" in q["text"] and q["example"] and q["answer_with"] == "text"
    # (a member workspace sees the route under its member-facing alias; the path given is used as-is below and must work)
    assert q["how"]["method"] == "POST" and q["how"]["path"].endswith(f"/goals/engine/{gid}/answer") and q["how"]["body"] == {"question": "q_event_start", "text": q["example"]}
    p = v["plan"]
    assert p is not None and p["state"] == "draft_needs_input" and p["version"] == 0 and p["outcome"] == "webinar_funnel"
    assert {"schedule", "build_event", "lifecycle", "evaluate"} <= {s["kind"] for s in p["steps"]} and all(s["status"] == "planned" for s in p["steps"])
    assert p["blocked_on"]["question"] == "q_event_start" and v["version"] == 0 and not v["approvals_needed"]
    assert http.get(f"{EP}/{gid}").json()["plan"]["state"] == "draft_needs_input"       # the same on every read, not only at intake
    # an unreadable answer is refused with how to fix it; the example answer (in the future) unblocks a real plan version
    assert http.post(f"{EP}/{gid}/answer", json={"question": "q_event_start", "text": "sometime soon"}).status_code == 400
    import datetime as dt
    when = (dt.date.today() + dt.timedelta(days=9)).isoformat() + " 19:00 Europe/London"
    r = http.post(q["how"]["path"], json={"question": "q_event_start", "text": when}); assert r.status_code == 200, r.text
    v = r.json()
    assert v["status"] != "needs_input" and v["question"] is None and v["plan"]["version"] == 1 and v["plan"]["state"] == "proposed" and v["plan"]["binding"]["event_start"]


def test_http_unbuilt_job_is_422_not_built_and_a_job_goal_runs_its_own_plan(http):
    adapter("pottery-J", pottery())
    n0 = len(http.get(EP).json()["goals"])
    for text in ("Write me a VSL to get more booked calls", "Plan organic content posts for Instagram"):
        r = http.post(EP, json={"outcome": text, "adapter": "pottery-J"})
        assert r.status_code == 422 and r.json()["detail"].startswith("Not built:"), (r.status_code, r.text)
    assert len(http.get(EP).json()["goals"]) == n0                                   # refused: no goal was recorded
    r = http.post(EP, json={"outcome": JOBS["reporting"][0], "adapter": "pottery-J"}); assert r.status_code == 200, r.text
    gid = r.json()["id"]; assert r.json()["outcome"] == "reporting"
    v = http.post(f"{EP}/{gid}/run").json()
    assert v["status"] == "completed" and v["plan"]["outcome"] == "reporting" and v["evaluation"]["status"] == "met"
    assert not (QUAL_ONLY & {s["kind"] for s in v["plan"]["steps"]})


# ======================================================================================================== 2. citations
def _fixture_index(tmp_path, monkeypatch):
    """A small real index (same class and search as production) with one passage per step topic, under a licensed root."""
    root = str(tmp_path / "licensed").replace("\\", "/") + "/"
    chunks = [corpus.Chunk(id=f"fixture:lesson-{i}#1", doc_id=f"fixture:lesson-{i}", kind="transcript", title=f"Lesson {i}: {q[:30]}", path=f"{root}lesson-{i}.txt",
                           line_start=1, line_end=9, text=(q + ". ") * 3 + "This lesson explains the order of the steps and what to check before moving on.", quality="ok")
              for i, q in enumerate(sorted(set(GJ.TOPICS.values())))]
    ix = index.Index(chunks); ix.sig = "fixture0001"
    monkeypatch.setattr(index, "_INDEX", ix); monkeypatch.setattr(GJ, "_licensed_roots", lambda: (root,))
    return ix, {c.id for c in chunks}


def test_every_step_cites_chunk_ids_that_resolve_and_missing_or_artifact_only_refs_fail(tmp_path, monkeypatch):
    ix, ids = _fixture_index(tmp_path, monkeypatch)
    with tenancy.use(tenant()):
        adapter("physio-J", physio()); adapter("pottery-J", pottery())
        plans = [GE.intake(OWNER, {"outcome": t, "adapter": "physio-J"})["plan"] for t, _ in JOBS.values()]
        plans.append(GE.intake(OWNER, {"outcome": "Qualify my inbound enquiries for assessments", "adapter": "physio-J"})["plan"])
        plans.append(GE.intake(OWNER, {"outcome": "Plan a webinar funnel for my pottery course", "adapter": "pottery-J"})["plan"])   # a draft plan (date question open) is cited too
        for p in plans:
            assert p["knowledge"]["status"] == "ok" and p["knowledge"]["pack"] == "kbpack_fixture0001" and p["knowledge"]["steps_cited"] == len(p["steps"])
            assert all(s["cites"] and all(c["chunk_id"] in ids and c["title"] and c["kind"] in ("lesson", "SOP") for c in s["cites"]) for s in p["steps"]), p["outcome"]
            assert GJ.verify_citations(p, ids.__contains__) == []
        p = json.loads(json.dumps(plans[0]))
        p["steps"][0]["cites"] = [{"chunk_id": "flw_0a1b2c3d"}]                       # an artifact ref is not a citation
        p["steps"][1]["cites"] = [{"chunk_id": "fixture:lesson-9999#1"}]              # an id that is not in the pack
        p["steps"][2]["cites"] = []
        bad = GJ.verify_citations(p, ids.__contains__)
        assert any(b.startswith(p["steps"][0]["id"] + ": only artifact refs") for b in bad)
        assert any(b == f"{p['steps'][1]['id']}: fixture:lesson-9999#1 is not in the pack" for b in bad)
        assert any(b == f"{p['steps'][2]['id']}: no citation" for b in bad) and len(bad) == 3


def test_a_full_pack_plan_names_its_signature_and_every_cite_is_looked_up_in_the_open_index(tmp_path, monkeypatch):
    ix, ids = _fixture_index(tmp_path, monkeypatch)
    with tenancy.use(tenant()):
        adapter("physio-J", physio())
        k = GE.intake(OWNER, {"outcome": JOBS["reporting"][0], "adapter": "physio-J"})["plan"]["knowledge"]
    assert k["pack"] == "kbpack_fixture0001" and k["sig"] == "fixture0001" and k["scope"] == "full" and "scope_note" not in k
    assert k["cites_resolved_in"] == k["pack"] and k["cites"] >= k["steps"] and k["cites_dropped"] == 0 and "fixture0001" in k["note"]
    assert GJ.has_chunk(ix, "fixture:lesson-0#1") and not GJ.has_chunk(ix, "fixture:lesson-0#2") and not GJ.has_chunk(ix, "4efllssh61#22")
    assert not GJ.has_chunk(ix, "") and not GJ.has_chunk(ix, "flw_0a1b2c3d")


def test_the_course_only_index_is_named_with_its_own_signature_never_none(tmp_path, monkeypatch):
    """Linux review of b789e869, item 2: an isolated server opened kbpack_legacy and the plan said sig None. The plan now names that index,
    gives it a signature made from its own chunk ids, and says it is the course-only index, so nobody checks the ids against another pack."""
    ix, ids = _fixture_index(tmp_path, monkeypatch); ix.sig = None
    with tenancy.use(tenant()):
        adapter("physio-J", physio())
        p = GE.intake(OWNER, {"outcome": JOBS["reporting"][0], "adapter": "physio-J"})["plan"]
    k = p["knowledge"]
    assert k["pack"] == "kbpack_legacy" and k["scope"] == "course_only" and "course-only index" in k["scope_note"] and k["chunks"] == len(ids)
    assert k["sig"] and k["sig"].startswith("legacy-") and len(k["sig"]) == 19 and k["sig"] == GJ.pack_fingerprint(ix) and k["sig"] in k["note"]
    assert GJ.verify_citations(p, lambda i: GJ.has_chunk(ix, i)) == [] and k["cites_resolved_in"] == "kbpack_legacy"
    other = index.Index([corpus.Chunk(id="fixture:other#1", doc_id="fixture:other", kind="transcript", title="Other", path="x.txt", line_start=1, line_end=2, text="other words", quality="ok")])
    assert GJ.pack_fingerprint(other) != k["sig"]                                    # a different set of chunks is a different signature


def test_a_cite_that_is_not_a_row_of_the_open_index_is_dropped_not_shown(tmp_path, monkeypatch):
    ix, ids = _fixture_index(tmp_path, monkeypatch)
    real = GJ.cites_for
    def stale(ix_, query, k=2): return real(ix_, query, k) + [{"chunk_id": "4efllssh61#22", "doc_id": "4efllssh61", "title": "Programme lesson", "kind": "lesson", "source": "programme", "lines": "1-2"}]
    monkeypatch.setattr(GJ, "cites_for", stale)
    with tenancy.use(tenant()):
        adapter("physio-J", physio())
        p = GE.intake(OWNER, {"outcome": JOBS["reporting"][0], "adapter": "physio-J"})["plan"]
    assert p["knowledge"]["cites_dropped"] == len(p["steps"]) and p["knowledge"]["status"] == "ok"
    assert all(c["chunk_id"] in ids for s in p["steps"] for c in s["cites"]) and GJ.verify_citations(p, ids.__contains__) == []


def test_with_no_pack_the_plan_says_so_and_invents_no_ids(monkeypatch):
    monkeypatch.setattr(index, "_INDEX", None)
    monkeypatch.setattr(GJ, "pack", lambda: (None, {"status": "unavailable", "why": "no knowledge pack on this machine"}))
    with tenancy.use(tenant()):
        adapter("physio-J", physio())
        gid = GE.intake(OWNER, {"outcome": JOBS["reporting"][0], "adapter": "physio-J"})["id"]; GE.drive(gid); v = GE.view(OWNER, gid)
        assert v["plan"]["knowledge"]["status"] == "unavailable" and all(s["cites"] == [] for s in v["plan"]["steps"])
        assert any("not every step of this plan is cited" in x for x in v["evaluation"]["not_claimed"])
        assert len(GJ.verify_citations(v["plan"], lambda i: True)) == len(v["plan"]["steps"])


def _real_pack_dir():
    # Review of 5f971863, item 3: the reviewer's pack was built under another root, so this test skipped ("no real knowledge pack under
    # data/"). OPERATOR_REAL_PACK_PATH names ONE built pack directory anywhere (it holds meta.json); a path with no pack is a failure,
    # not a skip. OPERATOR_REAL_DATA_DIR (+ OPERATOR_REAL_PACK_SIG) still names a data dir to look in.
    named = os.environ.get("OPERATOR_REAL_PACK_PATH")
    if named:
        d = Path(named)
        if not (d / "meta.json").exists(): pytest.fail(f"OPERATOR_REAL_PACK_PATH={named}: no built pack there (meta.json is missing)")
        return d, json.loads((d / "meta.json").read_text())
    root = Path(os.environ.get("OPERATOR_REAL_DATA_DIR") or Path(__file__).resolve().parents[1] / "data")
    want = os.environ.get("OPERATOR_REAL_PACK_SIG")
    packs = []
    for d in root.glob("kbpack_*"):
        if d.name == "kbpack_legacy" or not (d / "meta.json").exists(): continue
        m = json.loads((d / "meta.json").read_text())
        if want and m.get("sig") != want: continue
        packs.append((m.get("written") or 0, d, m))
    return max(packs, key=lambda x: x[0])[1:] if packs else (None, None)


def test_real_pack_every_plan_step_cites_ids_that_resolve_in_the_live_knowledge_pack(monkeypatch):
    """The evidence the review asked for: the REAL pack under data/ (kbpack_<sig>, the newest built one, or OPERATOR_REAL_PACK_SIG), opened
    read-only, not a tmp fixture store. Skips (loudly) only when this checkout has no pack; OPERATOR_REQUIRE_REAL_PACK=1 turns that into a failure."""
    from operator_ai import kbstore, library_licences
    d, meta = _real_pack_dir()
    if d is None:
        msg = ("no real knowledge pack under data/ (kbpack_<sig>): the LFS payloads / pack build are not present on this machine. "
               "Point at one built elsewhere with OPERATOR_REAL_PACK_PATH=/path/to/kbpack_<sig>")
        if os.environ.get("OPERATOR_REQUIRE_REAL_PACK") == "1": pytest.fail(msg)
        pytest.skip(msg)
    before = {p.name: (p.stat().st_size, p.stat().st_mtime_ns) for p in d.iterdir()}
    ix = kbstore.PackedIndex(d); ix.sig = meta["sig"]
    assert meta["N"] > 100_000, meta["N"]                                             # the real corpus, not a toy
    monkeypatch.setattr(index, "_INDEX", ix)
    assert library_licences.roots(), "no licensed source is switched on, so nothing may be cited"
    ids = GJ.pack_ids(ix); assert len(ids) == meta["N"]
    with tenancy.use(tenant()):
        adapter("physio-J", physio()); adapter("pottery-J", pottery())
        goals_ = [(t, "physio-J") for t, _ in JOBS.values()] + [("Qualify my inbound enquiries for assessments", "physio-J"),
                                                               ("Plan a webinar funnel for my pottery course on 2031-05-08 19:00 Europe/London", "pottery-J")]
        seen = set()
        for text, ad in goals_:
            p = GE.intake(OWNER, {"outcome": text, "adapter": ad})["plan"]
            assert p["knowledge"]["pack"] == f"kbpack_{meta['sig']}" and p["knowledge"]["chunks"] == meta["N"]
            assert GJ.verify_citations(p, ids.__contains__) == [], (p["outcome"], GJ.verify_citations(p, ids.__contains__))
            assert p["knowledge"]["status"] == "ok"
            for s in p["steps"]:
                for c in s["cites"]:
                    assert c["chunk_id"].split("#")[0] == c["doc_id"] and not GJ.ARTIFACT_REF.match(c["chunk_id"])
                    seen.add(c["chunk_id"])
        assert len(seen) >= 20, len(seen)                                             # different steps cite different passages, not one stock id
    assert {p.name: (p.stat().st_size, p.stat().st_mtime_ns) for p in d.iterdir()} == before   # opened read-only: the pack is unchanged
