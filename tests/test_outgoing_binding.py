"""Packages 41 + 17: every live external write waits for the owner's tap and is bound to exactly what was shown; unknown outcomes are
held (never retried blind, never given an invented id); sequence steps are claimed once; receipts are the provider's own or 'none'.
Fakes only (tests/exec_fakes.py): nothing leaves the box."""
import contextvars, json, threading, time
import pytest, requests
from operator_ai import tenancy, exec_hub as hub, db, auth, connections, action_safety as AS
from operator_ai.areas import email_send as EM
from tests.exec_fakes import net, tenant, OWNER, COACH, Resp  # noqa: F401

STRIPE = {"secret_key": "rk_test_secret"}
SHEETS = {"client_id": "cid", "client_secret": "cs", "refresh_token": "rt"}
SG = {"from_email": "hello@acme.example", "from_name": "Acme", "postal_address": "1 High St, Leeds LS1 1AA", "provider": "sendgrid", "sendgrid_api_key": "SG.secret"}
LINK = {"name": "Coaching Call", "amount": 150, "currency": "gbp"}
INVOICE = {"email": "sam@example.com", "amount": 500, "currency": "gbp", "description": "March coaching"}

def _stripe_ok(net):
    net.on("POST", "/v1/prices", {"id": "price_1"}); net.on("POST", "/v1/payment_links", {"id": "plink_1", "url": "https://buy.stripe.com/x"})
    net.on("GET", "/v1/payment_links/plink_1", {"id": "plink_1", "url": "https://buy.stripe.com/x"})   # Phase H: read back before "done"

# ------------------------------------------------------------------ 1. live writes from chat wait for the tap (default rule "ask")
def test_live_stripe_link_from_chat_awaits_tap_not_done(net):
    from operator_ai import agent_exec as X
    from tests.test_agent_exec import T
    _stripe_ok(net); t = tenant("stripe_pay", STRIPE, live=True)
    with tenancy.use(t):
        tl = T("make a payment link for Coaching Call at £150"); X.TOOLS["stripe_link"](tl, 1, {}, OWNER)
        a = tl.cards("ex_action")[-1]["action"]
        assert a["status"] == "awaiting" and a["mode"] == "live" and a["summary"]["gate"] == "write"
        assert "Nothing has been sent or spent yet" in tl.said[-1] and "LIVE" in tl.said[-1]
        assert net.calls == []                                   # no API write before permission
        assert db.q("SELECT status FROM queue WHERE kind='ex-stripe_pay'", one=True)["status"] == "pending"   # also in the approval queue
        d = hub.decide(a["id"], "approved", OWNER)
    assert d["status"] == "done" and d["result"]["url"] == "https://buy.stripe.com/x" and d["result"]["confirmed"] is True
    assert [c["method"] for c in net.calls] == ["POST", "POST", "GET"] and net.calls[-1]["url"].endswith("/v1/payment_links/plink_1")   # the two writes, then the one read-back

def test_live_sheets_report_from_chat_awaits_tap_not_done(net):
    from operator_ai import agent_exec as X
    from tests.test_agent_exec import T
    net.on("POST", "/token", {"access_token": "AT"}); net.on("POST", ":append", {}); t = tenant("sheets", SHEETS, live=True)
    with tenancy.use(t):
        from operator_ai import settings; settings.put("ex_sheets_id_live", "MINE", "test")
        tr = T("export my numbers to google sheets"); X.TOOLS["sheets_report"](tr, 1, {}, OWNER)
        a = tr.cards("ex_action")[-1]["action"]
        assert a["status"] == "awaiting" and a["summary"]["gate"] == "write" and net.calls == []
        assert "Nothing has been sent or spent yet" in tr.said[-1]
        d = hub.decide(a["id"], "approved", OWNER)
    assert d["status"] == "done" and any(":append" in c["url"] for c in net.calls)

