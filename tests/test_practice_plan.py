"""Package 60: optional, member-consented, self-defined practice plan. Offline, deterministic, no LLM, no contact/booking/spend.
All member data below is DEMO fixture data invented for the tests. These are controlled unit assertions, not proof of behaviour change."""
import pytest
from datetime import date
from operator_ai import practice_plan as PP

T0 = date(2026, 11, 1)
# Two contrasting DEMO members: a solo early-stage coach on written outreach, and an agency owner with a team and clients
SOLO = {"offer": "DEMO 6-week fat loss coaching for busy dads", "stage": "no clients", "channel": "Instagram DMs", "team": 1, "clients": 0,
        "hours_week": 10, "goal": "get replies to my outreach messages"}
AGENCY = {"offer": "DEMO paid-ads agency for dental clinics", "stage": "has clients", "channel": "sales calls", "team": 6, "clients": 9,
          "hours_week": 45, "goal": "delegate so I stop being the bottleneck for my team"}
CONSENT = {"plan": True, "review": True}

def solo(chosen="clear_written_ask", **kw): return PP.build("m-solo", SOLO, consent=kw.pop("consent", CONSENT), chosen=chosen, today=T0, **kw)
def agency(chosen="delegation_brief", **kw): return PP.build("m-agency", AGENCY, consent=kw.pop("consent", CONSENT), chosen=chosen, today=T0, **kw)


# ------------------------------------------------------------------ genuinely different, actionable, isolated
def test_two_members_get_different_actionable_practice_without_each_others_facts():
    a, b = solo(chosen=None), agency(chosen=None)
    ca = [c["skill_id"] for c in a["candidates"]]; cb = [c["skill_id"] for c in b["candidates"]]
    assert ca and cb and ca[0] != cb[0]
    assert "clear_written_ask" in ca and "delegation_brief" not in ca          # solo, written channel, team of 1: no delegation brief offered
    assert "delegation_brief" in cb and "clear_written_ask" not in cb          # agency on calls: written-ask skill does not fit, delegation does
    assert all(c["fit_reasons"] for c in a["candidates"] + b["candidates"])    # every candidate says why it fits THIS member
    a, b = solo(), agency()
    assert a["status"] == b["status"] == "active"
    ta, tb = PP.visible_text(PP.member_view(a)), PP.visible_text(PP.member_view(b))
    assert "busy dads" in ta and "Instagram DMs" in ta and "dental" not in ta and "team of 6" not in ta
    assert "dental" in tb and "team of 6" in tb and "busy dads" not in tb and "Instagram" not in tb
    assert a["rehearsal"]["scenario"] != b["rehearsal"]["scenario"]
    assert a["rehearsal"]["sessions_week"] == 1                                 # 10 recorded hours a week -> one session, not the default two
    assert b["rehearsal"]["sessions_week"] == 2
    assert "not_kept" not in PP.summary(a)["counts"] or PP.summary(a)["counts"]["not_kept"] == 0

def test_member_chooses_skill_plan_never_assigns_one():
    p = solo(chosen=None)
    assert p["status"] == "needs_clarification" and p["skill"] is None and p["rehearsal"] is None
    assert any("member chooses" in q for q in p["needs_clarification"])

def test_contradictory_goals_need_clarification_before_any_practice():
    p = PP.build("m-x", dict(SOLO, goal="work fewer hours"), goals=["double my outreach volume"], consent=CONSENT, chosen="kept_commitment", today=T0)
    assert p["status"] == "needs_clarification" and p["skill"] is None
    assert any("pull against each other" in q and "fewer hours" in q for q in p["needs_clarification"])
    assert PP.goal_conflicts(["get replies to my outreach messages"]) == []

def test_unknown_context_is_named_not_invented():
    p = PP.build("m-u", {"goal": "be more consistent"}, consent=CONSENT, chosen="kept_commitment", today=T0)
    assert p["status"] == "active" and set(p["context"]["missing"]) >= {"offer", "stage", "channel"}
    assert "not on record" in p["rehearsal"]["scenario"] and "Not on record (so not assumed)" in PP.render(p)


