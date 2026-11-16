"""Phase 1: approving an email draft from a member agent sends it through exec_hub email_send (gated, read back, once).
Practice mode records it on the simulator and touches no network; an unconnected workspace sends nothing and says what to connect;
demo items and example addresses are never emailed; a double tap or a retry after success never makes a second email action."""
import json, uuid
import pytest
from operator_ai import tenancy, db, exec_hub as hub, delivery_bridge as B
from operator_ai import app as A

PW = "correct-horse-battery-1"
AGENTS = ["webinar_run", "vsl_funnel", "sales", "lead_reply", "onboarding", "accountability", "followup_system", "fulfilment", "flows"]
TO = "lead.test-delete-me@acme-coaching.co.uk"


@pytest.fixture
def ws(monkeypatch):
    with db.use(db.DB): db.init()
    t = f"db{uuid.uuid4().hex[:8]}"
    tenancy.provision(t, "Delivery Bridge Co (TEST DELETE ME)", "client", owner_username="boss", owner_password=PW)
    def no_network(*a, **k): raise AssertionError("practice delivery touched the network")
    import httpx
    monkeypatch.setattr(httpx, "post", no_network); monkeypatch.setattr(httpx, "request", no_network)
    try:
        from operator_ai.live import net
        monkeypatch.setattr(net, "request", no_network)
    except Exception: pass
    with tenancy.use(t):
        db.init(); hub.load_areas(); hub._init()
        yield t


def _item(agent, to=TO, channel="email", demo=False, kind="follow-up 1"):
    qid = db.enqueue(None, agent, kind, channel, to, "TEST DELETE ME: your replay is ready", "Hi, the replay link is below. TEST DELETE ME.", demo=demo)
    db.x("UPDATE queue SET status='approved', decided_by='boss' WHERE id=?", (qid,))
    r = db.q("SELECT * FROM queue WHERE id=?", (qid,), one=True); r["meta"] = json.loads(r["meta"] or "{}")
    return r


def _email_actions(): return db.q("SELECT * FROM ex_actions WHERE area='email_send'") or []


@pytest.mark.parametrize("agent", AGENTS)
def test_practice_mode_one_simulated_send_read_back_and_no_second_send(ws, monkeypatch, agent):
    monkeypatch.setattr(hub, "mode", lambda aid: "practice" if aid == "email_send" else "setup")
    r = _item(agent)
    assert A._delivery_fn(r)[0] == "email"
    out = A._run_delivery(dict(r), "boss")
    assert out["delivery_ok"] and out["delivery"].startswith("PRACTICE (simulated, nothing sent)"), out["delivery"]
    acts = _email_actions()
    assert len(acts) == 1 and acts[0]["mode"] == "practice" and acts[0]["status"] == "done"
    assert json.loads(acts[0]["payload"])["to"] == [TO]
    again = A._run_delivery(dict(r), "boss")                       # double tap on Approve
    assert "not sent again" in again["delivery"].lower()
    B.deliver_email(r)                                            # even a direct second call reuses the same action
    assert len(_email_actions()) == 1


def test_not_connected_sends_nothing_and_says_what_to_connect(ws, monkeypatch):
    monkeypatch.setattr(hub, "mode", lambda aid: "setup")
    out = A._run_delivery(_item("vsl_funnel", kind="reminder 24h"), "boss")
    assert out["delivery_ok"] and "nothing was sent" in out["delivery"] and "Connect email" in out["delivery"]
    assert _email_actions() == []


@pytest.mark.parametrize("to,demo", [("someone@example.com", False), ("a@b.test", False), (TO, True)])
def test_demo_and_example_recipients_are_never_emailed(ws, monkeypatch, to, demo):
    monkeypatch.setattr(hub, "mode", lambda aid: "live")
    out = A._run_delivery(_item("sales", to=to, demo=demo), "boss")
    assert "nothing was sent" in out["delivery"] and _email_actions() == []


def test_no_address_is_a_plain_permanent_refusal(ws, monkeypatch):
    monkeypatch.setattr(hub, "mode", lambda aid: "practice")
    out = A._run_delivery(_item("onboarding", to="Sam (no email yet)", kind="welcome"), "boss")
    assert not out["delivery_ok"] and "no email address" in out["delivery"] and out["delivery_retry"] is False
    assert _email_actions() == []


