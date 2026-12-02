"""CLAUDE_AUTOPILOT_TRAINING_d108d5db AP-08 (section 3.1, Meta Marketing API). On top of AP-20's per-day rows, the reader asks the
object endpoints for the fields the brief lists: the account's disable_reason / spend_cap, each ad set's learning_stage_info and
lifetime_budget, each ad's ad_review_feedback. Learning stage is shown per variant; review feedback is a platform warning in the
platform's own words (the job stops, nothing is changed). A big budget jump is a duplicate at the new budget (POST {adset}/copies,
PAUSED, ads.scale.duplicate_jump), read back from the new object. Fixture: tests/fixtures/connectors/meta/insights_daily_10d.json.
No network, no token."""
import copy
import json

import pytest

from operator_ai import operator_brain as B
from tests.test_AP20_daily_maths import ACT, A, Bset, FIX, START, FakeGraph


class CopyGraph(FakeGraph):
    def post(self, path, **data):
        self.posts.append((path, data))
        if path.endswith("/copies"):
            src = path.split("/")[0]
            o = copy.deepcopy(next(x for x in self.fix["objects"]["adsets"] if x["id"] == src))
            o.update(id="23850000000000777", name=o["name"] + " - copy", effective_status="PAUSED", status="PAUSED")
            self.fix["objects"]["adsets"].append(o)
            return {"copied_adset_id": o["id"], "ad_object_ids": []}
        for o in self.fix["objects"]["adsets"]:
            if o["id"] == path:
                if "daily_budget" in data: o["daily_budget"] = str(data["daily_budget"])
                if "status" in data: o["status"] = o["effective_status"] = data["status"]
        return {"success": True}


@pytest.fixture()
def graph(monkeypatch):
    from tests.test_v2 import client
    client("owner"); B.init()
    fx = copy.deepcopy(FIX)
    fx["objects"]["adsets"][0]["learning_stage_info"] = {"status": "LEARNING"}
    fx["objects"]["adsets"][1]["learning_stage_info"] = {"status": "SUCCESS"}
    fx["objects"]["ads"] = [
        {"id": "23850000000000101", "name": "Ad 1", "adset_id": A, "campaign_id": "23850000000000900", "status": "ACTIVE", "effective_status": "ACTIVE"},
        {"id": "23850000000000102", "name": "Ad 2", "adset_id": Bset, "campaign_id": "23850000000000900", "status": "ACTIVE", "effective_status": "ACTIVE"}]
    g = CopyGraph(fx)
    from operator_ai.adapters import ads as AD

    def _adapter(account_id=None):
        a = object.__new__(AD.MetaGraphAdapter); a.account_id = ACT; a.c = g; return a
    monkeypatch.setattr(AD, "get_adapter", _adapter)
    return g


def _job():
    return B.start("owner", "ads", "Meta ads", goal={"target_cpr": 1000, "currency": "GBP"}, source={"kind": "ads_account", "account": ACT}, now=START)


def _fields(graph, edge):
    return next(p["fields"] for path, p in graph.calls if path.endswith("/" + edge))


def test_AP08_meta_reader_status_budget(graph):
    jid = _job(); data = B.connector(B.job(jid)).read(3)
    assert "learning_stage_info" in _fields(graph, "adsets") and "lifetime_budget" in _fields(graph, "adsets")
    assert "ad_review_feedback" in _fields(graph, "ads")
    by = {v["id"]: v for v in data["variants"]}
    assert by[A]["learning"] == "LEARNING" and by[Bset]["learning"] == "SUCCESS"
    assert by[A]["budget"] == 100.0 and by[A]["status"] == "ACTIVE"
    assert data["warnings"] == []


def test_AP08_account_fields_include_disable_reason_and_spend_cap(graph):
    graph.fix["objects"]["account"].update(spend_cap="50000", disable_reason=0)
    a = graph.ad_account(ACT)
    assert a["spend_cap"] == 500.0 and a["disable_reason"] == 0
    got = []
    orig = FakeGraph.get

    def spy(self, path, **params):
        got.append(params.get("fields", "")); return orig(self, path, **params)
    graph.get = spy.__get__(graph)
    graph.ad_account(ACT)
    assert "disable_reason" in got[-1] and "spend_cap" in got[-1]


def test_AP08_review_feedback_is_a_platform_warning_in_its_own_words(graph):
    graph.fix["objects"]["ads"][1]["ad_review_feedback"] = {"global": {"Personal Attributes": "Ads can't imply personal attributes."}}
    jid = _job()
    data = B.connector(B.job(jid)).read(3)
    assert any("Ad 2" in w and "Ads can't imply personal attributes." in w for w in data["warnings"])
    out = B.check(jid, START + 60)
    assert B.job(jid)["status"] == "needs_member" and any("personal attributes" in json.dumps(d) for d in out)
    assert not graph.posts                                                     # nothing was changed on the account


def test_AP08_duplicate_jump_posts_copies_paused_and_reads_back_the_new_object(graph):
    from operator_ai.adapters import ads as AD
    ad = AD.get_adapter(ACT)
    r = ad.duplicate(A, daily_budget=500)
    copies = [(p, d) for p, d in graph.posts if p.endswith("/copies")]
    assert copies and copies[0][0] == f"{A}/copies"
    assert copies[0][1]["status_option"] == "PAUSED" and copies[0][1]["deep_copy"] in ("true", True)
    assert r["id"] == "23850000000000777" and r["status"] == "PAUSED" and r["daily_budget"] == 500.0   # read back from the new object
    assert any(p == "23850000000000777" and d.get("daily_budget") == 50000 for p, d in graph.posts)   # minor units on the copy
    assert not any(p == A and "daily_budget" in d for p, d in graph.posts)    # the old ad set is not edited
