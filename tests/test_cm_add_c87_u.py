"""Addendum c87a9f85, section U (verification items). Each test names the U item it covers and extends the existing suites rather than
repeating them (see the per-test docstrings for which existing test already holds the rest). Offline only: fake Stripe transport,
fake Google token endpoint, fake channel transport, temp dirs; no network, no real send, no charge."""
import base64, hashlib, io, json, re, sys, tarfile, threading, time, uuid, zipfile
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from operator_ai import auth, channels, channels_ext, credits, db, tenancy

ROOT = Path(__file__).resolve().parents[1]
PW = "correct-horse-battery-1"


def _app():
    from operator_ai.app import app
    return app


def _member(prefix="cu"):
    """A fresh client workspace (member) signed in as its owner (same recipe as tests/test_cm_b1_leads.py `member`)."""
    with db.use(db.DB): db.init()
    t = f"{prefix}{uuid.uuid4().hex[:8]}"
    email = f"{t}@example.invalid"
    tenancy.provision(t, f"CM U {t} (TEST DELETE ME)", "client", owner_username=email, owner_password=PW)
    tenancy.add_login(email, t)
    c = TestClient(_app()); c.__enter__()
    assert c.post("/api/auth/login", json={"username": email, "password": PW}).status_code == 200
    with tenancy.use(t):
        db.init(); credits.set_plan("growth"); credits._wallet()
    return {"t": t, "email": email, "c": c}


def _team_user(m, role):
    """A team login (setter / closer / student / coach) inside member m's workspace, signed in on its own client."""
    name = f"{role}.{uuid.uuid4().hex[:6]}@example.invalid"
    with tenancy.use(m["t"]):
        auth.create_user(name, role, f"Team {role}", pw=PW, demo=False)
    tenancy.add_login(name, m["t"])
    c = TestClient(_app()); c.__enter__()
    r = c.post("/api/auth/login", json={"username": name, "password": PW})
    assert r.status_code == 200, r.text
    return c


# ================================================================================================================ U-04 role permissions
BILLING_WRITES = (("/api/credits/topup", {"pack": "pack_1k"}), ("/api/credits/subscribe", {"plan": "growth", "interval": "m"}),
                  ("/api/credits/portal", {}), ("/api/credits/spend-cap", {"monthly_cap_minor": 100}),
                  ("/api/credits/auto-refill", {"enabled": False}))


@pytest.mark.parametrize("role", ["setter", "closer", "student"])
def test_u04_team_roles_credits_read_and_billing_writes(role):
    """U-04 / P2-8. Owner workspace demo roles (tests/test_ui_headless.py drives the same in a browser) and a member workspace's team
    user. Fixed (c87 push 3): GET /api/credits answers 200 with the balance and prices only (no history, orders or buying) for setter,
    closer and student; every billing change is still refused."""
    from tests.test_v2 import client
    s = client(role)
    r = s.get("/api/credits")
    assert r.status_code == 200, r.text
    assert "history" not in r.json() and "orders" not in r.json()
    for path, body in BILLING_WRITES:
        assert s.post(path, json=body).status_code == 403, (role, path)        # can never change billing
    m = _member("u4")
    tc = _team_user(m, role)
    r = tc.get("/api/credits")
    assert r.status_code == 200, r.text
    assert "history" not in r.json() and "orders" not in r.json()
    for path, body in BILLING_WRITES:
        assert tc.post(path, json=body).status_code == 403, (role, path)
    assert tc.get("/api/me").status_code == 200                                 # the team login itself works


def test_u04_owner_and_member_owner_still_read_credits():
    from tests.test_v2 import client
    assert client("owner").get("/api/credits").status_code == 200
    m = _member("u4o")
    r = m["c"].get("/api/credits")
    assert r.status_code == 200 and "balance" in r.json() and "paid_open" in r.json(), r.text
    coach = _team_user(m, "coach")
    assert coach.get("/api/credits").status_code == 200                         # coach keeps the read
    assert coach.post("/api/credits/topup", json={"pack": "pack_1k"}).status_code == 403   # but cannot buy


