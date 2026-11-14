"""Behaviour tests for internal gaps closed from the final completion list. All of it is CONTROLLED: fakes, simulators and labelled test destinations.
Nothing here is evidence about a real provider, account, or host."""
import hashlib, hmac, json, os, time
from pathlib import Path

import httpx
import pytest
from fastapi.testclient import TestClient

from operator_ai import auth, channels, channels_ext as CX, connections, db, meta_ads, migration as M, migration_exec as MX, settings, support, tenancy
from operator_ai import live_ops
from operator_ai.live import net as live_net
from tests.exec_fakes import tenant, OWNER
from tests.test_acceptance_a import app  # noqa: F401  (a fixture)

T0 = 1_780_000_000.0


# ---- channels: the provider's id is kept, and only its own report says delivered
def _sent_sms(monkeypatch, reply):
    live_net.set_transport(httpx.MockTransport(lambda r: httpx.Response(201, json=reply)))
    connections.save("twilio", {"account_sid": "ACDEMO", "auth_token": "DEMO", "phone_number": "+447700900001"}, "test")
    settings.put("live_sms_enabled", True, "test"); monkeypatch.setattr(live_ops, "real", lambda: True)
    channels.init()
    mid = db.x("INSERT INTO channel_messages(channel,direction,chat_id,text,status,created) VALUES('sms','out','+447700900200','Thanks.','pending_approval',?)", (time.time(),))
    qid = db.enqueue(None, "sms", "sms reply", "sms", "+447700900200", "Reply", "Thanks.", {"chat_id": "+447700900200", "channel_message": mid, "conn_stamp": channels._conn_stamp("sms")}, True)
    row = db.q("SELECT * FROM queue WHERE id=?", (qid,), one=True)
    return mid, {**row, "meta": json.loads(row["meta"]), "decided_by": "boss"}


def test_a_live_send_says_accepted_and_only_a_provider_report_says_delivered(monkeypatch):
    try:
        with tenancy.use(tenant()):
            mid, card = _sent_sms(monkeypatch, {"sid": "SMDEMO9"})
            out = CX.deliver(card); assert "SMDEMO9" in out and "accepted" in out and "delivery not yet confirmed" in out
            row = db.q("SELECT * FROM channel_messages WHERE id=?", (mid,), one=True)
            assert row["provider_message_id"] == "SMDEMO9" and row["delivery_status"] == "accepted"
            assert channels.sms_inbound({"MessageSid": "SMDEMO9", "MessageStatus": "delivered"})["delivery_status"] == "delivered"
            assert "ignored" in CX.record_delivery("sms", "SMDEMO9", "sent")                                # a late report never moves it backwards
            assert "ignored" in CX.record_delivery("sms", "SMOTHER", "delivered")                           # nor can an id we never sent change anything
            assert "ignored" in CX.record_delivery("sms", "SMDEMO9", "made up")
            assert db.q("SELECT delivery_status d FROM channel_messages WHERE id=?", (mid,), one=True)["d"] == "delivered"
            CX.wa_inbound({"entry": [{"changes": [{"value": {"statuses": [{"id": "wamid.none", "status": "delivered"}]}}]}]})     # acknowledged, matched on channel and id, no effect
            assert db.q("SELECT COUNT(*) n FROM channel_messages WHERE delivery_status='delivered'", one=True)["n"] == 1
    finally: live_net.set_transport(None)


def test_a_provider_that_returns_no_id_is_reported_as_no_id(monkeypatch):
    try:
        with tenancy.use(tenant()):
            mid, card = _sent_sms(monkeypatch, {})
            assert "not returned" in CX.deliver(card)
            assert db.q("SELECT provider_message_id p FROM channel_messages WHERE id=?", (mid,), one=True)["p"] is None
    finally: live_net.set_transport(None)


def _signed(raw, secret="whsec-DEMO", ts=None):
    ts = str(int(ts if ts is not None else time.time()))
    return {"x-opai-timestamp": ts, "x-opai-signature": hmac.new(secret.encode(), f"{ts}.".encode() + raw, hashlib.sha256).hexdigest(), "content-type": "application/json"}


