"""Package 30: durable per-client fulfilment task state. done needs the output artifact AND a readback; a failed render, an errored
hook or an integration call without readback stays blocked; per-client constraints and SOP sequence drive the order; defaults are
labelled assumptions; the legacy on-paper pack is a plan/draft; tenant isolation. Offline, CONTROLLED (no provider, no send)."""
import pytest
from operator_ai import tenancy, db, fulfilment_state as FS
from tests.exec_fakes import tenant, OWNER, COACH

STUDENT = {"role": "student", "username": "member-1"}
TASKS = [
    {"key": "offer", "title": "Offer map", "requires": ["document"], "resource": "strategist", "sop_step": 1, "owner": "ana"},
    {"key": "page", "title": "Booking page", "requires": ["render"], "resource": "builder", "sop_step": 2, "depends": ["offer"], "owner": "ben"},
    {"key": "creative", "title": "Ad creative", "requires": ["render"], "resource": "designer", "sop_step": 2, "depends": ["offer"], "owner": "cy"},
    {"key": "ads", "title": "Ad set live", "requires": ["integration"], "resource": "media_buyer", "sop_step": 3, "depends": ["page", "creative"], "owner": "dee"},
]

@pytest.fixture
def ws():
    t = tenant()
    with tenancy.use(t): yield t

def _plan(client="Acme (DEMO)", **kw):
    rows = FS.plan_client(client, OWNER, tasks=TASKS, **kw)
    return {t["key"]: t for t in rows}

def test_done_requires_artifact_and_readback(ws):
    T = _plan(); page = T["page"]["id"]
    assert all(t["state"] == "planned" and not t["is_result"] for t in T.values())
    t = FS.start(page, COACH); assert t["state"] == "in_progress" and t["owner"] == "ben"
    t = FS.complete(page, COACH)                                            # nothing produced yet
    assert t["state"] == "blocked" and "render artifact missing" in t["blocked_reason"] and "no readback" in t["blocked_reason"]
    t = FS.record_artifact(page, "render", "site:acme/booking", COACH, ok=True)
    t = FS.complete(page, COACH)                                            # artifact alone is not done
    assert t["state"] == "blocked" and t["blocked_reason"] == "no readback / verification record"
    t = FS.record_readback(page, "fetch:/p/acme/booking", True, COACH, "200, title matched")
    t = FS.complete(page, COACH)
    assert t["state"] == "done" and t["done"] and t["is_result"] and t["blocked_reason"] is None
    assert [h["event"] for h in t["history"]][-1] == "done"
    with pytest.raises(FS.TransitionError): FS.block(page, "late", COACH)   # done is final

def test_failed_render_hook_error_and_unverified_integration_stay_blocked(ws):
    T = _plan()
    t = FS.record_artifact(T["creative"]["id"], "render", "job:77", COACH, ok=False, detail="renderer exited 1")
    assert t["state"] == "blocked" and t["blocked_reason"] == "render failed: renderer exited 1"
    t = FS.record_readback(T["creative"]["id"], "viewer", True, COACH)       # a readback of a failed render does not unblock it
    t = FS.complete(T["creative"]["id"], COACH)
    assert t["state"] == "blocked" and "render failed: renderer exited 1" in t["blocked_reason"]
    t = FS.record_artifact(T["offer"]["id"], "document", "doc:1", COACH); t = FS.record_readback(T["offer"]["id"], "doc-open", True, COACH)
    t = FS.record_hook(T["offer"]["id"], "notify_client", False, COACH, "webhook 500")
    assert t["state"] == "blocked" and "hook notify_client errored" in t["blocked_reason"]
    assert FS.complete(T["offer"]["id"], COACH)["state"] == "blocked"
    t = FS.record_integration_call(T["ads"]["id"], "meta", "req_abc", COACH)   # the call went out; nothing read back
    assert t["state"] == "blocked" and "no readback: not verified" in t["blocked_reason"] and t["readback"] is None
    assert FS.complete(T["ads"]["id"], COACH)["state"] == "blocked"
    t = FS.record_integration_call(T["ads"]["id"], "meta", "req_abc", COACH, readback={"id": "adset_1", "status": "PAUSED"})
    assert t["state"] == "in_progress" and t["readback"]["ok"]
    assert FS.complete(T["ads"]["id"], COACH)["state"] == "done"
    t = FS.record_quality(T["page"]["id"], "copy_review", False, COACH, "price missing")
    assert t["state"] == "blocked" and "quality check 'copy_review' failed" in t["blocked_reason"]

