"""Package 15: segmented email / SMS / WhatsApp lifecycle (operator_ai/lifecycle.py). Offline; nothing is sent: every released step is
a queue DRAFT. Fixtures are labelled DEMO."""
import threading, time
from datetime import datetime
from zoneinfo import ZoneInfo
import pytest
from operator_ai import tenancy, db, settings, exec_hub as hub, lifecycle as LC, channels_ext as CX
from operator_ai.areas import email_send as EM
from tests.exec_fakes import net, tenant, OWNER, Resp  # noqa: F401

# DEMO members: two different businesses with different offers, assets and sales motions
COACH = {"id": "m-coach", "business": "DEMO Ridgeway Coaching", "offer": "the 12-week Sales Floor programme", "sales_motion": "sales_team",
         "assets": ["the Sales Floor starter checklist", "the onboarding video"], "credibility": ["4.6/5 on Trustpilot from 212 reviews", "team photos on ridgeway.example/team"],
         "qualifiers": ["The fee is 1,500 GBP per month and you can cancel after 30 days.", "Results vary and nothing here is guaranteed."]}
SHOP = {"id": "m-shop", "business": "DEMO Northlight Desks", "offer": "the Northlight standing desk", "sales_motion": "ecommerce",
        "assets": ["the how-to-assemble video", "the independent review of the Northlight desk", "the monitor arm"],
        "credibility": ["free 30-day returns", "unboxing video on northlight.example"], "qualifiers": ["Returns are free within 30 days; after that a 15 GBP collection fee applies."]}
NEW_LEAD = {"name": "Sam", "email": "sam@example.com", "source": "meta_ad", "stage": "new_lead", "origin": {"ad": "Sales Floor ad #3", "form": "Apply now form"},
            "answers": {"team size": "4", "revenue": "under 50k/mo"}, "fields": {"city": "Leeds", "job": "agency owner", "timezone": "Europe/London"},
            "lead_magnet": "the Sales Floor scorecard", "events": [{"type": "opened"}, {"type": "clicked"}, {"type": "opened"}]}
BUYER = {"name": "Jo", "email": "jo@example.org", "source": "shopify", "events": [{"type": "purchased"}], "purchases": [{"sku": "Northlight desk"}],
         "fields": {"timezone": "America/Los_Angeles", "device": "mobile"}}
SKIMMER = {"name": "Lee", "email": "lee@example.com", "source": "webinar", "stage": "lead", "events": [{"type": "registered_event"}], "fields": {"age": "34"}}

def _ws():
    t = tenant(); LC.install(); return t

# ---------------------------------------------------------------- segmentation is bound to CRM signals and stays member-specific
def test_segments_trace_to_crm_signals_and_unknowns_are_honest():
    with tenancy.use(_ws()):
        s = LC.segment(NEW_LEAD)
        assert s["dims"]["funnel_stage"] == "new_lead" and s["dims"]["geographic"] == "Leeds" and s["dims"]["engagement"] == "avid" and s["dims"]["lead_magnet"].startswith("the Sales Floor")
        assert s["evidence"]["engagement"].startswith("3 open") and "source:meta_ad" in s["tags"]
        assert "purchases" in s["unknown"] and "membership" in s["unknown"] and len(s["unknown"]) + s["known"] == 15
        b = LC.segment(BUYER); assert b["dims"]["funnel_stage"] == "customer" and b["dims"]["loyalty"] == "first_buyer" and b["dims"]["device"] == "mobile"
        k = LC.segment(SKIMMER); assert k["dims"]["engagement"] == "skimmer" and k["dims"]["events"] == "attendee" and k["dims"]["demographic"] == "age=34"
        assert LC.segment({})["known"] == 0