# ================================================================================================================ U-05 isolation
def _canary_world():
    """Member A holds a canary in leads, queue, chats, an upload, deliverables, a credit order and a connection; member B holds nothing."""
    from operator_ai import connections, mbang, threads
    a, b = _member("u5a"), _member("u5b")
    can = "CANARY" + uuid.uuid4().hex[:10].upper()
    r = a["c"].post("/api/leads", json={"name": f"Lead {can}", "email": f"{can.lower()}@example.invalid", "company": f"Co {can}", "notes": can})
    assert r.status_code == 200, r.text
    with tenancy.use(a["t"]):
        threads.init(); mbang.init()
        user = {"username": a["email"], "role": "owner"}
        tid = threads.create(user, f"Chat about {can}", "general", "assistant")
        db.x("INSERT INTO messages(thread_id, role, text, meta, created) VALUES(?,?,?,?,?)", (tid, "user", f"my secret plan {can}", "{}", time.time()))
        threads.upload(user, "notes.txt", base64.b64encode(f"uploaded file body {can}".encode()).decode(), tid)
        db.x("INSERT INTO deliverables(owner, skill, title, request, markdown, sources, meta, created) VALUES(?,?,?,?,?,?,?,?)",
             (None, "ads", f"Ad pack {can}", "make ads", f"# {can}", "[]", "{}", time.time()))
        db.enqueue(None, "email", "email", "email", f"{can.lower()}@example.invalid", f"Subject {can}", f"Body {can}", {"prior_contact": "lead application"})
        db.x("INSERT INTO credit_orders(id,pack,credits,price_minor,currency,mode,status,session_id,username,created) VALUES(?,?,?,?,?,?,?,?,?,?)",
             ("co_" + can.lower()[:20], "pack_1k", 1000, 1500, "gbp", "setup", "open", "", a["email"], time.time()))
        connections.save("telegram", {"bot_token": f"123456:{can}"}, a["email"])
        assert connections.has("telegram")
    return a, b, can


def test_u05_member_b_never_sees_member_a_in_lists_search_export_or_connections():
    """U-05. Already covered: tests/test_tenant_isolation_matrix.py crawls every GET route as B for A's canary (plain-text bodies only,
    so a ZIP export was never decoded); tests/test_buyer_isolation.py::test_tokens_dont_cross_workspaces forges a T.<other>.<token>
    cookie. Added here: search (KB search + lead search), the decoded ZIP export, credit orders and the vault connection, plus the
    swapped cookie both ways."""
    from operator_ai import connections
    a, b, can = _canary_world()
    # A sees its own canary (the probes are real), B sees none of it
    assert can in a["c"].get("/api/leads").text
    zb = None
    for path in ("/api/leads", "/api/queue", "/api/mbang/agent/threads", "/api/mbang/deliverables", "/api/credits", "/api/credits/history.csv",
                 "/api/connections"):
        r = b["c"].get(path)
        assert can not in r.text and can.lower() not in r.text, (path, r.status_code)
    r = b["c"].get("/api/search", params={"q": f"{can} secret plan uploaded file body"})   # the query is echoed in "info"; results must not hold A
    assert r.status_code == 200 and can not in json.dumps(r.json()["results"]), r.text
    r = b["c"].post("/api/leads/search", json={"query": f"people like {can}"})
    assert can not in json.dumps({k: v for k, v in r.json().items() if k != "query"}) if r.status_code == 200 else r.status_code in (400, 403), r.text
    ea = a["c"].get("/api/office/workspace-data/export"); eb = b["c"].get("/api/office/workspace-data/export")
    assert ea.status_code == 200 and eb.status_code == 200, (ea.text[:200], eb.text[:200])
    def _blob(resp):
        z = zipfile.ZipFile(io.BytesIO(resp.content)); return "\n".join(z.read(n).decode("utf-8", "replace") for n in z.namelist())
    assert can in _blob(ea)                                       # A's own export carries A's data ...
    assert can not in _blob(eb) and can.lower() not in _blob(eb)  # ... and B's export carries none of it
    with tenancy.use(b["t"]): assert not connections.has("telegram")
    # swapped / foreign session cookie: A's token under B's workspace id (and the reverse) is anonymous everywhere
    ta = a["c"].cookies.get("opai_session"); tb = b["c"].cookies.get("opai_session")
    for tok in (f"T.{b['t']}." + ta.split(".", 2)[2], f"T.{a['t']}." + tb.split(".", 2)[2]):
        x = TestClient(_app()); x.cookies.set("opai_session", tok)
        assert x.get("/api/leads").status_code == 401 and can not in x.get("/api/me").text
        assert x.get("/api/office/workspace-data/export").status_code == 401
    # B's real cookie sent with A's workspace header-style session cannot read A either
    x = TestClient(_app()); r = x.get("/api/leads", headers={"x-session": tb})
    assert can not in r.text