def test_other_channels_and_agents_are_not_bridged(ws):
    assert A._delivery_fn(_item("sales", channel="calendar", kind="booking"))[1] is None
    assert A._delivery_fn(_item("weekly_digest", channel="internal", kind="owner digest"))[1] is None
    r = _item("hiring", kind="job post (you post it)")
    out = A._run_delivery(r, "boss")
    assert "ready for you to send yourself" in out["delivery"] and _email_actions() == []


# ---- Junior's 15 Nov safety items: real approver role, scheduled sends, exact recipient
@pytest.mark.parametrize("role", ["setter", "closer", "coach"])
def test_non_owner_approval_waits_for_the_owner_and_sends_nothing(ws, monkeypatch, role):
    monkeypatch.setattr(hub, "mode", lambda aid: "practice")
    monkeypatch.setattr(B, "_role", lambda u: role if u == "sam" else "owner")
    r = _item("sales"); db.x("UPDATE queue SET decided_by='sam' WHERE id=?", (r["id"],)); r["decided_by"] = "sam"
    out = A._run_delivery(dict(r), "sam")
    assert "Waiting for the workspace owner" in out["delivery"] and "Nothing was sent" in out["delivery"]
    acts = _email_actions()
    assert len(acts) == 1 and acts[0]["status"] == "awaiting" and acts[0]["by"] != "boss"


def test_owner_role_is_read_from_the_user_not_assumed(ws, monkeypatch):
    monkeypatch.setattr(hub, "mode", lambda aid: "practice")
    monkeypatch.setattr(B, "_role", lambda u: "")      # unknown user: never treated as the owner
    out = A._run_delivery(dict(_item("sales")), "boss")
    assert "Waiting for the workspace owner" in out["delivery"] and _email_actions()[0]["status"] == "awaiting"


def _timed(send_at):
    r = _item("webinar_run", kind="reminder 24h")
    m = r["meta"]; m["send_at"] = send_at; db.x("UPDATE queue SET meta=? WHERE id=?", (json.dumps(m), r["id"])); r["meta"] = m
    return r


def test_timed_reminder_is_held_until_its_time_then_sent_once(ws, monkeypatch):
    import time
    monkeypatch.setattr(hub, "mode", lambda aid: "practice")
    monkeypatch.setattr(B, "_role", lambda u: "owner")
    at = time.time() + 86400
    out = A._run_delivery(dict(_timed(at)), "boss")
    assert out["delivery"].startswith("Scheduled:") and _email_actions() == []
    assert B.send_due(time.time()) == 0 and _email_actions() == []          # not yet
    assert B.send_due(at + 1) == 1 and len(_email_actions()) == 1
    assert B.send_due(at + 2) == 0 and len(_email_actions()) == 1           # once


def test_timed_reminder_can_be_cancelled_and_iso_times_work(ws, monkeypatch):
    import time, datetime as dt
    monkeypatch.setattr(hub, "mode", lambda aid: "practice")
    monkeypatch.setattr(B, "_role", lambda u: "owner")
    at = time.time() + 3600
    r = _timed(dt.datetime.fromtimestamp(at, dt.timezone.utc).isoformat())
    assert A._run_delivery(dict(r), "boss")["delivery"].startswith("Scheduled:")
    assert B.cancel_scheduled(r["id"], "boss") and not B.cancel_scheduled(r["id"], "boss")
    assert B.send_due(at + 10) == 0 and _email_actions() == []
    r2 = _timed(at)                                                         # a rejected/withdrawn item is skipped at send time
    A._run_delivery(dict(r2), "boss"); db.x("UPDATE queue SET status='rejected' WHERE id=?", (r2["id"],))
    assert B.send_due(at + 10) == 0 and _email_actions() == []


def test_recipient_is_exactly_the_card_address(ws, monkeypatch):
    monkeypatch.setattr(hub, "mode", lambda aid: "practice")
    monkeypatch.setattr(B, "_role", lambda u: "owner")
    r = _item("onboarding", to="Sam (no email yet)", kind="welcome")
    r["meta"] = {**r["meta"], "email": "other@acme-coaching.co.uk", "to": "x@acme-coaching.co.uk"}
    out = A._run_delivery(dict(r), "boss")
    assert not out["delivery_ok"] and _email_actions() == []
    A._run_delivery(dict(_item("sales")), "boss")
    assert json.loads(_email_actions()[0]["payload"])["to"] == [TO]


