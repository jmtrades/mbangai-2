"""CLAUDE_MASTER_ALL_e2faa77a Step 1 NEW-09: an Autopilot job started from a goal can run. (1) An ads job resolves the member's
connected Meta ad account (the same connection store Meta uses) when it is created and at every check, leaves `blocked`, records a read
and charges 0. (2) Every `connect` target the brain can emit is one /api/oauth/<id>/start accepts (3xx), never a 404. (3) A domain whose
reader isn't built says so plainly, offers no Connect and never promises to start by itself. Recorded Meta fixture, no network."""
import re
from pathlib import Path

import pytest

from operator_ai import credits, db, operator_brain as B
from tests.test_AP20_daily_maths import ACT, FIX, START, FakeGraph

ROOT = Path(__file__).resolve().parents[1]
GOAL = "book 2 calls this month from Meta ads with a $3/day cap"


@pytest.fixture
def meta_connected(monkeypatch):
    from tests.test_v2 import client
    client("owner"); B.init()
    g = FakeGraph(FIX)
    from operator_ai import meta_ads
    from operator_ai.adapters import ads as AD
    monkeypatch.setattr(meta_ads, "_conn", lambda: {"access_token": "TEST_TOKEN_NOT_REAL", "ad_account_id": ACT})

    def _adapter(account_id=None):
        assert account_id == ACT
        a = object.__new__(AD.MetaGraphAdapter); a.account_id = ACT; a.c = g; return a
    monkeypatch.setattr(AD, "get_adapter", _adapter)
    return g


def _ads_job(jids):
    return next(B.job(j) for j in jids if B.job(j)["domain"] == "ads")


def test_new09_ads_job_runs_with_meta_connected(meta_connected):
    bal = credits.balance()
    j = _ads_job(B.start_from_goal("owner", GOAL, now=START))
    assert j["status"] != "blocked", j["blocked"]
    assert (j["source"] or {}).get("kind") == "ads_account" and j["source"]["account"] == ACT
    assert any(path.endswith("/insights") for path, _ in meta_connected.calls)          # it read the numbers
    assert credits.balance() == bal                                                      # 0 credits


def test_new09_ads_job_without_meta_points_at_a_startable_connect(monkeypatch):
    from tests.test_v2 import client
    client("owner"); B.init()
    from operator_ai import meta_ads
    monkeypatch.setattr(meta_ads, "_conn", lambda: {})
    j = _ads_job(B.start_from_goal("owner", "run Meta ads for 2 calls a week", now=START))
    assert j["status"] == "blocked" and j["blocked"]["connect"] == "meta"


def test_new09_connect_target_is_startable(monkeypatch):
    from tests.test_v2 import client
    monkeypatch.setenv("OPERATOR_META_APP_ID", "123456789012345")
    monkeypatch.setenv("OPERATOR_META_APP_SECRET", "test-secret-not-real")
    c = client("owner")
    src = (ROOT / "operator_ai" / "operator_brain.py").read_text(encoding="utf-8")
    targets = {v for v in B.CONNECT.values() if v} | set(re.findall(r'raise Blocked\([^\n]*?,\s*"([a-z_]+)"', src))
    assert targets, "the brain emits at least one connect target"
    for t in targets:
        r = c.get(f"/api/oauth/{t}/start", follow_redirects=False)
        assert 300 <= r.status_code < 400, (t, r.status_code, r.text[:200])


@pytest.mark.parametrize("dom", ["funnel", "outreach", "organic"])
def test_new09_not_built_says_so(dom, monkeypatch):
    from tests.test_v2 import client
    client("owner"); B.init()
    jid = B.start("owner", dom, dom.title(), source={"from": "chat"}, now=START)
    B.check(jid, START + 60)
    j = B.job(jid)
    assert "isn't built" in j["blocked"]["reason"] and not j["blocked"].get("connect") and j["blocked"].get("not_built") is True
    tl = " ".join(d["entry"] for d in B.decisions(jid))
    assert "as soon as it's connected" not in tl and "start by myself" not in tl
    ui = (ROOT / "web" / "src" / "views" / "Autopilot.tsx").read_text(encoding="utf-8")
    assert "not_built" in ui
