"""Closed-loop autonomy acceptance (addendum section 19) for operator_ai/goal_engine.py.

Two materially different businesses in two tenants, both DEMO and both observed through CONTROLLED TEST ADAPTERS
(goal_adapters.ControlledAdapter: deterministic fixtures, clearly labelled, no real account, no network):

  Scenario A  established service business (physio clinic, DEMO): consented inbound CRM qualification + appointment preparation.
  Scenario B  new education business (pottery school, DEMO): audience-appropriate webinar funnel + fulfilment plan.

Plus the failure modes the addendum names: source/memory corrections, cancelled goals, changed accounts, expired approvals,
unavailable dependencies, duplicate events, worker crashes, reconnect, quiet-hour suppression and unknown write outcomes.
Nothing here sends, publishes, books, charges or calls a provider; every "provider" signal is a signed event from a controlled source."""
import json, time
import datetime as dt
from zoneinfo import ZoneInfo
import pytest
from operator_ai import tenancy, db, goals, goal_engine as GE, goal_adapters as GA, member_memory as MM, flows as F, booking_state as B, journey as J
from operator_ai import task_events as TE, webinar_system as W
from tests.exec_fakes import tenant, OWNER, COACH

LON = ZoneInfo("Europe/London")

def _day(days, hour, minute=0):
    d = dt.datetime.now(LON).date() + dt.timedelta(days=days)
    return dt.datetime(d.year, d.month, d.day, hour, minute, tzinfo=LON)

def _iso(d): return d.astimezone(dt.timezone.utc).isoformat().replace("+00:00", "Z")

def physio(**over):
    f = {"business": {"name": "Riverside Physio (DEMO)", "kind": "service", "stage": "established"},
         "offer": {"name": "Initial physio assessment", "price": "65.00", "currency": "GBP", "duration_min": 45},
         "calendar": {"connected": True, "account": "cal-riverside-DEMO", "generation": "g1", "tz": "Europe/London",
                      "availability": [_iso(_day(d, h)) for d in (2, 3, 4) for h in (9, 11, 14)], "busy": []},
         "crm": {"connected": True, "account": "crm-riverside-DEMO", "generation": "c1",
                 "fields": ["first_name", "email", "phone", "marketing_consent", "body_area"], "stages": ["New enquiry", "Qualified", "Not a fit", "Booked"]},
         "staffing": {"practitioners": 2}, "assets": {}, "audience": {}}
    for k, v in over.items(): f[k] = {**f.get(k, {}), **v} if isinstance(v, dict) else v
    return f

def pottery(**over):
    f = {"business": {"name": "Clay Corner Pottery School (DEMO)", "kind": "education", "stage": "new"},
         "offer": {"name": "6-week wheel-throwing course", "price": "240.00", "deposit": "80.00", "balance": "160.00", "currency": "GBP", "seats": 8,
                   "refund_terms": "Full refund up to 7 days before the first class; the deposit is refunded if we cancel."},
         "audience": {"warm_list": 120, "ad_budget": "0.00", "description": "beginners from the open-studio newsletter"},
         "staffing": {"hosts": 1, "moderators": 0, "studio_capacity": 8},
         "hosting": {"live_supported": False, "in_app_room": True},
         "assets": {"logo": True, "photos": 3, "testimonials": 0},
         "recording": {"url": None, "accessible_urls": []},
         "calendar": {"connected": False, "tz": "Europe/London"}, "crm": {"connected": False}}
    for k, v in over.items(): f[k] = {**f.get(k, {}), **v} if isinstance(v, dict) else v
    return f

@pytest.fixture(autouse=True)
def _clean():
    goals._INFLIGHT.clear()
    yield
    for n in list(GA._REG): GA.unregister(n)

def adapter(name, fx):
    a = GA.ControlledAdapter(name, fx); GA.register(name, a); return a

def send(g, typ, data, eid, source="crm", at=None, secret=None):
    raw = json.dumps({"event_id": eid, "type": typ, "source": source, "data": data}).encode()
    ts = str(int(at or GE.now()))
    sec = secret or db.q("SELECT secret FROM ge_goals WHERE id=?", (g,), one=True)["secret"]
    tok = GE._CLOCK.set(at) if at else None
    try: return GE.ingest(g, raw, {"X-Goal-Timestamp": ts, "X-Goal-Signature": GE.sign(sec, ts, raw)})
    finally:
        if tok: GE._CLOCK.reset(tok)

def steps(v): return {s["id"]: s["status"] for s in v["plan"]["steps"]}
def run_id(gid):
    g = db.q("SELECT version FROM ge_goals WHERE id=?", (gid,), one=True)
    return db.q("SELECT run_id FROM ge_plans WHERE goal_id=? AND version=?", (gid, g["version"]), one=True)["run_id"]
def events(gid, member="boss"): return TE.events(None, member, task_id=f"goal:{gid}", limit=500)
def kinds(gid, member="boss"): return [e["kind"] for e in events(gid, member)]
def tagged_flows(gid, what): return [f for f in F.list_flows(OWNER) if f"[goal {gid} {what}]" in f["name"]]

A_GOAL = {"outcome": "Qualify our inbound assessment enquiries and get qualified people ready to book an initial assessment",
          "success_criteria": ["at least 1 confirmed assessment from qualified enquiries"], "adapter": "physio-A", "limits": {"approval_ttl_h": 240}}

def _publish_and_switch_on(fid):
    """The OWNER's own review / publish / switch-on in Flows (two approval cards). The agent never does this."""
    F.review(OWNER, fid, 1)
    f = F.request_publish(OWNER, fid, 1)
    if f.get("pending"): db.decide(f["pending"]["queue_id"], "approved", by="boss"); F.get_flow(OWNER, fid)
    f = F.request_activate(OWNER, fid)
    if f.get("pending"): db.decide(f["pending"]["queue_id"], "approved", by="boss")
    assert F.get_flow(OWNER, fid)["state"] == "active"