def test_practice_write_waits_too_and_is_labelled_practice(net):
    t = tenant()   # practice opt-in everywhere, nothing connected
    with tenancy.use(t):
        a = hub.propose("stripe_pay", "payment_link", LINK, OWNER)
        assert a["status"] == "awaiting" and a["mode"] == "practice" and a["summary"]["practice"] is True and "PRACTICE" in a["summary"]["mode_label"]
        assert db.q("SELECT demo, body FROM queue WHERE kind='ex-stripe_pay'", one=True)["body"].startswith("Mode: PRACTICE")
        a = hub.decide(a["id"], "approved", OWNER)
        assert a["status"] == "done" and a["result"]["url"] == "https://buy.stripe.com/practice-only" and a["result"]["price_id"].startswith("practice_")
        s = hub.propose("sheets", "report", {"tabs": {"Weekly numbers": [["d", 1]]}}, OWNER)
        assert s["status"] == "awaiting" and s["summary"]["practice"] is True
        s = hub.decide(s["id"], "approved", OWNER); assert s["status"] == "done" and s["result"]["url"] == "" and s["result"]["spreadsheet_id"].startswith("practice_")
    assert net.calls == []

# ------------------------------------------------------------------ 2. coach: no live money / write proposals
def test_coach_cannot_propose_live_stripe_or_sheets(net):
    from operator_ai import agent_exec as X
    from tests.test_agent_exec import T
    _stripe_ok(net); t = tenant("stripe_pay", STRIPE, live=True)
    with tenancy.use(t):
        a = hub.propose("stripe_pay", "payment_link", LINK, COACH)
        assert a["status"] == "failed" and a["error"]["kind"] == "role" and net.calls == []
        i = hub.propose("stripe_pay", "invoice", INVOICE, COACH)
        assert i["status"] == "failed" and i["error"]["kind"] == "role"
        tl = T("make a payment link for Coaching Call at £150"); X.TOOLS["stripe_link"](tl, 1, {}, COACH)
        assert tl.cards("ex_action") == [] and "only the workspace owner" in tl.said[-1]
        assert db.q("SELECT COUNT(*) n FROM ex_actions WHERE status IN ('awaiting','running','done')", one=True)["n"] == 0
    assert net.calls == []

def test_coach_may_still_rehearse_in_practice_owner_taps(net):
    t = tenant()
    with tenancy.use(t):
        a = hub.propose("stripe_pay", "payment_link", LINK, COACH)
        assert a["status"] == "awaiting" and a["mode"] == "practice"
        with pytest.raises(PermissionError): hub.decide(a["id"], "approved", COACH)
        assert hub.decide(a["id"], "approved", OWNER)["status"] == "done"
    assert net.calls == []

# ------------------------------------------------------------------ 3. binding: the tap is for exactly one thing
def _refused(d):
    return d["status"] == "failed" and d["error"]["kind"] == "binding"

def test_changed_payload_at_decide_is_refused_nothing_runs(net):
    _stripe_ok(net); t = tenant("stripe_pay", STRIPE, live=True)
    with tenancy.use(t):
        a = hub.propose("stripe_pay", "payment_link", LINK, OWNER)
        db.x("UPDATE ex_actions SET payload=? WHERE id=?", (json.dumps({**LINK, "amount": 1500}), a["id"]))   # amount changed under the card
        d = hub.decide(a["id"], "approved", OWNER)
        assert _refused(d) and "changed" in d["error"]["message"] and net.calls == []
        assert db.q("SELECT status FROM queue WHERE kind='ex-stripe_pay'", one=True)["status"] == "failed"
        assert db.q("SELECT 1 FROM audit WHERE action='ex_refused_binding' AND target=?", (a["id"],), one=True)

def test_swapped_tenant_at_decide_is_refused(net, monkeypatch):
    _stripe_ok(net); t = tenant("stripe_pay", STRIPE, live=True)
    with tenancy.use(t):
        a = hub.propose("stripe_pay", "payment_link", LINK, OWNER)
        monkeypatch.setattr(hub, "_tenant_id", lambda: "someone-else")
        d = hub.decide(a["id"], "approved", OWNER)
    assert _refused(d) and "different workspace" in d["error"]["message"] and net.calls == []

