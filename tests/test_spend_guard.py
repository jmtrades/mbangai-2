"""hardening2: ad-spend can't go wrong. Every bypass a member, an agent, a routine, a replay, a race or a crash could try is
refused here with the PRODUCTION guard (marked real_guard: no test-only tap). Everything runs on the practice Graph / mock
adapter: no real ad account exists in the suite."""
import json, os, threading, time, uuid, pytest, httpx
from fastapi.testclient import TestClient
from operator_ai import tenancy, settings, db, meta_ads, meta_graph, actions, config
from operator_ai import spend_guard as SG
from operator_ai.meta_graph import Graph, PracticeGraph
from operator_ai.adapters import ads as ads_mod
from operator_ai.live import net

pytestmark = pytest.mark.real_guard
OWNER = {"role": "owner", "username": "boss"}
COACH = {"role": "coach", "username": "coachy"}
TOKEN = "EAA" + "x" * 40

@pytest.fixture(autouse=True)
def env(tmp_path, monkeypatch):
    monkeypatch.delenv("OPERATOR_AD_CAPS_DEFAULT", raising=False)   # the real conservative defaults
    SG._CFG.update(mt=None, v=None)
    try: os.remove(os.path.join(config.DATA_DIR, "ad_safety.json"))
    except OSError: pass
    net.set_sleep(lambda s: None); meta_ads.SYNC = True
    fake = PracticeGraph(); meta_graph._PRACTICE = fake
    net.set_transport(httpx.MockTransport(lambda r: httpx.Response(599)))   # nothing may leave the box
    img = tmp_path / "ad.png"; img.write_bytes(b"\x89PNG fake " + os.urandom(16))
    yield {"fake": fake, "img": str(img)}
    try: os.remove(os.path.join(config.DATA_DIR, "ad_safety.json"))
    except OSError: pass
    net.set_sleep(None); net.set_transport(None); meta_graph._PRACTICE = None; meta_ads.SYNC = False

def tenant():
    t = f"sg{uuid.uuid4().hex[:8]}"; tenancy.provision(t, "DEMO Guard Co", "client", owner_username="boss", owner_password="correct-horse-battery-1"); return t

def launch(env, daily="£40/day"):
    cr = [{"kind": "image", "path": env["img"], "headline": "DEMO", "text": "Book a call", "cta": "BOOK_NOW", "job": "j0"}]
    spec = meta_ads.build_spec(OWNER, f"run these at {daily} for 7 days to https://acme.test/apply", cr, {"business_name": "DEMO"})
    return meta_ads.propose("launch", spec, meta_ads.summary(spec), OWNER)

def creates(env): return [r for r in env["fake"].requests if r["method"] == "POST" and r["path"].endswith("campaigns")]
def tap(aid, u=OWNER): return SG.human_tap(u, "card", f"meta:{aid}")
def req(aid): return SG.get("meta", aid)

# ------------------------------------------------------------------ approval can only come from a person
def test_proposal_shows_dry_run_preview_and_sends_nothing(env):
    with tenancy.use(tenant()):
        a = launch(env)
        assert a["status"] == "awaiting" and creates(env) == []
        s = a["safety"]; assert s and a["safety_status"] == "awaiting" and s["risk"] == "spend" and s["amount_after"] == 40
        assert s["dry_run"] and s["caps"]["max_daily_budget"] == 50 and "nothing has been changed" in s["note"]

def test_prompt_injection_agent_or_code_cannot_approve(env):
    """An agent tool / injected instruction calling decide() from Python has no person's tap: refused, nothing changes."""
    with tenancy.use(tenant()):
        a = launch(env)
        with pytest.raises(PermissionError): meta_ads.decide(a["id"], "approved", OWNER)
        with pytest.raises(PermissionError): meta_ads.decide(a["id"], "approved", {"role": "owner", "username": "boss", "via": "agent"})
        assert meta_ads.public(a["id"])["status"] == "awaiting" and req(a["id"])["status"] == "awaiting" and creates(env) == []

