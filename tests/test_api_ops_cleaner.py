"""P14 cleaner role over HTTP (added 2026-11-08: the functions existed with no caller). Owner assigns neglected leads to a named cleaner by a
recorded transfer; the reactivation sweep drafts into the approval queue only; coaches read progress; students get 403. DEMO data, offline."""
import time
import pytest
from tests.test_api_ops import w, PW, P, _bad_shapes, _assert_gated   # noqa: F401  (module fixture: two DEMO tenants, roles)


def _old_lead(w, tid, name, days=40):
    from operator_ai import tenancy, db
    with tenancy.use(tid):
        return db.x("INSERT INTO leads(name,email,source,message,answers,status,created,demo) VALUES(?,?,?,?,?,'new',?,1)",
                    (name, f"{name.lower().replace(' ', '.')}@example.com", "DEMO", "", "{}", time.time() - days * 86400))


def test_assign_sweep_progress_and_roles(w):
    a = w["a"]; lid = _old_lead(w, w["ta"], "Demo Neglected"); fresh = _old_lead(w, w["ta"], "Demo Fresh", days=2)
    r = a.post(P + "/cleaner/assign", json={"cleaner": "cleaner-demo", "reason": "DEMO: no owner activity"}); assert r.status_code == 200, r.text
    out = r.json(); assert lid in out["assigned"] and fresh not in out["assigned"] and out["skipped"].get("fresh", 0) >= 1
    assert any(t["lead_id"] == lid and t["to_cleaner"] == "cleaner-demo" for t in out["transfers"])
    tr = a.get(P + "/cleaner-transfers", params={"cleaner": "cleaner-demo"}).json()["items"]; assert any(t["lead_id"] == lid for t in tr)
    r = a.post(P + "/cleaner/cleaner-demo/sweep"); assert r.status_code == 200, r.text
    sw = r.json(); assert sw["checked"] >= 1 and sw["drafted"] + len(sw["held"]) == sw["checked"]
    for qid in sw["queue_ids"]: _assert_gated(w, qid)          # drafts wait for a person; nothing is sent
    pr = w["coach"].get(P + "/cleaner/cleaner-demo"); assert pr.status_code == 200 and pr.json()["assigned"] >= 1 and pr.json()["booked"] == 0
    r = w["coach"].post(P + f"/cleaner/leads/{lid}/outcome", json={"outcome": "replied"}); assert r.status_code == 200
    assert a.get(P + "/cleaner/cleaner-demo").json()["re_engaged"] == 1
    assert w["coach"].post(P + f"/cleaner/leads/{lid}/outcome", json={"outcome": "ghosted"}).status_code == 400
    # roles and tenancy
    assert w["coach"].post(P + "/cleaner/assign", json={"cleaner": "x"}).status_code == 403
    assert w["stu1"].get(P + "/cleaner/cleaner-demo").status_code == 403
    assert w["b"].get(P + "/cleaner/cleaner-demo").json()["assigned"] == 0   # the other tenant sees none of these leads
    assert a.post(P + "/cleaner/assign", json={"cleaner": ""}).status_code == 400
    assert a.post(P + "/cleaner/assign", json={"cleaner": "c", "older_than_days": 0}).status_code == 400
    _bad_shapes(a, "POST", P + "/cleaner/assign")