# ================================================================================================================ U-07 export + deletion
def test_u07_export_includes_uploads_and_deletion_request_gives_a_receipt_code():
    """U-07 / P2-10. Already covered: tests/test_addendum_g_data_a11y.py::test_page_claims_match_what_the_app_does (ZIP manifest, no
    secrets, request + cancel status page). Added: an uploaded file's content is in the export, and the deletion request's reference
    reads back on the public status page.
    GAP: operator_ai/office.py:755 request_delete only files a pending request (data_deletion_requests); nothing in operator_ai/ or
    scripts/ ever completes it: no erase of the contact/workspace data g21 names (leads, queue, flows, lifecycle, uploads, captures,
    CRM mirrors), no erase receipt, and no salted suppression hash is written (grep: no erase/receipt code; office.deletion_queue says
    "erasing stays a deliberate step"). The g21 'erase a contact everywhere' action (CLAUDE_COMPLETE_MASTER_81b79317.md:1044) is not built."""
    from operator_ai import office
    m = _member("u7")
    from operator_ai import threads
    can = "UPL" + uuid.uuid4().hex[:10].upper()
    with tenancy.use(m["t"]):
        threads.init()
        threads.upload({"username": m["email"], "role": "owner"}, "brief.txt", base64.b64encode(f"client brief {can}".encode()).decode())
    r = m["c"].get("/api/office/workspace-data/export")
    assert r.status_code == 200, r.text
    z = zipfile.ZipFile(io.BytesIO(r.content))
    assert "tables/uploads.json" in z.namelist()
    rows = json.loads(z.read("tables/uploads.json"))
    assert any(can in (x.get("text") or "") and x.get("name") == "brief.txt" for x in rows), rows
    assert json.loads(z.read("manifest.json"))["tables"]["uploads"] >= 1
    d = m["c"].post("/api/office/workspace-data/delete-account", json={"confirm": "DELETE MY ACCOUNT"}).json()
    code = d["code"]; assert re.fullmatch(r"WD[0-9A-F]{8}", code) and code in d["message"]
    again = m["c"].post("/api/office/workspace-data/delete-account", json={"confirm": "DELETE MY ACCOUNT"}).json()
    assert again["code"] == code                                                # asking twice files one request
    assert "Requested: not erased yet" in TestClient(_app()).get(f"/data-deletion/status?code={code}").text
    # g21 closed the gap: erasure.complete_delete / erase_contact (tests/test_g21_erasure.py); this request stays pending until then
    from operator_ai import erasure
    assert all(hasattr(erasure, n) for n in ("complete_delete", "erase_contact", "receipts"))
    with db.use(db.DB):
        assert db.q("SELECT status FROM data_deletion_requests WHERE code=?", (code,), one=True)["status"] == "pending"
    m["c"].post("/api/office/workspace-data/delete-account/cancel", json={"code": code})


# ================================================================================================================ U-08 Stripe lifecycle
from tests.test_stripe_flows import ws, Fake, _ev, _sid, _sign, WHSEC  # noqa: E402,F401  (ws is a fixture: a TEST-mode client workspace)