def test_two_members_two_segments_different_content_and_cadence():
    with tenancy.use(_ws()):
        a = LC.plan(COACH, NEW_LEAD); b = LC.plan(SHOP, BUYER); c = LC.plan(COACH, SKIMMER)
        assert a["kind"] == "nurture" and b["kind"] == "post_purchase" and c["kind"] == "reactivation"
        assert a["steps"][0]["kind"] == "origin_reminder" and "Sales Floor ad #3" in a["steps"][0]["body"] and "team size: 4" in a["steps"][0]["body"]
        assert b["steps"][0]["kind"] == "transactional" and "Northlight desk" in b["steps"][0]["subject"]
        assert any("how-to-assemble" in s["body"] for s in b["steps"]) and all("Ridgeway" not in s["body"] for s in b["steps"])
        assert all("Ridgeway" in s["body"] for s in a["steps"]) and any("Leeds" in s["subject"] for s in a["steps"])
        assert a["gap_days"] == 2 and c["gap_days"] == 5          # avid reader vs skimmer: different cadence
        assert [s["subject"] for s in a["steps"]] != [s["subject"] for s in c["steps"]]
        # the member's qualifier sentences ride on every marketing step
        assert all("1,500 GBP" in s["body"] for s in a["steps"] if s["kind"] != "transactional")

def test_generic_sequence_fails_member_specific():
    generic = [{"subject": "A quick note", "body": "Hi, I'm getting in touch. Reply if useful."}, {"subject": "Following up", "body": "Just following up on my last note."}]
    ok, why = LC.member_specific(generic, COACH); assert not ok and any("generic" in w or "names none" in w for w in why)
    assert LC.member_specific([{"subject": "x", "body": "y"}], {})[0] is False
    with tenancy.use(_ws()):
        with pytest.raises(ValueError): LC.plan({"business": "", "offer": ""}, NEW_LEAD)

def test_origin_reminder_only_where_a_sales_team_speaks_to_the_lead():
    o, why = LC.origin_reminder(COACH, NEW_LEAD); assert o and o["kind"] == "origin_reminder" and "Apply now form" in o["body"] and "Trustpilot" in o["body"]
    assert LC.origin_reminder(SHOP, {**NEW_LEAD, "origin": {"ad": "desk ad"}})[0] is None   # ecommerce: no verbal sales, reminder not needed
    assert LC.origin_reminder({**COACH, "sales_motion": "lead_magnet"}, NEW_LEAD)[0] is None
    assert LC.origin_reminder(COACH, {"name": "X", "email": "x@example.com"})[0] is None   # no origin data on record

# ---------------------------------------------------------------- state re-checked before EACH step
def test_optout_purchase_and_revocation_between_steps_suppress():
    with tenancy.use(_ws()):
        now = time.time()
        e = LC.enroll(COACH, {**NEW_LEAD, "fields": {}}, LC.plan(COACH, {**NEW_LEAD, "fields": {}}), OWNER["username"], now=now)
        assert LC.tick(now)["drafted"] == 1 and db.q("SELECT status FROM queue WHERE agent='lifecycle'", one=True)["status"] in ("pending", "blocked_guardrail")
        LC.record_event("sam@example.com", "purchased", detail="DEMO order 1")
        r = LC.tick(now + 3 * 86400); assert r["drafted"] == 0 and r["skipped"] >= 1
        assert {s["status"] for s in LC.steps(e["seq_id"]) if s["step"] == 1} == {"skipped"} and LC.steps(e["seq_id"])[1]["error"] == "purchased"
        # opt-out: also lands on the email executor's list, so one-off sends skip the person too
        e2 = LC.enroll(COACH, {**SKIMMER, "fields": {}}, LC.plan(COACH, {**SKIMMER, "fields": {}}), OWNER["username"], now=now)
        LC.record_event("lee@example.com", "opted_out", detail="replied STOP")
        assert LC.tick(now)["drafted"] == 0 and LC.steps(e2["seq_id"])[0]["error"] == "opted_out" and "lee@example.com" in EM.suppressed()
        # revocation: the owner cancels the approval -> every unreleased step stops, nothing drafted later
        e3 = LC.enroll(SHOP, {**BUYER, "fields": {}}, LC.plan(SHOP, {**BUYER, "fields": {}}), OWNER["username"], now=now + 10)
        assert LC.cancel(e3["seq_id"], "approval revoked") == len(e3["steps"]) and LC.tick(now + 30 * 86400)["drafted"] == 0
        assert {s["status"] for s in LC.steps(e3["seq_id"])} == {"cancelled"}

