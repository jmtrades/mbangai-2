"""END-TO-END: the whole connected chain, over HTTP, for three tenants at once, against network-boundary doubles only.

  Meta lead webhook (signed) -> tenant inbox -> real Meta client fetches the lead (fake Graph API) -> qualification with
  citations from THAT tenant's KB scope -> follow-up drafts (approval queue) -> reply -> booking DM with real free slots
  (fake Google freeBusy) -> calendar-invite proposal (approval queue) -> owner tap -> Google event + invite on THAT
  tenant's calendar (fake Google) -> show-up ladder drafts -> reporting.

Proves: (1) isolation (sessions, data, secrets, KB, calendars, Meta tokens never cross); (2) nothing leaves without an
approval (no Google insert, no message delivery before the tap; setters can't tap a calendar invite); (3) idempotency
(webhook replay, double approval); (4) signature checks; (5) gates OFF => nothing is fetched or sent."""
import json, uuid, pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from operator_ai import tenancy, settings, connections, auth, db, tenant_app
from operator_ai.live import meta
from tests.fakes import Wire

PW = "correct-horse-battery-1"
@pytest.fixture
def wire():
    w = Wire().install(); yield w; Wire.uninstall()
@pytest.fixture
def http():
    app = FastAPI(); tenant_app.mount(app); return TestClient(app)

def lead_payload(page, leadgen):
    return json.dumps({"object": "page", "entry": [{"id": page, "time": 1, "changes": [{"field": "leadgen",
                       "value": {"leadgen_id": leadgen, "page_id": page, "form_id": "f1", "ad_id": "ad1"}}]}]}).encode()
def lead_obj(leadgen, email, bottleneck="low show-up rate on booked sales calls"):
    fd = {"full_name": "Pat Fictional", "email": email, "phone_number": "+447700900123", "business_name": "Fictional Fitness",
          "monthly_revenue": "20000", "capital_ready": "yes", "when_can_you_start": "now", "are_you_the_decision_maker": "yes", "biggest_bottleneck": bottleneck}
    return {"id": leadgen, "form_id": "f1", "ad_id": "ad1", "adset_id": "as1", "campaign_id": "c1", "field_data": [{"name": k, "values": [v]} for k, v in fd.items()]}

def setup_tenant(wire, kind="client", scope=None, live=True, kb_text=None):
    tid = f"{'o' if kind == 'owner' else 'c'}{uuid.uuid4().hex[:8]}"
    if kind == "owner":
        ex = [t for t in tenancy.all_tenants() if t["kind"] == "owner"]
        tid = ex[0]["id"] if ex else tid
        if not ex: tenancy.provision(tid, "Owner Academy", "owner", "course", owner_username="boss", owner_password=PW)
    else:
        tenancy.provision(tid, f"Client {tid}", "client", scope, owner_username="boss", owner_password=PW)
    if kb_text:
        (tenancy.tenant_dir(tid) / "kb" / "our_sales_playbook.md").write_text(kb_text)
    token, secret, rt = f"EAA{uuid.uuid4().hex}", f"appsec-{tid}", f"1//{uuid.uuid4().hex}"
    leadgen = f"{tid}-lead-1"; email = f"pat.{tid}@example.org"
    wire.meta.add_tenant(token, secret, accounts=[f"act_{tid}"], leads={leadgen: lead_obj(leadgen, email)})
    wire.google.add_account(rt, f"cs-{tid}")
    with tenancy.use(tid):
        connections.save("meta_ads", {"access_token": token, "app_secret": secret, "page_id": f"page-{tid}"}, "test")
        connections.save("google_calendar", {"client_id": "x.apps.googleusercontent.com", "client_secret": f"cs-{tid}", "refresh_token": rt}, "test")
        # the box-side 'Junior said yes' step (scripts/tenant_admin.py); never reachable over HTTP
        settings.put("meta_allowlist", [f"act_{tid}"], "test"); settings.put("live_meta_enabled", live, "test"); settings.put("live_calendar_enabled", live, "test")
        if not auth.db.q("SELECT 1 FROM users WHERE username='setter1'", one=True): auth.create_user("setter1", "setter", "Setter", pw=PW, demo=False)
        from operator_ai import chain as _chain
        vt = _chain.webhook_secrets()[1]   # v4 N-9: the practice token lives under practice_verify_token; the webhook uses it
    return {"id": tid, "secret": secret, "vt": vt, "leadgen": leadgen, "email": email, "rt": rt, "page": f"page-{tid}", "token": token}

