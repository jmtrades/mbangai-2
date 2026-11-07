"""Package 33: scorecard traceability, evidence-bound scoring (quotes required, negation, missing outcomes unknown, fabricated earnings
flagged), protected traits refused, candidate video consent, member economics -> different hiring needs, drafts only, review workflow.
All fixtures are DEMO figures for fictional members; nothing is posted, sent, hired or paid."""
import json, pytest
from operator_ai import hiring as H, team_ops as T, capacity_model as CM, db

@pytest.fixture(autouse=True, scope="module")
def _db(): db.init()

# DEMO: solo coach under capacity (target missed, 29% of own closing slots used) vs an agency whose closer seat is over capacity.
SOLO = {"goal_revenue": 30000, "price": 3000, "show_pct": 70, "close_pct": 25, "booking_pct": 50, "qualified_pct": 40, "sales_cycle_days": 14,
        "horizon_days": 90, "hiring_lead_time_days": 21, "ramp_days": 30, "current_revenue": 12000, "delivery_hours_per_client_month": 2,
        "delivery_hours_capacity_month": 200, "clients_active": 4, "other_costs_monthly": 2000,
        "team": [{"name": "Dee", "role": "owner", "hours_per_day": 3, "workdays_per_week": 4, "availability_pct": 100, "call_minutes": 45, "calls_held_last_30": 20, "monthly_cost": 0}]}
AGENCY = {"goal_revenue": 240000, "price": 4000, "show_pct": 70, "close_pct": 20, "booking_pct": 50, "qualified_pct": 40, "sales_cycle_days": 30,
          "horizon_days": 90, "hiring_lead_time_days": 21, "ramp_days": 30, "hire_monthly_cost": 3000, "hiring_budget_monthly": 7000,
          "delivery_hours_per_client_month": 2, "delivery_hours_capacity_month": 400, "clients_active": 10, "other_costs_monthly": 20000,
          "team": [{"name": "S1", "role": "setter", "hours_per_day": 6, "workdays_per_week": 5, "availability_pct": 90, "call_minutes": 15, "calls_held_last_30": 400, "monthly_cost": 2500},
                   {"name": "S2", "role": "setter", "hours_per_day": 6, "workdays_per_week": 5, "availability_pct": 90, "call_minutes": 15, "calls_held_last_30": 380, "monthly_cost": 2500},
                   {"name": "C1", "role": "closer", "hours_per_day": 6, "workdays_per_week": 5, "availability_pct": 90, "call_minutes": 45, "calls_held_last_30": 140, "monthly_cost": 4000}]}

def _sc(): return H.build_scorecard("appointment setter", company="Acme Coaching")

# ---------------------------------------------------------------- scorecard
def test_scorecard_traceable_plain_mission_ranked_outcomes():
    sc = _sc()
    assert sc["traceable"] is True and sc["mission"]["trace"] == ["R1"] and sc["approval_required"] is True and sc["decision"] == "owner"
    assert 4 <= len(sc["outcomes"]) <= 8 and [o["rank"] for o in sc["outcomes"]] == list(range(1, len(sc["outcomes"]) + 1))
    assert all(o["trace"] == ["R2"] for o in sc["outcomes"]) and all(c["trace"] == ["R3"] for c in sc["competencies"]) and all(n["trace"] == ["R4"] for n in sc["non_negotiables"])
    # every rubric criterion points at a requirement id that exists and at the scorecard item it came from; rank 1 weighs most
    for c in sc["rubric"]:
        assert all(t in H.RUBRIC_REQUIREMENTS for t in c["trace"]) and "R6" in c["trace"] and c["item"]
    w = [c["weight"] for c in sc["rubric"] if c["item"].startswith("outcome")]; assert w == sorted(w, reverse=True)
    assert "hiring_a_players" in H.RUBRIC_REQUIREMENTS["R2"]["source"]      # internal provenance, not a visible citation requirement
    # a competency the owner writes that flows from an outcome is linked; one that flows from nothing is flagged, not dropped
    sc2 = H.build_scorecard("appointment setter", competencies=["Books calls on the calendar fast", "Enjoys mountain biking"])
    assert sc2["competencies"][0]["relevant"] is True and sc2["competencies"][0]["flows_from"].startswith("outcome")
    assert sc2["competencies"][1]["relevant"] is False and "unlinked" in sc2["competencies"][1]["flows_from"]