# ======================================================================================================== Scenario A
def test_scenario_a_physio_inbound_qualification_end_to_end():
    with tenancy.use(tenant()):
        a = adapter("physio-A", physio())
        MM.save("boss", "fact", "Our assessment price is £60", source="remembered", key="assessment_price")
        # --- intake: a conflict between corrected memory and the measured offer record is ONE small question, not a questionnaire
        v = GE.intake(OWNER, A_GOAL); gid = v["id"]
        assert v["status"] == "needs_input" and len(v["questions"]) == 1 and v["questions"][0]["id"] == "q_price", v["questions"]
        # review of cdf49f73 item 3: an open question never leaves an empty plan. The draft shows what will run; no version, no run yet.
        assert v["plan"]["state"] == "draft_needs_input" and v["plan"]["version"] == 0 and v["plan"]["steps"] and v["version"] == 0
        assert all(s["status"] == "planned" for s in v["plan"]["steps"]) and v["question"]["id"] == "q_price" and v["question"]["how"]["body"]["question"] == "q_price"
        assert db.q("SELECT COUNT(*) n FROM goal_runs WHERE goal_id=?", (gid,), one=True)["n"] == 0 and db.q("SELECT COUNT(*) n FROM ge_plans WHERE goal_id=?", (gid,), one=True)["n"] == 0
        assert v["event_secret"]
        v = GE.answer(OWNER, gid, "q_price", "offer_record")
        live = [r["text"] for r in MM.list_("boss", ["fact"])]
        assert any("65.00" in t for t in live) and not any("£60" in t for t in live), live          # the correction superseded the stale row
        # --- facts are classified; the controlled adapter is labelled on every measured fact
        cls = {f["class"] for f in v["facts"]}
        assert {"measured", "hypothesis"} <= cls and any(f["class"] in ("member_reported", "member_instruction") for f in v["facts"])
        assert all(f["controlled"] for f in v["facts"] if f["class"] == "measured") and v["adapter"]["controlled"] is True
        # --- the plan is an executable, persisted object: strategy with tradeoffs, envelope, boundaries, binding
        p = v["plan"]; assert v["version"] == 1 and p["state"] == "proposed"
        assert p["strategy"]["chosen"]["id"] == "qualify_then_offer_times"
        assert any(r["id"] == "offer_times_without_qualifying" for r in p["strategy"]["rejected"]) and p["strategy"]["tradeoffs"]
        env = p["cost_envelope"]; assert env["ai"]["estimate_usd"] == "0.000000" and env["external_spend"]["amount_minor"] == 0 and env["external_spend"]["authority"] == "none"
        assert {"price": "65.00", "currency": "GBP"}.items() <= p["binding"].items() and p["binding"]["calendar"] == {"account": "cal-riverside-DEMO", "generation": "g1"}
        assert {b["step"] for b in p["approval_boundaries"]} >= {"crm_fields", "go_live", "follow", "*"}
        for s in p["steps"]: assert s["acceptance"] and s["verify"] and s["agent"]
        rid = run_id(gid); assert db.q("SELECT kind, goal_id FROM goal_runs WHERE id=?", (rid,), one=True) == {"kind": "engine", "goal_id": gid}
        # --- safe work runs autonomously; nothing that acts for the clinic runs before approval
        v = GE.view(OWNER, GE.drive(gid)["id"]); st = steps(v)
        assert {st[k] for k in ("inspect", "qualify", "mapping", "flow", "dry_run", "slots")} == {"done"}, st
        assert st["crm_fields"] == "waiting_approval" and st["go_live"] == "waiting_approval" and st["follow"] == "waiting_approval", st
        assert a.writes == [] and len(tagged_flows(gid, "qualification")) == 1 and tagged_flows(gid, "qualification")[0]["state"] == "disabled"
        card = db.q("SELECT * FROM queue WHERE kind='goal-external-change'", one=True)
        assert card and card["status"] == "pending" and "pain_duration" in card["body"] and json.loads(card["meta"])["stamp"]["crm"]["account"] == "crm-riverside-DEMO"
        assert {n["kind"] for n in v["approvals_needed"]} == {"plan", "item"}
        assert "approval_requested" in kinds(gid) and not [e for e in events(gid) if e["kind"] == "outcome_verified"]
        with pytest.raises(GE.NotFound): GE.approve_plan(COACH, gid, 1)     # another member never sees it
        with pytest.raises(PermissionError): GE.approve_plan({"role": "coach", "username": "boss"}, gid, 1)   # only the owner role approves
        GE.approve_plan(OWNER, gid, 1)
        db.decide(card["id"], "approved", by="boss")
        v = GE.view(OWNER, GE.drive(gid)["id"]); st = steps(v)
        assert st["crm_fields"] == "done" and len(a.writes) == 1 and a.writes[0]["name"] == "pain_duration", (st, a.writes)
        assert st["follow"] == "waiting_approval" and st["go_live"] == "waiting_approval"     # observers: waiting for updates / your switch-on
        # --- webhook updates (signed, deduplicated) drive the follow-through
        t0 = _day(1, 10).timestamp()
        assert send(gid, "enquiry", {"contact": {"email": "sam.demo@example.test", "first_name": "Sam", "consent_marketing": "yes"},
                                      "answers": {"body_area": "knee", "pain_duration": "3 weeks", "ready": "Yes please, I'd like an assessment"}}, "e1", at=t0)[1]["status"] == "accepted"
        assert send(gid, "enquiry", {"contact": {"email": "sam.demo@example.test", "first_name": "Sam", "consent_marketing": "yes"},
                                      "answers": {"ready": "Yes please"}}, "e1", at=t0)[1]["status"] == "duplicate"
        send(gid, "enquiry", {"contact": {"email": "lee.demo@example.test", "first_name": "Lee", "consent_marketing": "yes"}, "answers": {"ready": "not ready yet"}}, "e2", at=t0)
        send(gid, "enquiry", {"contact": {"email": "kim.demo@example.test", "first_name": "Kim", "consent_marketing": "no"}, "answers": {"ready": "yes"}}, "e3", at=t0)
        send(gid, "enquiry", {"contact": {"email": "ana.demo@example.test", "first_name": "Ana", "consent_marketing": "yes"}, "answers": {"body_area": "back"}}, "e4", at=t0)
        send(gid, "booking", {"email": "sam.demo@example.test", "signal": "self_reported"}, "e5", source="crm", at=t0)
        GE.drive(gid, at=t0)
        offers = db.q("SELECT * FROM queue WHERE kind='goal-slot-offer'")
        assert [o["recipient"] for o in offers] == ["sam.demo@example.test"] and offers[0]["status"] == "pending"
        meta = json.loads(offers[0]["meta"]); assert meta["account"] == "cal-riverside-DEMO" and len(meta["slots"]) == 3 and meta["hold_until"] is None
        c = db.q("SELECT data FROM ge_items WHERE goal_id=? AND key='counts'", (gid,), one=True); c = json.loads(c["data"])
        assert (c["qualified"], c["not_qualified"], c["no_consent"], c["awaiting"], c["booked_confirmed"], c["pending_claims"]) == (1, 1, 1, 1, 0, 1), c
        assert B.list_bookings() == [] and J.state_of(GE._subject(gid, "sam.demo@example.test")) == "qualified"
        # a booking update from a DIFFERENT calendar account is refused; the clinic's signed calendar update confirms
        send(gid, "booking", {"email": "sam.demo@example.test", "signal": "webhook_signature", "event_id": "evt-1", "start": meta["slots"][0]["start_utc"],
                              "account": "cal-someone-else", "generation": "g1"}, "e6", source="calendar", at=t0 + 60)
        GE.drive(gid, at=t0 + 60)
        assert B.list_bookings() == []
        assert "refused" in db.q("SELECT outcome FROM ge_events WHERE event_id='e6'", one=True)["outcome"]
        send(gid, "booking", {"email": "sam.demo@example.test", "signal": "webhook_signature", "event_id": "evt-1", "start": meta["slots"][0]["start_utc"],
                              "account": "cal-riverside-DEMO", "generation": "g1"}, "e7", source="calendar", at=t0 + 120)
        GE.drive(gid, at=t0 + 120)
        bk = B.list_bookings(); assert len(bk) == 1 and B.is_confirmed(bk[0]) and J.state_of(GE._subject(gid, "sam.demo@example.test")) == "booking_confirmed"
        assert GE.view(OWNER, gid)["status"] in ("waiting", "executing", "awaiting_approval")   # B-06b: an open card reads awaiting_approval; Ana is still unanswered: not settled yet
        # Ana never answers: after the reply window she goes to a person (never read as yes or no)
        t1 = t0 + 49 * 3600
        _publish_and_switch_on(tagged_flows(gid, "qualification")[0]["id"])
        db.x("UPDATE goal_steps SET not_before=0 WHERE run_id=? AND status='waiting_approval'", (run_id(gid),))
        v = GE.view(OWNER, GE.drive(gid, at=t1)["id"])
        ev = v["evaluation"]
        assert v["status"] == "completed" and ev["status"] == "met", (v["status"], ev, steps(v))
        assert ev["counts"]["booked_confirmed"] == 1 and ev["counts"]["false_confirmations"] == 0 and ev["counts"]["person"] == 1
        assert all(c_["met"] for c_ in ev["criteria"]) and "nothing was sent, published, booked or charged by the agent" in ev["not_claimed"]
        assert any("slot-offer draft" in o for o in ev["remaining_obligations"])        # the drafted offer is still the owner's to approve
        assert len(a.writes) == 1 and len(tagged_flows(gid, "qualification")) == 1          # no duplicated effects across the whole run
        fin = [e for e in events(gid) if e["final"]]
        assert fin and fin[-1]["kind"] == "outcome_verified" and fin[-1]["evidence"]
        s = GE.summary(OWNER, gid); assert s["status"] == "completed" and s["milestones"]