def test_changed_connection_generation_at_decide_is_refused(net):
    _stripe_ok(net); t = tenant("stripe_pay", STRIPE, live=True)
    with tenancy.use(t):
        a = hub.propose("stripe_pay", "payment_link", LINK, OWNER)
        g0 = hub.generation("stripe_pay")
        connections.save("stripe_pay", {"secret_key": "rk_test_other_account"}, "test")   # the key (= the account) was swapped after proposal
        assert hub.generation("stripe_pay") != g0
        d = hub.decide(a["id"], "approved", OWNER)
        assert _refused(d) and "connection changed" in d["error"]["message"] and net.calls == []
        b = hub.propose("stripe_pay", "payment_link", LINK, OWNER)       # a fresh card under the new connection works normally
        assert hub.decide(b["id"], "approved", OWNER)["status"] == "done" and net.calls[0]["headers"]["Authorization"] == "Bearer rk_test_other_account"

def test_same_connection_resaved_keeps_binding(net):
    _stripe_ok(net); t = tenant("stripe_pay", STRIPE, live=True)
    with tenancy.use(t):
        a = hub.propose("stripe_pay", "payment_link", LINK, OWNER)
        connections.save("stripe_pay", {"secret_key": "rk_test_secret"}, "test")        # identical values: same account, still bound
        assert hub.decide(a["id"], "approved", OWNER)["status"] == "done"

def _signed_in_owner():
    auth.init()
    u = db.q("SELECT * FROM users WHERE username='boss'", one=True)
    if not u:
        auth.create_user("boss", "owner", "Boss", "correct-horse-battery-1", demo=False); u = db.q("SELECT * FROM users WHERE username='boss'", one=True)
    tok = auth._session(u)
    return {**OWNER, "session": tok}, tok

def test_revoked_session_at_decide_is_refused_live_session_runs(net):
    _stripe_ok(net); t = tenant("stripe_pay", STRIPE, live=True)
    with tenancy.use(t):
        user, tok = _signed_in_owner()
        a = hub.propose("stripe_pay", "payment_link", LINK, user)
        assert tok not in json.dumps(a) and tok not in json.dumps(db.q("SELECT binding, session FROM ex_actions WHERE id=?", (a["id"],), one=True))
        auth.end_session(tok)                                                           # signed out / password reset / removed
        d = hub.decide(a["id"], "approved", OWNER)
        assert _refused(d) and "signed out" in d["error"]["message"] and net.calls == []
        user2, _ = _signed_in_owner()
        b = hub.propose("stripe_pay", "payment_link", {**LINK, "name": "Second"}, user2)
        assert hub.decide(b["id"], "approved", OWNER)["status"] == "done"

def test_binding_also_checked_in_run_for_queue_path(net):
    _stripe_ok(net); t = tenant("stripe_pay", STRIPE, live=True)
    with tenancy.use(t):
        a = hub.propose("stripe_pay", "payment_link", LINK, OWNER)
        db.x("UPDATE ex_actions SET status='running', payload=? WHERE id=?", (json.dumps({**LINK, "currency": "usd"}), a["id"]))   # claimed, then tampered
        hub._run(a["id"])
        assert _refused(hub.public(a["id"])) and net.calls == []

# ------------------------------------------------------------------ 4. unknown outcomes are held: no blind retry, no invented id
def _timeout_once(net, monkeypatch, method, part):
    state = {"n": 0}
    def flaky(m, url, **kw):
        if m == method and part in url:
            state["n"] += 1
            if state["n"] == 1: raise requests.ReadTimeout("read timed out after the body went out")
        return net(m, url, **kw)
    monkeypatch.setattr(requests, "request", flaky); return state

