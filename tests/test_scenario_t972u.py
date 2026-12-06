"""t972u scenario hunt: regression tests for the bugs the generated-scenario harnesses (qa/scenario_t972u/) found."""
from operator_ai import mbang, agent


def test_bare_everything_is_not_a_whole_cycle_build():
    # "approve everything" / "explain everything you can do" started four paid builds (icp, offer, outreach, ads)
    for t in ("approve everything", "explain everything you can do", "delete everything", "show me everything", "what's everything you've built",
              "Approve everything please", "list everything", "tell me everything about my plan"):
        assert mbang.route_rules(t)[1] != "everything", t
        calls = (agent.plan_rules(t, 0, False) or {}).get("calls") or []
        assert sum(1 for c in calls if c.get("tool") == "build") <= 1, (t, calls)


def test_build_everything_still_orders_the_whole_cycle():
    for t in ("build everything", "Build everything for my client Acme Dental", "set up my whole business from scratch", "do everything for my launch",
              "build me everything i need", "I need everything to launch my offer"):
        assert mbang.route_rules(t)[1] == "everything", t


def test_release_into_an_expired_lot_does_not_break_the_wallet(monkeypatch):
    # ledger fuzz: reserve from a lot, the lot expires, the hold is released (credits go back to the expired lot), and the next wallet
    # read tried to write a second 'expire' row with the same entry id -> IntegrityError on every wallet read from then on.
    import time, uuid
    from operator_ai import tenancy, db, credits, credit_lots as L
    monkeypatch.delenv("OPERATOR_BILLING_V2", raising=False)
    with db.use(db.DB): db.init()
    t = f"t972u{uuid.uuid4().hex[:8]}"
    tenancy.provision(t, "Expiry Co (TEST)", "client", owner_username="boss972", owner_password="correct-horse-battery-1")
    with tenancy.use(t):
        credits._wallet(); now = time.time()
        with L.txn() as c: lot = L.grant(c, "topup", 100, now + 5, L.entry_id(t, "soon", uuid.uuid4().hex))
        credits.set_plan("free")
        with L.txn() as c: c.execute("UPDATE credit_lots SET remaining=0 WHERE lot_id<>?", (lot,)); L.refresh_cache(c)   # only the short lot is left
        hid = credits.reserve(next(iter(credits.config().get("rates") or {"answer": 1})), 1)
        assert hid
        credits._wallet(now + 10)                       # the lot expires while the hold is open
        assert credits.release(hid) > 0                 # credits go back to the expired lot
        credits._wallet(now + 11)                       # used to raise sqlite3.IntegrityError (UNIQUE credit_ledger.entry_id)
        credits._wallet(now + 12)
        assert db.q("SELECT COALESCE(SUM(remaining),0) s FROM credit_lots WHERE lot_id=?", (lot,), one=True)["s"] == 0
        assert len(db.q("SELECT 1 FROM credit_ledger WHERE kind='expire' AND lot_id=?", (lot,)) or []) == 2


def test_racing_signups_for_one_name_give_one_account_and_a_clean_409():
    # auth fuzz: a double-clicked sign-up made the second request fail with IntegrityError (UNIQUE logins.username) -> HTTP 500,
    # after a second workspace had already been provisioned
    import threading
    from fastapi.testclient import TestClient
    from operator_ai.app import app
    from operator_ai import buyer, tenancy
    TestClient(app).__enter__()
    for n in range(3):
        buyer._RL.clear(); name = f"t972u-race-{n}"; out = []
        def go(out=out, name=name):
            out.append(TestClient(app).post("/api/signup", json={"invite": buyer.new_invite("t", 7, "t"), "business": "Race Co", "display": "R",
                                                                  "username": name, "password": "t972u-password-123", "accept_terms": True}).status_code)
        th = [threading.Thread(target=go) for _ in range(3)]
        [t.start() for t in th]; [t.join() for t in th]
        assert sorted(out) == [200, 409, 409], out
        rows = tenancy.reg_exec("SELECT tid FROM logins WHERE username=?", (name,))
        assert len(rows) == 1 and rows[0]["tid"] and tenancy.login_tenant(name)