# ---- Junior's 16 Nov verification: overdue sends, honest 'delivered', stuck sends, owner approving a waiting email
from operator_ai import lead_followups as LF


def _row(qid):
    r = db.q("SELECT * FROM queue WHERE id=?", (qid,), one=True); r["meta"] = json.loads(r["meta"] or "{}"); return r


def test_overdue_reminder_approved_late_is_not_sent(ws, monkeypatch):
    """A 'starts in 1 hour' reminder approved after the webinar must not go out."""
    import time
    monkeypatch.setattr(hub, "mode", lambda aid: "practice")
    monkeypatch.setattr(B, "_role", lambda u: "owner")
    at = time.time() - 3 * 3600
    r = _timed(at)
    out = A._run_delivery(dict(r), "boss")
    assert out["delivery"].startswith("Not sent: its send time (") and "has passed" in out["delivery"], out["delivery"]
    assert out["delivery_sent"] is False and out["delivery_state"] == "expired" and _email_actions() == []
    m = _row(r["id"])["meta"]
    assert "delivery" not in m and m["delivery_held"]["state"] == "expired" and not LF.delivered(_row(r["id"]))
    # ISO, a few minutes late, is still fine (inside the ~15 min grace)
    r2 = _timed(time.time() - 120)
    assert A._run_delivery(dict(r2), "boss")["delivery_state"] == "practice" and len(_email_actions()) == 1


def test_overdue_held_send_is_not_sent_by_the_worker(ws, monkeypatch):
    import time
    monkeypatch.setattr(hub, "mode", lambda aid: "practice")
    monkeypatch.setattr(B, "_role", lambda u: "owner")
    at = time.time() + 3600
    r = _timed(at); A._run_delivery(dict(r), "boss")
    B.send_due(at + 2 * 3600)                                   # worker was down; it wakes two hours late
    assert _email_actions() == []
    assert B.scheduled(r["id"])["status"] == "expired"
    h = _row(r["id"])["meta"]["delivery_held"]
    assert h["state"] == "expired" and h["text"].startswith("Not sent: its send time (")


@pytest.mark.parametrize("case", ["waiting", "scheduled", "practice", "setup"])
def test_unsent_outcomes_are_never_recorded_as_contact(ws, monkeypatch, case):
    import time
    monkeypatch.setattr(hub, "mode", lambda aid: "setup" if case == "setup" else "practice")
    monkeypatch.setattr(B, "_role", lambda u: "setter" if case == "waiting" else "owner")
    r = _timed(time.time() + 86400) if case == "scheduled" else _item("sales")
    out = A._run_delivery(dict(r), "boss")
    assert out["delivery_ok"] and out["delivery_sent"] is False
    row = _row(r["id"]); m = row["meta"]
    assert "delivery" not in m and m["delivery_held"]["state"] in ("waiting", "scheduled", "practice")
    assert LF.delivered(row) is False


def test_waiting_scheduled_send_is_not_contact(ws, monkeypatch):
    import time
    monkeypatch.setattr(hub, "mode", lambda aid: "practice")
    monkeypatch.setattr(B, "_role", lambda u: "setter")
    at = time.time() + 3600
    r = _timed(at); A._run_delivery(dict(r), "boss")
    B.send_due(at + 5)
    row = _row(r["id"])
    assert row["meta"]["delivery_held"]["state"] == "waiting" and LF.delivered(row) is False


def test_live_accepted_send_is_the_only_contact(ws, monkeypatch):
    monkeypatch.setattr(hub, "mode", lambda aid: "live")
    monkeypatch.setattr(B, "_role", lambda u: "owner")
    monkeypatch.setattr(hub, "propose", lambda *a, **k: {"id": "ex1", "status": "done", "mode": "live", "result": {"sent": 1}})
    r = _item("sales")
    out = A._run_delivery(dict(r), "boss")
    assert out["delivery_sent"] is True and out["delivery"].startswith("Sent by email to")
    row = _row(r["id"])
    assert row["meta"]["delivery"]["sent"] is True and "delivery_held" not in row["meta"] and LF.delivered(row)


