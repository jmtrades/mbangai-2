"""Integrator hooks between the wiring streams (app.py / agent.py): member workspaces reach /api/ops and /api/browser,
browser input never accepts an Idempotency-Key (its body could hold a password and would be hashed into the database),
the member-workspace error log stays denied, chat routes explicit ops asks to the ops tools, and the ops worker is wired
into the leader's background start. Offline: temp data dir from conftest, DEMO fixtures."""
import pytest
from fastapi.testclient import TestClient

PW = "Integration-Hooks-Pass-1!"

@pytest.fixture(scope="module")
def m():
    from pathlib import Path
    from operator_ai import db, buyer
    prev = db.DEMO_DB
    db.DEMO_DB = Path(db.DB).with_name("demo_integration_hooks.db")
    from operator_ai.app import app
    boot = TestClient(app); boot.__enter__()
    buyer._RL.clear()
    c = TestClient(app, raise_server_exceptions=False); c.__enter__()
    r = c.post("/api/signup", json={"invite": buyer.new_invite("hooks", 7, "test"), "business": "Hooks DEMO", "display": "Boss",
                                    "username": "hooks-boss", "password": PW, "accept_terms": True})
    assert r.status_code == 200, r.text
    yield {"c": c, "tenant": r.json()["tenant"]["id"]}
    db.DEMO_DB = prev

def test_member_workspace_reaches_ops_and_browser_routes(m):
    c = m["c"]
    r = c.get("/api/browser/capabilities")
    assert r.status_code == 200, r.text
    r = c.get("/api/ops/practice-plan")
    assert r.status_code != 403, r.text           # allowlisted for member workspaces (route-level checks still apply)

def test_member_workspace_cannot_read_the_ops_error_log(m):
    r = m["c"].get("/api/ops/errors")
    assert r.status_code in (403, 404), r.text

def test_browser_input_refuses_an_idempotency_key_and_stores_nothing(m):
    from operator_ai import db, tenancy
    secret = "hunter2-NeverStoreMe-77"
    r = m["c"].post("/api/browser/sessions/abc123/input", json={"kind": "type", "text": secret},
                    headers={"Idempotency-Key": "browser-input-key-1"})
    assert r.status_code == 400 and r.json().get("code") == "idempotency_not_allowed", r.text
    import hashlib
    h = hashlib.sha256(('{"kind": "type", "text": "%s"}' % secret).encode()).hexdigest()
    with tenancy.use(m["tenant"]):
        for t in [x["name"] for x in db.q("SELECT name FROM sqlite_master WHERE type='table'")]:
            for row in db.q(f"SELECT * FROM {t}"):
                blob = " ".join(str(v) for v in row.values())
                assert secret not in blob and h not in blob, t

def test_chat_routes_an_explicit_ops_ask_to_the_ops_tool():
    from operator_ai import agent
    agent._register_plus()
    assert "ops_practice_plan" in agent.TOOLS
    owner = {"username": "demo-owner", "role": "owner"}
    got = agent.plan("show my practice plan", None, owner)
    plan = got[0] if isinstance(got, tuple) else got
    calls = plan.get("calls") or []
    assert any(c.get("tool") == "ops_practice_plan" for c in calls), got
    assert "ops_practice_plan" in agent.tool_doc(True)

def test_ops_worker_is_started_by_the_leader_background():
    from pathlib import Path
    src = (Path(__file__).resolve().parents[1] / "operator_ai" / "app.py").read_text(encoding="utf-8")
    bg = src[src.index("def _background():"):src.index("_leader.when_leader(_background)")]
    assert "_start_ops_worker()" in bg
    from operator_ai import app as A, ops_worker
    assert callable(A._start_ops_worker) and callable(ops_worker.tick)

def test_channel_reply_queued_before_a_reconnect_is_not_sent_live(monkeypatch):
    """An approved Telegram reply carries the connection stamp from queue time; after a reconnect (generation bump) the live
    send must refuse before any network call, never re-bind to the new connection."""
    from operator_ai import channels, channels_ext, connections, exec_hub
    calls = []
    import operator_ai.live.net as net
    monkeypatch.setattr(net, "request", lambda *a, **k: calls.append((a, k)))
    monkeypatch.setattr(channels_ext, "live_state", lambda ch: {"live": True})
    stamp = exec_hub.conn_stamp("telegram")
    row = {"id": 1, "agent": "telegram", "body": "Thanks, see you Tuesday.", "meta": {"chat_id": "42", "conn_stamp": stamp}}
    v = connections._load(); g = v.setdefault(connections.GEN_KEY, {}); g["telegram"] = int(g.get("telegram") or 0) + 1; connections._save(v)
    with pytest.raises(ValueError) as e:
        channels_ext.deliver(row)
    assert "not sent" in str(e.value) and "changed after it was approved" in str(e.value)
    assert calls == []

def test_channel_queue_meta_records_the_connection_stamp():
    from operator_ai import channels
    from operator_ai import exec_hub
    st = channels._conn_stamp("sms")
    assert st is not None and set(st) == {"gen", "account"} and isinstance(st["gen"], int), st
    assert st == exec_hub.conn_stamp("twilio")   # the channel's stamp is the stamp of its connection id
    assert channels.CONN_ID["sms"] == "twilio"

def test_drill_routes_use_the_members_own_deck():
    import inspect
    from operator_ai import api_v3
    src = inspect.getsource(api_v3.b_drills) + inspect.getsource(api_v3.b_drill_grade)
    assert "drills_for(u)" in src and "grade_for" in src and "drills_due()" not in src

def test_flow_cards_are_owner_only_in_the_queue():
    from operator_ai import spend_guard
    for k in ("flow-publish", "flow-activate", "flow-crm-proposal"):
        assert spend_guard.owner_only_kind(k) is True
    assert spend_guard.owner_only_kind("coach-note") is False

def test_hosted_publication_records_lifecycle_but_never_claims_public():
    from operator_ai import journey
    m = {}
    lc = journey.record_approved_publication(m, qa_score=88, approval_id=17, by="boss")
    assert lc["state"] == "approved_publication" and lc["indexable"] is False
    assert [h["to"] for h in lc["history"]] == ["draft", "preview", "reviewed_package", "approved_publication"]
    assert lc["history"][-1]["evidence"] == {"approval_id": 17}
    again = journey.record_approved_publication(m, qa_score=90, approval_id=18, by="boss")   # idempotent: no duplicate walk
    assert len(again["history"]) == 4
    assert journey.robots_for(m).lower().startswith("noindex")
    import pytest as _pt
    with _pt.raises(journey.MissingEvidence):
        journey.page_transition(m, "submitted_deployment", {}, by="boss")

def test_connection_generation_moves_only_when_a_stored_value_changes():
    from operator_ai import connections
    connections.save("telegram", {"bot_token": "123:AAA-test-token"}, "test")
    g1 = connections.generation("telegram")
    connections.save("telegram", {"bot_token": "123:AAA-test-token"}, "test")      # identical re-save: same grant
    assert connections.generation("telegram") == g1
    connections.save("telegram", {"bot_token": "456:BBB-other-token"}, "test")     # a different credential: new generation
    assert connections.generation("telegram") == g1 + 1