def test_unknown_post_outcome_is_held_and_never_resent(net, monkeypatch):
    _stripe_ok(net); st = _timeout_once(net, monkeypatch, "POST", "/v1/prices"); t = tenant("stripe_pay", STRIPE, live=True)
    with tenancy.use(t):
        a = hub.propose("stripe_pay", "payment_link", LINK, OWNER)
        d = hub.decide(a["id"], "approved", OWNER)
        assert d["status"] == "unknown" and d["error"]["kind"] == "unknown" and "unknown whether" in d["error"]["message"]
        assert st["n"] == 1 and net.calls == []                                   # exactly one attempt reached the wire; nothing after it
        assert hub.decide(a["id"], "approved", OWNER)["status"] == "unknown"      # a second tap changes nothing
        hub._run(a["id"]); hub.tick(time.time() + 3600)                           # neither the runner nor the scheduler retries it
        assert st["n"] == 1 and hub.public(a["id"])["status"] == "unknown"
        again = hub.propose("stripe_pay", "payment_link", LINK, OWNER)            # asking the same thing again returns the held action
        assert again.get("duplicate") and again["id"] == a["id"] and st["n"] == 1
        r = hub.reconcile(a["id"], OWNER)                                          # payment links offer no readback: stays unknown, still nothing sent
        assert r["status"] == "unknown" and r["readback"] == "none" and st["n"] == 1
        assert db.q("SELECT 1 FROM audit WHERE action='ex_unknown' AND target=?", (a["id"],), one=True)
        assert not db.q("SELECT 1 FROM audit WHERE action='ex_done' AND target=?", (a["id"],), one=True)

def test_invoice_timeout_reconciles_by_readback_only_no_second_invoice(net, monkeypatch):
    net.on("GET", "/v1/customers", {"data": [{"id": "cus_9"}]}); net.on("POST", "/v1/invoices", {"id": "in_1"}); net.on("POST", "/v1/invoiceitems", {"id": "ii"})
    net.on("POST", "/v1/invoices/in_1/finalize", {"hosted_invoice_url": "https://invoice.stripe.com/i/1"}); net.on("POST", "/v1/invoices/in_1/send", {"id": "in_1", "status": "open"})
    st = _timeout_once(net, monkeypatch, "POST", "/invoices/in_1/send"); t = tenant("stripe_pay", STRIPE, live=True)
    with tenancy.use(t):
        a = hub.propose("stripe_pay", "invoice", INVOICE, OWNER); d = hub.decide(a["id"], "approved", OWNER)
        assert d["status"] == "unknown" and st["n"] == 1
        posts_before = len(net.urls("POST"))
        net.on("GET", "/v1/invoices", {"data": []}, {"data": [   # first readback: Stripe shows nothing yet; second: the sent invoice is there
            {"id": "in_1", "status": "open", "customer_email": "sam@example.com", "currency": "gbp", "amount_due": 50000, "hosted_invoice_url": "https://invoice.stripe.com/i/1"}]})
        r = hub.reconcile(a["id"], OWNER)
        assert r["status"] == "unknown" and r["readback"] == "not_found" and len(net.urls("POST")) == posts_before
        r = hub.reconcile(a["id"], OWNER)
        assert r["status"] == "done" and r["readback"] == "found" and r["result"]["state"] == "sent" and r["result"]["reconciled"] is True and r["result"]["invoice_id"] == "in_1"
        assert len(net.urls("POST")) == posts_before          # reconcile only ever read (GET): no second invoice, no second send
        assert all(c["headers"].get("Idempotency-Key", "").startswith(a["id"]) for c in net.calls if c["method"] == "POST")   # every Stripe write keyed on the action id
    assert st["n"] == 1

def test_reconcile_http_is_read_only():
    hub.load_areas(); h = hub.Http("stripe_pay", "live", "ex_x", read_only=True)
    with pytest.raises(hub.ExError) as e: h.req("POST", "https://api.stripe.com/v1/prices", data={})
    assert e.value.kind == "read_only"