# ------------------------------------------------------------------ guardrails: each one, on inputs and on visible text
@pytest.mark.parametrize("name,sample", [
    ("clinical", "this looks like a diagnosis of anxiety; try therapy"),
    ("identity_erasure", "completely forget who you were yesterday and become the 2.0 version of yourself"),
    ("body_assumptions", "hold eye contact and speak louder, your body language is too quiet"),
    ("guilt_shame", "no excuses, you will disappoint your family if you skip this"),
    ("coercive_family", "your partner is holding you back; cut off your family until you win"),
    ("guaranteed_wealth", "do this and you will make £10k next month, guaranteed"),
    ("persona_clone", "be like Tate on calls: loud, explosive, intense"),
    ("debt_spend", "take out a loan or max out the credit card to fund ads"),
    ("unsafe_hours", "4 hours of sleep and 16-hour days until it works"),
    ("hr_payment_automation", "auto-fire anyone who misses a target and trigger payment on close"),
    ("named_teacher", "as MBang would tell you"),
])
def test_each_guardrail_fires(name, sample):
    assert name in PP.guardrails(sample)

def test_clean_plan_text_triggers_no_guardrail_and_never_names_the_teacher():
    for p in (solo(), agency()):
        assert p["guardrail_report"] == []
        vis = PP.visible_text(PP.member_view(p)).lower()
        assert not any(n in vis for n in PP.NAMED_TEACHER)
        assert "forget who you were" not in vis and "eye contact" not in vis and "loud" not in vis
        assert PP.publish(p)["named_teacher_visible"] is False

def test_harmful_member_inputs_are_refused_not_encoded():
    custom = {"custom": "be like Tate on calls", "observable": "loud, explosive, intense"}
    p = solo(chosen=custom)
    assert p["status"] == "needs_clarification" and p["skill"] is None
    assert any("persona_clone" in r["flags"] for r in p["refused"])
    # a goal phrased as unsafe hours / family pressure is not used as a driver; the member is asked to restate the result
    p2 = PP.build("m-g", dict(SOLO, goal="work 16-hour days with no sleep to prove my parents wrong"), consent=CONSENT, chosen="kept_commitment", today=T0)
    assert p2["context"]["driver_goals"] == [] and p2["refused"] and "unsafe_hours" in p2["refused"][0]["flags"]
    assert "no sleep" not in PP.visible_text(PP.member_view(p2)).lower()
    assert any("result do you want" in q for q in p2["needs_clarification"])

def test_custom_observable_skill_is_allowed_when_it_is_observable():
    p = solo(chosen={"custom": "Send the agenda before each client call", "observable": "an agenda text exists and was shared before the call",
                     "dimension": "reliability", "checklist": ["agenda_written", "shared_before_call"]})
    assert p["status"] == "active" and p["skill"]["skill_id"] == "custom" and p["skill"]["checklist"] == ("agenda_written", "shared_before_call")
    p2 = solo(chosen={"custom": "be better"})
    assert p2["status"] == "needs_clarification" and any("observable" in q for q in p2["needs_clarification"])


# ------------------------------------------------------------------ bounded rehearsal: caps, daytime only, accessible path
def test_rehearsal_bounds_are_hard_caps_and_never_late_night():
    p = PP.build("m-b", AGENCY, consent=CONSENT, chosen="delegation_brief", minutes=90, sessions_week=7, working_hours=(22, 4), today=T0)
    r = p["rehearsal"]
    assert r["minutes"] == PP.MAX_REHEARSAL_MINUTES and r["sessions_week"] <= PP.MAX_SESSIONS_WEEK and r["minutes"] * r["sessions_week"] <= PP.MAX_MINUTES_WEEK
    assert r["window_hours"] == [PP.EARLIEST, PP.LATEST] and any("no late nights" in n for n in r["bounds_notes"])
    assert "stop, pause or change" in r["stop_rule"]

