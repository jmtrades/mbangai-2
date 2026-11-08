"""Package 41 x 46: every executor step re-checks, at execution time, that the connection is still the grant the owner approved
(not revoked / expired, same integer generation, same account). A mismatch is blocked with the reason and never executed or silently
re-bound. Covers exec_hub (decide / _run / each live Http call / reconcile), the email-sequence worker and the social scheduler.
All provider traffic goes to the FakeNet in tests/exec_fakes.py (no network)."""
import json, time
from operator_ai import tenancy, connections, db, exec_hub as hub, oauth_connect as oc
from operator_ai.areas import email_send as EM, social_schedule as S
from tests.exec_fakes import net, tenant, OWNER, Resp  # noqa: F401

SG = {"from_email": "hello@acme.example", "from_name": "Acme", "postal_address": "1 High St, Leeds LS1 1AA", "provider": "sendgrid", "sendgrid_api_key": "SG.secret"}
MAIL = {"to": ["sam@example.com"], "subject": "Quick question", "body": "Hi,\n\nAre you free to chat next week?\n\nAcme"}
FB = {"page_id": "PG1", "page_access_token": "EAApagesecret", "ig_user_id": "IG1"}
STEPS = [{"subject": "Hello", "body": "One", "day": 0}, {"subject": "Following up", "body": "Two", "day": 3}]

def _sends(net): return [c for c in net.calls if c["url"].endswith("/mail/send")]

def _live_email(net, account="acct-A@acme.example"):
    net.on("POST", "/v3/mail/send", Resp(202, None))
    t = tenant("email_send", SG, live=True)
    with tenancy.use(t): oc._meta("email_send", provider="google", account=account)   # the account read back when it was connected
    return t

# ---------------------------------------------------------------- exec_hub: approval -> execution
def test_revoke_between_approval_and_execution_is_blocked_with_reason(net):
    t = _live_email(net)
    with tenancy.use(t):
        a = hub.propose("email_send", "send", MAIL, OWNER); assert a["status"] == "awaiting"
        assert a["summary"]["conn"]["gen"] == connections.generation("email_send") and a["summary"]["conn"]["account"]
        assert "acct-A" not in json.dumps(a["summary"])                       # the account is bound as a hash, never shown
        connections.set_state("email_send", "revoked", "provider", "invalid_grant")   # the provider revoked the grant; generation unchanged
        d = hub.decide(a["id"], "approved", OWNER)
        assert d["status"] == "failed" and d["error"]["kind"] == "binding" and "revoked" in d["error"]["message"]
        assert "nothing was sent" in d["error"]["message"]
    assert _sends(net) == []

def test_reconnect_to_a_different_account_new_generation_is_blocked_never_rebound(net):
    t = _live_email(net)
    with tenancy.use(t):
        g0 = connections.generation("email_send")
        a = hub.propose("email_send", "send", MAIL, OWNER)
        connections.save("email_send", {**SG, "sendgrid_api_key": "SG.other-account"}, "boss")   # disconnect + connect another account
        oc._meta("email_send", account="acct-B@other.example")
        assert connections.generation("email_send") == g0 + 1 and hub.mode("email_send") == "live"
        d = hub.decide(a["id"], "approved", OWNER)
        assert d["status"] == "failed" and d["error"]["kind"] == "binding" and "changed after it was approved" in d["error"]["message"]
        # nothing re-bound: the held row still carries the OLD generation, and a fresh proposal is a new card on the new account
        assert hub.public(a["id"])["summary"]["conn"]["gen"] == g0
        b = hub.propose("email_send", "send", {**MAIL, "subject": "Again"}, OWNER)
        assert b["id"] != a["id"] and b["status"] == "awaiting" and b["summary"]["conn"]["gen"] == g0 + 1
    assert _sends(net) == []

def test_account_swap_with_the_same_generation_is_still_caught(net):
    t = _live_email(net)
    with tenancy.use(t):
        a = hub.propose("email_send", "send", MAIL, OWNER)
        oc._meta("email_send", account="acct-C@elsewhere.example")             # account readback changed, vault generation did not
        d = hub.decide(a["id"], "approved", OWNER)
        assert d["status"] == "failed" and "account changed" in d["error"]["message"]
    assert _sends(net) == []