def test_u08_stripe_test_mode_lifecycle_in_one_run(ws, monkeypatch):
    """U-08 / e5. Each step has its own test already (tests/test_stripe_flows.py checkout/webhook/portal/dunning, tests/test_dunning.py
    cancel + final failure, tests/test_refunds_disputes.py refunds). Added: ONE recorded-fixture run through every transition in order
    on one workspace, through the signed webhook route: checkout -> webhook -> credits -> portal -> subscribe -> dunning -> recovery ->
    cancel -> refund. Fake Stripe transport only; any real HTTP call fails the test; the key is sk_test_."""
    import requests
    from operator_ai import billing_state as BS, connections, credit_lots as L
    monkeypatch.setattr(requests, "request", lambda *a, **k: (_ for _ in ()).throw(AssertionError("real Stripe call")))
    monkeypatch.setenv("OPERATOR_STRIPE_PLATFORM_WEBHOOK_SECRET", WHSEC)
    monkeypatch.setattr(connections, "get", lambda *a, **k: None)
    hook = TestClient(_app())
    def post(ev):
        body = json.dumps(ev).encode()
        r = hook.post("/api/billing/stripe/webhook", content=body, headers={"stripe-signature": _sign(body)})
        assert r.status_code == 200 and r.json()["received"], r.text
        return r.json().get("result")
    f = Fake(); DAY = 86400
    # 1 checkout (TEST mode) -> 2 webhook -> 3 credits
    o = credits.checkout("pack_1k", "boss", "https://x.test", transport=f)
    assert o["mode"] == "test" and o["checkout_url"]
    before = credits._wallet()["topup_left"]
    paid = _ev("checkout.session.completed", {"id": _sid(o["order"]), "payment_status": "paid", "payment_intent": "pi_test_u08",
                                              "metadata": {"credit_order": o["order"], "tenant": ws}})
    post(paid); post(paid)                                                      # a replayed delivery credits once
    assert credits._wallet()["topup_left"] == before + 1000
    # 4 portal
    assert credits.portal("https://x.test/back", transport=f)["url"].startswith("https://billing.stripe.test")
    # 5 subscription starts (invoice paid + subscription created)
    now = time.time(); cus = "cus_test_1"
    sub = {"id": f"sub_test_{ws}", "customer": cus, "status": "active", "metadata": {"tenant": ws, "plan": "growth"},
           "items": {"data": [{"current_period_start": now, "current_period_end": now + 30 * DAY}]}}
    inv = {"id": "in_test_u08" + ws, "customer": cus, "subscription": sub["id"], "subscription_details": {"metadata": {"tenant": ws, "plan": "growth"}},
           "lines": {"data": [{"period": {"start": now, "end": now + 30 * DAY}, "price": {"id": "price_gr_m"}}]}}
    post(_ev("invoice.paid", inv)); post(_ev("customer.subscription.created", sub)); credits._link("cus:" + cus, ws)
    assert credits._wallet()["plan"] == "growth" and BS.state()["state"] == "active"
    # 6 dunning: a failed renewal -> past_due; 7 the card is fixed -> active again
    post(_ev("invoice.payment_failed", {"id": "in_fail_u08" + ws, "customer": cus}))
    assert credits._wallet()["billing_state"] == "past_due"
    post(_ev("invoice.paid", {**inv, "id": "in_test_u08b" + ws}))
    assert BS.state()["state"] == "active", BS.state()
    # 8 cancel at period end, then the subscription ends -> free
    post(_ev("customer.subscription.updated", {**sub, "cancel_at_period_end": True}))
    assert BS.state()["state"] == "canceled_pending" and credits._wallet()["plan"] == "growth"
    post(_ev("customer.subscription.deleted", {**sub, "status": "canceled"}))
    assert BS.state()["state"] == "free" and credits._wallet()["plan"] == "free"
    # 9 refund of the pack bought in step 1
    top = credits._wallet()["topup_left"]
    post(_ev("charge.refunded", {"id": "ch_u08", "payment_intent": "pi_test_u08", "amount": 1900, "amount_refunded": 1900}))
    assert credits._wallet()["topup_left"] == top - 1000
    assert db.q("SELECT status FROM credit_orders WHERE id=?", (o["order"],), one=True)["status"] == "refunded"
    assert L.verify_ledger()["ok"]
    # no live charge: every Stripe call went to the fake transport with the TEST key
    assert f.calls and all(c[1].startswith(credits.STRIPE_API) and c[3].get("Authorization", "").startswith("Bearer sk_test_") for c in f.calls)