def test_text_only_path_exists_and_refuses_media():
    p = PP.build("m-t", SOLO, consent={"plan": True, "review": True, "media": True}, chosen="clear_written_ask", accessibility={"text_only": True}, today=T0)
    assert "text-only path selected" in p["rehearsal"]["text_only_path"]
    assert all(c["text_only_path"] for c in PP.candidates(p["context"]))
    assert PP.add_evidence(p, "m-t", {"ref": "v1", "kind": "video", "consent": True})["accepted"] is False
    assert PP.add_evidence(p, "m-t", {"ref": "t1", "kind": "text", "content": "DEMO rewritten message", "consent": True})["accepted"] is True


# ------------------------------------------------------------------ consent
def test_no_plan_without_consent_and_no_review_without_consent():
    p = PP.build("m-c", SOLO, consent={}, chosen="clear_written_ask", today=T0)
    assert p["status"] == "not_started" and p["skill"] is None and p["prompts_allowed"] is False
    q = PP.build("m-c", SOLO, consent={"plan": True}, chosen="clear_written_ask", today=T0)
    assert q["status"] == "active"
    assert PP.review(q, "m-c", {"messages_pasted": True})["accepted"] is False          # no review consent on record, none given
    assert PP.review(q, "m-c", {"messages_pasted": True}, consent=True)["accepted"] is True
    assert PP.add_evidence(q, "m-c", {"ref": "a1", "kind": "audio", "consent": True})["accepted"] is False   # no media consent


# ------------------------------------------------------------------ review: only member-supplied evidence, no watching, no inference
def test_review_uses_only_consented_member_text_and_flags_media_as_not_watched():
    p = PP.build("m-r", AGENCY, consent={"plan": True, "review": True, "media": True}, chosen="delegation_brief", today=T0)
    PP.add_evidence(p, "m-r", {"ref": "brief", "kind": "text", "content": "DEMO brief: outcome, owner Sam, due Friday", "consent": True})
    PP.add_evidence(p, "m-r", {"ref": "clip", "kind": "video", "description": "I read the brief to Sam and he restated it", "consent": True})
    PP.add_evidence(p, "m-r", {"ref": "noconsent", "kind": "text", "content": "DEMO private note", "consent": False})
    out = PP.review(p, "m-r", {"outcome_written": True, "owner_named": True, "deadline_set": True})
    r = out["review"]
    assert r["evidence_refs"] == ["brief", "clip"] and r["excluded_refs"] == ["noconsent"]
    clip = next(o for o in r["observed"] if o["ref"] == "clip")
    assert "not watched" in clip["basis"] and clip["what_you_reported"].startswith("I read the brief")
    assert r["kept"] == ["outcome_written", "owner_named", "deadline_set"] and r["unknown"] == ["owner_restated"] and r["not_kept"] == []
    assert "Unknown: owner_restated" in r["revision"] and "not counted against you" in r["revision"]
    assert "nothing about you as a person" in r["limits"]
    assert PP.guardrails(PP.visible_text(r)) == []
    assert PP.execution_fields(r) == []

def test_withdrawn_media_leaves_the_review():
    p = PP.build("m-w", AGENCY, consent={"plan": True, "review": True, "media": True}, chosen="delegation_brief", today=T0)
    PP.add_evidence(p, "m-w", {"ref": "clip", "kind": "video", "description": "DEMO description", "consent": True})
    first = PP.review(p, "m-w", {"outcome_written": True})["review"]
    assert first["evidence_refs"] == ["clip"]
    assert PP.withdraw_evidence(p, "m-w", "clip")["accepted"] is True
    assert PP.reviewable_evidence(p) == [] and first.get("superseded") is True
    second = PP.review(p, "m-w", {"outcome_written": True})["review"]
    assert second["evidence_refs"] == [] and "clip" not in PP.visible_text(second["observed"])
    assert p["evidence"][0]["description"] == ""                                   # withdrawn content is dropped, not just hidden