# ======================================================================================================== Scenario B
def b_goal(adapter_name="pottery-B", **res):
    start = _day(10, 19)
    return {"outcome": "Run a free online taster workshop that fills our first 6-week wheel-throwing course",
            "deadline": _day(21, 12).isoformat(), "adapter": adapter_name,
            "resources": {"event_start": start.replace(tzinfo=None).isoformat(timespec="minutes"), "duration_min": 45, "topic": "centring clay on the wheel", **res}}

def test_scenario_b_pottery_webinar_funnel_end_to_end():
    with tenancy.use(tenant()):
        adapter("pottery-B", pottery())
        v = GE.intake(OWNER, b_goal()); gid = v["id"]
        # context already answers everything: no question, a plan at once
        assert v["status"] == "executing" and v["questions"] == [] and v["version"] == 1
        p = v["plan"]
        assert p["outcome"] == "webinar_funnel" and p["strategy"]["chosen"]["id"] == "warm_recorded_showing"
        rej = {r["id"]: r["why"] for r in p["strategy"]["rejected"]}
        assert "no supported live hosting" in rej["live_with_live_qa"] and "moderator" in rej["live_with_live_qa"] and "0.00" in rej["cold_paid_traffic"]
        fc = [f for f in v["facts"] if f["class"] == "forecast"]; assert fc and fc[0]["value"] == "12-30" and "not a promise" in fc[0]["note"]
        # NOT Scenario A's assumptions: no qualification, no CRM, no calendar slots, no physio facts
        kinds_ = {s["kind"] for s in p["steps"]}
        assert not kinds_ & {"qualify_design", "crm_mapping", "crm_field", "prepare_slots", "follow_updates"}
        assert not [f for f in v["facts"] if "physio" in str(f["value"]).lower() or f["key"].startswith("calendar.connected") and f["value"]]
        v = GE.view(OWNER, GE.drive(gid)["id"]); st = steps(v)
        assert set(st.values()) == {"done"}, (st, [(s["id"], s["error"]) for s in v["plan"]["steps"] if s["status"] != "done"])
        assert v["status"] == "completed" and v["evaluation"]["status"] == "met", v["evaluation"]
        # actual artifacts, matching the event and strategy
        eid = json.loads(db.q("SELECT data FROM ge_items WHERE goal_id=? AND key='event'", (gid,), one=True)["data"])["eid"]
        ev = W.load(eid)
        assert ev["plan"]["template"] == "warm" and ev["plan"]["variant"] == "recorded" and ev["plan"]["live_qa"] is False and ev["plan"]["total_min"] == 45
        assert ev["status"] == "scheduled" and ev["goal"] == gid and "DEMO" in ev["label"]
        d = GE.artifact_dir(gid)
        assert {"register.html", "confirm.html", "deck.html", "event.ics", "replay.html"} <= {x.name for x in d.iterdir()}
        reg = (d / "register.html").read_text(encoding="utf-8")
        assert 'name="robots" content="noindex"' in reg and 'type="email" name="email" required' in reg and "checked" not in reg and "not live" in reg
        ics = (d / "event.ics").read_text(encoding="utf-8")
        assert "DTSTART:" + dt.datetime.fromtimestamp(ev["when"]["starts"], dt.timezone.utc).strftime("%Y%m%dT%H%M%SZ") in ics
        rp = (d / "replay.html").read_text(encoding="utf-8"); assert "<video" not in rp          # no recording: the replay is the slides, said plainly
        assert GE.validate_artifacts(gid, eid, v["deadline"]) == []
        ent = json.loads(db.q("SELECT data FROM ge_items WHERE goal_id=? AND key='entitlements'", (gid,), one=True)["data"])
        assert ent["deposit_paid"]["is_full_payment"] is False and ent["deposit_paid"]["balance_due"] == "160.00" and ent["findings"] == []
        lc = json.loads(db.q("SELECT data FROM ge_items WHERE goal_id=? AND key='lifecycle'", (gid,), one=True)["data"])
        assert F.get_flow(OWNER, lc["flow_id"])["state"] == "disabled" and "nothing is queued or sent" in lc["rules"]["state"]
        late = {r["step"]: r["state"] for r in lc["probe"][1]["steps"]}; buyer = {r["step"]: r["state"] for r in lc["probe"][2]["steps"]}
        assert late["reminder_24h"] == "skipped" and late["reminder_1h"] == "skipped" and buyer["reminder_24h"] == "suppressed"
        # nothing went out, nothing claims a broadcast; Zoom / YouTube remain unsupported
        assert [(r["kind"], r["status"]) for r in db.q("SELECT kind, status FROM queue")] == [("goal-publish", "pending")]   # the only thing waiting is the owner's tap on publishing
        assert "no webinar broadcast or attendance" in v["evaluation"]["not_claimed"] and W.adapters()["zoom_webinar"]["supported"] is False
        assert any("no webinar has run" in o for o in v["evaluation"]["remaining_obligations"])
        for e in events(gid): assert not TE.claims_unevidenced(e["summary"]) or e["kind"] == "outcome_verified"
        # follow-through after readiness: signed registrations (deduplicated), a purchase suppresses pitches; no new authority
        t = GE.now()
        assert send(gid, "registration", {"email": "jo.demo@example.test", "name": "Jo (DEMO)"}, "r1")[1]["status"] == "accepted"
        assert send(gid, "registration", {"email": "jo.demo@example.test", "name": "Jo (DEMO)"}, "r1")[1]["status"] == "duplicate"
        send(gid, "registration", {"email": "max.demo@example.test", "name": "Max (DEMO)", "tz": "Europe/London"}, "r2")
        send(gid, "purchase", {"email": "max.demo@example.test"}, "r3")
        GE.tick()
        ppl = W.people(eid); assert set(ppl) == {"jo.demo@example.test", "max.demo@example.test"} and ppl["max.demo@example.test"]["bought"] is True
        assert db.q("SELECT COUNT(*) n FROM queue WHERE NOT (kind='goal-publish' AND status='pending')", one=True)["n"] == 0 and GE.view(OWNER, gid)["status"] == "completed"
        # bad signature / replayed timestamp are refused
        raw = json.dumps({"event_id": "r9", "type": "registration", "data": {"email": "x@example.test"}}).encode()
        assert GE.ingest(gid, raw, {"X-Goal-Timestamp": str(int(t)), "X-Goal-Signature": "0" * 64})[0] == 401
        sec = db.q("SELECT secret FROM ge_goals WHERE id=?", (gid,), one=True)["secret"]
        assert GE.ingest(gid, raw, {"X-Goal-Timestamp": str(int(t - 900)), "X-Goal-Signature": GE.sign(sec, str(int(t - 900)), raw)})[0] == 401