# ================================================================================================================ U-11 concurrency
def test_u11_v2_credit_holds_never_overspend_under_threads():
    """U-11. Already covered: tests/test_credits_concurrency.py (6 processes x 4 threads, v1 path), tests/test_stripe_flows.py
    (concurrent webhook replay), tests/test_agentichard_safety.py::test_concurrent_approves_one_winner (owner DB). Added: the v2 price-book
    holds a member workspace uses, 16 threads against 5 holds' worth of credits. The load scripts (scripts/load_test.py, load_mix.py,
    load_staging.py ...) still need a staging host; they are not run here."""
    from operator_ai import credit_lots as L, usage
    m = _member("u11")
    with tenancy.use(m["t"]):
        assert credits._v2()
        act, cost = next((k, v["credits"]) for k, v in credits.action_costs().items() if (v.get("credits") or 0) >= 1 and k != "coach_answer" and v.get("mode", "fixed") == "fixed")   # next-da246 F-06: metered rows are "up to" caps, not reserve prices
        w = credits._wallet(); have = w["allowance_left"] + w["topup_left"]
        with L.txn() as c: L.consume(c, have - 5 * cost, "u11-spend-most")
        ok, out, go = [], [], threading.Barrier(16)
        t = tenancy.get(m["t"])
        def run(i):
            with tenancy.use(t):
                go.wait()
                try:
                    h = credits.reserve_action(act, 1, job_id=f"u11-{i}"); credits.commit(h); ok.append(h)
                except usage.OutOfCredits: out.append(i)
        ths = [threading.Thread(target=run, args=(i,)) for i in range(16)]
        [x.start() for x in ths]; [x.join(60) for x in ths]
        w = credits._wallet()
        assert len(ok) == 5 and len(out) == 11, (act, cost, len(ok), len(out))
        assert w["allowance_left"] + w["topup_left"] >= -1e-9 and abs(w["allowance_left"] + w["topup_left"]) < cost
        assert L.verify_ledger()["ok"]


def test_u11_concurrent_approve_in_a_member_workspace_sends_once(monkeypatch):
    """U-11: eight people tapping Approve on the same member queue card at once over HTTP: one delivery, one winner."""
    calls = []
    monkeypatch.setattr(channels_ext, "deliver", lambda r: calls.append(r["id"]) or "MOCK: recorded, not sent")
    m = _member("u11q")
    with tenancy.use(m["t"]):
        qid = db.enqueue(None, "email", "email", "email", "u11.lead@example.invalid", "U11 subject", "Hi there, worth a chat this week?",
                         {"prior_contact": "lead application"})
    tok = m["c"].cookies.get("opai_session"); res, go = [], threading.Barrier(8)
    def tap():
        c = TestClient(_app()); c.cookies.set("opai_session", tok); go.wait()
        res.append(c.post(f"/api/queue/{qid}/decide", json={"decision": "approved"}))
    ths = [threading.Thread(target=tap) for _ in range(8)]
    [x.start() for x in ths]; [x.join(60) for x in ths]
    assert all(r.status_code == 200 for r in res), [r.text[:120] for r in res]
    assert sum(1 for r in res if not r.json().get("already_decided")) == 1, [r.json() for r in res]
    assert len(calls) <= 1                                       # delivered at most once (a member's email may have no transport at all)
    with tenancy.use(m["t"]):
        assert db.q("SELECT status FROM queue WHERE id=?", (qid,), one=True)["status"] == "approved"


# ================================================================================================================ U-12 backup restore drill
from tests.test_backup_restore_full import env as dr_env, sb  # noqa: E402,F401  (dr_env is a fixture: fixture store + mirror + data dir)