def test_inbound_email_needs_a_signature_and_a_retry_makes_one_draft(app, monkeypatch):
    monkeypatch.setattr(channels, "_real", lambda: False)
    settings.put("email_inbound_signing_secret", "whsec-DEMO", "test")
    c = TestClient(app); raw = json.dumps({"from": "stranger@example.test", "subject": "Hi", "text": "A question", "message_id": "m-1"}).encode()
    assert c.post("/api/channels/email/inbound", content=raw).status_code == 401
    assert c.post("/api/channels/email/inbound", content=raw, headers=_signed(raw, "wrong-secret")).status_code == 401
    assert c.post("/api/channels/email/inbound", content=raw, headers=_signed(raw, ts=time.time() - 3600)).status_code == 401      # outside the window
    assert channels.email_verify("not a time", raw, "x") is False
    channels.init(); before = db.q("SELECT COUNT(*) n FROM channel_messages", one=True)["n"]
    assert c.post("/api/channels/email/inbound", content=raw, headers=_signed(raw)).status_code == 200
    made = db.q("SELECT COUNT(*) n FROM channel_messages", one=True)["n"]; assert made > before
    assert c.post("/api/channels/email/inbound", content=raw, headers=_signed(raw)).json() == {"ignored": "duplicate delivery"}
    assert db.q("SELECT COUNT(*) n FROM channel_messages", one=True)["n"] == made
    no_id = json.dumps({"from": "stranger@example.test", "text": "x"}).encode()
    assert c.post("/api/channels/email/inbound", content=no_id, headers=_signed(no_id)).json() == {"ignored": "no message id"}


def test_inbound_email_has_no_entry_without_a_secret(monkeypatch):
    monkeypatch.setattr(channels, "_real", lambda: True); monkeypatch.setattr(channels, "_vault", lambda *a: None)
    raw = b"{}"; h = _signed(raw)
    with tenancy.use(tenant()):
        settings.put("email_inbound_signing_secret", "whsec-DEMO", "test")
        assert channels.email_verify(h["x-opai-timestamp"], raw, h["x-opai-signature"]) is False               # a real workspace never falls back to a settings value


# ---- the import executor
def _approved():
    plan, snap = M.demo_plan(now=T0), M.demo_snapshot(now=T0); rep = M.dry_run(plan, snap, now=T0); assert rep["ok"]
    app = M.approval_record(plan, rep, approved_by="owner", role="owner", builder_clearance=True, authority="test", backup_verified=True, rollback_acknowledged=True, now=T0)
    return plan, snap, app, M.new_journal(plan["plan_id"])


GOOD = {"verified": True, "at": T0}


def test_no_approval_or_no_backup_writes_nothing():
    plan, snap, app, j = _approved(); d = MX.ControlledDestination()
    assert MX.execute(plan, snap, None, j, d, backup_receipt=GOOD, now=T0)["status"] == "refused" and d.writes == []
    r = MX.execute(plan, snap, app, j, d, now=T0); assert r["status"] == "refused" and "backup" in r["reasons"][0] and d.writes == []


def test_approved_items_are_written_read_back_and_never_written_twice():
    plan, snap, app, j = _approved(); d = MX.ControlledDestination()
    r = MX.execute(plan, snap, app, j, d, backup_receipt=GOOD, now=T0)
    assert r["status"] == "completed" and r["written"] and r["migration_proof"] is False and r["controlled"] is True and {w["kind"] for w in d.writes} <= set(d.KINDS)
    assert r["not_written_unsupported"] or r["disabled"]                                                       # a kind it can't write is said to be unwritten, not done
    assert not [x for x in d.writes if any(n in x["external_id"] for n in ("wf", "tpl"))]                       # imported workflows and templates stay out
    n = len(d.writes); again = MX.execute(plan, snap, app, j, d, backup_receipt=GOOD, now=T0)
    assert len(d.writes) == n and again["written"] == [] and set(again["already_applied"]) == set(r["written"])
    assert len({x["key"] for x in d.writes}) == n