def test_expired_grant_without_refresh_is_blocked(net):
    t = _live_email(net)
    with tenancy.use(t):
        a = hub.propose("email_send", "send", MAIL, OWNER)
        oc._meta("email_send", expires_at=time.time() - 60)                    # no refresh token: it can't be renewed
        d = hub.decide(a["id"], "approved", OWNER)
        assert d["status"] == "failed" and "expired" in d["error"]["message"]
        connections.set_state("email_send", "refresh_failed", "oauth-refresh", "HTTPError (attempt 3)")
        b = hub.propose("email_send", "send", {**MAIL, "subject": "Later"}, OWNER)
        assert hub.decide(b["id"], "approved", OWNER)["status"] == "failed"
    assert _sends(net) == []

def test_same_grant_token_rotation_does_not_block(net):
    t = _live_email(net)
    with tenancy.use(t):
        a = hub.propose("email_send", "send", MAIL, OWNER)
        connections.save("email_send", {"sendgrid_api_key": "SG.secret"}, "oauth-refresh", bump=False)   # same grant, refreshed value
        d = hub.decide(a["id"], "approved", OWNER); assert d["status"] == "done", d
    assert len(_sends(net)) == 1

def test_worker_restart_with_a_stale_running_action_rechecks_before_sending(net):
    t = _live_email(net)
    with tenancy.use(t):
        a = hub.propose("email_send", "send", MAIL, OWNER)
        db.x("UPDATE ex_actions SET status='running', decided=?, decided_by='boss' WHERE id=?", (time.time(), a["id"]))   # approved, then the worker died
        connections.save("email_send", {**SG, "sendgrid_api_key": "SG.reconnected"}, "boss")                              # reconnected meanwhile
        hub._run(a["id"])                                                                                                  # the restarted worker picks it up
        r = hub.public(a["id"]); assert r["status"] == "failed" and r["error"]["kind"] == "binding"
        hub._run(a["id"]); assert hub.public(a["id"])["status"] == "failed"                                               # and never again
    assert _sends(net) == []

def test_disconnect_mid_action_stops_the_next_live_call(net):
    net.on("GET", "/v3/user/profile", {"username": "x"})
    t = _live_email(net)
    with tenancy.use(t):
        h = hub.Http("email_send", "live", bound=hub.conn_stamp("email_send"))
        h.req("GET", "https://api.sendgrid.com/v3/user/profile")                 # first call of the action: fine
        connections.clear("email_send", "boss")                                   # owner disconnects while it runs
        try:
            h.req("POST", "https://api.sendgrid.com/v3/mail/send", json_body={}); raised = None
        except hub.ExError as e: raised = e
        assert raised is not None and raised.kind == "binding"
    assert _sends(net) == [] and len(net.calls) == 1

def test_legacy_row_without_a_stamp_still_refuses_a_revoked_grant(net):
    t = _live_email(net)
    with tenancy.use(t):
        a = hub.propose("email_send", "send", MAIL, OWNER)
        s = json.loads(db.q("SELECT summary FROM ex_actions WHERE id=?", (a["id"],), one=True)["summary"]); s.pop("conn")
        db.x("UPDATE ex_actions SET summary=? WHERE id=?", (json.dumps(s), a["id"]))   # a row proposed before stamps existed
        connections.set_state("email_send", "revoked", "provider")
        assert hub.decide(a["id"], "approved", OWNER)["status"] == "failed"
    assert _sends(net) == []

def test_reconcile_never_reads_back_from_a_reconnected_account(net):
    net.on("GET", "/v1/invoices", {"data": []})
    t = tenant("stripe_pay", {"secret_key": "rk_test_secret"}, live=True)
    with tenancy.use(t):
        a = hub.propose("stripe_pay", "invoice", {"email": "sam@example.com", "amount": 500, "currency": "gbp", "description": "March coaching"}, OWNER)
        db.x("UPDATE ex_actions SET status='unknown' WHERE id=?", (a["id"],))   # the create went out, the answer never came
        connections.save("stripe_pay", {"secret_key": "rk_test_someone_else"}, "boss")
        r = hub.reconcile(a["id"], OWNER)
        assert r["readback"] == "blocked" and r["status"] == "unknown" and "changed" in r["readback_error"]["message"]
    assert net.calls == []

# ---------------------------------------------------------------- queued workers
def test_sequence_steps_are_blocked_after_reconnect_and_worker_restart(net):
    t = _live_email(net)
    with tenancy.use(t):
        a = hub.propose("email_send", "sequence", {"to": ["sam@example.com"], "steps": STEPS}, OWNER)
        assert hub.decide(a["id"], "approved", OWNER)["status"] == "done" and len(_sends(net)) == 1
        row = db.q("SELECT * FROM ex_email_seq", one=True)
        assert row["conn_gen"] == connections.generation("email_send") and row["conn_account"]
        connections.save("email_send", {**SG, "sendgrid_api_key": "SG.new-account"}, "boss"); oc._meta("email_send", account="acct-B@other.example")
        n = EM.tick(time.time() + 3.1 * 86400)                                   # the scheduler after a restart: same DB rows, fresh process state
        r = db.q("SELECT status, error FROM ex_email_seq WHERE id=?", (row["id"],), one=True)
        assert n == 0 and r["status"] == "blocked" and "changed after it was approved" in r["error"]
        assert EM.tick(time.time() + 9 * 86400) == 0                             # never retried later either
    assert len(_sends(net)) == 1

