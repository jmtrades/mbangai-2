"""Owner command centre (owner_command.py): owner-only, never reachable from a member workspace, counts match the dbs,
log drill-in works, demo workspaces are badged. Plus the hard rule: outgoing/spend actions can't get standing (automatic) permission."""
import time
import pytest
from fastapi.testclient import TestClient
from operator_ai import tenancy, db, auth, exec_hub as hub, owner_command as oc
from tests.exec_fakes import net, OWNER  # noqa: F401
from tests.test_api_exec import app, P, PW  # noqa: F401
import uuid

def owner(app):
    from operator_ai import buyer; buyer._RL.clear(); k = uuid.uuid4().hex[:6]
    c = TestClient(app); c.__enter__()
    r = c.post("/api/signup", json={"invite": buyer.new_invite("test", 7, "test"), "business": f"CC Co {k}", "display": "Boss", "username": f"cc-boss-{k}", "password": PW, "accept_terms": True})
    assert r.status_code == 200, r.text
    return c, r.json()["tenant"]["id"]

@pytest.fixture(scope="module")
def boss(app):
    with db.use(db.DB):
        try: auth.create_user("owner-cc", "owner", "Owner", pw="owner-cc-password-1", demo=False)
        except Exception: pass
    c = TestClient(app); c.__enter__()
    assert c.post("/api/auth/login", json={"username": "owner-cc", "password": "owner-cc-password-1"}).status_code == 200
    return c

ROUTES = ["/api/owner/command", "/api/owner/command/log", "/api/owner/command/export.csv", "/api/owner/command/log/x/1"]

def test_member_never_sees_command_centre(app):
    c, tid = owner(app)                      # a member workspace (role "owner" inside its own workspace)
    for r in ROUTES:
        assert c.get(r).status_code in (401, 403, 404), r
    assert c.get("/api/owner/command").status_code == 403 or c.get("/api/owner/command").status_code == 401

def test_owner_sees_live_counts_and_drill_in(app, boss):
    c, tid = owner(app)
    with tenancy.use(tid):
        th = db.x("INSERT INTO threads(username,title,created,updated) VALUES(?,?,?,?)", ("member-x", "QA", time.time(), time.time()))
        db.x("INSERT INTO messages(thread_id,role,text,meta,created) VALUES(?,?,?,?,?)", (th, "user", "build me a funnel for dads", "{}", time.time() - 3))
        mid = db.x("INSERT INTO messages(thread_id,role,text,meta,created) VALUES(?,?,?,?,?)",
                   (th, "assistant", "Here is your funnel", '{"status": "done", "ms": 1234, "events": [{"t": "step", "tool": "build", "label": "Building"}]}', time.time()))
        n_user = db.q("SELECT COUNT(*) n FROM messages WHERE role='user'", one=True)["n"]
    r = boss.get("/api/owner/command"); assert r.status_code == 200
    d = r.json()
    m = next(x for x in d["members"] if x["id"] == tid)
    assert m["chats"] == n_user
    assert d["totals"]["chats"] == sum((x.get("chats") or 0) for x in d["members"] if not x.get("inactive"))
    assert any(e["msg_id"] == mid and e["tid"] == tid and e["area"] == "build" and e["ms"] == 1234 for e in d["log"])
    for k in ("feed", "pipeline", "followups", "fulfilment", "reporting", "totals"): assert k in d
    lg = boss.get("/api/owner/command/log", params={"tid": tid, "q": "dads"}).json()
    assert lg["total"] >= 1 and lg["rows"][0]["msg_id"] == mid
    it = boss.get(f"/api/owner/command/log/{tid}/{mid}").json()
    assert it["request"] == "build me a funnel for dads" and it["response"] == "Here is your funnel"
    assert boss.get("/api/owner/command/export.csv").text.startswith("workspace_id,")

def test_demo_badge_rules():
    assert oc.is_demo({"id": "sample-studio", "name": "Northstar Coaching (sample)"})
    assert oc.is_demo({"id": "demo-launch-qa-1", "name": "x"})
    assert not oc.is_demo({"id": "dad-fit-ltd", "name": "Dad Fit Ltd"})

def test_outgoing_actions_locked_to_approval(app, net):
    c, tid = owner(app)
    hub.load_areas()
    with tenancy.use(tid):
        for aid in hub.AREAS:
            with pytest.raises(PermissionError): hub.set_standing(aid, True, OWNER, daily_cap=50)
            st = hub.standing(aid); assert st["on"] is False and st["locked"] is True
