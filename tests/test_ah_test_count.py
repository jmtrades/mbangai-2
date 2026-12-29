"""B10: the Members list tagged 41 rows as test while another page's switch said 33. One rule, one unit (a workspace), the same count on every owner page."""
import uuid

import pytest

from operator_ai import buyer, owner_analytics as oa, owner_command as oc, tenancy, workspace_kind as WK
from tests.test_owner_analytics import app, boss, member  # noqa: F401


def counts(boss):
    oc.refresh(budget=None, force=True); oc._MEMO["ver"] = -1; oc._BG["last"] = 0; buyer.invalidate_overview()
    ov = boss.get("/api/buyers/overview", params={"fresh": 1, "include_test": 1}).json(); cc = boss.get("/api/owner/command").json()
    ins = boss.get("/api/owner/insights").json(); ws = boss.get("/api/owner/workspaces").json()["workspaces"]
    return {"members": {r["id"] for r in ov["members"] if r["test"]}, "command": {r["id"] for r in cc["members"] if r["test"]},
            "workspaces": {w["id"] for w in ws if w["test"]}}, ov["test_total"], ins["test_total"]


def test_every_owner_page_counts_the_same_test_workspaces(app, boss):  # noqa: F811
    k = uuid.uuid4().hex[:5]
    _, real = member(app); _, by_name = member(app, business=f"QA LIVETEST {k}"); _, by_person = member(app, username=f"e2e-tester-{k}")
    _, asleep = member(app, business=f"Test shop {k}")
    tenancy.reg_exec("UPDATE tenants SET status='suspended' WHERE id=?", (asleep,), write=True)
    sets, n_members, n_insights = counts(boss)
    assert sets["members"] == sets["command"] == sets["workspaces"], sets
    assert {by_name, by_person, asleep} <= sets["members"] and real not in sets["members"]
    assert n_members == n_insights == len(sets["members"])


def test_the_owner_mark_wins_over_a_testy_name(app, boss):  # noqa: F811
    _, tid = member(app, username=f"tester-{uuid.uuid4().hex[:5]}"); t = tenancy.get(tid)
    assert WK.is_test(t)
    tenancy.set_test(tid, False); assert not WK.is_test(tenancy.get(tid)) and oa.test_reason(tenancy.get(tid), [{"username": "tester-1"}]) == ""
    tenancy.set_test(tid, True); assert WK.is_test(tenancy.get(tid))


@pytest.mark.parametrize("people,email", [([{"display": "Contestant Sam", "username": "sam@dadfit.co.uk"}], ""), ([{"display": "Latest Coaching", "username": "jo"}], "jo@testimonials.co")])
def test_a_real_member_is_not_a_test(people, email): assert WK.reason({"id": "dad-fit", "name": "Dad Fit"}, people, email) == ""


def test_support_and_billing_keep_the_narrow_rule(app):  # noqa: F811
    _, tid = member(app, username=f"tester-{uuid.uuid4().hex[:5]}")
    assert not tenancy.is_test(tenancy.get(tid))   # a paying member with a testy email still reaches the support queue