def test_two_callbacks_racing_on_one_oauth_state_exchange_the_code_once(monkeypatch):
    # oauth fuzz: 180 of ~12.8k raced callbacks ran the token exchange twice (SELECT then DELETE was not atomic); the loser's provider
    # rejection then recorded a working connector as refused
    import threading, uuid
    from operator_ai import tenancy, db, oauth_connect as O
    monkeypatch.setenv("OPERATOR_PUBLIC_URL", "https://mbangai.com")
    p, aid = next((p, a) for a, p in O.AREA_PROVIDER.items() if p in O.EXCH and p not in ("meta", "paypal", "google"))
    for n in O._envn(p): monkeypatch.setenv(n, "fake-" + n.lower())
    calls = []
    monkeypatch.setitem(O.EXCH, p, lambda *a: calls.append(1))
    t = "oarace" + uuid.uuid4().hex[:6]; tenancy.provision(t, "Race (TEST)", "client", owner_username="u_" + t, owner_password="correct-horse-battery-1")
    user = {"username": "u_" + t}
    with tenancy.use(t):
        url = O.start(p, aid, user)
    st = dict(x.split("=", 1) for x in url.split("?", 1)[1].split("&"))["state"]
    gate = threading.Barrier(4, timeout=5); real_q = db.q
    def q(sql, *a, **k):
        r = real_q(sql, *a, **k)
        if "FROM oauth_states WHERE state=?" in sql: gate.wait()   # every racer has read the row before any of them deletes it
        return r
    monkeypatch.setattr(db, "q", q)
    out = []
    def go():
        with tenancy.use(t):
            try: out.append(("ok", O.callback(p, {"state": st, "code": "c1"}, user)))
            except O.OAuthError: out.append(("refused", None))
    th = [threading.Thread(target=go) for _ in range(4)]; [x.start() for x in th]; [x.join() for x in th]
    assert len(calls) == 1 and sorted(o[0] for o in out) == ["ok", "refused", "refused", "refused"], (calls, out)


def test_patch_someone_elses_thread_with_no_known_keys_is_403_not_500():
    from fastapi.testclient import TestClient
    from operator_ai.app import app
    from operator_ai import threads
    c = TestClient(app); c.__enter__()
    tid = threads.create({"username": "t972u-somebody-else"}, "theirs")
    from operator_ai import buyer, csrf_guard
    buyer._RL.clear()
    r = c.post("/api/signup", json={"invite": buyer.new_invite("t", 7, "t"), "business": "Patch Co", "display": "P", "username": "t972u-patcher",
                                    "password": "t972u-password-123", "accept_terms": True}); assert r.status_code == 200, r.text
    csrf_guard.arm_client(c)
    for body in ({}, {"limit": -5}, {"email": "x"}):
        assert c.patch(f"/api/threads/{tid}", json=body).status_code in (403, 404)


def test_overlong_font_name_is_404_not_500():
    from fastapi.testclient import TestClient
    from operator_ai.app import app
    c = TestClient(app)
    assert c.get("/fx/fonts/" + "a" * 300 + ".woff2").status_code == 404