def test_tap_for_another_card_or_another_thread_or_stale_is_refused(env):
    with tenancy.use(tenant()):
        a = launch(env); b = launch(env, "£30/day")
        with tap(b["id"]), pytest.raises(PermissionError): meta_ads.decide(a["id"], "approved", OWNER)   # tap was for card b
        out = {}
        with tap(a["id"]):
            def bg():
                with tenancy.use(t_):
                    try: meta_ads.decide(a["id"], "approved", OWNER)
                    except PermissionError as e: out["e"] = e
            t_ = tenancy.current(); th = threading.Thread(target=bg); th.start(); th.join()
        assert "e" in out                                                    # a background thread can't borrow the tap
        with tap(a["id"]):
            SG._TAP.get()["at"] -= SG.TAP_MAX_AGE + 1                        # stale tap
            with pytest.raises(PermissionError): meta_ads.decide(a["id"], "approved", OWNER)
        assert creates(env) == []

def test_non_owner_cannot_approve(env):
    with tenancy.use(tenant()):
        a = launch(env)
        with tap(a["id"], COACH), pytest.raises(PermissionError): meta_ads.decide(a["id"], "approved", COACH)
        with SG.human_tap({"role": "coach", "username": "boss"}, "card", f"meta:{a['id']}"), pytest.raises(PermissionError):
            meta_ads.decide(a["id"], "approved", OWNER)                     # owner dict passed in but the tapping person is a coach
        assert creates(env) == []

def test_routine_daily_check_and_queue_decide_from_code_never_approve(env):
    with tenancy.use(tenant()):
        a = launch(env)
        r = meta_ads.daily_check(OWNER); assert not r.get("auto")
        q = req(a["id"])["qid"]
        with pytest.raises(PermissionError): db.decide(q, "approved", "boss")       # a routine / scheduler calling the queue directly
        assert db.q("SELECT status FROM queue WHERE id=?", (q,), one=True)["status"] == "pending"
        with SG.human_tap(OWNER, "queue", f"queue:{q}"): db.decide(q, "approved", "boss")   # the owner's own tap on that card
        assert meta_ads.public(a["id"])["status"] == "done" and len(creates(env)) == 1

def test_happy_path_owner_tap_runs_once(env):
    with tenancy.use(tenant()):
        a = launch(env)
        with tap(a["id"]): r = meta_ads.decide(a["id"], "approved", OWNER)
        assert r["status"] == "done" and len(creates(env)) == 1 and req(a["id"])["status"] == "executed"
        ev = [x["event"] for x in SG.recent()]; assert {"requested", "approved", "executing", "executed"} <= set(ev)

# ------------------------------------------------------------------ replay, altered amount, races, crash
def test_replayed_approval_never_runs_twice(env):
    with tenancy.use(tenant()):
        a = launch(env)
        with tap(a["id"]): meta_ads.decide(a["id"], "approved", OWNER)
        with tap(a["id"]): meta_ads.decide(a["id"], "approved", OWNER)          # replay of the same tap
        with pytest.raises(SG.Duplicate):
            with SG.execute("meta", a["id"], meta_ads._fp(meta_ads._row(a["id"]) if hasattr(meta_ads, "_row") else db.q("SELECT * FROM meta_actions WHERE id=?", (a["id"],), one=True))): pass
        assert len(creates(env)) == 1

def test_altered_amount_after_proposal_voids_the_approval(env):
    with tenancy.use(tenant()):
        a = launch(env)
        row = db.q("SELECT spec FROM meta_actions WHERE id=?", (a["id"],), one=True)
        spec = json.loads(row["spec"]); spec["daily_total"] = 400; spec["per_adset"] = 400
        db.x("UPDATE meta_actions SET spec=? WHERE id=?", (json.dumps(spec), a["id"]))   # someone edits the amount behind the card
        with tap(a["id"]): r = meta_ads.decide(a["id"], "approved", OWNER)
        assert r["status"] == "failed" and req(a["id"])["status"] in ("void", "failed") and creates(env) == []