# ======================================================================================================== intake judgement
def test_no_questionnaire_when_context_answers_and_vague_or_conflicting_goals_get_one_small_question():
    with tenancy.use(tenant()):
        a = adapter("physio-A", physio())
        MM.save("boss", "fact", "Our assessment price is £65", source="remembered", key="assessment_price")      # agrees with the record
        v = GE.intake(OWNER, A_GOAL); assert v["questions"] == [] and v["status"] == "executing"
        v = GE.intake(OWNER, {"outcome": "Grow my clinic", "adapter": "physio-A"})
        assert v["status"] == "needs_input" and [q["id"] for q in v["questions"]] == ["q_outcome"] and v["plan"]["steps"] == [] and v["plan"]["state"] == "draft_needs_input"
        v = GE.intake(OWNER, {"outcome": "Run a webinar and also qualify my assessment enquiries", "adapter": "physio-A"})
        assert v["status"] == "needs_input" and len(v["questions"]) == 1 and "two different results" in v["questions"][0]["text"]
        v = GE.answer(OWNER, v["id"], "q_outcome", "inbound_qualification"); assert v["plan"]["outcome"] == "inbound_qualification"
        # a vague aspiration: bounded defaults, authority limited to internal preparation, nothing external without approval
        v = GE.intake(OWNER, {"outcome": "get more bookings", "adapter": "physio-A"})
        assert v["plan"]["authority"].startswith("none beyond internal preparation") and all(c["source"] == "default" for c in v["plan"]["success_criteria"])
        assert any("vague goal" in r for r in v["plan"]["risks"])
        GE.drive(v["id"]); assert a.writes == [] and db.q("SELECT COUNT(*) n FROM queue WHERE kind='goal-slot-offer'", one=True)["n"] == 0
        with pytest.raises(PermissionError): GE.intake({"role": "student", "username": "stu"}, A_GOAL)

def test_memory_correction_supersedes_stale_fact_and_survives_restart():
    with tenancy.use(tenant()):
        adapter("physio-A", physio(offer={"price": "70.00"}))
        mid = MM.save("boss", "fact", "Our assessment price is £60", source="remembered", key="assessment_price")
        v = GE.intake(OWNER, A_GOAL)
        q = v["questions"][0]; assert q["id"] == "q_price" and q["values"] == {"offer_record": "70.00", "my_note": "60.00"}
        v = GE.answer(OWNER, v["id"], "q_price", "my_note")                 # the member says the offer record is stale
        assert v["plan"]["binding"]["price"] == "60.00" and "update the offer record" in v["decisions"]["stale_source"]
        hist = MM.history("boss", mid); assert len(hist) == 2 and hist[0]["superseded"] is True and "60.00" in hist[-1]["text"]
        GE._READY.clear(); goals._INFLIGHT.clear()                          # "restart": no in-process state survives
        v2 = GE.intake(OWNER, A_GOAL)                                       # fresh read: only the corrected row is used
        assert v2["questions"][0]["values"]["my_note"] == "60.00"
        mem = [f["value"] for f in v2["facts"] if f["source"] == "member_memory"]
        assert mem and all("(corrected" in t for t in mem if "price" in t.lower()) and not any(t == "Our assessment price is £60" for t in mem)


