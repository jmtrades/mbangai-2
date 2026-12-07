"""Sweep t985u, Part B (agentic jobs). All local: temp data dir, practice ad account behind a mock transport, no network.

B3 Autopilot: a stopped job stays stopped (pause then resume used to start it again).
B4 Goal runs: a step that was working when the run was stopped stays stopped, and what it made is kept.
B5 Meta launch: any failure part-way cleans up, and "nothing is left running" is only said when that was confirmed.
B9 Undo: an action with no automatic undo is refused in plain words, never marked rolled back; undo never deletes a contact that already existed."""
import json, time

import httpx
import pytest

from operator_ai import db, actions


# ---------------------------------------------------------------- B3 Autopilot
def test_a_stopped_autopilot_job_cannot_be_paused_or_resumed_back_to_life():
    from tests.test_v2 import client
    from tests.test_operator_brain import ADS
    from operator_ai import operator_brain as B
    c = client("owner"); B.init(); now = time.time()
    jid = B.start("owner", "ads", "Booked calls", goal={"target_cpr": 50}, caps={"daily_budget_cap": 100}, source=ADS, now=now)
    assert c.post(f"/api/operator/jobs/{jid}/pause").json()["status"] == "paused"          # a live job pauses and resumes as before
    assert c.post(f"/api/operator/jobs/{jid}/resume").json()["status"] != "paused"
    assert c.post(f"/api/operator/jobs/{jid}/stop").json()["status"] == "stopped"
    r = c.post(f"/api/operator/jobs/{jid}/pause")
    assert r.status_code == 409 and "stopped" in r.json()["detail"] and B.job(jid)["status"] == "stopped"
    assert B.pause(jid, "owner") is False and B.resume(jid, "owner") is False and B.job(jid)["status"] == "stopped"
    assert c.post(f"/api/operator/jobs/{jid}/resume").status_code == 409 and B.job(jid)["status"] == "stopped"
    before = db.q("SELECT COUNT(*) n FROM brain_decisions WHERE job_id=?", (jid,), one=True)["n"]
    B.tick_due(now + 5 * B.DAY)                                                               # and the ticker never picks it up again
    assert db.q("SELECT COUNT(*) n FROM brain_decisions WHERE job_id=?", (jid,), one=True)["n"] == before


# ---------------------------------------------------------------- B4 Goal runs
def test_a_step_working_when_the_run_is_stopped_stays_stopped_and_keeps_its_result(monkeypatch):
    from operator_ai import goals, tenancy
    from tests.exec_fakes import tenant, OWNER
    box = {}
    def stop_during_research(q, n=5):
        if not box.get("stopped"):                                                           # the member taps Stop while a step is working
            box["was"] = [s["tool"] for s in db.q("SELECT tool FROM goal_steps WHERE status='running'")]
            box["stopped"] = goals.stop_runs(OWNER["username"])
        return [{"title": "R", "url": "https://ex.org/1", "snippet": "s"}]
    monkeypatch.setattr(goals, "_search", stop_during_research)
    monkeypatch.setattr(goals, "cap", lambda: 1)
    with tenancy.use(tenant()):
        r = goals.start(OWNER, "Get me 3 booked calls from fitness coaches"); rid = r["id"]
        goals.drive(rid)
        assert box.get("stopped") == [rid]
        steps = {s["tool"]: s for s in db.q("SELECT tool, status, output FROM goal_steps WHERE run_id=?", (rid,))}
        assert len(box["was"]) == 1, box
        mid = steps[box["was"][0]]
        assert mid["status"] == "skipped", mid                                                # was: flipped back to done
        assert mid["output"]                                                                  # what it had already made is kept
        assert all(s["status"] in ("done", "skipped") for s in steps.values()) and steps["report"]["status"] == "skipped"
        assert db.q("SELECT status FROM goal_runs WHERE id=?", (rid,), one=True)["status"] == "stopped"


# ---------------------------------------------------------------- B5 Meta launch
from tests.test_meta_run_ads import env, tenant as ads_tenant, launch, OWNER as ADS_OWNER   # noqa: E402,F401  (env is a fixture)


def _statuses(fake):
    """Last status written to each object id by a POST to that id."""
    out = {}
    for r in fake.requests:
        if r["method"] == "POST" and r["args"].get("status") and r["path"].rsplit("/", 1)[-1].replace("_", "").isalnum() and not r["path"].endswith(("campaigns", "adsets", "ads", "adcreatives", "adimages", "advideos")):
            out[r["path"].rsplit("/", 1)[-1]] = r["args"]["status"]
    return out