def test_scorecard_rejects_bad_mission_and_outcome_counts():
    with pytest.raises(ValueError): H.build_scorecard("closer", outcomes=["Close deals", "Log the CRM", "Follow up"])               # 3 < 4
    with pytest.raises(ValueError): H.build_scorecard("closer", outcomes=[f"Outcome {i}" for i in range(9)])                       # 9 > 8
    with pytest.raises(ValueError): H.build_scorecard("closer", mission="Leverage synergies as a rockstar ninja to 10x the paradigm")  # jargon
    with pytest.raises(ValueError): H.build_scorecard("closer", mission=" ".join(["word"] * 60))                                   # not an executive summary
    assert H.build_scorecard("closer", mission="Turn booked calls into clients who are a good fit, honestly.")["mission"]["text"].startswith("Turn")

def test_protected_traits_rejected_everywhere():
    for bad in ({"mission": "Hire a young energetic closer"}, {"outcomes": ["Close deals", "Log CRM", "Follow up", "Be a family man"]},
                {"competencies": ["Attractive appearance on camera"]}, {"non_negotiables": ["No health issues", "Native speaker"]}):
        with pytest.raises(ValueError): H.build_scorecard("closer", **bad)
    with pytest.raises(ValueError): H.validate_criteria(["Has no children", "Closes deals"])
    with pytest.raises(ValueError): T.employment_decision("Ana", "decline", evidence=["too old for the team"])
    with pytest.raises(ValueError): T.review_workflow({"name": "Ana", "role": "closer", "scorecard": {"outcomes": [{"outcome": "Looks professional on camera"}]}}, AGENCY)
    assert H.validate_criteria(["Books 40 calls a month"]) == ["Books 40 calls a month"]
    # the signals derived from a scorecard never contain a protected term and the rubric passes the existing validator
    sc = _sc(); assert not any(H.PROTECTED.search(" ".join(c["signals"])) for c in sc["rubric"]); H.check_rubric(sc["rubric"])

# ---------------------------------------------------------------- evidence-bound scoring
def test_scores_require_quotes_else_unknown():
    sc = _sc()
    text = "I booked 40 calls a month for a fitness coach and kept the CRM up to date in GoHighLevel."
    r = H.score_applicant({"name": "Ava", "text": text}, sc)
    quoted = [c for c in r["criteria"] if c["status"] == "quoted"]; unknown = [c for c in r["criteria"] if c["status"] == "unknown"]
    assert quoted and all(c["quote"] and c["score"] is not None and c["quote"] in text.lower() for c in quoted)   # verbatim, from the application
    assert unknown and all(c["score"] is None and c["quote"] is None for c in unknown)
    assert r["unknown_items"] == len(unknown) and r["decision"].endswith("not a rejection)") and r["approval_required"] is True
    empty = H.score_applicant({"name": "Nil", "text": "Hello, I would love this job."}, sc)
    assert empty["score"] is None and empty["scored_items"] == 0 and all(c["status"] == "unknown" for c in empty["criteria"])

def test_keyword_negation_is_not_experience():
    rub = [{"criterion": "DM / setting experience", "weight": 3, "signals": ["dm", "setting", "cold-calling"]}]
    neg = H._rate("I have no cold-calling experience and have never done DM setting.", rub)[1][0]
    assert neg["score"] == 0 and neg["status"] == "unknown" and set(neg["negated"]) >= {"dm", "setting"} and "negated" in neg["note"]
    pos = H._rate("Two years of DM setting; I do not drink coffee.", rub)[1][0]
    assert pos["score"] > 0 and pos["status"] == "quoted" and "dm" in pos["matched"]
    # the same sentence, with and without the negation, orders two applicants correctly through screen()
    res = H.screen([{"name": "No", "text": "no DM setting experience at all"}, {"name": "Yes", "text": "3 years DM setting experience"}], rub, ai=False)
    assert [x["name"] for x in res] == ["Yes", "No"] and res[1]["score"] == 0

def test_missing_actual_outcomes_are_unknown_not_fabricated():
    sc = _sc()
    rows = H.extract_actual_outcomes("I am a fast learner and very motivated. I love talking to people.", sc)
    assert all(r["actual"] == "unknown" and r["quote"] is None and r["status"] == "unknown" for r in rows)
    rows2 = H.extract_actual_outcomes("Last year I booked 40 calls a month for a coach from inbound DMs.", sc)
    hit = [r for r in rows2 if r["status"] == "quoted"]
    assert hit and all("booked 40 calls" in r["quote"] for r in hit) and any(r["actual"] == "unknown" for r in rows2)
    assert all(r["actual"] in ("unknown", r["quote"]) for r in rows2)     # actual is either unknown or a verbatim sentence, never a paraphrase