# ======================================================================================================== failure modes
def test_changed_calendar_account_blocks_and_needs_a_new_approval():
    with tenancy.use(tenant()):
        a = adapter("physio-A", physio())
        gid = GE.intake(OWNER, A_GOAL)["id"]; GE.drive(gid); GE.approve_plan(OWNER, gid, 1)
        a.reconnect_calendar("g2")                                          # the owner reconnected the calendar: a new generation
        GE.drive(gid)
        v = GE.view(OWNER, gid)
        assert v["version"] == 2 and v["plan"]["binding"]["calendar"]["generation"] == "g2" and v["plan"]["state"] == "proposed", (v["version"], steps(v))
        assert v["approval"]["version"] == 1 and "plan" in {n["kind"] for n in v["approvals_needed"]}      # the v1 grant did not carry over
        old = db.q("SELECT state, run_id FROM ge_plans WHERE goal_id=? AND version=1", (gid,), one=True)
        assert old["state"] == "superseded" and db.q("SELECT status FROM goal_runs WHERE id=?", (old["run_id"],), one=True)["status"] == "superseded"
        assert steps(v)["follow"] == "waiting_approval" and len(tagged_flows(gid, "qualification")) == 1      # the flow draft was carried, not duplicated
        with pytest.raises(GE.TransitionError): GE.approve_plan(OWNER, gid, 1)
        a.reconnect_calendar("g3")                                          # changed again before approval: refused, a new version is prepared
        with pytest.raises(GE.TransitionError): GE.approve_plan(OWNER, gid, 2)
        GE.drive(gid); assert GE.view(OWNER, gid)["version"] == 3
        GE.approve_plan(OWNER, gid, 3)
        assert any(e["kind"] == "blocker" and "calendar account changed" in e["summary"] for e in events(gid))

def test_expired_approval_stops_acting_steps_until_reapproved():
    with tenancy.use(tenant()):
        adapter("physio-A", physio())
        gid = GE.intake(OWNER, {**A_GOAL, "limits": {"approval_ttl_h": 1}})["id"]
        GE.drive(gid); GE.approve_plan(OWNER, gid, 1)
        later = time.time() + 2 * 3600
        send(gid, "enquiry", {"contact": {"email": "sam.demo@example.test", "consent_marketing": "yes"}, "answers": {"ready": "yes please"}}, "x1", at=later)
        v = GE.view(OWNER, GE.drive(gid, at=later)["id"])
        assert v["status"] == "awaiting_approval" and steps(v)["follow"] == "waiting_approval"
        assert "approval expired" in next(s_["waiting_for"] for s_ in v["plan"]["steps"] if s_["id"] == "follow")
        assert db.q("SELECT processed FROM ge_events WHERE event_id='x1'", one=True)["processed"] is None          # nothing acted on it
        assert any(e["kind"] == "approval_requested" and "expired" in e["summary"] for e in events(gid))
        GE.approve_plan(OWNER, gid, 1); GE.drive(gid, at=time.time() + 60)
        assert db.q("SELECT processed FROM ge_events WHERE event_id='x1'", one=True)["processed"] is not None

def test_unavailable_calendar_blocks_one_branch_while_independent_work_continues():
    with tenancy.use(tenant()):
        adapter("physio-A", physio(calendar={"connected": False}))
        v = GE.intake(OWNER, A_GOAL); gid = v["id"]
        assert v["plan"]["strategy"]["chosen"]["id"] == "qualify_then_owner_callback"     # the strategy adapts to what exists
        GE.drive(gid); GE.approve_plan(OWNER, gid, 1)
        send(gid, "enquiry", {"contact": {"email": "sam.demo@example.test", "consent_marketing": "yes"}, "answers": {"ready": "yes please"}}, "u1")
        GE.drive(gid)
        st = steps(GE.view(OWNER, gid))
        assert st["slots"] == "blocked" and st["flow"] == "done" and st["dry_run"] == "done" and st["mapping"] == "done", st
        lead = json.loads(db.q("SELECT data FROM ge_items WHERE goal_id=? AND kind='lead'", (gid,), one=True)["data"])
        assert lead["state"] == "qualified" and lead["offer"] == "owner_callback"
        assert db.q("SELECT COUNT(*) n FROM queue WHERE kind='goal-slot-offer'", one=True)["n"] == 0             # no slots without a calendar
        assert any(e["kind"] == "blocker" and "no calendar is connected" in e["summary"] and "Independent work carries on" in e["summary"] for e in events(gid))

def test_unknown_write_outcome_is_held_never_repeated_then_settled_by_the_owner():
    with tenancy.use(tenant()):
        a = adapter("physio-A", physio())
        gid = GE.intake(OWNER, A_GOAL)["id"]; GE.drive(gid); GE.approve_plan(OWNER, gid, 1)
        card = db.q("SELECT id FROM queue WHERE kind='goal-external-change'", one=True)["id"]; db.decide(card, "approved", by="boss")
        a.fail_next_write = "timeout_before"                               # the CRM never answered and nothing changed
        GE.drive(gid)
        st = steps(GE.view(OWNER, gid)); eff = [e for e in GE.effects(gid) if e["kind"] == "crm_field"]
        assert st["crm_fields"] == "blocked" and [e["state"] for e in eff] == ["unknown"] and a.writes == []
        for _ in range(3): GE.drive(gid)
        assert a.writes == [] and len([e for e in GE.effects(gid) if e["kind"] == "crm_field"]) == 1               # never repeated on its own
        assert "outcome_unknown" in kinds(gid)
        with pytest.raises(PermissionError): GE.resolve_effect({"role": "coach", "username": "boss"}, gid, eff[0]["key"], "did_not_happen")
        GE.resolve_effect(OWNER, gid, eff[0]["key"], "did_not_happen")
        GE.drive(gid)                                                       # new version (same scope: the unexpired approval carries)
        v = GE.view(OWNER, gid)
        assert v["version"] == 2 and v["plan"]["state"] == "approved" and v["approval"]["carried_from"] == 1
        assert len(a.writes) == 1 and steps(v)["crm_fields"] == "done"     # exactly one new attempt, under the same owner-approved card
    with tenancy.use(tenant()):                                             # a timeout AFTER the write: read back, settled, never written twice
        a = adapter("physio-A", physio())
        gid = GE.intake(OWNER, A_GOAL)["id"]; GE.drive(gid); GE.approve_plan(OWNER, gid, 1)
        db.decide(db.q("SELECT id FROM queue WHERE kind='goal-external-change'", one=True)["id"], "approved", by="boss")
        a.fail_next_write = "timeout"
        GE.drive(gid); GE.drive(gid)
        assert len(a.writes) == 1 and steps(GE.view(OWNER, gid))["crm_fields"] == "done"
        assert [e["state"] for e in GE.effects(gid) if e["kind"] == "crm_field"] == ["completed"]

def _dead_claim(rid, tool):
    run = db.q("SELECT * FROM goal_runs WHERE id=?", (rid,), one=True); stp = db.q("SELECT * FROM goal_steps WHERE run_id=? AND tool=?", (rid, tool), one=True)
    key = goals.claim_key(run, stp)
    db.x("INSERT INTO goal_claims(key,run_id,step_id,tool,state,at,updated,owner) VALUES(?,?,?,?,?,?,?,?)", (key, rid, stp["id"], stp["tool"], "claimed", time.time(), time.time(), "dead-worker"))
    db.x("UPDATE goal_steps SET claim_key=? WHERE id=?", (key, stp["id"]))
    return stp