def test_bounce_and_complaint_suppress_even_transactional():
    with tenancy.use(_ws()):
        now = time.time(); e = LC.enroll(SHOP, {**BUYER, "fields": {}}, LC.plan(SHOP, {**BUYER, "fields": {}}), OWNER["username"], now=now)
        assert LC.steps(e["seq_id"])[0]["kind"] == "transactional"
        LC.record_event("jo@example.org", "complained", detail="spam report from provider")
        assert LC.tick(now)["drafted"] == 0 and LC.steps(e["seq_id"])[0]["error"] == "complained"
        assert LC.consent("jo@example.org") == {"ok": False, "reasons": ["complained", "suppressed"]}

# ---------------------------------------------------------------- durable claims: overlapping ticks never duplicate
def test_two_overlapping_ticks_never_duplicate(monkeypatch):
    t = _ws()
    with tenancy.use(t):
        now = time.time()
        n_steps = 0
        for i in range(6):
            c = {**NEW_LEAD, "name": f"P{i}", "email": f"p{i}@example.com", "fields": {}}
            pl = LC.plan(COACH, c); n_steps += len(pl["steps"]); LC.enroll(COACH, c, pl, OWNER["username"], now=now - 10 * 86400)
        due = db.q("SELECT COUNT(*) n FROM lc_steps WHERE status='queued' AND due<=?", (now,), one=True)["n"]; assert due == n_steps >= 12
    results, errors = [], []
    real_enqueue = db.enqueue
    def slow_enqueue(*a, **k):
        time.sleep(0.002); return real_enqueue(*a, **k)
    monkeypatch.setattr(db, "enqueue", slow_enqueue)
    def worker():
        try:
            with tenancy.use(t): results.append(LC.tick(now))
        except Exception as ex: errors.append(ex)
    th = [threading.Thread(target=worker) for _ in range(3)]; [x.start() for x in th]; [x.join() for x in th]
    assert not errors and sum(r["drafted"] for r in results) == due
    with tenancy.use(t):
        rows = db.q("SELECT recipient, kind FROM queue WHERE agent='lifecycle'")
        assert len(rows) == due and len({(r["recipient"], r["kind"]) for r in rows}) == due   # one draft per (recipient, step)
        assert LC.tick(now)["drafted"] == 0 and LC.stuck(now + 3600) == []

def test_crashed_claim_is_reported_not_rereleased(monkeypatch):
    with tenancy.use(_ws()):
        now = time.time(); LC.enroll(COACH, {**NEW_LEAD, "fields": {}}, LC.plan(COACH, {**NEW_LEAD, "fields": {}}), OWNER["username"], now=now)
        monkeypatch.setattr(db, "enqueue", lambda *a, **k: (_ for _ in ()).throw(RuntimeError("crash mid-release")))
        with pytest.raises(RuntimeError): LC.tick(now)
        monkeypatch.undo()
        assert LC.tick(now)["drafted"] == 0 and len(LC.stuck(now + LC.STUCK_AFTER + 1)) == 1
        assert db.q("SELECT COUNT(*) n FROM queue WHERE agent='lifecycle'", one=True)["n"] == 0

