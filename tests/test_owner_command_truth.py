"""Package 37: the owner command centre tells the truth. Every tile says when it was read and whether that is stale; cached output
is labelled, never shown as fresh; approvals reconcile to the queue / ex_actions tables (and a tampered tile is flagged); finance and
capacity say "unknown" when their inputs are missing; a partly connected provider never renders all-green; every activity link
resolves to a real record; and coach / member roles get 403 while owner views carry titles and counts, never message bodies or memory.
All fixtures are local DEMO data; nothing is sent anywhere."""
import json, sqlite3, time, uuid
import pytest
from fastapi.testclient import TestClient
from operator_ai import tenancy, db, auth, exec_hub as hub, owner_command as oc, connections
from tests.exec_fakes import net, OWNER  # noqa: F401
from tests.test_api_exec import app, P, PW  # noqa: F401
from tests.test_owner_command import owner, boss  # noqa: F401

ROUTES = ["/api/owner/command", "/api/owner/command/system", "/api/owner/command/log", "/api/owner/command/export.csv",
          "/api/owner/command/log/x/1", "/api/owner/command/artifact/x/thread/1"]

def fresh(boss):
    """A full (non-memo) read so the tiles reflect the rows just inserted."""
    oc._MEMO["ver"] = -1; oc._BG["last"] = 0
    r = boss.get("/api/owner/command"); assert r.status_code == 200, r.text
    return r.json()

def member_row(d, tid):
    return next(m for m in d["members"] if m["id"] == tid)

# ------------------------------------------------------------------ role scoping
@pytest.fixture(scope="module")
def coach(app):
    with db.use(db.DB):
        try: auth.create_user("coach-cc", "coach", "Coach", pw="coach-cc-password-1", demo=False)
        except Exception: pass
    c = TestClient(app); c.__enter__()
    assert c.post("/api/auth/login", json={"username": "coach-cc", "password": "coach-cc-password-1"}).status_code == 200
    return c

def test_coach_gets_403_on_every_owner_view(app, coach):
    for r in ROUTES:
        assert coach.get(r).status_code == 403, r

def test_member_workspace_gets_no_owner_view_including_artifacts(app):
    c, tid = owner(app)
    for r in ROUTES + [f"/api/owner/command/artifact/{tid}/thread/1"]:
        assert c.get(r).status_code in (401, 403, 404), r

def test_anonymous_gets_401(app):
    for r in ROUTES: assert TestClient(app).get(r).status_code == 401, r

# ------------------------------------------------------------------ stale-data indicators
def test_every_tile_and_member_carries_as_of_and_stale(app, boss, monkeypatch):
    c, tid = owner(app)
    import unittest.mock as um
    oc.refresh(budget=None)                 # quiescent cache: the bg thread must not bump the version between the two reads below
    with um.patch.object(oc, "refresh", lambda *a, **k: 0):
        d = fresh(boss); d2 = boss.get("/api/owner/command").json()
    for k in oc.TILES:
        t = d[k]; assert isinstance(t, dict), k
        assert isinstance(t.get("as_of"), (int, float)) and isinstance(t.get("stale"), bool) and t.get("source") == "cache", k
    m = member_row(d, tid)
    assert isinstance(m["as_of"], (int, float)) and m["stale"] is False and m["source"] == "cache"
    f = d["freshness"]
    assert f["cache_hit"] is False and f["label"] in ("LIVE READ", "PARTLY STALE") and f["stale_after_s"] == oc.STALE_S
    # the next read inside the memo window is served from cache and must say so (never presented as a fresh read)
    assert d2["freshness"]["cache_hit"] is True and d2["freshness"]["label"].startswith("CACHED")
    # a workspace the budgeted refresh skipped is flagged stale on its row and on the aggregate tiles
    # 17 Nov (verify lane, Linux): refresh() is held still for these reads. A full refresh pass (the request's own, or the 8 s background
    # loop) rebuilds _STALE from what IT skipped, so it wiped the hand-injected mark; and a re-summarise mid-request stamps as_of after
    # the request's clock, so the age check below could read "fresh". Product behaviour is unchanged; only the test was racing.
    with um.patch.object(oc, "refresh", lambda *a, **k: 0):
        oc._STALE.add(tid)
        try:
            d3 = boss.get("/api/owner/command").json()
            assert member_row(d3, tid)["stale"] is True and d3["totals"]["stale"] is True and d3["freshness"]["stale"] is True
            assert d3["freshness"]["label"] in ("CACHED (stale)", "PARTLY STALE")
        finally: oc._STALE.discard(tid)
        # cache age alone makes a tile stale once it passes the threshold
        monkeypatch.setattr(oc, "STALE_S", 0.0)
        time.sleep(0.01)
        d4 = boss.get("/api/owner/command").json()
    assert member_row(d4, tid)["stale"] is True and d4["followups"]["stale"] is True and "stale" in d4["freshness"]["label"].lower()