def test_worker_crash_is_reconciled_from_observations_not_replayed():
    with tenancy.use(tenant()):
        adapter("physio-A", physio())
        gid = GE.intake(OWNER, A_GOAL)["id"]; rid = run_id(gid)
        stp = _dead_claim(rid, "ge_build_flow")                            # a worker took the claim, made the draft, and died before recording it
        F.create_flow(OWNER, {"name": f"Assessment enquiry qualification [goal {gid} qualification]", "definition": {
            "nodes": [{"id": "t", "type": "trigger", "trigger": {"type": "form_submission"}}, {"id": "e", "type": "end"}], "edges": [{"from": "t", "to": "e"}]}})
        GE._READY.clear(); goals._INFLIGHT.clear()                          # restart
        GE.drive(gid)
        s = db.q("SELECT status, output FROM goal_steps WHERE id=?", (stp["id"],), one=True)
        assert s["status"] == "done" and json.loads(s["output"])["reconciled_from"] == "flows read-back" and len(tagged_flows(gid, "qualification")) == 1
    with tenancy.use(tenant()):                                             # a claim with nothing left behind: 'unknown', then retried once on the owner's word
        adapter("physio-A", physio())
        gid = GE.intake(OWNER, A_GOAL)["id"]; rid = run_id(gid)
        stp = _dead_claim(rid, "ge_build_flow")
        GE.drive(gid)
        st = steps(GE.view(OWNER, gid)); assert st["flow"] == "unknown" and st["dry_run"] == "queued" and st["slots"] == "done", st
        assert tagged_flows(gid, "qualification") == [] and "outcome_unknown" in kinds(gid)
        goals.control(rid, "resolve_unknown", OWNER, stp["id"], "retry"); GE.drive(gid)
        assert steps(GE.view(OWNER, gid))["flow"] == "done" and len(tagged_flows(gid, "qualification")) == 1

def test_cancel_pause_resume_are_owner_visible_and_final():
    with tenancy.use(tenant()):
        a = adapter("physio-A", physio())
        gid = GE.intake(OWNER, A_GOAL)["id"]; GE.drive(gid)
        v = GE.control(OWNER, gid, "pause"); assert v["status"] == "paused"
        before = db.q("SELECT COUNT(*) n FROM goal_steps WHERE run_id=? AND status='done'", (run_id(gid),), one=True)["n"]
        GE.approve_plan(OWNER, gid, 1); GE.drive(gid)
        assert db.q("SELECT COUNT(*) n FROM goal_steps WHERE run_id=? AND status='done'", (run_id(gid),), one=True)["n"] == before
        v = GE.control(OWNER, gid, "resume"); assert v["status"] in ("executing", "awaiting_approval", "waiting")
        card = db.q("SELECT id FROM queue WHERE kind='goal-external-change'", one=True)["id"]
        v = GE.control(OWNER, gid, "cancel"); assert v["status"] == "cancelled"
        assert db.q("SELECT status FROM queue WHERE id=?", (card,), one=True)["status"] == "rejected"           # its pending approval expired
        assert tagged_flows(gid, "qualification")[0]["state"] == "cancelled"
        GE.drive(gid); assert a.writes == []                               # nothing of a cancelled goal acts
        assert send(gid, "enquiry", {"contact": {"email": "z@example.test", "consent_marketing": "yes"}}, "c1")[0] == 409
        fin = [e for e in events(gid) if e["kind"] == "canceled"]; assert fin and fin[-1]["final"]
        with pytest.raises(GE.TransitionError): GE.control(OWNER, gid, "resume")
        g2 = GE.intake(OWNER, {**A_GOAL, "limits": {"max_days": 1}})["id"]   # expiry: a goal past its time limit stops by itself
        GE.tick(time.time() + 2 * 86400); assert GE.view(OWNER, g2)["status"] == "expired"
        assert db.q("SELECT status FROM goal_runs WHERE id=?", (run_id(g2),), one=True)["status"] == "cancelled"

def test_quiet_hours_duplicate_events_and_reconnecting_viewer():
    with tenancy.use(tenant()):
        adapter("physio-A", physio())
        gid = GE.intake(OWNER, {**A_GOAL, "limits": {"approval_ttl_h": 240}})["id"]; GE.drive(gid); GE.approve_plan(OWNER, gid, 1)
        night = _day(1, 23, 15).timestamp()
        seen = TE.last_seq(None, "boss")
        for _ in range(2):
            send(gid, "enquiry", {"contact": {"email": "nia.demo@example.test", "first_name": "Nia", "consent_marketing": "yes"}, "answers": {"ready": "yes, please"}}, "q1", at=night)
        GE.drive(gid, at=night); GE.drive(gid, at=night + 30)
        offers = db.q("SELECT meta FROM queue WHERE kind='goal-slot-offer'")
        assert len(offers) == 1                                            # duplicate delivery -> one draft
        hold = json.loads(offers[0]["meta"])["hold_until"]
        assert hold and dt.datetime.fromtimestamp(hold, LON).hour == 8 and hold > night
        new = TE.events(None, "boss", after=seen, task_id=f"goal:{gid}")   # a viewer reconnecting reads from its last seq
        assert new and len({e["seq"] for e in new}) == len(new) and all(e["seq"] > seen for e in new)
        again = TE.events(None, "boss", after=seen, task_id=f"goal:{gid}"); assert [e["seq"] for e in again] == [e["seq"] for e in new]
        assert db.q("SELECT COUNT(*) n FROM queue WHERE kind='goal-slot-offer'", one=True)["n"] == 1          # re-reading progress replays nothing


# ======================================================================================================== Scenario B failure modes
def test_b_invalid_calculation_and_inaccessible_media_block_their_branches_only():
    with tenancy.use(tenant()):
        adapter("pottery-B", pottery(offer={"balance": "150.00"}, recording={"url": "https://media.example.test/private.mp4", "accessible_urls": []}))
        gid = GE.intake(OWNER, b_goal())["id"]
        v = GE.view(OWNER, GE.drive(gid)["id"]); st = steps(v)
        assert st["entitlements"] == "blocked" and st["replay"] == "blocked" and st["lifecycle"] == "skipped", st
        assert st["pages"] == "done" and st["validate"] == "done" and st["event"] == "done"                      # independent work carried on
        assert v["status"] == "partial" and v["evaluation"]["status"] == "partial"
        why = " ".join(str(b["why"]) for b in v["evaluation"]["blocked_branches"])
        assert "GBP 80.00 + balance GBP 150.00 = GBP 230.00, not the price GBP 240.00" in why and "recording" in why, why
        assert v["questions"] and v["questions"][0]["id"] == "q_offer_terms"