# ---------------------------------------------------------------- recipient-zone quiet hours
def test_quiet_hours_shift_into_recipient_window():
    la = ZoneInfo("America/Los_Angeles")
    night = datetime(2026, 3, 10, 23, 30, tzinfo=la).timestamp()
    d, note = LC.in_window(night, "America/Los_Angeles")
    assert datetime.fromtimestamp(d, la).hour == 12 and datetime.fromtimestamp(d, la).day == 11 and "afternoon" in note
    morning = datetime(2026, 3, 10, 9, 0, tzinfo=la).timestamp()
    assert datetime.fromtimestamp(LC.in_window(morning, "America/Los_Angeles")[0], la).hour == 12
    ok = datetime(2026, 3, 10, 15, 0, tzinfo=la).timestamp(); assert LC.in_window(ok, "America/Los_Angeles")[0] == ok
    # transactional: only the night is avoided, moved to 08:00 local (receipts do best in the morning)
    assert datetime.fromtimestamp(LC.in_window(night, "America/Los_Angeles", transactional=True)[0], la).hour == 8
    assert LC.in_window(morning, "America/Los_Angeles", transactional=True)[0] == morning
    assert LC.in_window(night, None) == (night, "timezone unknown: due time left as planned")
    with tenancy.use(_ws()):
        now = datetime(2026, 3, 10, 23, 30, tzinfo=la).timestamp()
        e = LC.enroll(SHOP, BUYER, LC.plan(SHOP, BUYER), OWNER["username"], now=now)
        assert e["timezone"] == "America/Los_Angeles"
        hours = [datetime.fromtimestamp(s["due"], la).hour for s in e["steps"]]
        assert hours[0] == 8 and all(12 <= h < 18 for h in hours[1:])

def test_email_executor_sequence_due_moves_into_recipient_window(net):
    net.on("POST", "/v3/mail/send", Resp(202, None)); t = tenant("email_send", {"from_email": "hello@acme.example", "from_name": "Acme", "postal_address": "1 High St", "provider": "sendgrid", "sendgrid_api_key": "SG.secret"}, live=True)
    with tenancy.use(t):
        LC.install(); LC.update_preferences("sam@example.com", timezone="Asia/Tokyo")
        steps = [{"subject": "Hello", "body": "One", "day": 0}, {"subject": "Following up", "body": "Two", "day": 3}]
        d = hub.decide(hub.propose("email_send", "sequence", {"to": ["sam@example.com", "jo@example.org"], "steps": steps}, OWNER)["id"], "approved", OWNER)
        assert d["result"]["queued_later"] == 2
        rows = {r["recipient"]: r["due"] for r in db.q("SELECT recipient, due FROM ex_email_seq")}
        h = datetime.fromtimestamp(rows["sam@example.com"], ZoneInfo("Asia/Tokyo")).hour; assert 12 <= h < 18
        assert abs(rows["jo@example.org"] - (time.time() + 3 * 86400)) < 120   # unknown timezone: unchanged
        # lifecycle state also gates the executor's own approved steps at claim time
        LC.record_event("jo@example.org", "purchased", detail="DEMO")
        sent = EM.tick(rows["jo@example.org"] + 1)
        jo = db.q("SELECT status, error, sent_at FROM ex_email_seq WHERE recipient='jo@example.org'", one=True)
        assert jo["error"] == "purchased" and jo["status"] != "sent" and not jo["sent_at"]      # the buyer's step is held, never sent
        sam = db.q("SELECT status FROM ex_email_seq WHERE recipient='sam@example.com'", one=True)
        # sam's step was moved into Tokyo's daytime window, which may fall before or after jo's due time depending on the clock:
        # it is sent only if it was due, and it is the only email the tick may have sent
        assert sent == (1 if rows["sam@example.com"] <= rows["jo@example.org"] + 1 else 0) and (sam["status"] == "sent") == bool(sent)