# ------------------------------------------------------------------ approvals / blockers reconcile to the tables
def test_approvals_reconcile_exactly_to_queue_and_ex_actions(app, boss):
    c, tid = owner(app)
    with tenancy.use(tid):
        hub._init()
        for i in range(2): db.enqueue(None, "sales", "follow-up", "email", f"demo-lead-{i}@example.com", "DEMO hello", "DEMO body: checking in on your plan")
        db.x("INSERT INTO queue(run_id,agent,kind,channel,recipient,subject,body,meta,status,created) VALUES(?,?,?,?,?,?,?,?,?,?)",
             (None, "sales", "follow-up", "email", "demo@example.com", "DEMO held", "DEMO", "{}", "blocked_guardrail", time.time()))
        for st in ("awaiting", "failed", "done"):
            db.x("INSERT INTO ex_actions(id,area,op,status,mode,payload,summary,created,by) VALUES(?,?,?,?,?,?,?,?,?)",
                 (uuid.uuid4().hex, "google_ads", "launch", st, "practice", "{}", "{}", time.time(), "boss"))
        direct_q = {r["status"]: r["n"] for r in db.q("SELECT status, COUNT(*) n FROM queue GROUP BY status")}
        direct_ex = {r["status"]: r["n"] for r in db.q("SELECT status, COUNT(*) n FROM ex_actions GROUP BY status")}
    d = fresh(boss)
    a = member_row(d, tid)["approvals"]
    assert a["queue_pending"] == direct_q.get("pending", 0) == 2 and a["queue_blocked"] == direct_q.get("blocked_guardrail", 0) == 1
    assert a["ex_awaiting"] == direct_ex["awaiting"] == 1 and a["ex_failed"] == direct_ex["failed"] == 1 and a["waiting"] == 3
    assert a["queue_table"] and a["ex_table"]
    b = member_row(d, tid)["blockers"]
    assert b["held_guardrail"] == 1 and b["ex_failed"] == 1 and b["total"] >= 2
    rec = d["reconciliation"]
    assert rec["reconciled"] is True and rec["mismatches"] == [] and rec["checked"] == rec["of"] and d["approvals"]["reconciled"] is True
    assert d["approvals"]["queue_pending"] >= 2 and d["blockers"]["reconciled"] is True
    # a cached tile that drifts from the table is flagged, with the exact field, instead of passing as the truth
    with oc._L: oc._CACHE[tid]["approvals"] = dict(oc._CACHE[tid]["approvals"], queue_pending=99)
    try:
        out = oc.reconcile({"approvals": dict(d["approvals"]), "blockers": dict(d["blockers"])}, budget=5)
        r = out["reconciliation"]
        assert r["reconciled"] is False and out["approvals"]["reconciled"] is False and r["label"] == "MISMATCH"
        assert any(m["tid"] == tid and m["field"] == "queue_pending" and m["tile"] == 99 and m["direct"] == 2 for m in r["mismatches"])
    finally:
        oc._MEMO["ver"] = -1; oc.refresh(budget=None, force=True)
    # a budget too small to reach every workspace is reported as partial, never as reconciled
    out = oc.reconcile({"approvals": {}}, budget=-1)
    assert out["reconciliation"]["reconciled"] is False and out["reconciliation"]["checked"] == 0 and out["reconciliation"]["label"].startswith("PARTIAL")