def test_altered_after_approval_before_execution_is_refused(env):
    with tenancy.use(tenant()):
        a = launch(env)
        r = db.q("SELECT * FROM meta_actions WHERE id=?", (a["id"],), one=True)
        with tap(a["id"]): SG.approve("meta", a["id"], OWNER, meta_ads._fp(r))
        r2 = dict(r); spec = json.loads(r["spec"]); spec["daily_total"] = 45; r2["spec"] = json.dumps(spec)
        with pytest.raises(SG.Blocked) as e:
            with SG.execute("meta", a["id"], meta_ads._fp(r2)): pass
        assert e.value.kind == "changed"
        with pytest.raises(SG.Blocked):                                       # and the original can't be used afterwards either
            with SG.execute("meta", a["id"], meta_ads._fp(r)): pass

def test_concurrent_double_submit_runs_exactly_once(env):
    with tenancy.use(tenant()):
        a = launch(env); t = tenancy.current(); errs = []; go = threading.Barrier(8)
        def tapper():
            with tenancy.use(t), tap(a["id"]):
                go.wait()
                try: meta_ads.decide(a["id"], "approved", OWNER)
                except Exception as e: errs.append(e)
        ths = [threading.Thread(target=tapper) for _ in range(8)]
        for th in ths: th.start()
        for th in ths: th.join()
        assert len(creates(env)) == 1 and req(a["id"])["status"] == "executed"

def test_concurrent_execute_claims_are_atomic_across_connections(env):
    with tenancy.use(tenant()):
        ref = "race1"; SG.register("meta", ref, "launch", {"x": 1}, risk="spend", amount_after=10, delta=10, by="t")
        with SG.human_tap(OWNER, "card", f"meta:{ref}"): SG.approve("meta", ref, OWNER, SG.fingerprint("meta", "launch", {"x": 1}, "", "practice"))
        t = tenancy.current(); ran = []; go = threading.Barrier(10)
        def worker():
            with tenancy.use(t):
                go.wait()
                try:
                    with SG.execute("meta", ref, SG.fingerprint("meta", "launch", {"x": 1}, "", "practice")): ran.append(1)
                except SG.Blocked: pass
        ths = [threading.Thread(target=worker) for _ in range(10)]
        for th in ths: th.start()
        for th in ths: th.join()
        assert len(ran) == 1

def test_crash_mid_execution_is_marked_interrupted_and_never_rerun(env):
    with tenancy.use(tenant()):
        ref = "crash1"; fp = SG.fingerprint("meta", "launch", {"x": 2}, "", "practice")
        SG.register("meta", ref, "launch", {"x": 2}, risk="spend", amount_after=10, delta=10, by="t")
        with SG.human_tap(OWNER, "card", f"meta:{ref}"): SG.approve("meta", ref, OWNER, fp)
        db.x("UPDATE spend_requests SET status='executing', exec_owner='999999:1', exec_at=? WHERE system='meta' AND ref=?", (time.time(), ref))   # worker died here
        assert SG.sweep() >= 1 and SG.get("meta", ref)["status"] == "interrupted"
        with pytest.raises(SG.Duplicate):
            with SG.execute("meta", ref, fp): pass
        with SG.human_tap(OWNER, "card", f"meta:{ref}"), pytest.raises(SG.Blocked): SG.approve("meta", ref, OWNER, fp)

def test_exception_during_writes_marks_failed_not_retried(env):
    with tenancy.use(tenant()):
        ref = "boom1"; fp = SG.fingerprint("meta", "launch", {"x": 3}, "", "practice")
        SG.register("meta", ref, "launch", {"x": 3}, risk="spend", amount_after=10, delta=10, by="t")
        with SG.human_tap(OWNER, "card", f"meta:{ref}"): SG.approve("meta", ref, OWNER, fp)
        with pytest.raises(RuntimeError):
            with SG.execute("meta", ref, fp): raise RuntimeError("network died")
        assert SG.get("meta", ref)["status"] == "failed"
        with pytest.raises(SG.Blocked):
            with SG.execute("meta", ref, fp): pass