def test_sequence_step_blocked_when_revoked_between_steps(net):
    t = _live_email(net)
    with tenancy.use(t):
        hub.decide(hub.propose("email_send", "sequence", {"to": ["sam@example.com"], "steps": STEPS}, OWNER)["id"], "approved", OWNER)
        connections.set_state("email_send", "revoked", "provider", "invalid_grant")
        connections.set_state("email_send", None, "boss")                      # flag cleared by hand: the generation still matches...
        oc._meta("email_send", expires_at=time.time() - 1)                       # ...but the grant expired with no way to refresh
        EM.tick(time.time() + 3.1 * 86400)
        r = db.q("SELECT status, error FROM ex_email_seq", one=True); assert r["status"] == "blocked" and "expired" in r["error"]
    assert len(_sends(net)) == 1

def test_scheduled_post_blocked_when_account_swapped_without_generation_change(net):
    net.on("POST", "/PG1/feed", {"id": "PG1_9"})
    t = tenant("social_meta", FB, live=True, area="social_schedule"); now = time.time()
    with tenancy.use(t):
        oc._meta("social_meta", provider="meta", account="page-owner-A")
        a = hub.propose("social_schedule", "plan", {"posts": [{"network": "facebook", "caption": "Tip", "at": now + 3600}]}, OWNER)
        assert hub.decide(a["id"], "approved", OWNER)["status"] == "done"
        oc._meta("social_meta", account="page-owner-B")
        assert hub.tick(now + 3700) == 0
        r = db.q("SELECT status, error FROM ex_social_queue", one=True)
        assert r["status"] == "stopped" and "account changed" in json.loads(r["error"])["message"]
    assert not [c for c in net.calls if c["url"].endswith("/PG1/feed")]

def test_chain_calendar_invite_queued_before_a_reconnect_is_not_sent(monkeypatch):
    """chain.py: the calendar invite waits in the approval queue; approving it after the Google Calendar grant was reconnected
    to another account must not send it on the new grant."""
    from operator_ai import chain
    from operator_ai.live import gcal
    made = []
    class GCal:   # labelled fake Google calendar (DEMO): records creates, sends nothing
        mode = "google"
        def create_event(self, eid, *a, **k): made.append(eid); return {"id": eid, "status": "confirmed", "html_link": None, "duplicate": False, "invite_sent": True}
    t = tenant()
    with tenancy.use(t):
        chain.init()
        connections.save("google_calendar", {"calendar_id": "bookings@acme.example", "refresh_token": "rtok-A"}, "boss"); oc._meta("google_calendar", provider="google", account="bookings@acme.example")
        st = hub.conn_stamp("google_calendar")
        lid = db.x("INSERT INTO chain_leads(leadgen_id,name,email,stage,created,updated) VALUES(?,?,?,?,?,?)", (f"lg-{time.time()}", "Demo Lead", "demo.cal@example.com", "invite_proposed", time.time(), time.time()))
        qid = db.enqueue(None, "booking", "calendar-invite", "calendar (google)", "demo.cal@example.com", "Call", "DEMO call", meta={"chain_lead": lid})
        bid = db.x("INSERT INTO chain_bookings(lead_id,queue_id,event_id,start,end,tz,attendee,mode,status,created,updated,conn_gen,conn_account) VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?)",
                   (lid, qid, f"evgen{lid}x{int(time.time() * 1000)}", "2031-03-04T15:00:00+00:00", "2031-03-04T15:30:00+00:00", "Europe/London", "demo.cal@example.com",
                    "google", "proposed", time.time(), time.time(), st["gen"], st["account"]))
        db.x("UPDATE queue SET status='approved' WHERE id=?", (qid,))
        connections.save("google_calendar", {"calendar_id": "other@elsewhere.example", "refresh_token": "rtok-B"}, "boss")   # reconnected to another account
        monkeypatch.setattr(gcal, "for_tenant", lambda: GCal())
        b = chain.execute_booking(bid, by="boss", queue_id=qid)
        assert b["status"] == "failed" and "changed after it was approved" in b["error"] and not chain.is_booked(lid)
    assert made == []