# ------------------------------------------------------------------ finance / capacity say "unknown"
def test_finance_and_capacity_unknown_when_inputs_missing(app, boss):
    tid = f"demo-bare-{uuid.uuid4().hex[:6]}"
    p = tenancy.tenant_dir(tid) / "tenant.db"
    with sqlite3.connect(p) as c:   # a workspace db with no wallet, ledger, goal_runs or jobs tables
        c.executescript("""CREATE TABLE users(id INTEGER PRIMARY KEY, username TEXT, role TEXT); INSERT INTO users(username, role) VALUES('bare-owner','owner');
                           CREATE TABLE threads(id INTEGER PRIMARY KEY, username TEXT, title TEXT, created REAL, updated REAL);
                           CREATE TABLE messages(id INTEGER PRIMARY KEY, thread_id INTEGER, role TEXT, text TEXT, run_id INTEGER, meta TEXT, created REAL);
                           CREATE TABLE audit(id INTEGER PRIMARY KEY, ts REAL, actor TEXT, action TEXT, target TEXT, detail TEXT);
                           CREATE TABLE queue(id INTEGER PRIMARY KEY, run_id INTEGER, status TEXT, created REAL);""")
    s = oc.summarise({"id": tid, "name": "DEMO bare", "kind": "client", "status": "active", "created": time.time()})
    f, cap = s["finance"], s["capacity"]
    # D2 (20 Nov): a client workspace with no wallet yet shows the allowance its wallet opens with (what Members / Client credits
    # show via credits.balance()), never 0 and never "unknown"; only workspaces that are never charged say unknown.
    plan, start = oc._start_allowance()
    assert f["known"] is True and f["opened"] is False and f["balance"] == start and f["used"] == 0 and f["plan"] == plan
    nf = oc.summarise({"id": tid, "name": "DEMO bare", "kind": "owner", "status": "active", "created": time.time()})["finance"]
    assert nf["known"] is False and nf["balance"] == "unknown" and nf["used"] == "unknown" and nf["topups"] == "unknown" and nf["plan"] == "unknown" and nf["why"]
    assert cap["known"] is False and cap["goals_running"] == "unknown" and cap["jobs_waiting"] == "unknown" and cap["clients"] == "unknown" and cap["users"] == 1
    assert s["approvals"]["ex_table"] is False and s["approvals"]["ex_awaiting"] == 0 and s["blockers"]["goals_failed"] == "unknown"
    # a real workspace knows its numbers (numbers, not the string)
    c, tid2 = owner(app)
    d = fresh(boss); m = member_row(d, tid2)
    assert m["finance"]["known"] is True and isinstance(m["finance"]["balance"], (int, float)) and isinstance(m["finance"]["used"], (int, float))
    assert m["capacity"]["known"] is True and isinstance(m["capacity"]["goals_running"], int) and isinstance(m["capacity"]["jobs_waiting"], int)
    for k in ("finance", "capacity"):
        assert d[k]["known"] is True and d[k]["known_workspaces"] >= 1 and d[k]["workspaces"] >= d[k]["known_workspaces"]
    # with no known workspace at all the aggregate says unknown too
    with oc._L: saved = dict(oc._CACHE); oc._CACHE.clear()
    try:
        empty = oc._build(time.time(), 0)
        assert empty["finance"]["known"] is False and empty["finance"]["balance"] == "unknown" and empty["capacity"]["known"] is False and empty["capacity"]["why"]
    finally:
        with oc._L: oc._CACHE.update(saved)

# ------------------------------------------------------------------ partial providers never all-green
def test_partial_provider_connection_is_not_green_and_leaks_no_values(app, boss, net):
    hub.load_areas()
    token = "DEMO-partial-token-" + uuid.uuid4().hex
    connections.save("google_ads", {"client_id": token}, "test")   # one required field of several: partial, not connected
    try:
        d = fresh(boss); pv = d["providers"]
        assert pv["known"] is True and pv["all_connected"] is False and "ALL CONNECTED" not in pv["label"]
        g = next(a for a in pv["areas"] if a["id"] == "google_ads")
        assert g["state"] == "partial" and g["green"] is False and g["fields_set"] == 1 and g["fields_required"] >= 2 and len(g["missing"]) == g["fields_required"] - 1
        assert pv["counts"]["partial"] >= 1 and set(pv["counts"]) == {"connected", "partial", "setup_required", "revoked", "refresh_failed"}
        assert all(a["state"] in ("connected", "partial", "setup_required", "revoked", "refresh_failed") for a in pv["areas"])
        assert all((a["state"] == "connected") == a["green"] for a in pv["areas"])
        blob = json.dumps(d)
        assert token not in blob and "OAuth client id" not in g["missing"] and "OAuth client secret" in g["missing"]   # names of missing fields, never values
        for a in pv["areas"]:
            assert not any(k in a for k in ("fields", "value", "values", "oauth", "token", "secret")), a.keys()
    finally:
        connections.clear("google_ads", "test")
    d = fresh(boss); g = next(a for a in d["providers"]["areas"] if a["id"] == "google_ads")
    assert g["state"] in ("setup_required", "revoked") and g["fields_set"] == 0 and g["green"] is False   # a cleared grant is flagged revoked: still not green

