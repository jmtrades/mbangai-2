"""Package 59: tenant/account/channel-bound community capability manifest; drafts queue only; moderation previews with exact
violation/evidence/reason and reversible remediation; no coercive removal; no policy from a keyword; signup codes grant nothing;
dedup, cancel, opt-out and withdrawn permission honoured; demo posts labelled. Everything offline, nothing executes."""
import json
import pytest
from operator_ai import db, community_ops as C

T, ACC, CH = "tenant-pilates", "acct-main", "whatsapp:clients"
RULES = [{"id": "r1", "text": "No unsolicited promotion of your own offers"}, {"id": "r2", "text": "No explicit or violent media"}]

@pytest.fixture(scope="module", autouse=True)
def _db():
    db.init()

def test_manifest_separates_capabilities_and_executes_nothing():
    m = C.manifest(T, ACC, CH)
    assert set(m["capabilities"]) == set(C.CAPABILITIES) and m["executes_anything"] is False
    assert m["capabilities"]["content_draft"]["status"] == "built"
    for k in C.CAPABILITIES:
        c = m["capabilities"][k]; assert c["executes"] is False
        if k != "content_draft": assert c["status"] == "unverified" and "builder" in " ".join(c["requires"]).lower()
    v = C.manifest(T, ACC, CH, verified={"delivery": "Builder checked the WhatsApp Business connector on 2026-11-01"})
    assert v["capabilities"]["delivery"]["status"] == "verified_by_builder" and v["capabilities"]["delivery"]["executes"] is False

def test_unbound_or_cross_tenant_requests_fail_closed():
    with pytest.raises(PermissionError): C.manifest("", ACC, CH)
    with pytest.raises(PermissionError): C.manifest(T, None, CH)
    with pytest.raises(PermissionError): C.membership_view(T, ACC, CH, requester_tenant="tenant-other", requester_role="owner")
    with pytest.raises(PermissionError): C.membership_view(T, ACC, CH, requester_tenant=T, requester_role="member")
    mv = C.membership_view(T, ACC, CH, requester_tenant=T, requester_role="owner")
    assert mv["members"] is None and mv["status"] == "unverified"

def test_signup_community_code_grants_no_group_authority():
    assert C.code_grants_group_authority("JOIN-2026")["granted"] is False
    assert C.permission(T, ACC, CH, "new-member", "group_creation") is None and C.can(T, ACC, CH, "new-member", "proposed_removal") is False

def test_platform_choice_is_contextual_not_a_whatsapp_mandate():
    ex = C.choose_platform({"existing_community": {"platform": "skool", "members": 13000, "paid": True}, "expected_members": 500})
    assert ex["platform"] == "skool" and ex["mode"] == "existing community" and "paid" in ex["reasons"][0]
    big = C.choose_platform({"expected_members": 8000}); assert big["mode"] == "broadcast"
    small = C.choose_platform({"expected_members": 150, "needs_interactive": True}); assert small["mode"] == "interactive"
    unk = C.choose_platform({}); assert unk["mode"] == "unknown" and unk["platform"] is None
    assert "write the group rules and post them first" in ex["before_launch"] and any("WhatsApp" in n for n in ex["not"])

def test_drafts_queue_only_promises_need_confirmation_and_demo_is_labelled():
    d = C.draft_post(T, ACC, CH, "Live teardown this Thursday: drop your funnel link and I'll reply to every one.")
    assert d["status"].startswith("needs_confirmation") and d["queue_id"] is None and set(d["promise"]["unconfirmed"]) == {"reply_everyone", "live_event"}
    ok = C.draft_post(T, ACC, CH, "Live teardown this Thursday: drop your funnel link and I'll reply to every one.", confirmed={"owner_replies": True, "live_event": True})
    assert ok["status"] == "queued (not posted)" and ok["queue_id"]
    row = db.q("SELECT * FROM queue WHERE id=?", (ok["queue_id"],), one=True)
    assert row["status"] == "pending" and row["channel"] == "draft (not posted)" and json.loads(row["meta"])["tenant"] == T
    demo = C.draft_post(T, ACC, CH, "Welcome to the group. Post your one number for the week.", demo=True)
    drow = db.q("SELECT * FROM queue WHERE id=?", (demo["queue_id"],), one=True)
    assert drow["body"].startswith("[DEMO]") and drow["subject"].startswith("[DEMO]") and drow["demo"] == 1
    assert C.promise_check("New in the classroom: the hook lesson.")["unconfirmed"] == ["new_lesson"]

def test_withdrawn_permission_and_opt_out_are_honoured():
    C.set_permission(T, ACC, CH, "setter-1", "announcement_permission", True)
    assert C.draft_post(T, ACC, CH, "Reminder: rules are pinned at the top.", actor="setter-1", queue=False)["status"] == "draft"
    C.withdraw_permission(T, ACC, CH, "setter-1", "announcement_permission")
    b = C.draft_post(T, ACC, CH, "Reminder: rules are pinned at the top.", actor="setter-1")
    assert b["status"].startswith("blocked") and b["queue_id"] is None
    C.opt_out(T, ACC, CH, "m-7")
    f = C.recipients_filter(T, ACC, CH, ["m-5", "m-7", "m-9"])
    assert f["kept"] == ["m-5", "m-9"] and f["suppressed"] == 1
    assert C.opted_out("tenant-other", ACC, CH, "m-7") is False                        # opt-outs are bound to the group