def test_fabricated_earnings_flagged_never_credited():
    sc = _sc()
    text = "I made $250k in commission last year and generated 1.2M in sales. I booked calls daily in GoHighLevel."
    r = H.score_applicant({"name": "Big", "text": text}, sc)
    assert len(r["earnings_claims"]) >= 2 and all(c["status"] == "unverified" and c["credited"] is False and c["verify"] for c in r["earnings_claims"])
    assert any(c["amount"].lower() == "$250k" for c in r["earnings_claims"])
    claim_sent = "i made $250k in commission last year and generated 1.2m in sales"
    for c in r["criteria"]:                                    # no scored row quotes the claim sentence
        if c["score"] is not None: assert "250k" not in (c["quote"] or "") and "1.2m" not in (c["quote"] or "")
    plain = H.score_applicant({"name": "Plain", "text": "I booked calls daily in GoHighLevel."}, sc)
    assert r["score"] == plain["score"]                        # the money claims add nothing to the score
    assert H.flag_earnings_claims("I booked 40 calls a month") == []        # a volume number without money is evidence, not an earnings claim
    post = T.draft_job_post(H.build_scorecard("closer", pay="Earn $30k a month closing!"))
    assert post["blocked"] and post["earnings_claims"]

# ---------------------------------------------------------------- candidate video privacy
def test_candidate_video_is_a_consent_gated_reference():
    sc = _sc()
    app = {"name": "Vid", "text": "I set appointments for a coach.", "video": "https://www.loom.com/share/DEMO123"}
    r = H.score_applicant(app, sc)
    assert r["video"]["kind"] == "video_reference" and r["video"]["consent"] is False and r["video"]["transcript"] is None and r["video"]["stored"] is False
    assert "loom.com" not in json.dumps(r["criteria"]) and "loom.com" not in json.dumps(r["actual_outcomes"])   # URL never enters the scored text
    with pytest.raises(PermissionError): H.transcribe_video(r["video"], transcriber=lambda ref: "should not run")
    with pytest.raises(PermissionError): H.transcribe_video(H.video_reference("x", consent="yes"))           # truthy string is not consent
    ok = H.video_reference("https://www.loom.com/share/DEMO123", consent=True)
    assert H.transcribe_video(ok)["status"] == "not transcribed" and H.transcribe_video(ok)["stored"] is False
    t = H.transcribe_video(ok, transcriber=lambda ref: "FAKE transcript for test")
    assert t["status"] == "transcribed" and t["stored"] is False and t["text"].startswith("FAKE")
    form = H.application_form(sc)
    assert form["video"]["optional"] and form["video"]["consent_required"] and form["video"]["alternative"] and form["permissioned"] is True
    assert "age" in form["never_asked"] and not any(H.PROTECTED.search(q) for q in form["questions"]) and form["accessibility"]

# ---------------------------------------------------------------- member economics -> hiring need
def test_two_members_economics_give_different_hiring_needs():
    solo, ag = T.hiring_need(SOLO), T.hiring_need(AGENCY)
    assert solo["finding"] == "enablement" and solo["job_post_warranted"] is False and solo["recommendation"].startswith("no hire; enablement")
    assert ag["finding"] == "hiring_need" and ag["job_post_warranted"] is True and ag["roles"][0]["role"] == "closer" and ag["roles"][0]["additional_people"] == 1
    assert solo["finding"] != ag["finding"] and ag["ramp_lead_time_days"] == 51 and ag["decision"] == "owner"
    # capacity_need (Package 49 adapter) is what drives it
    assert H.capacity_need(CM.build(SOLO))["need"] == "enablement" and H.capacity_need(CM.build(AGENCY))["need"] == "hiring_need"
    plan_solo, plan_ag = T.team_plan(SOLO), T.team_plan(AGENCY)
    assert plan_solo["drafts"] == [] and "enablement" in plan_solo["message"] and plan_solo["enablement_checks"]
    assert len(plan_ag["drafts"]) == 1 and plan_ag["drafts"][0]["scorecard"]["family"] == "closer" and plan_ag["drafts"][0]["job_post"]["approval_required"] is True
    assert plan_ag["drafts"][0]["video"]["kind"] == "recruitment_vsl"       # performance-paid / high-churn sales role
    unknown = T.hiring_need({"team": [{"name": "X", "role": "closer"}]})
    assert unknown["finding"] == "unknown" and unknown["recommendation"].startswith("unknown") and unknown["job_post_warranted"] is False