def test_a_dropped_connection_while_switching_on_removes_everything_created(env, monkeypatch):
    from operator_ai import meta_ads, meta_graph, tenancy
    real_update = meta_graph.Graph.update; n = {"active": 0}
    def flaky(self, obj_id, op, **data):
        if data.get("status") == "ACTIVE":
            n["active"] += 1
            if n["active"] == 2: raise httpx.ReadError("connection reset")                   # not one of the errors the client wraps
        return real_update(self, obj_id, op, **data)
    monkeypatch.setattr(meta_graph.Graph, "update", flaky)
    with tenancy.use(ads_tenant()):
        _, a = launch(env)
        meta_ads.decide(a["id"], "approved", ADS_OWNER)
        row = db.q("SELECT status, error FROM meta_actions WHERE id=?", (a["id"],), one=True)
        assert row["status"] == "failed"
        err = json.loads(row["error"])
        assert "connection to Meta dropped" in err["message"] and "nothing is left running" in err["fix"]
        st = _statuses(env["fake"])
        assert st and "ACTIVE" not in st.values() and set(st.values()) == {"DELETED"}, st      # the one ad switched on before the error is gone too
        assert meta_ads.campaigns() == []


def test_when_the_clean_up_cannot_be_confirmed_the_member_is_told_to_check(env, monkeypatch):
    from operator_ai import meta_ads, meta_graph, tenancy
    real_update = meta_graph.Graph.update; n = {"active": 0}
    def down(self, obj_id, op, **data):
        if data.get("status") == "ACTIVE":
            n["active"] += 1
            if n["active"] == 2: raise httpx.ReadError("connection reset")
        if data.get("status") in ("DELETED", "PAUSED") and n["active"] >= 2: raise httpx.ReadError("still down")
        return real_update(self, obj_id, op, **data)
    monkeypatch.setattr(meta_graph.Graph, "update", down)
    with tenancy.use(ads_tenant()):
        _, a = launch(env)
        meta_ads.decide(a["id"], "approved", ADS_OWNER)
        err = json.loads(db.q("SELECT error FROM meta_actions WHERE id=?", (a["id"],), one=True)["error"])
        assert err["kind"] == "rollback_incomplete" and "Ads Manager" in err["fix"]
        assert "nothing is left running" not in (err["message"] + err["fix"]).lower()
        assert db.q("SELECT 1 FROM audit WHERE action='meta_rollback_incomplete'", one=True)


# ---------------------------------------------------------------- B9 Undo
def test_undo_refuses_what_it_cannot_take_back_and_never_says_rolled_back():
    from operator_ai.adapters.crm import MockCRM
    c = actions.propose("crm", "upsert_contact", {"name": "Pat (DEMO)", "email": "pat@example.invalid"}, "test", account="crm")
    cid = c["result"]["id"]
    for op, params in (("add_note", {"body": "Called, no answer"}), ("create_task", {"title": "Call back", "assignee": "owner", "due": "2026-12-09"})):
        a = actions.propose("crm", op, params, "test", target=cid, account="crm")
        assert a["status"] == "executed"
        with pytest.raises(actions.CannotUndo) as e: actions.rollback(a["id"])
        assert "still on the contact" in str(e.value)
        assert actions.get(a["id"])["status"] == "executed"                                   # was: marked rolled_back with the note/task still there
        assert MockCRM().get(cid) is not None                                                 # was: create_task's undo deleted "contact None"
    assert not db.q("SELECT 1 FROM audit WHERE action='crm_action_rolled_back'", one=True)


def test_undo_of_an_update_restores_the_contact_instead_of_deleting_it():
    from operator_ai.adapters.crm import MockCRM
    first = actions.propose("crm", "upsert_contact", {"name": "Lee (DEMO)", "email": "lee@example.invalid", "stage": "new"}, "test", account="crm")
    cid = first["result"]["id"]
    second = actions.propose("crm", "upsert_contact", {"name": "Lee Renamed (DEMO)", "email": "lee@example.invalid", "stage": "booked"}, "test", account="crm")
    assert second["result"]["id"] == cid and MockCRM().get(cid)["name"] == "Lee Renamed (DEMO)"
    actions.rollback(second["id"])
    got = MockCRM().get(cid)
    assert got is not None and got["name"] == "Lee (DEMO)" and got["stage"] == "new"         # was: the existing contact was deleted
    actions.rollback(first["id"]); assert MockCRM().get(cid) is None                          # undoing the creation still removes what it created


def test_undo_route_answers_in_plain_words():
    from tests.test_v2 import client
    c = client("owner")
    con = actions.propose("crm", "upsert_contact", {"name": "Kim (DEMO)", "email": "kim@example.invalid"}, "test", account="crm")
    a = actions.propose("crm", "add_note", {"body": "hello"}, "test", target=con["result"]["id"], account="crm")
    r = c.post(f"/api/actions/{a['id']}/rollback")
    assert r.status_code == 409 and "can't take a note back automatically" in r.json()["detail"]