def test_approval_expires_if_not_run_quickly(env):
    with tenancy.use(tenant()):
        ref = "late1"; fp = SG.fingerprint("meta", "launch", {"x": 4}, "", "practice")
        SG.register("meta", ref, "launch", {"x": 4}, risk="spend", amount_after=10, delta=10, by="t")
        with SG.human_tap(OWNER, "card", f"meta:{ref}"): SG.approve("meta", ref, OWNER, fp)
        db.x("UPDATE spend_requests SET approved_at=? WHERE system='meta' AND ref=?", (time.time() - SG.EXEC_WINDOW - 5, ref))
        with pytest.raises(SG.Blocked):
            with SG.execute("meta", ref, fp): pass
        ref2 = "old1"; SG.register("meta", ref2, "launch", {"x": 5}, risk="spend", amount_after=10, delta=10, by="t")
        db.x("UPDATE spend_requests SET created=? WHERE system='meta' AND ref=?", (time.time() - SG.REQUEST_TTL - 5, ref2))
        with SG.human_tap(OWNER, "card", f"meta:{ref2}"), pytest.raises(SG.Blocked):
            SG.approve("meta", ref2, OWNER, SG.fingerprint("meta", "launch", {"x": 5}, "", "practice"))

# ------------------------------------------------------------------ caps + kill switch
def test_daily_cap_blocks_at_proposal_and_member_is_told(env):
    with tenancy.use(tenant()):
        a = launch(env, "£80/day")                                            # default cap 50/day
        assert a["status"] == "failed" and creates(env) == []
        assert "50" in json.dumps(a) and db.q("SELECT COUNT(*) n FROM queue WHERE kind LIKE 'meta-%'", one=True)["n"] == 0

def test_percent_cap_changes_per_day_and_unknown_amount(env):
    with tenancy.use(tenant()):
        with pytest.raises(SG.Blocked) as e: SG.register("meta", "p1", "scale", {"a": 1}, risk="spend", amount_after=15, delta=5, pct=50, by="t")
        assert e.value.kind.startswith("cap")
        with pytest.raises(SG.Blocked): SG.register("meta", "u1", "resume", {"a": 1}, risk="spend", amount_after=None, delta=None, by="t")
        for i in range(5):
            SG.register("meta", f"c{i}", "change", {"i": i}, risk="change", by="t")
            with SG.human_tap(OWNER, "card", f"meta:c{i}"): SG.approve("meta", f"c{i}", OWNER, SG.fingerprint("meta", "change", {"i": i}, "", "practice"))
        with pytest.raises(SG.Blocked) as e: SG.register("meta", "c5", "change", {"i": 5}, risk="change", by="t")
        assert "change" in e.value.kind
        SG.register("meta", "r1", "pause", {"i": 9}, risk="reduce", by="t")      # pausing is always allowed

def test_cap_rechecked_at_approval_time(env):
    with tenancy.use(tenant()):
        a = launch(env, "£40/day"); b = launch(env, "£30/day")              # each fine alone; together 70 > 50
        with tap(a["id"]): meta_ads.decide(a["id"], "approved", OWNER)
        with tap(b["id"]): r = meta_ads.decide(b["id"], "approved", OWNER)
        assert r["status"] == "failed" and len(creates(env)) == 1