# ---------------------------------------------------------------- transactional exception + preferences
def test_transactional_bypasses_frequency_cap_but_not_suppression():
    with tenancy.use(_ws()):
        now = time.time()
        plan = LC.plan(SHOP, {**BUYER, "fields": {}}); assert plan["steps"][0]["kind"] == "transactional" and plan["steps"][1]["kind"] == "marketing" and plan["gap_days"] == 5
        e = LC.enroll(SHOP, {**BUYER, "fields": {}}, plan, OWNER["username"], now=now)
        LC.update_preferences("jo@example.org", frequency="weekly")   # the preference arrives AFTER the plan was approved: still honoured at claim time
        # a marketing message already went out today -> the marketing step waits, the receipt does not
        LC.enroll(SHOP, {**BUYER, "fields": {}}, {**plan, "steps": [{**plan["steps"][1], "day": 0}]}, OWNER["username"], now=now - 60)
        r = LC.tick(now); st = {s["step"]: s for s in LC.steps(e["seq_id"])}
        assert st[0]["status"] == "drafted" and r["drafted"] == 2
        r2 = LC.tick(now + plan["steps"][1]["day"] * 86400 + 1); st = {s["step"]: s for s in LC.steps(e["seq_id"])}
        assert st[1]["status"] == "skipped" and st[1]["error"].startswith("frequency cap")
        # but suppression beats transactional
        e2 = LC.enroll(SHOP, {**BUYER, "email": "ann@example.com", "fields": {}}, plan, OWNER["username"], now=now)
        LC.record_event("ann@example.com", "revoked", detail="withdrew consent in writing")
        assert LC.tick(now)["drafted"] == 0 and LC.steps(e2["seq_id"])[0]["error"] == "revoked"

def test_preference_update_honoured_channel_topics_frequency():
    with tenancy.use(_ws()):
        now = time.time()
        p = LC.update_preferences("sam@example.com", frequency="monthly", topics=["education"], channels=["email"])
        assert p == {"frequency": "monthly", "channels": ["email"], "topics": ["education"], "timezone": None}
        with pytest.raises(ValueError): LC.update_preferences("sam@example.com", frequency="hourly")
        with pytest.raises(ValueError): LC.update_preferences("sam@example.com", timezone="Mars/Olympus")
        plan = LC.plan(COACH, {**NEW_LEAD, "fields": {}}); assert plan["gap_days"] == 30 and plan["segment"]["dims"]["cadence"] == "monthly"   # stated 'monthly' stretches an avid reader's 2-day gap
        e = LC.enroll(COACH, {**NEW_LEAD, "fields": {}}, plan, OWNER["username"], now=now - 31 * 86400)
        LC.tick(now); st = {s["topic"]: s for s in LC.steps(e["seq_id"])}
        assert st["education"]["status"] == "drafted" and st["booking"]["status"] == "skipped" and "topics" in st["booking"]["error"]
        # the recipient's cadence pref, when the CRM carries it, stretches the plan
        assert LC.plan(COACH, {**NEW_LEAD, "fields": {}, "cadence": "weekly"})["gap_days"] == 7
        # channel preference: an SMS marketing step is skipped for an email-only recipient
        LC.update_preferences("+447700900123", channels=["email"])
        e2 = LC.enroll(COACH, {"name": "Sam", "phone": "+447700900123", "email": "sam@example.com", "source": "meta_ad", "stage": "new_lead"},
                       LC.plan(COACH, {"name": "Sam", "phone": "+447700900123", "email": "sam@example.com", "source": "meta_ad", "stage": "new_lead"}, channel="sms"), OWNER["username"], now=now)
        LC.tick(now + 60 * 86400); assert all(s["status"] == "skipped" and "email only" in s["error"] for s in LC.steps(e2["seq_id"]))

