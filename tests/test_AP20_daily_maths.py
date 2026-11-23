"""CLAUDE_AUTOPILOT_TRAINING_d108d5db AP-20 (section 3.0, daily maths). The ads reader asks the platform for PER-DAY rows (Meta
time_increment=1 + time_range, the ad account's own time zone) instead of diffing rolling last_7d snapshots; it re-reads the last 3 days
every check and upserts by (object, date), so restated days replace the old numbers; status and budget come from the object endpoints
(cents / 100, the campaign's budget when CBO is on); money stays in the account currency; derived metrics are computed from sums, never
by averaging daily ratios; a restricted account or a disapproved / with-issues ad set is a platform warning that stops the job.
Fixture: tests/fixtures/connectors/meta/insights_daily_10d.json (recorded response shapes, ids scrubbed, no tokens). No network."""
import copy
import datetime
import json
from pathlib import Path

import pytest

from operator_ai import db, operator_brain as B
from operator_ai.live import meta as M

FIX = json.loads((Path(__file__).parent / "fixtures" / "connectors" / "meta" / "insights_daily_10d.json").read_text(encoding="utf-8"))
ACT = FIX["objects"]["account"]["id"]
A, Bset = "23850000000000001", "23850000000000002"
START = datetime.datetime(2026, 11, 2, 0, 30, tzinfo=datetime.timezone.utc).timestamp()   # day 0 = 2 Nov (London = UTC in November)


class FakeGraph(M.MetaClient):
    """The real MetaClient (its insights / objects / ad_account code runs), with the HTTP layer replaced by the recorded fixture."""

    def __init__(self, fix):
        super().__init__("TEST_TOKEN_NOT_REAL", "TEST_SECRET_NOT_REAL"); self.fix = copy.deepcopy(fix); self.calls = []; self.posts = []

    def paged(self, path, max_pages=20, **params):
        self.calls.append((path, params))
        if path.endswith("/insights"):
            tr = json.loads(params["time_range"]) if "time_range" in params else None
            rows = self.fix["insights"]
            return [r for r in rows if tr and tr["since"] <= r["date_start"] <= tr["until"]]
        edge = path.rsplit("/", 1)[-1]
        return copy.deepcopy(self.fix["objects"].get(edge, []))

    def get(self, path, **params):
        if path == ACT: return dict(self.fix["objects"]["account"])
        for edge in ("adsets", "campaigns"):
            for o in self.fix["objects"].get(edge, []):
                if o["id"] == path: return dict(o)
        return {"id": path}

    def post(self, path, **data):
        self.posts.append((path, data)); return {"success": True}


@pytest.fixture()
def graph(monkeypatch):
    from tests.test_v2 import client
    client("owner"); B.init()
    g = FakeGraph(FIX)
    from operator_ai.adapters import ads as AD

    def _adapter(account_id=None):
        a = object.__new__(AD.MetaGraphAdapter); a.account_id = ACT; a.c = g; return a
    monkeypatch.setattr(AD, "get_adapter", _adapter)
    return g


def _job(goal=None):
    return B.start("owner", "ads", "Meta ads", goal=goal or {"target_cpr": 1000, "currency": "GBP"},
                   source={"kind": "ads_account", "account": ACT}, now=START)


def _rows(aid):
    return [r for r in FIX["insights"] if r["adset_id"] == aid]


def test_rolling_window_diff_is_wrong_on_this_fixture():
    """The old reader: last_7d totals diffed day over day = day(t) - day(t-7), not day t. On this fixture it goes negative."""
    sp = [float(r["spend"]) for r in _rows(A)]
    rolling = [sum(sp[max(0, t - 6):t + 1]) for t in range(len(sp))]
    diffs = [b - a for a, b in zip(rolling, rolling[1:])]
    assert min(diffs) < 0 and diffs != sp[1:]


def test_meta_insights_are_requested_per_day_with_a_time_range(graph):
    rows = graph.insights_daily(ACT, "adset", "2026-11-01", "2026-11-03")
    path, params = graph.calls[-1]
    assert path == f"{ACT}/insights" and params["time_increment"] == 1 and "date_preset" not in params
    assert json.loads(params["time_range"]) == {"since": "2026-11-01", "until": "2026-11-03"}
    assert {r["date"] for r in rows} == {"2026-11-01", "2026-11-02", "2026-11-03"}
    a1 = next(r for r in rows if r["id"] == A and r["date"] == "2026-11-01")
    assert a1["spend"] == 40.0 and a1["leads"] == 1 and a1["link_clicks"] == int(int(40 * 25) * 0.03 * 0.8)