def test_old_records_with_unsent_text_are_not_contact():
    for t in ("Waiting for the workspace owner: ...", "Scheduled: this email ...", "PRACTICE (simulated, nothing sent): ..."):
        assert LF.delivered({"status": "approved", "meta": {"delivery": {"ok": True, "text": t}}}) is False
    assert LF.delivered({"status": "approved", "meta": {"delivery": {"ok": True, "text": "Sent by WhatsApp."}}}) is True


def test_crash_mid_send_is_unknown_never_resent_and_the_owner_is_told(ws, monkeypatch):
    import time
    from operator_ai import notifications
    monkeypatch.setattr(hub, "mode", lambda aid: "practice")
    monkeypatch.setattr(B, "_role", lambda u: "owner")
    told = []; monkeypatch.setattr(notifications, "add", lambda u, t, **k: told.append((u, t, k)))
    at = time.time() + 3600
    r = _timed(at); A._run_delivery(dict(r), "boss")
    # the worker claimed it, then died before finishing
    db.x("UPDATE scheduled_sends SET status='sending', claimed=? WHERE qid=?", (at, r["id"]))
    assert B.send_due(at + 60) == 0                             # not stuck long enough yet: left alone
    assert B.scheduled(r["id"])["status"] == "sending"
    B.send_due(at + B.STUCK + 60)
    assert B.scheduled(r["id"])["status"] == "unknown" and _email_actions() == []
    h = _row(r["id"])["meta"]["delivery_held"]
    assert h["state"] == "unknown" and h["text"].startswith("Unknown:")
    assert told and told[0][0] == "boss" and told[0][2]["kind"] == "alert"
    B.send_due(at + B.STUCK + 999)                              # never resent, owner told once
    assert _email_actions() == [] and len(told) == 1


def test_owner_approving_a_non_owners_waiting_email_sends_it_once(ws, monkeypatch):
    monkeypatch.setattr(hub, "mode", lambda aid: "practice")
    monkeypatch.setattr(B, "_role", lambda u: "setter" if u == "sam" else "owner")
    r = _item("sales"); db.x("UPDATE queue SET decided_by='sam' WHERE id=?", (r["id"],)); r["decided_by"] = "sam"
    out = A._run_delivery(dict(r), "sam")
    assert out["delivery_state"] == "waiting"
    act = _email_actions()[0]; assert act["status"] == "awaiting"
    owner = {"role": "owner", "username": "boss"}
    done = hub.decide(act["id"], "approved", owner, wait=True)
    assert done["status"] == "done"
    again = hub.decide(act["id"], "approved", owner, wait=True)   # a second tap changes nothing
    assert again["status"] == "done"
    acts = _email_actions(); assert len(acts) == 1 and acts[0]["status"] == "done"
    B.send_due()                                                 # the worker copies the owner's outcome back to the card
    h = _row(r["id"])["meta"]["delivery_held"]
    assert h["state"] == "practice" and h["action"] == act["id"]
    A._run_delivery(dict(r), "sam")                              # the setter's card tapped again: no second email action
    assert len(_email_actions()) == 1


# ---- Phase 1 rest: texts, calendar bookings and CRM notes through the same bridge (practice / setup only; no network)
PHONE = "+447700900123"


def _ch(channel, to, meta=None, agent="webinar_run", kind="reminder 1h"):
    qid = db.enqueue(None, agent, kind, channel, to, "TEST DELETE ME", "Starting in 1 hour. TEST DELETE ME.")
    r = db.q("SELECT * FROM queue WHERE id=?", (qid,), one=True); m = json.loads(r["meta"] or "{}"); m.update(meta or {})
    db.x("UPDATE queue SET status='approved', decided_by='boss', meta=? WHERE id=?", (json.dumps(m), qid))
    r = db.q("SELECT * FROM queue WHERE id=?", (qid,), one=True); r["meta"] = json.loads(r["meta"] or "{}")
    return r


def _acts(area): return db.q("SELECT * FROM ex_actions WHERE area=?", (area,)) or []