@pytest.mark.parametrize("fault, writes_after_retry", [("timeout_before", 1), ("timeout_after", 0)])
def test_a_timeout_stops_the_run_and_the_next_run_reads_back_before_any_write(fault, writes_after_retry):
    plan, snap, app, j = _approved(); d = MX.ControlledDestination(); d.fail_next = fault
    r = MX.execute(plan, snap, app, j, d, backup_receipt=GOOD, now=T0)
    assert r["status"] == "held" and "unknown" in r["held"]["why"]
    done = len(d.writes); assert done == (1 if fault == "timeout_after" else 0)
    r2 = MX.execute(plan, snap, app, j, d, backup_receipt=GOOD, now=T0)
    assert r2["status"] == "completed"
    assert (r["held"]["item"] in r2["reconciled"]) is (fault == "timeout_after")                                # present: adopted, not written again
    keys = [w["key"] for w in d.writes]; assert len(keys) == len(set(keys))


def test_a_refused_write_stops_the_run_and_cancelling_stops_the_next():
    plan, snap, app, j = _approved(); d = MX.ControlledDestination(); d.fail_next = "error"
    r = MX.execute(plan, snap, app, j, d, backup_receipt=GOOD, now=T0); assert r["status"] == "failed" and d.writes == []
    M.cancel_run(j, "owner stopped it", now=T0)
    assert MX.execute(plan, snap, app, j, d, backup_receipt=GOOD, now=T0)["status"] == "refused" and d.writes == []


def test_the_highlevel_destination_is_off_by_default_and_never_sends_an_opt_in():
    with tenancy.use(tenant()):
        with pytest.raises(PermissionError): MX.GhlDestination("loc_DEMO")
        settings.put("live_migration_enabled", True, "test")
        sent = []
        class C:
            def _req(self, method, path, **kw): sent.append((method, path, kw)); return {"contact": {"id": "c1", "email": "a@example.test"}}
        d = MX.GhlDestination("loc_DEMO", client=C())
        d.write("contact", "hubspot:1", {"email": "a@example.test", "dnd": False, "marketing_consent": "granted", "externalId": "hubspot:1", "pipelineStageId": "s", "city_note": "x"}, "k")
        body = sent[0][2]["json"]
        assert "dnd" not in body and "marketing_consent" not in body and body["customFields"] == [{"key": "city_note", "field_value": "x"}] and body["locationId"] == "loc_DEMO"
        d.write("contact", "hubspot:2", {"email": "b@example.test", "dnd": True}, "k2"); assert sent[1][2]["json"]["dnd"] is True


# ---- ad clean-up and diagnostics on the practice graph
@pytest.fixture
def practice_campaign(monkeypatch):
    monkeypatch.setattr(meta_ads, "SYNC", True, raising=False)
    with tenancy.use(tenant()):
        meta_ads.init(); m = meta_ads.mode()
        db.x("INSERT INTO meta_campaigns(mode,account,campaign_id,name,objective,currency,objects,status,created,launched,ends,action_id) VALUES(?,?,?,?,?,?,?,?,?,?,?,?)",
             (m, "act_x", "camp_own", "Test", "OUTCOME_LEADS", "GBP", json.dumps([{"adset_id": "as_own", "ad_id": "ad_own"}]), "PAUSED", time.time(), None, time.time() + 9, "a1"))
        yield m


def test_clean_up_can_only_name_our_own_stopped_objects_and_waits_for_the_tap(practice_campaign):
    with pytest.raises(ValueError, match="Not one of ours"): meta_ads.propose_delete(["camp_own", "camp_theirs"], OWNER)
    with pytest.raises(ValueError, match="Name the test"): meta_ads.propose_delete([], OWNER)
    db.x("UPDATE meta_campaigns SET status='ACTIVE' WHERE campaign_id='camp_own'")
    with pytest.raises(ValueError, match="Pause these first"): meta_ads.propose_delete(["camp_own"], OWNER)
    db.x("UPDATE meta_campaigns SET status='PAUSED' WHERE campaign_id='camp_own'")
    a = meta_ads.propose_delete(["ad_own"], OWNER)
    assert a["status"] == "awaiting" and a["kind"] == "delete_test_objects" and a["spec"]["object_ids"] == ["ad_own"]
    assert meta_ads.can_approve({"role": "coach", "username": "c"}) is False
    with pytest.raises(PermissionError): meta_ads.decide(a["id"], "approved", {"role": "coach", "username": "c"})