def test_two_clients_with_different_constraints_get_different_orders(ws):
    _plan("A Ltd", constraints={"resources": {"builder": 1}, "unavailable": ["designer"]}, sop=["offer", "page", "ads", "creative"])
    _plan("B Ltd", constraints={}, sop=["offer", "creative", "page", "ads"])
    a = FS.execution_order("A Ltd", OWNER); b = FS.execution_order("B Ltd", OWNER)
    ka = [o["key"] for o in a["order"]]; kb = [o["key"] for o in b["order"]]
    assert ka == ["offer", "page", "creative", "ads"] and kb == ["offer", "creative", "page", "ads"] and ka != kb
    assert a["order"][2]["note"].startswith("waiting: resource 'designer'") and all("note" not in o for o in b["order"])
    assert ka.index("page") < ka.index("ads") and ka.index("creative") < ka.index("ads") and kb.index("creative") < kb.index("ads")   # ads waits for page AND creative in both
    c = FS.set_constraints("B Ltd", OWNER, constraints={"resources": {"designer": 0}})                          # no designer slots: creative waits behind the rest
    assert c["source"] == "member"
    b2 = FS.execution_order("B Ltd", OWNER); kb2 = [o["key"] for o in b2["order"]]
    assert kb2 == ["offer", "page", "creative", "ads"] and kb2 != kb and b2["order"][2]["note"].startswith("waiting: resource 'designer'")

def test_defaults_are_labelled_assumptions_not_results(ws):
    rows = FS.plan_client("New Co", OWNER)                    # no member plan: the default plan
    assert rows and all(t["source"] == "default" and t["label"] == FS.DEFAULT_LABEL and t["state"] == "planned" and not t["is_result"] for t in rows)
    s = FS.summary("New Co", OWNER)
    assert s["by_state"]["done"] == 0 and s["results"] == [] and set(s["assumptions"]) == {t["key"] for t in rows} and s["label"].startswith("no client results yet")
    assert FS.client_config("New Co")["source"] == "none"
    for t in FS.default_plan("x"): assert t["label"] == FS.DEFAULT_LABEL and t["owner"] is None
    lab = FS.label_as_plan({"launch_plan": ["w1"]})
    assert lab["status"] == "plan_draft" and lab["executed"] is False and lab["label"] == FS.DRAFT_LABEL and lab["launch_plan"] == ["w1"]

def test_roles_and_tenant_isolation():
    ta, tb = tenant(), tenant()
    with tenancy.use(ta):
        T = _plan("Shared Name"); tid = T["offer"]["id"]
        with pytest.raises(FS.Forbidden): FS.plan_client("Z", STUDENT, tasks=TASKS)
        with pytest.raises(FS.Forbidden): FS.start(tid, STUDENT)
        assert FS.get(tid, STUDENT)["key"] == "offer"                     # a member may read, never write
        assert len(FS.tasks_for("Shared Name", OWNER)) == 4
    with tenancy.use(tb):
        with pytest.raises(FS.NotFound): FS.get(tid, OWNER)
        with pytest.raises(FS.NotFound): FS.start(tid, OWNER)
        assert FS.tasks_for("Shared Name", OWNER) == [] and FS.execution_order("Shared Name", OWNER)["order"] == []
    with tenancy.use(ta):
        assert FS.get(tid, OWNER)["state"] == "planned"

def test_legacy_fulfilment_run_is_a_plan_draft_and_records_planned_tasks_only(ws):
    from operator_ai.agents import fulfilment
    f = fulfilment.run({"name": "Paper Co (DEMO)", "demo": 1, "model": {"monthly_goal": 30000, "offer_value": 3000, "close_rate": .2, "show_rate": .6, "book_rate": .1, "cost_per_lead": 10}})
    assert f["model"]["expected"]["sales"] == 10                                         # existing behaviour kept
    assert f["status"] == "plan_draft" and f["executed"] is False and f["label"] == FS.DRAFT_LABEL
    assert f["pack"]["status"] == "plan_draft" and f["pack"]["executed"] is False
    assert f["pack"]["client_report"].lower().startswith("plan/draft")
    assert f["bottleneck"]["metrics_source"].startswith("DEFAULT metrics (assumption") and f["bottleneck"]["note"].startswith("DEFAULT metrics (assumption")
    assert f["tasks"]["recorded"] >= 1 and f["tasks"]["states"] == ["planned"]
    rows = FS.tasks_for("Paper Co (DEMO)", OWNER)
    assert rows and all(t["state"] == "planned" and t["source"] == "default" for t in rows)
    g = fulfilment.run({"name": "Paper Co (DEMO)", "demo": 1, "metrics": {"show_rate": .5}, "model": {"monthly_goal": 30000, "offer_value": 3000}})
    assert g["tasks"]["recorded"] == 0 and g["bottleneck"]["metrics_source"] == "client-supplied metrics"   # no duplicate plan; supplied metrics named as such
    assert len(FS.tasks_for("Paper Co (DEMO)", OWNER)) == len(rows)
    q = db.q("SELECT body FROM queue WHERE kind='client report' AND recipient='Paper Co (DEMO)' ORDER BY id DESC LIMIT 1", one=True)
    assert q and q["body"].lower().startswith("plan/draft")