def test_invoice_states_come_from_stripe_not_assumed(net):
    from operator_ai.areas import stripe_pay as SP
    assert SP.invoice_state({"status": "open"}) == "sent" and SP.invoice_state({"status": "paid"}) == "paid"
    assert SP.invoice_state({"status": "paid"}, {"status": "succeeded", "refunded": False}) == "settled"
    assert SP.invoice_state({"status": "paid"}, {"status": "succeeded", "refunded": True}) == "paid" and SP.invoice_state({"status": "void"}) == "void"
    net.on("GET", "/v1/charges/ch_1", {"status": "succeeded", "refunded": False}); net.on("GET", "/v1/charges", {"data": []})   # specific route first (substring match)
    net.on("GET", "/v1/invoices/in_7", {"id": "in_7", "status": "paid", "charge": "ch_1", "currency": "gbp", "amount_due": 50000, "customer_email": "sam@example.com", "status_transitions": {"paid_at": 1700000000}})
    t = tenant("stripe_pay", STRIPE, live=True)
    with tenancy.use(t):
        a = hub.propose("stripe_pay", "payments", {"invoice_id": "in_7"}, OWNER)      # cash readback lives in the read op
        assert a["status"] == "done" and a["result"]["invoices"] == [{"invoice_id": "in_7", "state": "settled", "amount": "GBP 500.00", "to": "sam@example.com", "paid_at": 1700000000, "url": None}]
        assert all(c["method"] == "GET" for c in net.calls) and len(net.calls) == 3
        net.routes.clear(); net.on("GET", "/v1/customers", {"data": [{"id": "cus_9"}]}); net.on("POST", "/v1/invoices", {"id": "in_2"}); net.on("POST", "/v1/invoiceitems", {})
        net.on("POST", "/v1/invoices/in_2/finalize", {"hosted_invoice_url": "u"}); net.on("POST", "/v1/invoices/in_2/send", {"id": "in_2", "status": "open"})
        net.on("GET", "/v1/invoices/in_2", {"id": "in_2", "status": "open", "hosted_invoice_url": "u"})   # Phase H: read back before "done"
        d = hub.decide(hub.propose("stripe_pay", "invoice", INVOICE, OWNER)["id"], "approved", OWNER)
        assert d["result"]["state"] == "sent" and d["result"]["receipt"] == "provider"   # a freshly sent invoice is never reported as paid
        assert d["status"] == "done" and d["result"]["confirmed"] is True and net.calls[-1]["method"] == "GET" and net.calls[-1]["url"].endswith("/v1/invoices/in_2")
        t2 = tenant()
    with tenancy.use(t2):
        p = hub.propose("stripe_pay", "payments", {}, OWNER); assert p["status"] == "done" and p["result"]["invoices"] == [] and len(p["result"]["rows"]) == 2

# ------------------------------------------------------------------ 5. stale in-flight idempotency keys hold, never replay blind
def test_stale_inflight_idempotency_key_holds_and_5xx_keeps_key_unknown():
    t = tenant()
    with tenancy.use(t):
        k, fp = "k:" + "a" * 40, "fp1"
        assert AS.idem_begin(k, fp) == ("new", None)
        assert AS.idem_begin(k, fp) == ("busy", None)
        db.x("UPDATE idem_keys SET created=? WHERE k=?", (time.time() - 10 * AS.STALE_AFTER, k))
        st, row = AS.idem_begin(k, fp)
        assert st == "stale" and row["status"] == "inflight"                       # was: silently 'new' again -> a second run of the same action
        assert AS.idem_begin(k, fp)[0] == "stale"                                   # and it stays held
        AS.idem_finish(k, 503, b'{"detail":"x"}', "application/json")
        st, row = AS.idem_begin(k, fp)
        assert st == "unknown" and row["status"] == "unknown" and row["code"] == 503   # the key is kept, not deleted
        assert AS.idem_begin(k, "other-body")[0] == "mismatch"
        k2 = "k:" + "b" * 40; AS.idem_begin(k2, fp); AS.idem_finish(k2, 200, b'{"ok":1}', "application/json")
        assert AS.idem_begin(k2, fp)[0] == "replay"

# ------------------------------------------------------------------ 6. sequence steps are claimed once; opt-outs between steps are honoured
STEPS = [{"subject": "Hello", "body": "One", "day": 0}, {"subject": "Following up", "body": "Two", "day": 3}, {"subject": "Last note", "body": "Three", "day": 7}]
TO = ["sam@example.com", "jo@example.org", "lee@example.net"]