def test_event_diagnostics_are_labelled_and_never_claim_server_events(practice_campaign):
    d = meta_ads.event_diagnostics("px_DEMO")
    assert d["server_side_events"] is False and d["state"] == "nothing_received" and d["events"] == [] and "not Meta" in d["evidence"]


# ---- media rights
def test_revoking_is_scoped_to_the_owner_and_withdraws_pending_drafts():
    from operator_ai import content_engine as CE
    with tenancy.use(tenant()):
        a = CE.register_asset(OWNER, "video", "Talk", "https://cdn.example/t.mp4", rights="licensed", rights_evidence="licence from the speaker")
        qid = db.enqueue(None, "content", "content draft", "post", "", "Clip", "Draft", {"asset": a["id"], "prospect_facing": False})
        with pytest.raises(KeyError): CE.revoke_asset({"username": "someone_else", "role": "member"}, a["id"], "x y z")
        with pytest.raises(ValueError): CE.revoke_asset(OWNER, a["id"], "   ")
        r = CE.revoke_asset(OWNER, a["id"], "licence withdrawn")
        assert r["rights"] == "revoked" and r["pending_drafts_withdrawn"] == 1 and db.q("SELECT status FROM queue WHERE id=?", (qid,), one=True)["status"] == "rejected"


# ---- support queue
def test_a_backlog_cant_hide_a_new_ticket_or_an_emergency():
    old = [{"key": f"o{i}", "at": 100 + i, "severity": "normal"} for i in range(400)]
    new = {"key": "new", "at": 9999, "severity": "normal"}; em = {"key": "em", "at": 50, "severity": "emergency"}
    keys = {x["key"] for x in support.visible_items(old + [em, new])}          # both sorted past the cap
    assert "new" in keys and "em" in keys and "o0" in keys and len(keys) < 402
    few = [{"key": str(i), "at": i, "severity": "normal"} for i in range(10)]
    assert support.visible_items(few) == few


# ---- sign out everywhere else
def test_signing_out_other_devices_keeps_this_one_and_no_one_elses(monkeypatch):
    from operator_ai.app import app
    with tenancy.use(tenant()):
        u = db.q("SELECT * FROM users WHERE username='boss'", one=True)
        other = db.q("SELECT id FROM users WHERE username<>'boss' LIMIT 1", one=True)
        for tok, uid in (("tok-this", u["id"]), ("tok-phone", u["id"])) + ((("tok-them", other["id"]),) if other else ()):
            db.x("INSERT INTO sessions(token,user_id,created) VALUES(?,?,?)", (db.tok_hash(tok), uid, time.time()))
        assert auth.end_other_sessions(u["id"], "tok-this") == 1
        left = {r["token"] for r in db.q("SELECT token FROM sessions")}
        h = db.tok_hash   # F-013: the table holds hashes, never the token
        assert h("tok-this") in left and h("tok-phone") not in left and (not other or h("tok-them") in left)
    assert TestClient(app).post("/api/auth/sessions/revoke-others").status_code == 401                       # signed out: nothing happens