def test_a_pack_refund_that_arrives_before_its_purchase_still_claws_back(monkeypatch):
    # webhook fuzz / ordering: Whop retries a failed delivery later, so refund.created / payment.refunded / dispute.created could land
    # before payment.succeeded. The refund was ignored ("no matching pack purchase") and the late purchase credited the full pack.
    import json, time, uuid, hmac, hashlib, base64
    from fastapi.testclient import TestClient
    from operator_ai.app import app
    from operator_ai import tenancy, credits
    monkeypatch.setenv("WHOP_WEBHOOK_SECRET", "ws_t972u_test"); monkeypatch.setenv("OPERATOR_BILLING_PROVIDER", "whop")
    monkeypatch.setenv("WHOP_CREDIT_PACKS", '{"plan_t972uPackA": {"credits": 1000, "price": 50, "currency": "usd"}}')
    c = TestClient(app); c.__enter__()
    def post(ev):
        b = json.dumps(ev).encode(); mid = "msg_" + uuid.uuid4().hex; ts = str(int(time.time()))
        s = "v1," + base64.b64encode(hmac.new(b"ws_t972u_test", f"{mid}.{ts}.".encode() + b, hashlib.sha256).digest()).decode()
        r = c.post("/api/webhooks/whop", content=b, headers={"webhook-id": mid, "webhook-timestamp": ts, "webhook-signature": s}); assert r.status_code == 200, r.text
        return r.json()
    t = "rf" + uuid.uuid4().hex[:6]; email = t + "@example.com"
    tenancy.provision(t, "RF (TEST)", "client", owner_username=email, owner_password="correct-horse-battery-1"); tenancy.add_login(email, t)
    def top():
        with tenancy.use(t): return float((credits._wallet() or {}).get("topup_left") or 0)
    cases = [("payment.refunded", lambda p: {"id": p, "plan_id": "plan_t972uPackA", "status": "refunded"}, 0),
             ("refund.created", lambda p: {"id": "re_1", "payment": {"id": p, "plan_id": "plan_t972uPackA"}, "status": "succeeded"}, 0),
             ("refund.created", lambda p: {"id": "re_2", "payment": {"id": p, "plan_id": "plan_t972uPackA"}, "status": "succeeded", "amount": 25}, 500),
             ("dispute.created", lambda p: {"id": "dp_1", "payment": {"id": p, "plan_id": "plan_t972uPackA"}}, 0),
             ("refund.created", lambda p: {"id": "re_3", "payment": {"id": p, "plan_id": "plan_t972uPackA"}, "status": "pending"}, 1000)]   # not a refund yet
    for typ, data, keep in cases:
        pay = "pay_" + uuid.uuid4().hex[:8]; t0 = top()
        post({"type": typ, "timestamp": "2026-12-06T10:00:05Z", "data": data(pay)})
        buy = {"type": "payment.succeeded", "timestamp": "2026-12-06T10:00:00Z", "data": {"id": pay, "plan_id": "plan_t972uPackA", "customer_email": email, "metadata": {"mbang_tenant": t}}}
        post(buy); post(buy)   # (Whop got a 200 for the refund, so it never sends it again)
        assert abs(top() - t0 - keep) < 0.01, (typ, top() - t0, keep)
    pay = "pay_" + uuid.uuid4().hex[:8]; t0 = top()   # normal order still works: buy, then refund
    post({"type": "payment.succeeded", "timestamp": "2026-12-06T10:00:00Z", "data": {"id": pay, "plan_id": "plan_t972uPackA", "customer_email": email, "metadata": {"mbang_tenant": t}}})
    assert abs(top() - t0 - 1000) < 0.01
    post({"type": "payment.refunded", "timestamp": "2026-12-06T10:00:05Z", "data": {"id": pay, "plan_id": "plan_t972uPackA", "status": "refunded"}})
    assert abs(top() - t0) < 0.01


def _whop_client(monkeypatch):
    import json, time, uuid, hmac, hashlib, base64
    from fastapi.testclient import TestClient
    from operator_ai.app import app
    monkeypatch.setenv("WHOP_WEBHOOK_SECRET", "ws_t972u_test"); monkeypatch.setenv("OPERATOR_BILLING_PROVIDER", "whop")
    monkeypatch.setenv("WHOP_CREDIT_PACKS", '{"plan_t972uPackA": {"credits": 1000, "price": 50, "currency": "usd"}}')
    TestClient(app).__enter__()
    def post(ev, mid=None, client=None):
        b = json.dumps(ev).encode(); mid = mid or "msg_" + uuid.uuid4().hex; ts = str(int(time.time()))
        s = "v1," + base64.b64encode(hmac.new(b"ws_t972u_test", f"{mid}.{ts}.".encode() + b, hashlib.sha256).digest()).decode()
        return (client or TestClient(app)).post("/api/webhooks/whop", content=b, headers={"webhook-id": mid, "webhook-timestamp": ts, "webhook-signature": s})
    return post


def _ws(prefix):
    import uuid
    from operator_ai import tenancy
    t = prefix + uuid.uuid4().hex[:6]; email = t + "@example.com"
    tenancy.provision(t, "W (TEST)", "client", owner_username=email, owner_password="correct-horse-battery-1"); tenancy.add_login(email, t)
    return t, email