def test_kill_switch_stops_pending_and_approved_writes(env):
    with tenancy.use(tenant()):
        ref = "k1"; fp = SG.fingerprint("meta", "launch", {"x": 6}, "", "practice")
        SG.register("meta", ref, "launch", {"x": 6}, risk="spend", amount_after=10, delta=10, by="t")
        with SG.human_tap(OWNER, "card", f"meta:{ref}"): SG.approve("meta", ref, OWNER, fp)
        SG.set_config("owner", frozen_all=True)
        with pytest.raises(SG.Blocked) as e:
            with SG.execute("meta", ref, fp): pass
        assert e.value.kind == "frozen"
        a = launch(env); assert a["status"] == "failed" and creates(env) == []
        with pytest.raises(SG.Blocked):
            with ads_mod_ticket(): ads_mod.MockAdsAdapter().set_budget("x", 1)
        SG.set_config("owner", frozen_all=False)

def ads_mod_ticket():
    import contextlib
    @contextlib.contextmanager
    def cm():
        tok = SG._TICKET.set({"rid": "x", "system": "meta", "ref": "x", "op": "x"})
        try: yield
        finally: SG._TICKET.reset(tok)
    return cm()

def test_caps_are_clamped_and_per_member(env):
    with pytest.raises(ValueError): SG.set_config("owner", caps_all={"max_increase_pct": 5000})
    t1 = tenant()
    SG.set_config("owner", tenant=t1, tenant_caps={"max_daily_budget": 10})
    with tenancy.use(t1): assert SG.caps()["max_daily_budget"] == 10
    with tenancy.use(tenant()): assert SG.caps()["max_daily_budget"] == SG.DEFAULT_CAPS["max_daily_budget"]

# ------------------------------------------------------------------ the low-level writers refuse without a ticket
def test_low_level_writers_need_an_approved_ticket(env):
    with tenancy.use(tenant()):
        g = meta_graph.practice_graph()
        with pytest.raises(SG.Blocked): g.request("POST", "act_1/campaigns", op="create_campaign", data={"name": "x", "status": "PAUSED"})
        with pytest.raises(SG.Blocked): ads_mod.MockAdsAdapter().set_budget("adset_1", 99999)
        with pytest.raises(SG.Blocked): ads_mod.MockAdsAdapter().set_status("ad_1", "ACTIVE")
        tok = SG._TICKET.set({"rid": None, "system": "x", "ref": "x", "op": "x", "no_spend": True})
        try:
            with pytest.raises(SG.Blocked): ads_mod.MockAdsAdapter().set_budget("adset_1", 99999)   # a no-spend ticket can't raise spend
        finally: SG._TICKET.reset(tok)

def test_actions_budget_raise_needs_tap_and_rollback_cannot_raise_spend(env):
    from operator_ai import seed; db.init(); seed.seed()   # legacy owner workspace with the DEMO mock ad account
    if True:
        ad = ads_mod.MockAdsAdapter()
        with SG.internal("seed"): pass
        live = next((o for o in ad.list_objects("adset") if o["status"] == "ACTIVE" and o["daily_budget"]), None)
        if live is None: pytest.skip("no seeded mock adset")
        SG.set_config("owner", caps_all={"max_daily_budget": max(50, float(live["daily_budget"]) * 2)})   # owner-configured cap above this DEMO adset
        new = round(float(live["daily_budget"]) * 1.1, 2)
        b = actions.propose("ads", "set_budget", {"daily_budget": new}, "DEMO scale", target=live["id"])
        assert b["status"] == "awaiting_approval"
        with pytest.raises(PermissionError): db.decide(b["queue_id"], "approved", "boss")
        assert ad.get(live["id"])["daily_budget"] == live["daily_budget"]
        with SG.human_tap(OWNER, "queue", f"queue:{b['queue_id']}"): db.decide(b["queue_id"], "approved", "boss")
        assert actions.get(b["id"])["status"] == "executed" and ad.get(live["id"])["daily_budget"] == new
        actions.rollback(b["id"])                                             # undo = back DOWN: allowed
        assert ad.get(live["id"])["daily_budget"] == live["daily_budget"]