# ---- the workload model
def test_the_mix_model_covers_the_whole_load_and_spends_nothing():
    import importlib.util, pathlib
    spec = importlib.util.spec_from_file_location("load_mix", pathlib.Path(__file__).resolve().parent.parent / "scripts" / "load_mix.py")
    L = importlib.util.module_from_spec(spec); spec.loader.exec_module(L)
    m = L.model(); assert m["members_registered"] == 700 and m["paid_steps_in_a_free_run"] == 0 and "MODEL ONLY" in m["evidence"] and m["unit_costs_known"] is False
    assert set(m["per_hour"]) >= {"ai_turn", "browser_session", "voice_call", "video_call", "websocket_reconnect", "flow_event"} and set(m["backpressure"]) >= {"ai", "browser", "voice_video", "flows"}
    assert L.model(members=1400)["peak_concurrent"] == 2 * m["peak_concurrent"]
    with pytest.raises(SystemExit): L.run_free("https://example.test", 1)                                    # never someone else's server
    assert L.run_free("http://127.0.0.1:1", 0.01, get=lambda u: 200)["paid_steps_run"] == 0


# ---- Scenario 10, the real thing: a worker process killed with no chance to clean up, then a new process
KILL_CHILD = """
import json, os, sys
sys.path.insert(0, os.getcwd())
from operator_ai import db, goal_engine as GE, tenancy
from tests.exec_fakes import tenant, OWNER
from tests.test_goal_scenarios import physio, adapter, A_GOAL
d = os.environ["WORK"]; log = os.path.join(d, "writes.txt"); phase = os.environ["PHASE"]
def provider_fields():
    try: return [l.strip() for l in open(log) if l.strip()]
    except FileNotFoundError: return []
def wired(a, die):
    real = a.create_crm_field
    def write(name, kind, h):
        r = real(name, kind, h)
        with open(log, "a") as f: f.write(name + chr(10)); f.flush(); os.fsync(f.fileno())
        if die: os._exit(9)     # the answer is in hand and nothing has been recorded: no finally, no atexit, no settle
        return r
    a.create_crm_field = write
    return a
fx = physio()
if phase == "first":
    t = tenant(); open(os.path.join(d, "tenant.txt"), "w").write(t)
    with tenancy.use(t):
        a = wired(adapter("physio-A", fx), True); gid = GE.intake(OWNER, A_GOAL)["id"]; open(os.path.join(d, "goal.txt"), "w").write(gid)
        GE.drive(gid); GE.approve_plan(OWNER, gid, 1)
        db.decide(db.q("SELECT id FROM queue WHERE kind='goal-external-change'", one=True)["id"], "approved", by="boss")
        GE.drive(gid)
    os._exit(3)                 # reaching here means the fault point was never hit
t = open(os.path.join(d, "tenant.txt")).read(); gid = open(os.path.join(d, "goal.txt")).read()
fx.setdefault("crm", {}).setdefault("fields", []).extend(provider_fields())     # the provider kept what it received; this process remembers nothing else
with tenancy.use(t):
    a = wired(adapter("physio-A", fx), False)
    import time
    for _ in range(3): GE.drive(gid)
    v = GE.view(OWNER, gid); soon = {"effects": [e["state"] for e in GE.effects(gid) if e["kind"] == "crm_field"], "step": v["plan"]["steps"][3]["status"]}
    db.x("UPDATE goal_steps SET heartbeat=heartbeat-700 WHERE status='running'")            # ten minutes pass with no heartbeat: stale steps are judged on the real clock
    for _ in range(3): GE.drive(gid)
    v = GE.view(OWNER, gid)
    print(json.dumps({"soon": soon, "effects": [e["state"] for e in GE.effects(gid) if e["kind"] == "crm_field"], "steps": {s["id"]: s["status"] for s in v["plan"]["steps"]}, "pid": os.getpid()}))
"""


def _child(phase, data, work):
    import subprocess, sys
    env = {**os.environ, "OPERATOR_DATA_DIR": data, "OPERATOR_DEMO_DB": os.path.join(data, "operator.db"), "PHASE": phase, "WORK": work}
    return subprocess.run([sys.executable, "-c", KILL_CHILD], env=env, capture_output=True, text=True, timeout=100, cwd=os.getcwd())