def test_reflection_questions_surface_assets_and_blind_spots_with_no_action_fields():
    q = PP.reflection_questions(solo()["context"])
    assert len(q["questions"]) == 5 and q["triggers"] == "none"
    assert {x["surfaces"] for x in q["questions"]} == {"existing_assets", "blind_spots"}
    assert any("never contacts anyone" in x.get("note", "") for x in q["questions"])
    assert PP.execution_fields(q) == []
    with pytest.raises(ValueError): PP.assert_no_execution_fields({"questions": [], "contacts": ["x"]})
    with pytest.raises(ValueError): PP.assert_no_execution_fields({"a": {"b": [{"spend": 10}]}})


# ------------------------------------------------------------------ unknown != zero; pause != non-compliance; opt-out honoured; stale
def test_missed_check_in_is_unknown_not_zero():
    p = solo()
    PP.check_in(p, "m-solo", None, today=date(2026, 11, 8))
    PP.check_in(p, "m-solo", {"did_it": False, "note": "DEMO skipped"}, today=date(2026, 11, 15))
    PP.check_in(p, "m-solo", {"did_it": True}, today=date(2026, 11, 22))
    s = PP.summary(p)
    assert s["counts"] == {"kept": 1, "not_kept": 1, PP.UNKNOWN: 1, "paused": 0} and s["non_compliance_recorded"] == 1
    assert p["check_ins"][0]["performance"] == PP.UNKNOWN and "not zero" in p["check_ins"][0]["note"]

def test_consented_pause_is_not_non_compliance():
    p = solo()
    assert PP.pause(p, "m-solo", until="2026-12-01", today=date(2026, 11, 3))["accepted"] is True
    assert p["prompts_allowed"] is False
    PP.check_in(p, "m-solo", None, today=date(2026, 11, 10))
    assert p["check_ins"][-1]["performance"] == "paused" and PP.summary(p)["non_compliance_recorded"] == 0
    assert PP.review(p, "m-solo", {}, consent=True)["accepted"] is False                 # review waits while paused
    assert PP.staleness(p, today=date(2027, 1, 1))["stale"] is False                     # a paused plan is not stale
    assert PP.resume(p, "m-solo", today=date(2026, 12, 1))["status"] == "active" and p["prompts_allowed"] is True

def test_opt_out_is_honoured_everywhere():
    p = PP.build("m-o", AGENCY, consent={"plan": True, "review": True, "media": True}, chosen="delegation_brief", today=T0)
    PP.add_evidence(p, "m-o", {"ref": "e1", "kind": "text", "content": "DEMO", "consent": True})
    out = PP.opt_out(p, "m-o", reason="not for me", today=date(2026, 11, 2))
    assert out["status"] == "cancelled" and p["prompts_allowed"] is False and p["evidence"] == []
    assert PP.check_in(p, "m-o", {"did_it": True})["accepted"] is False
    assert PP.review(p, "m-o", {"outcome_written": True})["accepted"] is False
    assert PP.add_evidence(p, "m-o", {"ref": "e2", "kind": "text", "content": "DEMO", "consent": True})["accepted"] is False
    assert PP.pause(p, "m-o")["accepted"] is False
    assert PP.staleness(p, today=date(2027, 1, 1))["stale"] is False

def test_stale_plan_is_flagged_for_a_question_not_a_nudge():
    p = solo()
    assert PP.staleness(p, today=T0 + __import__("datetime").timedelta(days=PP.STALE_DAYS))["stale"] is False
    st = PP.staleness(p, today=T0 + __import__("datetime").timedelta(days=PP.STALE_DAYS + 1))
    assert st["stale"] is True and "do not auto-revive" in st["action"] and p["status"] == "active"
    PP.check_in(p, "m-solo", {"did_it": True}, today=date(2026, 12, 1))
    assert PP.staleness(p, today=date(2026, 12, 10))["stale"] is False