def test_reader_gives_exact_per_day_numbers_and_takes_restated_days(graph):
    jid = _job(); c = B.connector(B.job(jid))
    for day in range(0, 10): c.read(day)                                     # day 9 = 11 Nov reads 8..10 Nov
    got = {x["day"]: x for x in B._daily(jid, A, 10)}
    want = _rows(A)
    assert sorted(got) == list(range(-1, 9))                                  # 1 Nov (day -1) .. 10 Nov (day 8), nothing missing
    for i, r in enumerate(want):
        x = got[i - 1]
        assert x["spend"] == pytest.approx(float(r["spend"])) and x["spend"] >= 0
        assert x["results"] == sum(int(a["value"]) for a in r["actions"])
    # Meta restates recent days: the next check re-reads the last 3 days and the new numbers replace the old ones (no double count)
    graph.fix["insights"] = [r for r in graph.fix["insights"] if r["date_start"] < "2026-11-09"] + FIX["restated_last_2_days"]
    c.read(10)
    got = {x["day"]: x for x in B._daily(jid, A, 11)}
    assert got[7]["spend"] == pytest.approx(float(want[8]["spend"]) + 3) and got[7]["results"] == 3
    assert got[8]["spend"] == pytest.approx(float(want[9]["spend"]) + 3)
    assert db.q("SELECT COUNT(*) n FROM brain_daily WHERE job_id=? AND variant=?", (jid, A), one=True)["n"] == 10
    reads = [json.loads(p["time_range"]) for path, p in graph.calls if path.endswith("/insights")]
    assert reads[-1] == {"since": "2026-11-09", "until": "2026-11-11"}        # day 10 = 12 Nov: the last 3 full days


def test_status_and_budget_come_from_the_object_endpoint_in_account_currency(graph):
    jid = _job(); data = B.connector(B.job(jid)).read(3)
    by = {v["id"]: v for v in data["variants"]}
    assert by[A]["budget"] == 100.0 and by[Bset]["budget"] == 25.0          # Meta budgets are cents
    assert by[A]["status"] == "ACTIVE" and data["currency"] == "GBP"
    # CBO: the ad sets carry no budget, the campaign does
    graph.fix["objects"]["campaigns"][0]["daily_budget"] = "6000"
    for o in graph.fix["objects"]["adsets"]: o["daily_budget"] = None
    data = B.connector(B.job(jid)).read(4)
    assert {v["budget"] for v in data["variants"]} == {60.0}


def test_derived_metrics_come_from_sums_not_averaged_ratios():
    days = [{"spend": 10, "impressions": 1000, "link_clicks": 10, "leads": 1, "booked": 1, "showed": 1, "won": 0, "purchases": 0, "revenue": 0,
             "visitors": 100, "optins": 10},
            {"spend": 90, "impressions": 9000, "link_clicks": 30, "leads": 2, "booked": 3, "showed": 1, "won": 1, "purchases": 1, "revenue": 300,
             "visitors": 400, "optins": 20}]
    s = {k: sum(d[k] for d in days) for k in days[0]}
    m = B.derived(s)
    assert m["cpm"] == pytest.approx(100 / 10000 * 1000) and m["ctr"] == pytest.approx(40 / 10000)
    assert m["cpc"] == pytest.approx(100 / 40) and m["cpl"] == pytest.approx(100 / 3) and m["cost_per_booked"] == pytest.approx(25.0)
    assert m["cpa"] == pytest.approx(100.0) and m["roas"] == pytest.approx(3.0) and m["show_rate"] == pytest.approx(0.5)
    assert m["close_rate"] == pytest.approx(0.5) and m["optin_rate"] == pytest.approx(30 / 500)
    avg_ctr = sum(d["link_clicks"] / d["impressions"] for d in days) / 2
    assert m["ctr"] != pytest.approx(avg_ctr)
    assert B.derived({"spend": 50, "impressions": 0})["cpm"] is None          # no division by zero, no made-up number


@pytest.mark.parametrize("break_it, word", [
    (lambda f: f["objects"]["account"].update(account_status=2), "restricted"),
    (lambda f: f["objects"]["adsets"][1].update(effective_status="DISAPPROVED"), "Hook 5 - case question"),
    (lambda f: f["objects"]["adsets"][0].update(effective_status="WITH_ISSUES"), "Hook 3 - busy coaches"),
])
def test_platform_warnings_are_read_and_stop_the_job(graph, break_it, word):
    break_it(graph.fix)
    jid = _job()
    out = B.check(jid, START + 60)
    j = B.job(jid)
    assert j["status"] == "needs_member" and any(d["action"] == "ask" and "flagged" in d["entry"] for d in out)
    assert any(word in json.dumps(d) for d in out)
    assert not graph.posts                                                     # nothing was changed on the account