def test_b_missing_link_and_live_claims_are_detected():
    with tenancy.use(tenant()):
        adapter("pottery-B", pottery())
        gid = GE.intake(OWNER, b_goal())["id"]; GE.drive(gid)
        eid = json.loads(db.q("SELECT data FROM ge_items WHERE goal_id=? AND key='event'", (gid,), one=True)["data"])["eid"]
        d = GE.artifact_dir(gid); (d / "event.ics").unlink()
        reg = d / "register.html"; reg.write_text(reg.read_text(encoding="utf-8").replace("</body>", "<p>Join us live! Only 3 spots left.</p></body>"), encoding="utf-8")
        f = GE.validate_artifacts(gid, eid)
        assert "event.ics missing or empty" in f and any("links to event.ics, which does not exist" in x for x in f)
        assert any("calls a recorded session live" in x for x in f) and any("scarcity" in x for x in f)

def test_b_optional_paid_ai_branch_is_blocked_and_an_open_gate_is_not_spend_permission(tmp_path, monkeypatch):
    import types
    with tenancy.use(tenant()):
        adapter("pottery-B", pottery())
        v = GE.intake(OWNER, b_goal(ai_copy=True)); gid = v["id"]
        env = v["plan"]["cost_envelope"]
        assert env["ai"]["gate"] == "held" and env["ai"]["estimate_usd"] == "0.000000" and env["external_spend"]["authority"] == "none"
        v = GE.view(OWNER, GE.drive(gid)["id"]); st = steps(v)
        assert st["polish"] == "blocked" and st["lifecycle"] == "done" and v["status"] == "partial"
        assert "spend ledger is held" in next(s["error"] for s in v["plan"]["steps"] if s["id"] == "polish")
    from tests import _spend_fixture as SF
    from operator_ai import config
    data = SF.setup(tmp_path, monkeypatch, approvals=SF.default_approvals() + [{"id": "apr-goal", "tenant": "*", "member": "*", "purpose": "goal_engine",
                                                                               "provider": "xai", "model": config.LLM_MODEL, "max_cost_usd": 1.0, "max_total_usd": 2.0}])
    SF.verified_supplier(monkeypatch)
    env = GE.cost_envelope("webinar_funnel", {"currency": "GBP"}, "boss")
    assert env["ai"]["gate"] == "clear" and env["external_spend"]["authority"] == "none", env
    why = GE._prereq(types.SimpleNamespace(plan={"outcome": "webinar_funnel"}, g={"member": "boss"}), "spend_gate")
    assert why and ("spend approval" in why or "unavailable" in why)        # an open gate is still not permission to spend
    assert [x for x in SF.ops(data) if x in ("reserve", "commit")] == []

def test_two_tenants_and_two_members_are_isolated():
    t1, t2 = tenant(), tenant()
    with tenancy.use(t1):
        adapter("physio-A", physio()); ga = GE.intake(OWNER, A_GOAL)["id"]
        gc = GE.intake(COACH, {**A_GOAL, "outcome": "Qualify enquiries for the sports massage add-on appointments"})["id"]
        assert [g["id"] for g in GE.list_goals(COACH)] == [gc] and {g["id"] for g in GE.list_goals(OWNER)} == {ga, gc}
        with pytest.raises(GE.NotFound): GE.view({"role": "coach", "username": "coach2"}, gc)
        with pytest.raises(GE.NotFound): GE.control({"role": "coach", "username": "coach2"}, gc, "cancel")
        assert "event_secret" not in GE.view(COACH, gc)
    with tenancy.use(t2):
        with pytest.raises(GE.NotFound): GE.view(OWNER, ga)
        assert GE.list_goals(OWNER) == [] and GE.ingest(ga, b"{}", {})[0] == 404


def test_crm_login_is_handed_to_the_member_and_a_wrong_account_blocks():
    with tenancy.use(tenant()):
        a = adapter("physio-A", physio(crm={"login_required": True}))
        gid = GE.intake(OWNER, A_GOAL)["id"]; GE.drive(gid)
        st = steps(GE.view(OWNER, gid)); assert st["inspect"] == "waiting_approval" and st["qualify"] == "queued", st
        assert any(e["kind"] == "intervention_needed" and "member computer" in e["summary"] and "password never reaches me" in e["summary"] for e in events(gid))
        a.fx["crm"]["login_required"] = False; a.fx["crm"]["session_account"] = "crm-someone-else-DEMO"     # signed in, but to the wrong account
        db.x("UPDATE goal_steps SET not_before=0 WHERE run_id=?", (run_id(gid),)); GE.drive(gid)
        v = GE.view(OWNER, gid); st = steps(v)
        assert st["inspect"] == "blocked" and st["mapping"] == "skipped" and st["flow"] == "skipped" and a.writes == [] and tagged_flows(gid, "qualification") == []
        assert v["status"] == "partial" and any("wrong CRM account" in str(b["why"]) for b in v["evaluation"]["blocked_branches"])
        a.fx["crm"]["session_account"] = None                               # the member signs in to the right account and asks again
        GE.replan(OWNER, gid, "signed in to the right CRM account"); GE.drive(gid)
        v = GE.view(OWNER, gid); assert v["version"] == 2 and steps(v)["mapping"] == "done" and v["status"] in ("executing", "awaiting_approval", "waiting")

def test_goal_states_have_explicit_allowed_transitions():
    assert set(GE.TRANSITIONS) - {None} == set(GE.STATUSES)
    for s in GE.FINAL: assert GE.TRANSITIONS[s] == set()
    with tenancy.use(tenant()):
        adapter("physio-A", physio())
        gid = GE.intake(OWNER, A_GOAL)["id"]; GE.control(OWNER, gid, "cancel")
        with pytest.raises(GE.TransitionError): GE._status(gid, "executing")
        with pytest.raises(GE.TransitionError): GE.replan(OWNER, gid)

def test_changed_price_needs_a_new_review_never_the_old_grant():
    with tenancy.use(tenant()):
        a = adapter("physio-A", physio())
        gid = GE.intake(OWNER, A_GOAL)["id"]; GE.drive(gid); GE.approve_plan(OWNER, gid, 1)
        a.fx["offer"]["price"] = "75.00"
        GE.drive(gid)
        v = GE.view(OWNER, gid)
        assert v["version"] == 2 and v["plan"]["binding"]["price"] == "75.00" and v["plan"]["state"] == "proposed" and v["approval"]["version"] == 1
        assert any("offer price changed from 65.00 to 75.00" in e["summary"] for e in events(gid))