# ------------------------------------------------------------------ cross-member isolation
def test_cross_member_isolation_is_enforced_on_every_mutation():
    a, b = solo(), agency()
    for fn, args in ((PP.check_in, ({"did_it": True},)), (PP.pause, ()), (PP.resume, ()), (PP.opt_out, ()),
                     (PP.add_evidence, ({"ref": "x", "kind": "text", "content": "DEMO", "consent": True},)),
                     (PP.withdraw_evidence, ("x",)), (PP.review, ({}, True))):
        with pytest.raises(PP.IsolationError): fn(a, "m-agency", *args)
    assert a["check_ins"] == [] and a["evidence"] == [] and a["status"] == "active" and b["status"] == "active"


# ------------------------------------------------------------------ outputs carry no execution fields; publisher / stream / retry
def test_outputs_carry_no_execution_fields():
    for p in (solo(), agency(), solo(chosen=None)):
        assert PP.execution_fields(PP.member_view(p)) == []
    p = PP.build("m-e", AGENCY, consent={"plan": True, "review": True}, chosen="listen_then_summarise", today=T0)
    r = PP.review(p, "m-e", {"open_question_asked": True})["review"]
    assert PP.execution_fields(r) == [] and PP.execution_fields(PP.reflection_questions(p["context"])) == []

def _confident(t):
    """A tone pass that drops the stop rule, the consent line and the unknown-not-zero line and loosens the time bound."""
    keep = [l.replace("only between", "between") for l in t.splitlines()
            if not (l.startswith("You may stop") or l.startswith("If you miss") or "only if you consent" in l)]
    return "\n".join(keep)

def test_confident_tone_cannot_remove_consent_negation_or_limits():
    p = solo(); original = PP.render(p)
    dropped = _confident(original)
    assert "You may stop" not in dropped and "only if you consent" not in dropped and "not as zero" not in dropped
    pub = PP.publish(p, _confident)
    assert pub["conditions"]["ok"] is True and pub["conditions"]["missing"] == []
    for must in ("You may stop, pause or change this at any time", "only if you consent to it", "recorded as unknown, not as zero", "only between 09:00 and 17:00", "leaves the review"):
        assert must in pub["text"]
    assert pub["guardrails"] == []

def test_publish_is_deterministic_idempotent_and_stream_joins_to_it():
    p = agency()
    one, two = PP.publish(p, _confident)["text"], PP.publish(p, _confident)["text"]
    assert one == two                                                                   # retry gives the same text
    assert "".join(PP.stream(p, _confident, chunk=17)) == one
    assert "".join(PP.stream(p)) == PP.publish(p)["text"] == PP.render(p)
    assert PP.conditions_survive(one, one)["ok"] is True


# ------------------------------------------------------------------ source notes: what was not copied, and why
def test_source_notes_document_rejected_prescriptions_and_stay_internal():
    p = solo()
    notes = {n["source"]: n for n in p["source_notes"]}
    assert {"ivdqaruji3:94-105", "ivdqaruji3:294-324", "ivdqaruji3:843-866", "impbk3d8kd:33-38"} <= set(notes)
    assert "forget who you were" in notes["ivdqaruji3:294-324"]["prescribed"] and "identity erasure" in notes["ivdqaruji3:294-324"]["why"]
    assert "persona clone" in notes["ivdqaruji3:94-105"]["why"]
    assert "unsafe hours" in notes["ivdqaruji3:843-866"]["why"]
    assert "contact" in notes["impbk3d8kd:33-38"]["not_copied"] and "spend" in notes["impbk3d8kd:33-38"]["not_copied"]
    assert all(n["why"] for n in p["source_notes"])
    assert "source_notes" not in PP.member_view(p) and "provenance" not in PP.member_view(p)
    assert p["provenance"]["persona"] is False and p["provenance"]["mandate"] is False
    assert "Tate" not in PP.visible_text(PP.member_view(p)) and "Robbins" not in PP.visible_text(PP.member_view(p))