def test_actions_rollback_that_would_raise_spend_is_refused(env):
    from operator_ai import seed; db.init(); seed.seed()   # legacy owner workspace with the DEMO mock ad account
    if True:
        ad = ads_mod.MockAdsAdapter()
        live = next((o for o in ad.list_objects("adset") if o["status"] == "ACTIVE" and o["daily_budget"]), None)
        if live is None: pytest.skip("no seeded mock adset")
        b = actions.propose("ads", "set_budget", {"daily_budget": round(float(live["daily_budget"]) * 0.5, 2)}, "DEMO cut", target=live["id"])
        if b["status"] == "awaiting_approval":
            with SG.human_tap(OWNER, "queue", f"queue:{b['queue_id']}"): db.decide(b["queue_id"], "approved", "boss")
        assert actions.get(b["id"])["status"] == "executed"
        with pytest.raises(PermissionError): actions.rollback(b["id"])       # undoing a cut = a raise: needs its own approval
        assert ad.get(live["id"])["daily_budget"] == round(float(live["daily_budget"]) * 0.5, 2)

def _client(role):
    from operator_ai.app import app
    c = TestClient(app); c.__enter__()
    assert c.post("/api/auth/demo", json={"role": role}).status_code == 200
    return c

def test_http_queue_card_coach_refused_owner_tap_runs_once_and_kill_switch(env):
    from operator_ai import seed; db.init(); seed.seed()
    ad = ads_mod.MockAdsAdapter()
    live = next((o for o in ad.list_objects("adset") if o["status"] == "ACTIVE" and o["daily_budget"]), None)
    if live is None: pytest.skip("no seeded mock adset")
    SG.set_config("owner", caps_all={"max_daily_budget": max(50, float(live["daily_budget"]) * 2)})
    new = round(float(live["daily_budget"]) * 1.1, 2)
    b = actions.propose("ads", "set_budget", {"daily_budget": new}, "DEMO scale", target=live["id"])
    qid = b["queue_id"]
    coach = _client("coach")
    r = coach.post(f"/api/queue/{qid}/decide", json={"decision": "approved"}); assert r.status_code == 403
    assert ad.get(live["id"])["daily_budget"] == live["daily_budget"]
    own = _client("owner")
    s = own.get("/api/ad-safety").json(); assert "caps" in json.dumps(s) and "recent" in s
    r = own.post(f"/api/queue/{qid}/decide", json={"decision": "approved"}); assert r.status_code == 200, r.text
    assert ad.get(live["id"])["daily_budget"] == new and actions.get(b["id"])["status"] == "executed"
    r2 = own.post(f"/api/queue/{qid}/decide", json={"decision": "approved"})               # replayed tap: nothing runs twice
    assert r2.status_code == 200 and r2.json().get("already_decided") is True and "nothing ran again" in r2.json()["delivery"], r2.text
    assert ad.get(live["id"])["daily_budget"] == new
    assert db.q("SELECT COUNT(*) n FROM actions WHERE queue_id=? AND status='executed'", (qid,), one=True)["n"] == 1   # exactly one execution for this card
    assert db.q("SELECT COUNT(*) n FROM audit WHERE action='ads_action_executed' AND target=?", (f"action:{b['id']}",), one=True)["n"] == 1
    assert coach.post("/api/owner/ad-safety", json={"frozen_all": True}).status_code == 403   # only the owner holds the kill switch
    k = own.post("/api/owner/ad-safety", json={"frozen_all": True}); assert k.status_code == 200 and k.json()["frozen_all"]
    b2 = actions.propose("ads", "set_budget", {"daily_budget": round(new * 1.05, 2)}, "DEMO scale 2", target=live["id"])
    if b2.get("queue_id"):
        own.post(f"/api/queue/{b2['queue_id']}/decide", json={"decision": "approved"})
    assert ad.get(live["id"])["daily_budget"] == new                                        # frozen: nothing changed
    assert own.post("/api/owner/ad-safety", json={"caps_all": {"max_increase_pct": 5000}}).status_code == 400   # out of the safe range
    assert own.post("/api/owner/ad-safety", json={"frozen_all": False}).json()["frozen_all"] is False