def test_u12_restore_drill_checks_knowledge_store_checksums_and_safe_extraction(dr_env, tmp_path, monkeypatch):
    """U-12 / OPS-2 / P2-18. Already covered (POSIX only, they fail on this Windows box): tests/test_backup_restore.py (bash scripts),
    tests/test_backup_restore_full.py. Added, runs on Windows: back up the FIXTURE data dir + FIXTURE knowledge store (--ks full), restore
    into a throwaway dir with the same code path restore uses (unpack_and_verify + restore_ks), check every knowledge-store file's
    sha256 against the manifest, and record that tar extraction ran with filter="data". RTO printed. Production disks are never touched."""
    calls = []
    real = tarfile.TarFile.extractall
    def spy(self, path=".", members=None, *, numeric_owner=False, filter=None):
        calls.append(filter); return real(self, path, members, numeric_owner=numeric_owner, filter=filter)
    monkeypatch.setattr(tarfile.TarFile, "extractall", spy)
    t0 = time.time()
    arc, man = sb.backup(dr_env["data"], dr_env["bk"], ks_mode="full")
    backup_s = time.time() - t0
    unpack, ks_dest = tmp_path / "unpacked", tmp_path / "restored_ks"
    unpack.mkdir()
    t1 = time.time()
    m2, probs = sb.unpack_and_verify(arc, str(unpack))
    assert not probs, probs
    probs = sb.restore_ks(str(unpack), ks_dest, m2, log=lambda *a: None)
    rto = time.time() - t1
    assert not probs, probs
    assert calls and all(f == "data" for f in calls), calls                  # P2-18: every extraction used the "data" filter
    kf = man["ks_files"]; assert kf and any(r.startswith("blobs/") for r in kf)
    for rel, meta in kf.items():                                              # knowledge-store checksums after restore
        p = ks_dest / rel
        assert p.is_file() and hashlib.sha256(p.read_bytes()).hexdigest() == meta["sha256"] and p.stat().st_size == meta["bytes"], rel
    for rel, sha in man["databases"].items():                                 # every database restored byte-identical
        assert hashlib.sha256((unpack / rel).read_bytes()).hexdigest() == sha, rel
    n, seq, h, *_ = sb.ks.ledger_head(ks_dest)
    assert seq == man["knowledge_store"]["head_seq"] and h == man["knowledge_store"]["head_hash"]
    # the source extractall calls in shipped code all pass filter="data" (the <3.12 fallback runs only after every member was checked)
    for f in (ROOT / "scripts" / "state_backup.py", ROOT / "scripts" / "restore_drill.py"):
        for line in f.read_text(encoding="utf-8").splitlines():
            if ".extractall(" in line and 'filter="data"' not in line:
                assert "except TypeError" in line and "members=members" in line, (f.name, line.strip())
    created = time.mktime(time.strptime(man["created"][:19], "%Y-%m-%dT%H:%M:%S")) - time.timezone
    print(f"\nU-12 restore drill: backup {backup_s:.2f}s, RTO (unpack + verify + knowledge-store restore) {rto:.2f}s, "
          f"{len(man['files'])} data files + {len(kf)} knowledge-store files, RPO = backup age {max(0.0, time.time() - created):.0f}s")


@pytest.mark.skipif(sys.platform == "win32", reason="POSIX-only: rehearse() boots app holders check + chmod 0o600 archive mode (tests/test_backup_restore_full.py)")
def test_u12_full_rehearsal_posix(dr_env, tmp_path):
    ok, rep = sb.rehearse(sb.backup(dr_env["data"], dr_env["bk"], ks_mode="full")[0], tmp_path / "rh", log=lambda *a: None)
    assert ok, rep["checks"]


# ================================================================================================================ U-14 channels inbound
_ids = iter(range(990000, 999999))


@pytest.fixture()
def chan(monkeypatch):
    from tests.test_v2 import client
    client("owner"); channels.init()
    sent = []
    monkeypatch.setattr(channels_ext, "_send", lambda c, to, body, tenant: sent.append((c, str(to), body)) or "msg-u14")
    monkeypatch.setattr(channels_ext, "live_state", lambda c: {"live": True, "reasons": []})
    return sent


def _student(tag):
    name = f"u14_{tag}_{uuid.uuid4().hex[:6]}"
    auth.create_user(name, "student", f"U14 {tag}", pw="x" * 12, demo=False)
    return name


def _num():
    return f"+447700900{next(_ids) % 1000:03d}"