def login(http, tid, user="boss"):
    r = http.post(f"/t/{tid}/auth/login", json={"username": user, "password": PW}); assert r.status_code == 200, r.text
    tok = r.cookies.get(f"opai_t_{tid}"); http.cookies.clear(); return {"x-tenant-session": tok}

def run_chain(http, wire, T):
    tid = T["id"]; H = login(http, tid); S = login(http, tid, "setter1")
    # handshake
    r = http.get(f"/t/{tid}/webhooks/meta", params={"hub.mode": "subscribe", "hub.verify_token": T["vt"], "hub.challenge": "8675309"})
    assert r.status_code == 200 and r.text == "8675309"
    assert http.get(f"/t/{tid}/webhooks/meta", params={"hub.mode": "subscribe", "hub.verify_token": "wrong", "hub.challenge": "1"}).status_code == 403
    # signed webhook, then a replay (idempotent)
    raw = lead_payload(T["page"], T["leadgen"])
    assert http.post(f"/t/{tid}/webhooks/meta", content=raw, headers={"x-hub-signature-256": "sha256=" + "0" * 64}).status_code == 403
    r = http.post(f"/t/{tid}/webhooks/meta", content=raw, headers={"x-hub-signature-256": meta.sign(raw, T["secret"])}); assert r.json()["accepted"] == 1
    r = http.post(f"/t/{tid}/webhooks/meta", content=raw, headers={"x-hub-signature-256": meta.sign(raw, T["secret"])}); assert r.json()["duplicates"] == 1
    assert http.post(f"/t/{tid}/chain/process", headers=S).status_code == 403               # owner-only
    assert len(http.post(f"/t/{tid}/chain/process", headers=H).json()["processed"]) == 1
    L = http.get(f"/t/{tid}/leads", headers=S).json()["leads"]; assert len(L) == 1
    lead = L[0]; assert lead["tier"] == "hot" and lead["stage"] == "followup_queued", lead
    pending = http.get(f"/t/{tid}/queue", headers=H).json()["items"]
    assert pending and all(i["status"] == "pending" for i in pending)
    # reply -> booking DM with real free slots from the tenant's Google calendar
    r = http.post(f"/t/{tid}/leads/{lead['id']}/reply", json={"text": "Yes, keen. When can we talk?"}, headers=S).json()
    assert r["calendar"] == "google" and len(r["slots"]) == 2
    booking_dm = [i for i in http.get(f"/t/{tid}/queue", headers=H).json()["items"] if i["meta"].get("step") == "booking" or i["kind"] == "booking-dm" or "slots" in i["meta"]]
    assert booking_dm and r["slots"][0]["label"] in booking_dm[0]["body"]
    # propose the invite: queued, nothing sent
    for bad in ("jmtrades1990@gmail.com", "junior.contentai+x@googlemail.com"):
        assert http.post(f"/t/{tid}/leads/{lead['id']}/book", json={"start": r["slots"][0]["start"], "attendee": bad}, headers=S).status_code == 400
    p = http.post(f"/t/{tid}/leads/{lead['id']}/book", json={"start": r["slots"][0]["start"], "attendee": T["email"]}, headers=S).json()
    assert p["calendar"] == "google"
    assert wire.google.inserts() == [] or all(T["rt"] not in json.dumps(x) for x in wire.google.inserts())
    assert not wire.google.accounts[T["rt"]]["events"]                                        # NOTHING on the calendar before the tap
    assert http.post(f"/t/{tid}/queue/{p['queue_id']}/decide", json={"decision": "approved"}, headers=S).status_code == 403   # setter can't
    assert not wire.google.accounts[T["rt"]]["events"]
    d = http.post(f"/t/{tid}/queue/{p['queue_id']}/decide", json={"decision": "approved"}, headers=H).json()
    assert d["delivery"]["booking"] == "created" and d["delivery"]["calendar"] == "google", d
    evs = wire.google.accounts[T["rt"]]["events"]; assert len(evs) == 1
    ev = next(iter(evs.values())); assert ev["attendees"] == [{"email": T["email"]}]
    http.post(f"/t/{tid}/queue/{p['queue_id']}/decide", json={"decision": "approved"}, headers=H)         # double tap
    assert len(wire.google.accounts[T["rt"]]["events"]) == 1
    rep = http.get(f"/t/{tid}/report", headers=S).json()
    assert rep["tenant"] == tid and rep["external_sends"] == 1 and rep["bookings"] == {"created": 1}
    assert rep["steps"]["show_up_ladder"] == {"queued": 1} and rep["leads_by_stage"] == {"ladder_queued": 1}
    assert http.post(f"/t/{tid}/leads/{lead['id']}/outcome", json={"outcome": "showed"}, headers=S).status_code == 200
    return {"H": H, "S": S, "lead": lead, "report": rep}