# ---------------------------------------------------------------- drafts only; default channel labelled
def test_job_post_outreach_and_decisions_are_drafts_pending_owner():
    sc = _sc()
    post = T.draft_job_post(sc)
    assert post["approval_required"] is True and post["decision"] == "owner" and post["posted"] is False and post["title"].startswith("[DRAFT]")
    assert post["channel"]["name"] == "Upwork" and post["channel"]["default"] is True and "not a mandate" in post["channel"]["label"] and post["sop_preferred_channels"]
    assert "Compensation: to be confirmed by the owner" in post["text"] and post["missing"] == ["pay"] and "job-related skills only" in post["text"]
    assert T.draft_job_post(H.build_scorecard("virtual assistant", pay="$900/month"))["missing"] == []
    own = T.draft_job_post(sc, channel="Paid Facebook group"); assert own["channel"]["default"] is False
    qid = T.draft_job_post(sc, queue=True)["queue_id"]
    q = db.q("SELECT * FROM queue WHERE id=?", (qid,), one=True)
    assert q["status"] == "pending" and "not posted" in q["channel"] and q["demo"] == 0
    out = T.draft_outreach({"name": "Jo Doe", "url": "https://www.contra.com/jodoe", "why": "mentions setting"}, sc)
    assert out["sent"] is False and out["approval_required"] is True and out["decision"] == "owner" and "Hi Jo" in out["text"]
    for kind in T.DECISION_KINDS:
        d = T.employment_decision("Ana", kind, evidence=["Booked 42 calls in month 2 (CRM)"])
        assert d["approval_required"] is True and d["decision"] == "owner" and d["executed"] is False and d["status"] == "draft"
    bare = T.employment_decision("Ana", "end_trial", review={"assessable": False, "why": "10 days in seat on a 30-day ramp", "reviews_held": 0})
    assert bare["ready_for_owner"] is False and len(bare["fairness_checks"]) >= 3
    with pytest.raises(ValueError): T.employment_decision("Ana", "fire")
    blob = json.dumps([post, out, bare]).lower()                 # no draft carries an executed/sent/posted/approved state
    for frag in ('"status": "approved"', '"posted": true', '"sent": true', '"executed": true', '"approval_required": false'): assert frag not in blob

# ---------------------------------------------------------------- fair review workflow with ramp expectations
def test_review_workflow_ramp_from_capacity_model():
    hire = {"name": "New", "role": "closer", "hours_per_day": 6, "call_minutes": 45, "days_in_seat": 10, "scorecard": H.build_scorecard("closer")}
    w = T.review_workflow(hire, AGENCY)
    assert w["kind"] == "review_workflow" and w["approval_required"] is True and w["decision"] == "owner"
    assert w["assessable"] is False and "10 days in seat" in w["why"]                     # inside the 30-day ramp/sales cycle: not judged
    re_ = w["ramp_expectations"]
    assert re_["ramp_days"] == 30 and re_["assessable_after_days"] == 30 and re_["ramp_lead_time_days"] == 51 and re_["conversion_basis"] == "ramping cohort"
    assert re_["ramp_close_pct"] == 10.0 and any(a["field"] == "ramp_close_pct" for a in re_["assumptions"])   # half the performing rate, labelled as an assumption
    assert any("day 30" in c["when"] for c in w["cadence_proposal"]) and any("day 90" in c["when"] for c in w["cadence_proposal"])
    assert all(not H.PROTECTED.search(c) for c in w["criteria"]) and len(w["criteria"]) == 4
    later = T.review_workflow(dict(hire, days_in_seat=45), AGENCY)
    assert later["assessable"] is True
    longer = T.review_workflow(hire, dict(AGENCY, ramp_days=60))
    assert longer["ramp_expectations"]["ramp_lead_time_days"] == 81 and any("day 60" in c["when"] for c in longer["cadence_proposal"])

# ---------------------------------------------------------------- hiring video type and batch shortlist
def test_video_type_and_batch_shortlist_role_appropriate():
    setter, va = _sc(), H.build_scorecard("virtual assistant", pay="$900/month")
    assert H.hiring_video_plan(setter)["kind"] == "recruitment_vsl" and H.hiring_video_plan(va)["kind"] == "scorecard_walkthrough"
    assert H.hiring_video_plan(va, performance_pay=True)["kind"] == "recruitment_vsl"
    for plan in (H.hiring_video_plan(setter), H.hiring_video_plan(va)):
        assert plan["approval_required"] is True and plan["earnings_claims_allowed"] is False
    assert "never invented" in H.hiring_video_plan(setter)["outline"][3] and "$900/month" in H.hiring_video_plan(va)["outline"][3]
    apps = [{"name": f"A{i}", "text": "booked calls daily in GoHighLevel for a coach" if i % 2 else "hello"} for i in range(7)]
    screened = [H.score_applicant(a, setter) for a in apps]
    sl = H.batch_shortlist(screened, setter)
    assert sl["reviewed_as_batch"] is True and sl["n_interviews"] == 3 and "sales role" in sl["role_rule"] and sl["decision"] == "owner"
    assert set(sl["unscored_need_follow_up"]) == {"A0", "A2", "A4", "A6"} and all(s["score"] is not None for s in sl["shortlist"])
    small = H.batch_shortlist(screened[:2], va)
    assert "wait" in small and small["n_interviews"] <= 3 and "1-3" in small["role_rule"]
