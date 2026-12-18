"""Exercise scheduled checks using the real daily Meta adapter over scrubbed fixtures."""

import pytest

from operator_ai import autonomy, db, operator_brain as B, revenue_actions as R
from operator_ai.live import meta
from tests.test_AP20_daily_maths import ACT, A, Bset, START, graph  # noqa: F401

NOW = START + 4 * B.DAY


def data(graph):
    for row in graph.fix["insights"]:
        row["spend"] = "20"
        val = "100" if row["adset_id"] == A else "20"
        row["actions"] = [
            {"action_type": "purchase", "value": "2"},
            {"action_type": "offsite_conversion.fb_pixel_purchase", "value": "2"},
        ]
        row["action_values"] = [
            {"action_type": item["action_type"], "value": val}
            for item in row["actions"]
        ]


def new(cap=200):
    return B.start(
        "owner",
        "ads",
        "Purchase return",
        goal={"target_roas": 3, "currency": "GBP"},
        caps={"daily_budget_cap": cap},
        source={"kind": "ads_account", "account": ACT},
        now=NOW,
    )


@pytest.mark.parametrize(
    "text,expected",
    [
        ("Manage my Meta ads, target 3x ROAS, $100/day cap", 3),
        ("ROAS target of 3.5×", 3.5),
        ("Monitor Meta ads. Target ROAS 2.25x", 2.25),
        ("We got 4x ROAS yesterday", None),
        ("Target 0x ROAS", None),
        ("Target 2x ROAS or target 3x ROAS", None),
        ("Target -3x ROAS", None),
    ],
)
def test_explicit_target(text, expected):
    assert R.target(text) == expected


def test_goal_start(graph, monkeypatch):
    data(graph)
    monkeypatch.setattr(B, "_member_ad_account", lambda: ACT)
    reply = B.start_goal(
        "owner", "Manage my Meta ads, target 3x ROAS, £200/day cap", now=NOW
    )
    assert len(reply["jobs"]) == 1
    j = reply["jobs"][0]
    assert j["goal"]["target_roas"] == 3 and j["caps"]["daily_budget_cap"] == 200
    assert B.goal_question("Manage ads target 3x ROAS £100/day $500/month")
    assert B.goal_question("Monitor ads for ROAS")
    assert B.goal_question("Manage ads with target of 3x ROAS") is None
    B.stop(j["id"], "owner", now=NOW)
    assert not graph.posts


def test_duplicate_and_missing_values(graph):
    data(graph)
    row = graph.fix["insights"][0]

    def read():
        return meta.normalize_insight(row, "adset", "day")

    assert read()["revenue"] == 100 and read()["purchases"] == 2
    row["action_values"].pop(0)
    assert not read()["purchase_basis"]
    row["actions"].pop(0)
    assert (
        read()["revenue"] == 100
        and read()["purchase_basis"] == "offsite_conversion.fb_pixel_purchase"
    )
    row["action_values"][0]["value"] = "NaN"
    assert not read()["purchase_basis"]


def test_revenue_loop(graph):
    data(graph)
    j = new()
    B.check(j, NOW)
    decisions = B.decisions(j)
    (change,) = [x for x in decisions if x["action"] == "set_budget"]
    assert change["variant"] == A and change["approval"] == "queued"
    facts = change["shown"]
    assert facts["purchases"] == 6 and facts["spend"] == 60 and facts["revenue"] == 300
    assert (
        facts["roas"] == 5
        and facts["days_on_target"] == 3
        and facts["total_after"] == 145
    )
    assert facts["since"] == "2026-11-03" and facts["until"] == "2026-11-05"
    (draft,) = [x for x in decisions if x["action"] == "draft"]
    assert draft["variant"] == Bset and draft["params"]["deliverable_id"]
    assert draft["shown"]["roas"] == 1 and draft["shown"]["target_roas"] == 3
    assert db.q("SELECT id FROM queue WHERE id=?", (draft["queue_id"],), one=True)
    assert not B.check(j, NOW + 60)
    job = B.job(j)
    assert R.revalidate(job, B.connector(job), change, NOW + 60)
    assert not R.revalidate(job, B.connector(job), change, NOW + B.DAY)
    graph.fix["objects"]["adsets"][0]["daily_budget"] = "14000"
    assert not R.revalidate(job, B.connector(job), change, NOW + 60)
    graph.fix["objects"]["adsets"][0]["daily_budget"] = "10000"
    B.pause(j, "owner")
    assert not R.revalidate(job, B.connector(job), change, NOW + 60)
    B.resume(j, "owner", now=NOW + 120)
    B.check(j, NOW + B.DAY)
    assert (
        len([d for d in B.decisions(j) if d["action"] in ("draft", "set_budget")]) == 2
    )
    assert not graph.posts


@pytest.mark.parametrize(
    "change",
    [
        "unpriced",
        "restated",
        "shared",
        "currency",
        "timezone",
        "account",
        "duplicate",
        "cap",
        "paused",
        "low_sample",
    ],
)
def test_refuse_unsafe_increases(graph, change, monkeypatch):
    data(graph)
    j = new(144 if change == "cap" else 200)
    acct = graph.fix["objects"]["account"]
    rows = graph.fix["insights"]
    if change == "unpriced":
        for r in rows:
            r.pop("action_values")
    if change == "restated":
        B.connector(B.job(j)).read(0, at=NOW)
        graph.fix["insights"] = [r for r in rows if r["date_start"] != "2026-11-04"]
    if change == "shared":
        graph.fix["objects"]["adsets"][0]["daily_budget"] = None
        graph.fix["objects"]["campaigns"][0]["daily_budget"] = "10000"
    if change == "currency":
        acct["currency"] = "USD"
    if change == "timezone":
        acct["timezone_name"] = "bad/timezone"
    if change == "account":
        acct["id"] = "act_other"
    if change == "duplicate":
        rows.extend(list(rows))
    if change == "paused":
        monkeypatch.setattr(autonomy, "paused", lambda: True)
    if change == "low_sample":
        for r in rows:
            if r["date_start"] == "2026-11-04":
                r["actions"][0]["value"] = "0"
                r["action_values"][0]["value"] = "0"
            else:
                r["actions"][0]["value"] = "1"
    B.check(j, NOW)
    actions = {d["action"] for d in B.decisions(j)}
    assert "set_budget" not in actions and not graph.posts
    if change not in ("shared", "cap"):
        assert "draft" not in actions


def test_weighted_return_and_caps():
    dates = ["1", "2", "3"]
    rows = [
        dict(
            date=day,
            currency="GBP",
            spend=cost,
            purchases=2,
            revenue=amount,
            purchase_basis="purchase",
        )
        for day, cost, amount in zip(dates, (5, 5, 90), (50, 50, 10))
    ]
    facts = R.evidence(rows, dates, "GBP", 3)
    assert facts["roas"] == 1.1 and facts["verdict"] == "hold"
    v = {"id": "a", "budget": 100}
    assert (
        R.increase(
            [v],
            v,
            {"daily_budget_cap": 150, "monthly_spend_cap": 3000},
            20,
            "GBP",
            {"currency": "GBP"},
        )
        is None
    )
    assert (
        R.increase([v], v, {"daily_budget_cap": 150}, 20, "GBP", {"currency": "USD"})
        is None
    )
    assert R.increase([v], v, {}, 20, "GBP", {"currency": "GBP"}) is None
    with pytest.raises(ValueError):
        R.validate({"target_roas": float("nan")}, {})