def test_a_killed_worker_process_leaves_an_unclear_write_held_and_a_new_process_never_repeats_it(tmp_path):
    data, work = str(tmp_path / "data"), str(tmp_path / "work"); os.makedirs(data); os.makedirs(work)
    first = _child("first", data, work)
    assert first.returncode == 9, (first.returncode, first.stderr[-1500:])            # really died at the fault point, after the write and before anything recorded it
    assert open(os.path.join(work, "writes.txt")).read().split() != []
    wrote = open(os.path.join(work, "writes.txt")).read().split()
    second = _child("second", data, work)
    assert second.returncode == 0, second.stderr[-1500:]
    out = json.loads(second.stdout.strip().splitlines()[-1])
    assert open(os.path.join(work, "writes.txt")).read().split().count(wrote[0]) == 1, out                # the field that was written is never written again
    assert out["soon"]["effects"] == ["submitted"] and out["soon"]["step"] == "running", out              # before the staleness window: left alone, not replayed
    assert out["steps"]["crm_fields"] != "running", out                                                   # after it: reconciled, the writes count above still 1
    assert out["effects"] == ["completed"] and out["steps"]["crm_fields"] == "done" and out["steps"]["flow"] == "done", out   # adopted from the CRM read-back; the plan carried on


# ---- signup mail: the provider's bounce and complaint events
def _ec_signed(raw, ts=None):
    import base64
    from cryptography.hazmat.primitives import hashes, serialization
    from cryptography.hazmat.primitives.asymmetric import ec
    k = ec.generate_private_key(ec.SECP256R1()); ts = str(int(ts or time.time()))
    pub = base64.b64encode(k.public_key().public_bytes(serialization.Encoding.DER, serialization.PublicFormat.SubjectPublicKeyInfo)).decode()
    return pub, ts, base64.b64encode(k.sign(ts.encode() + raw, ec.ECDSA(hashes.SHA256()))).decode()


def test_mail_events_need_a_valid_signature_and_a_bounced_address_is_not_mailed_again():
    from operator_ai import signup_mail as SM
    raw = b'[{"event":"bounce","email":"gone@example.test"}]'; pub, ts, sig = _ec_signed(raw)
    assert SM.verify_event_signature(pub, ts, raw, sig) is True
    assert SM.verify_event_signature(pub, ts, raw + b" ", sig) is False and SM.verify_event_signature("", ts, raw, sig) is False and SM.verify_event_signature(pub, ts, raw, "AAAA") is False
    p2, t2, s2 = _ec_signed(raw, ts=time.time() - 3600); assert SM.verify_event_signature(p2, t2, raw, s2) is False
    with tenancy.use(tenant()):
        calls = []; SM.set_provider(lambda *a: calls.append(a) or {"delivered": True})
        try:
            assert SM.record_events([{"event": "bounce", "email": "Gone@Example.test"}, {"event": "delivered", "email": "fine@example.test"}, {"event": "spamreport", "email": "angry@example.test"}, {"event": "bounce"}]) == {"suppressed": 2}
            assert SM.suppressed("gone@example.test") == "bounced" and SM.suppressed("angry@example.test") == "complained" and SM.suppressed("fine@example.test") is None
            r = SM.send("reset", "gone@example.test", "tok"); assert r["delivered"] is False and "bounced" in r["reason"] and calls == []
        finally: SM.set_provider(None)


def test_the_mail_event_route_refuses_without_a_key(app, monkeypatch):
    monkeypatch.delenv("SENDGRID_EVENT_PUBLIC_KEY", raising=False)
    assert TestClient(app).post("/api/mail/events/sendgrid", content=b"[]").status_code == 401


# ---- small residual items
def test_a_blank_store_setting_counts_as_unset_and_never_means_the_current_folder(monkeypatch, tmp_path):
    import importlib, subprocess, sys
    code = "import operator_ai.config as C, operator_ai.knowledge_store as K, operator_ai.sop_ledger as S, pathlib; d=pathlib.Path('.').resolve(); assert C.KNOWLEDGE_STORE.resolve()!=d and K.ROOT.resolve()!=d; assert all(pathlib.Path(p).resolve()!=d/'views'/'current'/'sops' for p in [S.sop_dir()] if p); print('ok')"
    for blank in ("", "   "):
        env = {**os.environ, "OPERATOR_KNOWLEDGE_STORE": blank, "PYTHONPATH": str(Path(__file__).resolve().parents[1])}
        r = subprocess.run([sys.executable, "-c", code], env=env, capture_output=True, text=True, timeout=90)
        assert r.returncode == 0 and "ok" in r.stdout, r.stderr[-400:]