# ======================================================================================================== HTTP: roles, tenant + member scoping, signed ingress
PW = "goal-engine-test-password-1"
@pytest.fixture(scope="module")
def w():
    from fastapi.testclient import TestClient
    from operator_ai import buyer
    from operator_ai.app import app
    boot = TestClient(app); boot.__enter__()
    out = {}
    for k, biz in (("a", "Riverside Physio DEMO"), ("b", "Clay Corner Pottery DEMO")):
        buyer._RL.clear()
        c = TestClient(app, raise_server_exceptions=False); c.__enter__()
        r = c.post("/api/signup", json={"invite": buyer.new_invite("goals", 7, "test"), "business": biz, "display": "Boss " + k, "username": f"goal-boss-{k}",
                                        "password": PW, "accept_terms": True})
        assert r.status_code == 200, r.text
        out[k], out["t" + k] = c, r.json()["tenant"]["id"]
    for role, name in (("coach", "goal-coach1-a"), ("coach", "goal-coach2-a"), ("student", "goal-stu-a")):
        buyer._RL.clear()
        code = out["a"].post("/api/tenant/team/invite", json={"role": role, "display": name}).json()["code"]
        c = TestClient(app, raise_server_exceptions=False); c.__enter__()
        r = c.post("/api/join", json={"accept_terms": True, "code": code, "username": name, "password": PW, "display": name})
        assert r.status_code == 200 and r.json()["role"] == role, r.text
        out[name] = c
    out["anon"] = TestClient(app, raise_server_exceptions=False)
    yield out

EP = "/api/mbang/goals/engine"

def test_http_goal_routes_roles_scoping_and_signed_events(w):
    adapter("physio-http", physio()); adapter("pottery-http", pottery())
    a, b, c1, c2, stu, anon = w["a"], w["b"], w["goal-coach1-a"], w["goal-coach2-a"], w["goal-stu-a"], w["anon"]
    body = {**A_GOAL, "adapter": "physio-http"}
    assert anon.post(EP, json=body).status_code == 401
    assert stu.post(EP, json=body).status_code == 403 and stu.get(EP).status_code == 403
    assert a.post(EP, json=[1, 2]).status_code == 400 and a.post(EP, json={"outcome": ""}).status_code == 400
    assert a.post(EP, json={**body, "adapter": "not-registered"}).status_code == 400
    r = a.post(EP, json=body); assert r.status_code == 200, r.text
    ga = r.json(); gid, secret = ga["id"], ga["event_secret"]
    assert ga["plan"]["version"] == 1 and ga["plan"]["steps"] and ga["approvals_needed"]
    r = a.post(EP + f"/{gid}/run"); assert r.status_code == 200
    v = r.json(); st = {s["id"]: s["status"] for s in v["plan"]["steps"]}
    assert st["inspect"] == "done" and st["follow"] == "waiting_approval" and v["progress"]
    # coach 1 makes their own goal; coach 2 can't see or steer it; a coach can't approve a plan
    gc = c1.post(EP, json={**body, "outcome": "Qualify enquiries for the sports massage add-on appointments"}).json()["id"]
    assert "event_secret" not in c1.get(EP + f"/{gc}").json()
    assert [g["id"] for g in c1.get(EP).json()["goals"]] == [gc] and {g["id"] for g in a.get(EP).json()["goals"]} >= {gid, gc}
    for path in (f"/{gc}", f"/{gc}/summary", f"/{gc}/plans/1", f"/{gc}/evaluation", f"/{gid}"):
        assert c2.get(EP + path).status_code == 404, path
    assert c2.post(EP + f"/{gc}/cancel").status_code == 404 and c2.post(EP + f"/{gc}/approve", json={"version": 1}).status_code == 404
    assert c1.post(EP + f"/{gc}/approve", json={"version": 1}).status_code == 403
    assert c1.post(EP + f"/{gid}/approve", json={"version": 1}).status_code == 404
    # tenant B never sees tenant A's goal
    assert b.get(EP + f"/{gid}").status_code == 404 and b.post(EP + f"/{gid}/cancel").status_code == 404
    assert b.get(EP).json()["goals"] == []
    # approve (owner), bad versions, plan version read
    assert a.post(EP + f"/{gid}/approve", json={"version": "1"}).status_code == 400
    assert a.post(EP + f"/{gid}/approve", json={"version": 7}).status_code == 404
    assert a.post(EP + f"/{gid}/approve", json={"version": 1}).status_code == 200
    pv = a.get(EP + f"/{gid}/plans/1").json(); assert pv["state"] == "approved" and pv["cost_envelope"]["external_spend"]["authority"] == "none"
    # signed events: accepted once, duplicate after, wrong tenant URL / bad signature refused
    raw = json.dumps({"event_id": "h1", "type": "enquiry", "data": {"contact": {"email": "sam.demo@example.test", "consent_marketing": "yes"}, "answers": {"ready": "yes please"}}}).encode()
    ts = str(int(time.time())); hdr = {"content-type": "application/json", "x-goal-timestamp": ts, "x-goal-signature": GE.sign(secret, ts, raw)}
    assert anon.post(EP + f"/events/{w['ta']}/{gid}", content=raw, headers=hdr).json()["status"] == "accepted"
    assert anon.post(EP + f"/events/{w['ta']}/{gid}", content=raw, headers=hdr).json()["status"] == "duplicate"
    assert anon.post(EP + f"/events/{w['tb']}/{gid}", content=raw, headers=hdr).status_code == 404
    assert anon.post(EP + f"/events/nope/{gid}", content=raw, headers=hdr).status_code == 404
    assert anon.post(EP + f"/events/{w['ta']}/{gid}", content=raw, headers={**hdr, "x-goal-signature": "0" * 64}).status_code == 401
    v = a.post(EP + f"/{gid}/run").json()
    assert any(e["kind"] == "observation" and "qualified" in e["summary"] for e in v["progress"])
    # pause / resume / cancel and the old swarm routes still answer
    assert a.post(EP + f"/{gid}/pause").json()["status"] == "paused"
    assert a.post(EP + f"/{gid}/pause").status_code == 409
    assert a.post(EP + f"/{gid}/resume").json()["status"] in ("executing", "waiting", "awaiting_approval")
    assert a.post(EP + f"/{gid}/cancel").json()["status"] == "cancelled"
    assert a.post(EP + f"/{gid}/explode").status_code == 404
    assert a.get("/api/mbang/goals").status_code == 200 and c1.get("/api/mbang/goals").status_code == 403
    # tenant B: a different business with its own adapter gets a different, webinar plan
    vb = b.post(EP, json=b_goal("pottery-http")).json()
    assert vb["plan"]["outcome"] == "webinar_funnel" and vb["plan"]["strategy"]["chosen"]["id"] == "warm_recorded_showing"