def test_providers_summary_unavailable_is_labelled(monkeypatch):
    import operator_ai.exec_hub as h
    monkeypatch.setattr(h, "all_status", lambda: (_ for _ in ()).throw(RuntimeError("boom")))
    pv = oc.providers()
    # D2/A24 (20 Nov): the reason is plain words, never the raw exception name
    assert pv["known"] is False and pv["all_connected"] is False and pv["why"] and "RuntimeError" not in pv["why"] and pv["areas"] == []

# ------------------------------------------------------------------ activity links resolve to real records
def test_every_activity_href_resolves_to_an_existing_record(app, boss):
    c, tid = owner(app)
    from operator_ai import mbang
    with tenancy.use(tid):
        hub._init(); mbang.init()
        th = db.x("INSERT INTO threads(username,title,created,updated) VALUES(?,?,?,?)", ("hrefs", "DEMO Launch plan", time.time(), time.time()))
        db.x("INSERT INTO messages(thread_id,role,text,meta,created) VALUES(?,?,?,?,?)", (th, "user", "DEMO private request body", "{}", time.time() - 2))
        rid = db.x("INSERT INTO runs(agent,title,status,input,trace,output,started,finished) VALUES(?,?,?,?,?,?,?,?)", ("mbang", "DEMO funnel run", "done", "{}", "[]", "{}", time.time() - 5, time.time()))
        mid = db.x("INSERT INTO messages(thread_id,role,text,meta,created,run_id) VALUES(?,?,?,?,?,?)", (th, "assistant", "DEMO private reply body", '{"status":"done","ms":50}', time.time(), rid))
        db.audit("mbang", "run_finished", f"run:{rid}", "done")
        did = db.x("INSERT INTO deliverables(owner,skill,title,request,markdown,created) VALUES(?,?,?,?,?,?)", ("hrefs", "funnel", "DEMO Funnel copy", "DEMO req", "# DEMO private markdown", time.time()))
        qid = db.enqueue(rid, "sales", "follow-up", "email", "demo-lead@example.com", "DEMO subject", "DEMO body: following up on your plan")
        gid = uuid.uuid4().hex
        db.x("INSERT INTO goal_runs(id,username,goal,kind,status,created,updated) VALUES(?,?,?,?,?,?,?)", (gid, "hrefs", "DEMO private goal text", "research", "running", time.time(), time.time()))
        db.audit("hrefs", "goal_started", gid, "research (auto plan): DEMO private goal text")
        xid = uuid.uuid4().hex
        db.x("INSERT INTO ex_actions(id,area,op,status,mode,payload,summary,created,by) VALUES(?,?,?,?,?,?,?,?,?)", (xid, "google_ads", "launch", "awaiting", "practice", '{"secret":"DEMO payload"}', "{}", time.time(), "hrefs"))
        db.audit("exec_hub", "ex_proposed", xid, "google_ads.launch practice gate=spend auto=0")
    d = fresh(boss)
    rows = [r for r in d["feed"] + d["log"] if r.get("tid") == tid]
    kinds = {r["kind"] for r in rows if "kind" in r}
    assert {"chat", "build", "run_finished", "goal_started", "ex_proposed"} <= kinds and kinds & {"queued_for_approval", "guardrail_blocked"}, kinds
    for r in rows:   # (the guardrail may hold a cold follow-up: both queue outcomes link to the queue row)
        if r.get("kind") in ("chat", "build", "run_finished", "queued_for_approval", "guardrail_blocked", "goal_started", "ex_proposed") or "msg_id" in r:
            assert r.get("href"), r
    hrefs = {r["href"] for r in rows if r.get("href")}
    assert len(hrefs) >= 6
    expected = {oc.href(tid, "thread", th), oc.href(tid, "reply", mid), oc.href(tid, "run", rid), oc.href(tid, "deliverable", did),
                oc.href(tid, "queue", qid), oc.href(tid, "goal", gid), oc.href(tid, "ex_action", xid)}
    assert expected <= hrefs, hrefs - expected
    table = {"thread": "threads", "reply": "messages", "run": "runs", "deliverable": "deliverables", "queue": "queue", "goal": "goal_runs", "ex_action": "ex_actions", "deal": "office_deals"}
    for h in hrefs:
        parsed = oc.parse_href(h); assert parsed, h            # every href follows the one resolvable pattern
        ptid, kind, ident = parsed; assert ptid == tid
        with tenancy.use(tid):                                 # ...and points at a row that really exists
            assert db.q(f"SELECT 1 x FROM {table[kind]} WHERE id=?", (int(ident) if kind in ("thread", "reply", "run", "deliverable", "queue") else ident,), one=True), h
        r = boss.get(h); assert r.status_code == 200, (h, r.text)
        j = r.json(); assert j["exists"] is True and j["kind"] == kind and j["tid"] == tid and j["href"] == h
    # a link to a record that does not exist is a clean 404, never a fabricated artifact
    assert boss.get(oc.href(tid, "run", 999999)).status_code == 404
    assert boss.get(f"/api/owner/command/artifact/{tid}/payload/1").status_code == 404
    assert boss.get(oc.href("no-such-tenant", "thread", 1)).status_code == 404
    # reply and queue artifacts chain to their run; the log item carries thread/run links
    j = boss.get(oc.href(tid, "reply", mid)).json(); assert j["run_href"] == oc.href(tid, "run", rid) and j["thread_href"] == oc.href(tid, "thread", th) and j["title"] == "DEMO Launch plan"
    it = boss.get(f"/api/owner/command/log/{tid}/{mid}").json()
    assert it["href"] == oc.href(tid, "reply", mid) and it["thread_href"] == oc.href(tid, "thread", th) and it["run_href"] == oc.href(tid, "run", rid)
    assert boss.get("/api/owner/command/log", params={"tid": tid, "thread_id": th}).json()["rows"][0]["msg_id"] == mid