def test_whop_cancel_under_billing_v1_returns_to_the_default_plan_not_a_500(monkeypatch):
    # webhook fuzz (billing v1, production's default until the box flag is set): a cancel called set_plan("free"), v1 has no "free" plan
    # -> ValueError -> 500 on every Whop retry, and the cancelled member kept the membership
    from operator_ai import tenancy, credits, whop_billing as W
    monkeypatch.setenv("OPERATOR_BILLING_V2", "0")
    post = _whop_client(monkeypatch); t, email = _ws("v1c")
    with tenancy.use(t): start = credits._wallet()["plan"]
    d = {"id": "mem_" + t, "product_id": W.PRODUCT_ID, "plan_id": W.PLAN_MONTHLY, "metadata": {"mbang_tenant": t}}
    assert post({"type": "membership.went_valid", "timestamp": "2026-12-06T10:00:00Z", "data": d}).status_code == 200
    with tenancy.use(t): assert credits._wallet()["plan"] == "membership"
    r = post({"type": "membership.went_invalid", "timestamp": "2026-12-06T11:00:00Z", "data": d}); assert r.status_code == 200, r.text
    with tenancy.use(t): assert credits._wallet()["plan"] == start == credits.config()["default_plan"]


def test_racing_deliveries_of_one_pack_payment_credit_it_once(monkeypatch):
    # webhook fuzz: the same payment.succeeded under different message ids at the same moment (two webhook endpoints, or a retry racing
    # the original) credited 2000-3000 instead of 1000 under billing v1
    import threading, uuid
    from operator_ai import tenancy, credits
    for v2 in ("0", None):
        if v2: monkeypatch.setenv("OPERATOR_BILLING_V2", v2)
        else: monkeypatch.delenv("OPERATOR_BILLING_V2", raising=False)
        post = _whop_client(monkeypatch); t, email = _ws("prc")
        def top(t=t):
            with tenancy.use(t): return float((credits._wallet() or {}).get("topup_left") or 0)
        for _ in range(3):
            pay = "pay_" + uuid.uuid4().hex[:8]; t0 = top()
            ev = {"type": "payment.succeeded", "timestamp": "2026-12-06T10:00:00Z", "data": {"id": pay, "plan_id": "plan_t972uPackA", "customer_email": email, "metadata": {"mbang_tenant": t}}}
            out = []
            th = [threading.Thread(target=lambda out=out, post=post, ev=ev: out.append(post(ev).status_code)) for _ in range(5)]
            [x.start() for x in th]; [x.join() for x in th]
            post(ev)   # a retry after any failure
            assert abs(top() - t0 - 1000) < 0.01, (v2, top() - t0, out)


def test_non_ascii_secrets_are_refused_not_a_500(monkeypatch):
    monkeypatch.setenv("WHOP_WEBHOOK_SECRET", "ws_t972u_test")
    # http fuzz: /api/widget/<non-ASCII>/... raised TypeError in hmac.compare_digest (str with non-ASCII) -> HTTP 500 for anyone
    from fastapi.testclient import TestClient
    from operator_ai.app import app
    c = TestClient(app, raise_server_exceptions=False); c.__enter__()
    for p in ("/api/widget/é中🙂/embed.js", "/api/widget/é中🙂/messages", "/api/widget/é中🙂/preview"):
        assert c.get(p).status_code < 500, p
    assert c.post("/api/widget/é中🙂/message", json={"text": "hi"}).status_code < 500
    r = c.post("/api/webhooks/whop", content=b"{}", headers={"webhook-id": "a", "webhook-timestamp": "1", "webhook-signature": "v1,é中".encode("utf-8")})
    assert r.status_code == 400, r.status_code   # a bad signature, not a 500
    import hmac
    from operator_ai import channels_ext, webinar_system
    try: channels_ext.widget_message("é中", "v", "hi")
    except PermissionError: pass
    assert hmac.compare_digest("é".encode(), "é".encode()) and webinar_system.by_token("nope", "é中🙂") is None