# ---------------------------------------------------------------- SMS / WhatsApp: requirements + honest capability
def test_a2p_and_jurisdiction_unmet_blocks_and_consent_checkbox_is_not_clearance():
    with tenancy.use(_ws()):
        c = {"name": "Sam", "phone": "+447700900123", "source": "meta_ad", "stage": "new_lead", "consent": {"sms": True}}
        r = LC.requirements("sms", c); assert r["blocked"] and set(r["unmet"]) == {"a2p_registration", "jurisdiction"}
        assert [f for f in r["fields"] if f["id"] == "consent_record"][0]["met"] is True
        now = time.time(); e = LC.enroll(COACH, c, LC.plan(COACH, c, channel="sms"), OWNER["username"], now=now)
        out = LC.tick(now); assert out["blocked"] >= 1 and out["drafted"] == 0
        assert LC.steps(e["seq_id"])[0]["status"] == "blocked" and "a2p_registration" in LC.steps(e["seq_id"])[0]["error"]
        settings.put("sms_a2p_registration", {"status": "approved", "campaign": "DEMO-CAMPAIGN"}, "owner"); settings.put("messaging_jurisdictions_cleared", ["GB"], "owner")
        assert not LC.requirements("sms", c)["blocked"] and LC.requirements("sms", {**c, "phone": "+15551230100"})["unmet"] == ["jurisdiction"]
        assert LC.requirements("sms", {**c, "consent": {}})["unmet"] == []   # the opt-in recorded at enrol is an lc_event now: still on record
        assert LC.requirements("sms", {**c, "phone": "+447700900999", "consent": {}})["unmet"] == ["consent_record"]   # nobody recorded one for this number
        assert LC.requirements("whatsapp", c)["unmet"] == ["whatsapp_template_approval", "consent_record"]
        assert LC.requirements("email", c) == {"channel": "email", "blocked": False, "unmet": [], "fields": []}

def test_stored_only_sms_path_reports_unavailable():
    with tenancy.use(_ws()):
        cap = CX.capability("sms"); assert cap["available"] is False and cap["transport"] == "stored_only" and any("stored-only" in r for r in cap["reasons"])
        assert CX.capability("whatsapp")["transport"] == "stored_only" and CX.capability("fax")["transport"] == "unavailable"
        assert LC.capability("sms")["available"] is False
        settings.put("sms_a2p_registration", {"status": "approved"}, "owner"); settings.put("messaging_jurisdictions_cleared", ["GB"], "owner")
        c = {"name": "Sam", "phone": "+447700900123", "source": "meta_ad", "stage": "new_lead", "consent": {"sms": True}}
        now = time.time(); e = LC.enroll(COACH, c, LC.plan(COACH, c, channel="sms"), OWNER["username"], now=now)
        out = LC.tick(now); assert out["unavailable"] >= 1 and out["drafted"] == 0
        s = LC.steps(e["seq_id"])[0]; assert s["status"] == "unavailable" and "stored-only" in s["error"] and s["queue_id"] is None
        assert db.q("SELECT COUNT(*) n FROM queue WHERE agent='lifecycle'", one=True)["n"] == 0

# ---------------------------------------------------------------- rights / fees / qualifiers survive the style filter
def test_qualifier_sentence_survives_spam_filter():
    body = "Hi Sam.\n\nResults vary and nothing here is guaranteed. The fee is 1,500 GBP per month and you can cancel after 30 days. Act now to grab your spot.\n\nRidgeway"
    out, rep = LC.safe_filter(body)
    assert rep["softened"] and "guaranteed" not in out and "nothing here is assured" in out and "1,500 GBP per month" in out and "cancel after 30 days" in out
    assert "when you are ready" in out and out.count(".") >= body.count(".") - 1
    assert not EM.SPAMMY.search(out)
    # an outer filter that DROPS flagged sentences: the protected clause comes back (meaning_guard), never deleted
    def dropper(t): return "\n".join(l for l in t.split("\n") if "fee" not in l.lower())
    out2, rep2 = LC.safe_filter(body, outer=dropper)
    assert "1,500 GBP per month" in out2 and "cancel after 30 days" in out2 and rep2["restored"]
    with tenancy.use(_ws()):
        now = time.time(); e = LC.enroll(COACH, {**NEW_LEAD, "fields": {}}, LC.plan(COACH, {**NEW_LEAD, "fields": {}}), OWNER["username"], now=now)
        LC.tick(now); q = db.q("SELECT body FROM queue WHERE agent='lifecycle'", one=True)
        assert "1,500 GBP per month" in q["body"] and "nothing here is" in q["body"] and "guaranteed" not in q["body"]