def test_moderation_preview_shows_violation_evidence_reason_and_reversible_remedy():
    p = C.moderation_preview(T, ACC, CH, {"message_ref": "msg-1", "author_ref": "u-1", "text": "Buy my course now, link in bio", "reason": "self-promo", "rule_id": "r1"}, RULES)
    assert p["violation"]["rule_id"] == "r1" and p["violation"]["rule"] == RULES[0]["text"] and p["evidence"]["quote"].startswith("Buy my course")
    assert p["remediation"]["reversible"] is True and p["proposed_removal"] is False and p["executes"] is False and p["status"] == "proposed" and p["duplicate"] is False
    assert all(o["reversible"] for o in p["options"])                                   # removal not even offered on a first violation
    dup = C.moderation_preview(T, ACC, CH, {"message_ref": "msg-1", "author_ref": "u-1", "text": "Buy my course now, link in bio", "reason": "self-promo", "rule_id": "r1"}, RULES)
    assert dup["duplicate"] is True and dup["job_id"] == p["job_id"]
    assert db.q("SELECT COUNT(*) n FROM community_mod_jobs WHERE message_ref='msg-1'", one=True)["n"] == 1

def test_no_policy_from_a_keyword_alone_and_no_removal_for_complaint_or_opt_out():
    k = C.moderation_preview(T, ACC, CH, {"message_ref": "msg-2", "author_ref": "u-2", "text": "this casino of a market lol", "reason": "gambling keyword"}, RULES)
    assert k["violation"] is None and k["remediation"] is None and k["proposed_removal"] is False and "no written rule" in k["note"]
    u = C.moderation_preview(T, ACC, CH, {"message_ref": "msg-3", "author_ref": "u-3", "text": "x", "reason": "self-promo", "rule_id": "r9"}, RULES)
    assert u["violation"] is None                                                       # rule id not in the written rules
    c = C.moderation_preview(T, ACC, CH, {"message_ref": "msg-4", "author_ref": "u-4", "text": "This group is useless, the host never answers", "reason": "complaint"}, RULES)
    assert c["violation"] is None and c["remediation"]["action"] == "respond_and_log" and c["proposed_removal"] is False
    o = C.moderation_preview(T, ACC, CH, {"message_ref": "msg-5", "author_ref": "u-5", "text": "please take me off this list", "reason": "opt_out"}, RULES)
    assert o["remediation"]["action"] == "honour_opt_out" and o["proposed_removal"] is False and o["violation"] is None

def test_removal_only_after_repeated_written_rule_violations_and_still_a_proposal():
    for i in range(2):
        C.moderation_preview(T, ACC, CH, {"message_ref": f"rep-{i}", "author_ref": "u-rep", "text": "promo spam", "reason": "self-promo", "rule_id": "r1"}, RULES)
    third = C.moderation_preview(T, ACC, CH, {"message_ref": "rep-2", "author_ref": "u-rep", "text": "promo spam again", "reason": "self-promo", "rule_id": "r1"}, RULES)
    assert third["proposed_removal"] is True and third["evidence"]["prior_violations"] == 2 and third["executes"] is False
    assert third["remediation"]["reversible"] is True and any(o["action"] == "remove" and o["reversible"] is False for o in third["options"])
    other = C.moderation_preview("tenant-other", ACC, CH, {"message_ref": "rep-3", "author_ref": "u-rep", "text": "promo", "reason": "self-promo", "rule_id": "r1"}, RULES)
    assert other["evidence"]["prior_violations"] == 0                                   # strikes never cross tenants

def test_cancel_receipt_and_idempotent_replay():
    p = C.moderation_preview(T, ACC, CH, {"message_ref": "msg-c", "author_ref": "u-c", "text": "promo", "reason": "self-promo", "rule_id": "r1"}, RULES)
    with pytest.raises(PermissionError): C.cancel_job(p["job_id"], "tenant-other")
    with pytest.raises(PermissionError): C.record_receipt(p["job_id"], T, "removed", verified=False)
    assert C.cancel_job(p["job_id"], T)["status"] == "cancelled"
    assert C.cancel_job(p["job_id"], T)["changed"] is False                              # replay is a no-op
    again = C.moderation_preview(T, ACC, CH, {"message_ref": "msg-c", "author_ref": "u-c", "text": "promo", "reason": "self-promo", "rule_id": "r1"}, RULES)
    assert again["duplicate"] is True and again["status"] == "cancelled"                # a cancelled job does not come back as a new one
    with pytest.raises(ValueError): C.record_receipt(p["job_id"], T, "removed", verified=True)
    q = C.moderation_preview(T, ACC, CH, {"message_ref": "msg-r", "author_ref": "u-r", "text": "promo", "reason": "self-promo", "rule_id": "r1"}, RULES)
    assert C.record_receipt(q["job_id"], T, "warned (connector read-back)", verified=True)["status"] == "confirmed"