def test_overlapping_ticks_claim_each_step_once_and_skip_new_unsubscribe(net, monkeypatch):
    net.on("POST", "/v3/mail/send", Resp(202, None, {"X-Message-Id": "sgm-1"})); t = tenant("email_send", SG, live=True)
    with tenancy.use(t):
        a = hub.propose("email_send", "sequence", {"to": TO, "steps": STEPS}, OWNER); d = hub.decide(a["id"], "approved", OWNER)
        assert d["result"]["sent_now"] == 3 and d["result"]["queued_later"] == 6
        sent, lock = [], threading.Lock(); real = EM.send_one
        def slow(h, c, mode, to, subject, body):
            time.sleep(0.05); mid = real(h, c, mode, to, subject, body)
            with lock: sent.append((to, subject))
            return mid
        monkeypatch.setattr(EM, "send_one", slow)
        now = time.time() + 3.5 * 86400; out = []
        ths = [threading.Thread(target=lambda c=contextvars.copy_context(): out.append(c.run(EM.tick, now))) for _ in range(2)]   # the tenant binding is copied HERE, not in the new thread
        [x.start() for x in ths]; [x.join() for x in ths]
        assert sum(out) == 3 and len(sent) == 3 and sorted(x[0] for x in sent) == sorted(TO)      # step 2: once per recipient across both ticks
        rows = db.q("SELECT recipient, step, status, message_id, receipt, claimed_by FROM ex_email_seq WHERE step=1")
        assert all(r["status"] == "sent" and r["message_id"] == "sgm-1" and r["receipt"] == "provider" and r["claimed_by"] for r in rows)
        hub.propose("email_send", "suppress", {"emails": ["jo@example.org"]}, OWNER)                   # jo opts out between step 2 and step 3
        sent.clear(); assert EM.tick(now + 4 * 86400) == 2 and sorted(x[0] for x in sent) == ["lee@example.net", "sam@example.com"]
        assert db.q("SELECT status FROM ex_email_seq WHERE recipient='jo@example.org' AND step=2", one=True)["status"] == "skipped"
        assert EM.tick(now + 4 * 86400) == 0

def test_skip_hook_and_cancel_stop_later_steps(net):
    net.on("POST", "/v3/mail/send", Resp(202, None)); t = tenant("email_send", SG, live=True)
    EM.SKIP_HOOKS.append(lambda r: "purchased" if r == "lee@example.net" else None)
    try:
        with tenancy.use(t):
            a = hub.propose("email_send", "sequence", {"to": TO, "steps": STEPS}, OWNER); hub.decide(a["id"], "approved", OWNER)
            n0 = len(net.calls); assert EM.tick(time.time() + 3.5 * 86400) == 2 and len(net.calls) == n0 + 2
            assert db.q("SELECT status, error FROM ex_email_seq WHERE recipient='lee@example.net' AND step=1", one=True) == {"status": "skipped", "error": "purchased"}
            assert EM.cancel_sequence(a["id"], "boss") == 3                                     # the owner cancels: the 3 remaining step-3 rows stop
            assert EM.tick(time.time() + 8 * 86400) == 0 and len(net.calls) == n0 + 2
            assert {r["status"] for r in db.q("SELECT status FROM ex_email_seq WHERE step=2")} == {"cancelled"}
    finally: EM.SKIP_HOOKS.clear()

def test_crashed_sending_row_is_reported_not_resent(net):
    net.on("POST", "/v3/mail/send", Resp(202, None)); t = tenant("email_send", SG, live=True)
    with tenancy.use(t):
        a = hub.propose("email_send", "sequence", {"to": TO[:1], "steps": STEPS}, OWNER); hub.decide(a["id"], "approved", OWNER)
        old = time.time() - 3600
        db.x("UPDATE ex_email_seq SET status='sending', claimed_by='dead-worker', claimed_at=? WHERE step=1", (old,))   # a worker died mid-send
        n0 = len(net.calls); assert EM.tick(time.time() + 3.5 * 86400) == 0 and len(net.calls) == n0
        assert [s["claimed_by"] for s in EM.stuck()] == ["dead-worker"]
        assert db.q("SELECT 1 FROM audit WHERE action='email_seq_stuck'", one=True)

