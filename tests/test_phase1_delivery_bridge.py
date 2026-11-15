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