def test_u14_coaching_question_is_answered_to_the_member_on_sms_whatsapp_and_slack(chan):
    """U-14 / d3. Telegram is covered by tests/test_cm_add_c87_d3_channels.py. Added: SMS, WhatsApp and Slack: link, then a real
    coaching question; the answer goes straight to that member (no queue row) on the fake transport."""
    # SMS
    n = _num(); who = _student("sms")
    code = channels.link_code(who, "test", channel="sms")
    assert channels.sms_inbound({"From": n, "Body": f"start {code}", "MessageSid": "SM" + uuid.uuid4().hex})["action"] == "linked"
    r = channels.sms_inbound({"From": n, "Body": "How do I handle the price objection on a sales call?", "MessageSid": "SM" + uuid.uuid4().hex})
    assert r["action"] == "answer" and r["reply"]["status"] == "delivered_live" and r["reply"]["queue_id"] is None, r
    assert chan[-1][0] == "sms" and chan[-1][1] == n and chan[-1][2]
    # WhatsApp
    n2 = _num(); who2 = _student("wa")
    code = channels.link_code(who2, "test", channel="whatsapp")
    channels_ext.wa_inbound(channels_ext.wa_payload(n2, f"start {code}"))
    out = channels_ext.wa_inbound(channels_ext.wa_payload(n2, "How do I handle the price objection when they say it is too expensive?"))["handled"][0]
    assert out["action"] == "answer" and out["reply"]["status"] == "delivered_live", out
    assert chan[-1][0] == "whatsapp" and chan[-1][1] == n2
    # Slack (direct message)
    uid = "U" + uuid.uuid4().hex[:8].upper(); who3 = _student("slack")
    code = channels.link_code(who3, "test", channel="slack")
    ev = lambda text: {"type": "event_callback", "event_id": "Ev" + uuid.uuid4().hex, "event": {"type": "message", "channel_type": "im", "channel": "D" + uid, "user": uid, "text": text}}
    assert channels.slack_event(ev(f"/start {code}"))["action"] == "linked"
    out = channels.slack_event(ev("How do I handle the price objection on a discovery call?"))
    assert out["action"] == "answer" and out["reply"]["status"] == "delivered_live", out
    assert chan[-1][0] == "slack"


def test_u14_prospect_facing_reply_waits_for_approval_on_every_channel(chan):
    """A sender who is not a linked member (a prospect) never gets a live reply: it is a draft in the approval queue and nothing is sent."""
    before = len(chan)
    r1 = channels.sms_inbound({"From": _num(), "Body": "Hi, how much is your programme?", "MessageSid": "SM" + uuid.uuid4().hex})
    r2 = channels_ext.wa_inbound(channels_ext.wa_payload(_num(), "Is this still available?"))["handled"][0]
    r3 = channels.slack_event({"type": "event_callback", "event_id": "Ev" + uuid.uuid4().hex,
                               "event": {"type": "message", "channel_type": "im", "channel": "DPROSPECT", "user": "UPROSPECT" + uuid.uuid4().hex[:4], "text": "pricing?"}})
    for r in (r1, r2, r3):
        assert r["action"] == "unlinked" and r["reply"]["status"] == "pending_approval" and r["reply"]["queue_id"], r
        row = db.q("SELECT status, meta FROM queue WHERE id=?", (r["reply"]["queue_id"],), one=True)
        assert row["status"] == "pending"
    assert len(chan) == before                                                  # nothing left the app


def test_u14_stop_on_sms_and_whatsapp_is_honoured(chan):
    """STOP by SMS or WhatsApp records an opt-out on the lifecycle suppression list (tests/test_acceptance_b.py covers email STOP)."""
    from operator_ai import flows as F, lifecycle as LC
    now = time.time()
    F.poll_sources(now)                                                        # first sight: the poller starts its cursor here
    a, b = _num(), _num()
    channels.sms_inbound({"From": a, "Body": "STOP", "MessageSid": "SM" + uuid.uuid4().hex})
    channels_ext.wa_inbound(channels_ext.wa_payload(b, "STOP"))
    F.poll_sources(now + 1)
    assert not LC.consent(a, "sms")["ok"], LC.consent(a, "sms")
    assert not LC.consent(b, "whatsapp")["ok"], LC.consent(b, "whatsapp")