# ------------------------------------------------------------------ 7. receipts are the provider's own, or 'none'
def test_sendgrid_without_message_id_is_receipt_none_not_invented(net):
    net.on("POST", "/v3/mail/send", Resp(202, None)); t = tenant("email_send", SG, live=True)
    mail = {"to": ["sam@example.com", "jo@example.org"], "subject": "Quick question", "body": "Hi"}
    with tenancy.use(t):
        d = hub.decide(hub.propose("email_send", "send", mail, OWNER)["id"], "approved", OWNER)
        assert d["status"] == "done" and d["result"]["sent"] == 2 and d["result"]["ids"] == [None, None] and d["result"]["receipt"] == "none"
        assert "sg-" not in json.dumps(d["result"]) and all(r["receipt"] == "none" for r in d["result"]["receipts"])
        net.routes.clear(); net.on("POST", "/v3/mail/send", Resp(202, None, {"x-message-id": "AbC123"}))
        d2 = hub.decide(hub.propose("email_send", "send", {**mail, "subject": "Second"}, OWNER)["id"], "approved", OWNER)
        assert d2["result"]["ids"] == ["AbC123", "AbC123"] and d2["result"]["receipt"] == "provider"
    t2 = tenant()
    with tenancy.use(t2):
        p = hub.decide(hub.propose("email_send", "send", mail, OWNER)["id"], "approved", OWNER)
        assert p["mode"] == "practice" and all(i.startswith("practice_") for i in p["result"]["ids"]) and p["result"]["receipt"] == "practice"

def test_smtp_send_is_receipt_none(net, monkeypatch):
    from tests.test_exec_email import FakeSMTP, SMTPC
    monkeypatch.setattr(EM, "SMTP", FakeSMTP); FakeSMTP.sent = []; t = tenant("email_send", SMTPC, live=True)
    with tenancy.use(t): d = hub.decide(hub.propose("email_send", "send", {"to": ["sam@example.com"], "subject": "Q", "body": "Hi"}, OWNER)["id"], "approved", OWNER)
    assert d["status"] == "done" and len(FakeSMTP.sent) == 1 and d["result"]["ids"] == [None] and d["result"]["receipt"] == "none" and "smtp-" not in json.dumps(d)

# ------------------------------------------------------------------ 8. duplicate approval runs once
def test_stripe_duplicate_approval_runs_once(net):
    _stripe_ok(net); t = tenant("stripe_pay", STRIPE, live=True)
    with tenancy.use(t):
        a = hub.propose("stripe_pay", "payment_link", LINK, OWNER)
        out = []
        ths = [threading.Thread(target=lambda c=contextvars.copy_context(): out.append(c.run(hub.decide, a["id"], "approved", OWNER))) for _ in range(6)]
        [x.start() for x in ths]; [x.join() for x in ths]
        assert hub.decide(a["id"], "approved", OWNER)["status"] == "done"                      # a late tap: nothing new
        q = db.decide(db.q("SELECT id FROM queue WHERE kind='ex-stripe_pay'", one=True)["id"], "approved", "boss")   # the queue card tap after the chat tap
        assert q["already_decided"] and q["status"] == "approved"
        assert db.q("SELECT 1 FROM audit WHERE action='decide_repeat_ignored'", one=True)
    assert len([c for c in net.calls if c["method"] == "POST"]) == 2 and all(o["status"] in ("running", "done") for o in out)   # one price + one link, ever

def test_write_gate_registered_for_sheets_and_payment_links():
    hub.load_areas()
    assert "write" in hub.GATES
    assert hub.AREAS["sheets"]["ops"]["report"]["gate"] == "write" and hub.AREAS["stripe_pay"]["ops"]["payment_link"]["gate"] == "write"
    assert hub.AREAS["stripe_pay"]["ops"]["invoice"]["gate"] == "send"
    assert hub.AREAS["stripe_pay"]["ops"]["payment_link"]["owner_only"] and hub.AREAS["sheets"]["ops"]["report"]["owner_only"]