def test_cancelled_lifecycle_steps_stay_readable_over_http():
    src = Path("operator_ai/ops_features.py").read_text(encoding="utf-8")
    assert '_lc_seq_owned(u, seq_id, ("enrolled", "cancelled"))' in src
    assert '@router.get(P + "/lifecycle/sequences/{seq_id}/steps")' in Path("operator_ai/api_ops.py").read_text(encoding="utf-8")


def test_every_member_screen_gap_now_has_an_entry_point_on_a_real_route():
    grow = Path("web/src/views/OpsGrowth.tsx").read_text(encoding="utf-8"); money = Path("web/src/views/OpsMoney.tsx").read_text(encoding="utf-8"); team = Path("web/src/views/OpsTeam.tsx").read_text(encoding="utf-8")
    ops = Path("operator_ai/api_ops.py").read_text(encoding="utf-8")
    for screen, path in ((grow, "/sop/workflows/{wf}/adapt"), (grow, "/book-funnel"), (grow, "/challenge/manifest"), (grow, "/profile-funnel/align"), (grow, "/local-seo/plans"), (money, "/cohort-economics/readiness"), (money, "/grok-parity"), (team, "/cleaner/assign")):
        assert f"/api/ops{path}" in screen and f'P + "{path}"' in ops, path
    assert "/api/ops/sales-review" in grow and 'P + "/sales-review"' in ops


def test_hiring_criteria_refuse_looks_and_nationality_and_keep_job_related_ones():
    from operator_ai import hiring as H
    for bad in ("professional look", "UK nationals only", "British nationality"):
        with pytest.raises(ValueError, match="job-related"): H.validate_criteria([bad])
    assert H.validate_criteria(["two years of closing experience"])


def test_the_advice_only_checks_answer_over_http_and_send_nothing(app):
    from operator_ai import auth, db as D
    c = TestClient(app); assert c.post("/api/auth/demo", json={"role": "owner"}).status_code == 200
    r = c.post("/api/ops/checks/ad-kill", json={"row": {"cpr": 40, "target": 50, "ctr": 0.5}}); assert r.status_code == 200 and r.json()["kill"] is False
    assert c.post("/api/ops/checks/ad-kill", json={}).status_code == 400
    r = c.post("/api/ops/checks/ad-budget", json={"current_daily": 50, "proposed_daily": 5000, "approved_daily_cap": 100, "current_days": 7, "proposed_days": 7, "approved_days": 7, "profitable": True, "learning_window_days": 3, "days_running": 10}); assert r.status_code == 200, r.text
    assert r.json()["status"] == "BLOCKED" and r.json()["executed"] is False and any("approved daily cap" in x for x in r.json()["reasons"])
    r = c.post("/api/ops/checks/booked-email-plan", json={"booking_at": "2027-03-05T10:00", "now": "2027-03-03T10:00", "existing_reminders": 3}); assert r.status_code == 200 and len(r.json()["emails"]) <= 11
    r = c.post("/api/ops/checks/booked-email-plan", json={"booking_at": "2027-03-05T10:00", "now": "2027-03-03T10:00", "state": "opted_out"}); assert r.json()["emails"] == []
    r = c.post("/api/ops/checks/spend-split", json={"allocations": {"a": 80, "b": 40}}); assert r.status_code == 200 and r.json()["accepted"] is False and r.json()["total_pct"] == 120
    assert c.post("/api/ops/checks/ad-prohibited", json={"text": "buy a fake business identity to evade suspension"}).json()["refusal"]["refused"] is True
    assert c.post("/api/ops/checks/ad-prohibited", json={"text": "plain honest ad"}).json()["refusal"] is None