def test_u14_two_members_threads_stay_isolated(monkeypatch):
    """Two member workspaces: the same phone number linked in A is a stranger in B, and neither workspace's channel log or inbox shows the other's."""
    sent = []
    monkeypatch.setattr(channels_ext, "_send", lambda c, to, body, tenant: sent.append((c, str(to), (tenant or {}).get("id") if isinstance(tenant, dict) else tenant)) or "m")
    monkeypatch.setattr(channels_ext, "live_state", lambda c: {"live": True, "reasons": []})
    a, b = _member("u14a"), _member("u14b"); n = _num(); can = "U14CAN" + uuid.uuid4().hex[:8]
    with tenancy.use(a["t"]):
        channels.init()
        code = channels.link_code(a["email"], "test", channel="sms")
        assert channels.sms_inbound({"From": n, "Body": f"start {code}", "MessageSid": "SM" + uuid.uuid4().hex})["action"] == "linked"
        r = channels.sms_inbound({"From": n, "Body": f"my private question {can}", "MessageSid": "SM" + uuid.uuid4().hex})
        assert r["reply"]["status"] == "delivered_live", r
    with tenancy.use(b["t"]):
        channels.init()
        r = channels.sms_inbound({"From": n, "Body": "hello again", "MessageSid": "SM" + uuid.uuid4().hex})
        assert r["action"] == "unlinked" and r["reply"]["status"] == "pending_approval"
        assert not db.q("SELECT 1 FROM channel_messages WHERE text LIKE ?", (f"%{can}%",))
    with tenancy.use(a["t"]):
        assert db.q("SELECT 1 FROM channel_messages WHERE text LIKE ?", (f"%{can}%",))
        assert not db.q("SELECT 1 FROM channel_messages WHERE text LIKE '%hello again%'")
    assert can not in b["c"].get("/api/inbox").text and can not in b["c"].get("/api/channels/sms/messages").text


# ================================================================================================================ U-09 / U-13 note
def test_u09_u13_platform_send_d1_exists_but_ships_off():
    """U-09 / U-13 depend on d1 platform sending. Contrary to the brief, operator_ai/member_sender.py IS present (d1 built, switches OFF).
    Not exercised here beyond this presence/OFF check; U-09 (rendered templates) and U-13 (sandbox approve -> send) still need tests."""
    from operator_ai import member_sender as MS
    assert MS.OWNER_FLAG == "platform_send_enabled" and MS.BOX_FLAG == "live_platform_send_enabled"


# ================================================================================================================ U-06 Google sign-up (last: its
# module fixture repoints db.DEMO_DB for the rest of the module, exactly as tests/test_f011_google_signin.py does)
from tests.test_f011_google_signin import env as gsi_env, google, _flow, _email, _tenants  # noqa: E402,F401


def test_u06_google_signup_lands_in_the_wizard_and_a_retry_makes_no_second_account(gsi_env, google):
    """U-06. Already covered: tests/test_f011_google_signin.py (PKCE, state, unverified, bad claims, new sign-up creates one workspace,
    a later SIGN-IN reuses it). Added: the account lands in the setup wizard (not finished), and a RETRY of the SIGN-UP button with the
    same Google account (double click / back button) signs into the same workspace instead of creating a second one. No recovery-code
    step is issued on the Google path (the e-mail path shows one; Google members reset by e-mail link), recorded here as current behaviour."""
    em = _email(); before = _tenants()
    c, loc, _ = _flow(gsi_env, google, em, intent="signup")
    assert loc == "/"
    new = _tenants() - before; assert len(new) == 1
    s = c.get("/api/tenant/setup")
    assert s.status_code == 200 and s.json()["finished"] is False and not all(x["done"] for x in s.json()["steps"]), s.text
    me = c.get("/api/me").json(); assert me["user"]["username"] == em and "recovery_code" not in json.dumps(me)
    c2, loc2, _ = _flow(gsi_env, google, em, intent="signup")                   # retry the sign-up
    assert loc2 == "/" and _tenants() - before == new
    assert c2.get("/api/me").json()["user"]["username"] == em
    assert len(tenancy.reg_exec("SELECT 1 FROM logins WHERE username=?", (em,))) == 1