def test_sms_with_consent_practice_once_and_stop_line(ws, monkeypatch):
    monkeypatch.setattr(hub, "mode", lambda aid: "practice")
    monkeypatch.setattr(B, "_role", lambda u: "owner")
    r = _ch("sms", PHONE, {"sms_consent": True})
    assert A._delivery_fn(r)[0] == "sms"
    out = A._run_delivery(dict(r), "boss")
    assert out["delivery_state"] == "practice" and out["delivery_sent"] is False and "text" in out["delivery"], out["delivery"]
    a = _acts("sms_send"); assert len(a) == 1 and a[0]["status"] == "done" and json.loads(a[0]["payload"])["to"] == PHONE
    A._run_delivery(dict(r), "boss"); B.deliver_email(r)
    assert len(_acts("sms_send")) == 1 and _acts("email_send") == []


def test_sms_without_consent_or_number_is_never_sent(ws, monkeypatch):
    monkeypatch.setattr(hub, "mode", lambda aid: "practice")
    monkeypatch.setattr(B, "_role", lambda u: "owner")
    out = A._run_delivery(dict(_ch("sms", PHONE)), "boss")                       # no consent recorded
    assert not out["delivery_ok"] and "agreed to receive texts" in out["delivery"]
    out = A._run_delivery(dict(_ch("sms", "Sam (no number)", {"sms_consent": True})), "boss")
    assert not out["delivery_ok"] and "no mobile number" in out["delivery"] and out["delivery_retry"] is False


def test_sms_live_needs_the_workspace_switch(ws):
    from operator_ai.areas import sms_send
    from operator_ai import settings
    hub.load_areas()
    assert hub.mode("sms_send") in ("setup", "practice")                       # not connected, switch off: never live
    settings.put("live_sms_enabled", True, by="test")
    assert hub.mode("sms_send") != "live" or hub.connected("sms_send")


def test_sms_not_connected_says_what_to_connect(ws, monkeypatch):
    monkeypatch.setattr(hub, "mode", lambda aid: "setup")
    out = A._run_delivery(dict(_ch("sms", PHONE, {"sms_consent": True})), "boss")
    assert "nothing was sent" in out["delivery"] and "Connect SMS" in out["delivery"] and _acts("sms_send") == []


def test_crm_note_saved_in_practice_is_not_contact(ws, monkeypatch):
    monkeypatch.setattr(hub, "mode", lambda aid: "practice")
    monkeypatch.setattr(B, "_role", lambda u: "owner")
    r = _ch("crm", "Sam Lead", {"contact_id": "ct_test1"}, agent="sales", kind="call notes")
    assert A._delivery_fn(r)[0] == "crm"
    out = A._run_delivery(dict(r), "boss")
    a = _acts("ghl_full"); assert len(a) == 1 and a[0]["op"] == "note" and json.loads(a[0]["payload"])["contact_id"] == "ct_test1"
    assert out["delivery_sent"] is False and not LF.delivered(_row(r["id"]))
    assert A._delivery_fn(_ch("crm", "Sam Lead", agent="sales", kind="call notes"))[1] is None   # no contact id: not bridged


def test_calendar_draft_with_a_time_books_through_booking_and_chain_invites_stay_apart(ws, monkeypatch):
    import datetime as dt
    monkeypatch.setattr(hub, "mode", lambda aid: "setup")
    start = (dt.datetime.now(dt.timezone.utc) + dt.timedelta(days=3)).replace(hour=10, minute=0, second=0, microsecond=0).isoformat()
    r = _ch("calendar", TO, {"booking": {"start": start, "minutes": 30}}, agent="onboarding", kind="kickoff call")
    assert A._delivery_fn(r)[0] == "calendar"
    out = A._run_delivery(dict(r), "boss")
    assert "Connect your calendar" in out["delivery"] and _acts("booking") == []
    assert A._delivery_fn(_ch("calendar", TO, {"booking": {"start": start}}, agent="sales", kind="calendar-invite"))[1] is None
    monkeypatch.setattr(B, "_role", lambda u: "setter")
    monkeypatch.setattr(hub, "mode", lambda aid: "practice")
    out = A._run_delivery(dict(_ch("calendar", TO, {"booking": {"start": start}}, agent="onboarding", kind="kickoff call")), "boss")
    assert out["delivery_state"] == "waiting" and _acts("booking")[0]["status"] == "awaiting"   # a setter can't book under the owner