def test_full_chain_three_tenants_isolated(wire, http):
    own = setup_tenant(wire, "owner")
    a = setup_tenant(wire, "client", "empty")
    b = setup_tenant(wire, "client", "own", kb_text="# Our sales playbook\n\nWhen a lead says the show-up rate on booked sales calls is low, "
                     "confirm the call by text the day before and send a short pre-call video.\n" * 3)
    res = {T["id"]: run_chain(http, wire, T) for T in (own, a, b)}
    with tenancy.use(own["id"]): qo = json.loads(db.q("SELECT qualification FROM chain_leads", one=True)["qualification"])
    with tenancy.use(a["id"]): qa = json.loads(db.q("SELECT qualification FROM chain_leads", one=True)["qualification"])
    with tenancy.use(b["id"]): qb = json.loads(db.q("SELECT qualification FROM chain_leads", one=True)["qualification"])
    assert qo["kb_scope"] == "course" and qo["citations"]                                         # owner: course KB
    assert qa["kb_scope"] == "empty" and qa["citations"] == []                                    # client: starts empty
    assert qb["citations"] and all(c["doc_id"].startswith(b["id"] + ":") for c in qb["citations"])  # client: ONLY its own material
    # sessions don't cross tenants
    assert http.get(f"/t/{a['id']}/leads", headers=res[b["id"]]["H"]).status_code == 401
    # each tenant's calendar got exactly its own one event; each Meta token read only its own lead
    for T in (own, a, b): assert len(wire.google.accounts[T["rt"]]["events"]) == 1
    lead_gets = [r["path"] for r in wire.meta.requests if "-lead-" in r["path"]]
    assert sorted(lead_gets) == sorted(f"/{meta.GRAPH_VERSION}/{T['leadgen']}" for T in (own, a, b))
    # NOTHING was delivered to a person apart from the three approved calendar invites
    for T in (own, a, b):
        with tenancy.use(T["id"]):
            assert db.q("SELECT COUNT(*) n FROM queue WHERE status='approved' AND kind!='calendar-invite'", one=True)["n"] == 0
            assert db.q("SELECT COUNT(*) n FROM channel_messages WHERE direction='out' AND status LIKE 'deliver%' OR status='sent'", one=True)["n"] == 0
    assert not [r for r in wire.meta.requests if r["method"] == "POST"]                           # no ad writes at all
    assert wire.stray == []

def test_cross_tenant_lead_injection_goes_dead_not_leaked(wire, http):
    a = setup_tenant(wire); b = setup_tenant(wire)
    raw = lead_payload(b["page"], a["leadgen"])                    # B's webhook names A's lead
    assert http.post(f"/t/{b['id']}/webhooks/meta", content=raw, headers={"x-hub-signature-256": meta.sign(raw, b["secret"])}).json()["accepted"] == 1
    # A's secret can't sign for B
    raw2 = lead_payload(b["page"], "x-1")
    assert http.post(f"/t/{b['id']}/webhooks/meta", content=raw2, headers={"x-hub-signature-256": meta.sign(raw2, a["secret"])}).status_code == 403
    assert http.post(f"/t/{b['id']}/chain/process", headers=login(http, b["id"])).json()["processed"] == []
    with tenancy.use(b["id"]):
        assert db.q("SELECT status FROM chain_inbox", one=True)["status"] == "dead" and db.q("SELECT COUNT(*) n FROM chain_leads", one=True)["n"] == 0
    with tenancy.use(a["id"]): assert db.q("SELECT COUNT(*) n FROM chain_leads", one=True)["n"] == 0