# ------------------------------------------------------------------ owner scope: titles and counts, never bodies or memory
def test_owner_views_carry_no_message_bodies_or_private_memory(app, boss):
    c, tid = owner(app)
    body, reply, fact = "SECRET-BODY-" + uuid.uuid4().hex, "SECRET-REPLY-" + uuid.uuid4().hex, "SECRET-MEMORY-" + uuid.uuid4().hex
    from operator_ai import mbang
    with tenancy.use(tid):
        mbang.init()
        th = db.x("INSERT INTO threads(username,title,created,updated) VALUES(?,?,?,?)", ("priv", "Pricing questions", time.time(), time.time()))
        db.x("INSERT INTO messages(thread_id,role,text,meta,created) VALUES(?,?,?,?,?)", (th, "user", body, "{}", time.time() - 1))
        mid = db.x("INSERT INTO messages(thread_id,role,text,meta,created) VALUES(?,?,?,?,?)", (th, "assistant", reply, '{"status":"done","ms":10}', time.time()))
        try: db.x("INSERT INTO memories(subject,project,fact,source,created) VALUES(?,?,?,?,?)", ("priv", "general", fact, "test", time.time()))
        except Exception: pass
        did = db.x("INSERT INTO deliverables(owner,skill,title,request,markdown,created) VALUES(?,?,?,?,?,?)", ("priv", "offer", "Offer draft", body, reply, time.time()))
    d = fresh(boss)
    pages = [json.dumps(d), boss.get("/api/owner/command/log", params={"tid": tid}).text, boss.get("/api/owner/command/log", params={"q": "pricing"}).text,
             boss.get(f"/api/owner/command/log/{tid}/{mid}").text, boss.get("/api/owner/command/export.csv").text,
             boss.get(oc.href(tid, "thread", th)).text, boss.get(oc.href(tid, "reply", mid)).text, boss.get(oc.href(tid, "deliverable", did)).text]
    for pg in pages:
        assert body not in pg and reply not in pg and fact not in pg
    assert d["privacy"]["message_bodies"] is False and d["privacy"]["private_memory"] is False
    row = next(r for r in d["log"] if r.get("tid") == tid and r["msg_id"] == mid)
    assert row["title"] == "Pricing questions" and row["request_chars"] == len(body) and row["response_chars"] == len(reply)
    assert "request" not in row and "response" not in row
    feed_chat = next(r for r in d["feed"] if r.get("tid") == tid and r["kind"] == "chat")
    assert feed_chat["what"] == "chat: Pricing questions"
    it = boss.get(f"/api/owner/command/log/{tid}/{mid}").json()
    assert it["thread"] == "Pricing questions" and it["request_chars"] == len(body) and "request" not in it and "response" not in it
    # title search still works on titles / members
    lg = boss.get("/api/owner/command/log", params={"tid": tid, "q": "Pricing"}).json(); assert lg["total"] >= 1 and lg["rows"][0]["msg_id"] == mid
    assert boss.get("/api/owner/command/log", params={"tid": tid, "q": body[:20]}).json()["total"] == 0   # bodies are not searchable from here
    art = boss.get(oc.href(tid, "deliverable", did)).json()
    assert art["title"] == "Offer draft" and not any(k in art for k in oc._NEVER)