def test_switches_off_holds_leads_and_sends_nothing(wire, http):
    T = setup_tenant(wire, live=False)
    raw = lead_payload(T["page"], T["leadgen"])
    # with Meta off, the webhook is still signature-checked with the tenant's practice secret
    with tenancy.use(T["id"]):
        connections.save("meta_ads", {"app_secret": ""}, "test"); ps = connections.get("meta_ads", "practice_app_secret")
    assert http.post(f"/t/{T['id']}/webhooks/meta", content=raw, headers={"x-hub-signature-256": meta.sign(raw, T["secret"])}).status_code == 403
    assert http.post(f"/t/{T['id']}/webhooks/meta", content=raw, headers={"x-hub-signature-256": meta.sign(raw, ps)}).json()["accepted"] == 1
    H = login(http, T["id"]); http.post(f"/t/{T['id']}/chain/process", headers=H)
    rep = http.get(f"/t/{T['id']}/report", headers=H).json()
    assert rep["inbox"] == {"held": 1} and rep["external_sends"] == 0 and not rep["live"]["meta"]["ok"]
    assert wire.meta.requests == [] and wire.google.requests == []

def test_retryable_meta_failure_backs_off_then_recovers(wire, http):
    T = setup_tenant(wire); H = login(http, T["id"])
    raw = lead_payload(T["page"], T["leadgen"])
    http.post(f"/t/{T['id']}/webhooks/meta", content=raw, headers={"x-hub-signature-256": meta.sign(raw, T["secret"])})
    wire.meta.fail_next = [(503, {"error": {"code": 2}}, None)] * 3
    assert http.post(f"/t/{T['id']}/chain/process", headers=H).json()["processed"] == []
    with tenancy.use(T["id"]):
        from operator_ai import chain
        row = db.q("SELECT * FROM chain_inbox", one=True); assert row["status"] == "retry" and row["attempts"] == 1 and row["next_at"] > 0
        assert chain.process_pending(now=row["next_at"] + 1)                                    # due again -> succeeds
        assert db.q("SELECT status FROM chain_inbox", one=True)["status"] == "done"

def test_live_switches_not_writable_over_http(wire, http):
    T = setup_tenant(wire, live=False); H = login(http, T["id"])
    r = http.get(f"/t/{T['id']}/live", headers=H)
    assert r.status_code == 200 and r.json()["live_meta_enabled"] is False
    assert T["token"] not in r.text and T["rt"] not in r.text and T["secret"] not in r.text        # status only, never values
    assert http.post(f"/t/{T['id']}/connections/meta_ads", json={"live_meta_enabled": True}, headers=H).status_code in (400, 403)
    with tenancy.use(T["id"]): assert settings.get("live_meta_enabled") is False
    from operator_ai.app import app as main
    from operator_ai import auth as mauth
    c = TestClient(main); c.__enter__()
    mauth.create_user("e2e-owner", "owner", "Owner", pw=PW, demo=False)
    assert c.post("/api/auth/login", json={"username": "e2e-owner", "password": PW}).status_code == 200
    for k, v in (("live_meta_enabled", True), ("live_calendar_enabled", True), ("meta_allowlist", ["act_1"])):
        assert c.post("/api/settings", json={k: v}).status_code == 403
    ready = c.get("/ready").json()
    assert ready["live_meta_enabled"] is False and ready["live_calendar_enabled"] is False and ready["ads_adapter"] == "mock"
    assert c.get(f"/t/{T['id']}/me").status_code == 401                                          # tenant routes are mounted on the main app
    assert c.get(f"/t/{T['id']}/me", headers=H).status_code == 200                               # and use the tenant's own session table
    assert c.get("/t/no-such-tenant/me", headers=H).status_code == 404
    c.__exit__(None, None, None)
