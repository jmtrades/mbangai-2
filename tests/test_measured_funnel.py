import contextvars
import datetime as dt
import json
import time
from types import SimpleNamespace

import pytest
from operator_ai import (
    bottleneck_scan as scan,
    diagnostic,
    measured_funnel as mf,
    member_context,
)


def test_can_never_construct_a_funnel_from_unrelated_totals():
    sources = [
        scan._src("crm", "used", {"new_contacts": 100, "appointments": 65, "won": 90}),
        scan._src(
            "checkins",
            "used",
            {"latest": {"outreach": 80, "conversations": 27, "booked": 25}},
        ),
        scan._src(
            "profile", "used", {"show_rate": 0.4, "close_rate": 0.2, "ad_spend": 35}
        ),
    ]
    data = scan.to_diagnostic(sources)
    assert data == {
        "outbound": {"sent": 80, "quality_conversation": 27, "booked": 25},
        "ads": {},
        "webinar": {},
    }
    assert not diagnostic.analyse(data)["bottleneck"]


@pytest.mark.parametrize(
    "msg",
    [
        "100 booked, 40 showed, 2 closed",
        "booked 100 showed 40 closed 2",
        "Booked: 100, showed: 40, closed: 2",
    ],
)
def test_one_reported_cohort(msg):
    data, origins = mf.select([], msg)
    assert data["outbound"] == dict(booked=100, showed=40, closed=2)
    d = scan._public_diagnosis(diagnostic.analyse(data), data)
    answer = mf.explain(dict(diagnosis=d, measurement_sources=origins))
    assert (
        "2/40" in answer
        and "5%" in answer
        and "20%" in answer
        and "6 additional sales" in answer
    )
    assert "message" in answer


def test_zero_is_real_and_infinity_must_never_escape():
    data, _ = mf.select([], "40 booked, 0 showed")
    d = diagnostic.analyse(data)
    assert d["bottleneck"]["rate_pct"] == 0
    json.dumps(d, allow_nan=False)
    for n in (50, -1, "inf", "nan", 1.5, True, None):
        assert not diagnostic.analyse({"outbound": {"booked": 40, "showed": n}})[
            "bottleneck"
        ]
    assert not diagnostic.analyse({"outbound": {"booked": 10, "showed": 1}})[
        "bottleneck"
    ]
    assert not mf.from_message("goal 50 booked 2 closed")
    assert not mf.from_message("showed 12%, closed 1%")


def test_ads_are_calculated_with_inputs():
    data, o = mf.select([], "10,000 impressions, 67 link clicks, spent $120, 3 leads")
    d = scan._public_diagnosis(diagnostic.analyse(data), data)
    text = mf.explain(dict(diagnosis=d, measurement_sources=o))
    assert "67/10000" in text and "120 ÷ 3 = 40" in text and "qualified lead" in text


def test_previous_completed_calendar_only():
    start = dt.datetime(2026, 1, 1, tzinfo=dt.timezone.utc)
    ev = [
        {"id": str(i), "appointmentStatus": status, "startTime": start.isoformat()}
        for i, status in enumerate(["no-show", "showed", "cancelled", "confirmed"])
    ]
    provider = SimpleNamespace(
        appointments=lambda a, b: ev
        + [ev[1], dict(ev[1], id="f", startTime="2027-01-01")]
    )
    assert mf.appointments(provider, start, start + dt.timedelta(days=7)) == {
        "pending": 1,
        "showed": 1,
        "missed": 1,
    }


def test_ad_windows_cannot_cross_customers_use_partial_or_blend_platforms():
    p = dict(
        tenant="t",
        mode="live",
        complete=True,
        account_id="a",
        platform="meta",
        status="ok",
        totals={"impressions": 10000, "link_clicks": 0, "clicks": 300, "spend": 120},
    )
    run = dict(
        by="u",
        tenant="t",
        client="a",
        range={"since": "2026-01-01", "until": "2026-01-07"},
        platforms=[p],
    )

    def view(x):
        return mf.ad_window(x, "u", "a", "t", dt.date(2026, 1, 9))

    assert view(run)["numbers"]["clicks"] == 0
    for wrong in [
        dict(by="other"),
        dict(client=None),
        dict(tenant="z"),
        dict(platforms=[p, p]),
        dict(demo=True),
        dict(platforms=[dict(p, complete=False)]),
        dict(platforms=[dict(p, mode="practice")]),
    ]:
        assert not view(dict(run, **wrong))


def test_context_and_timeout(monkeypatch):
    current = contextvars.ContextVar("test_scope", default="wrong")
    current.set("correct")
    token = member_context.FOR_CLIENT.set("client")

    def ok(user):
        return scan._src(
            "profile",
            "used",
            {"scope": current.get(), "client": member_context.FOR_CLIENT.get()},
        )

    def slow(user):
        time.sleep(0.5)

    try:
        monkeypatch.setattr(
            scan, "_READERS", [("profile", ok), ("website", slow), ("crm", slow)]
        )
        before = time.monotonic()
        s = scan.gather("u", timeout=0.06)
        assert time.monotonic() - before < 0.35
        assert s["sources"][0]["facts"] == {"scope": "correct", "client": "client"}
        assert s["sources"][1]["detail"] == "timeout"
        assert s["sources"][2]["status"] == "empty"
    finally:
        member_context.FOR_CLIENT.reset(token)


def test_saved_zero_needs_an_explicit_entry():
    from operator_ai import member_journey as journey

    u = "checkin-measured"
    journey.checkin(u, {"booked": 30})
    assert scan._checkins(u)["facts"]["latest"].get("shown") is None
    journey.checkin(u, {"booked": 30, "shown": 0})
    assert scan._checkins(u)["facts"]["latest"]["shown"] == 0
    journey.from_chat(u, "I booked 35 calls")
    assert "closed" not in scan._checkins(u)["facts"]["latest"]


def test_query_scope_uncertain_and_mixed_periods():
    assert not mf.from_message("20 booked last month, 4 showed this week")
    assert not mf.from_message("100 booked in May, 15 showed in June")
    assert not mf.from_message("spent £500, cash collected $600")
    assert mf.from_message("I want to know what happened. 50 booked, 0 showed")
    scans = [scan._src("checkins", "used", {"latest": {"booked": 90, "shown": 30}})]
    assert not mf.select(scans, "Find my webinar bottleneck")[0]["outbound"]
    data, source = mf.select(
        scans, "Find my ad bottleneck. 50 impressions, 0 link clicks"
    )
    result = scan._public_diagnosis(diagnostic.analyse(data), data)
    reply = mf.explain({"diagnosis": result, "measurement_sources": source})
    assert "95%" in reply and "Collect more" in reply and "0/50" in reply


def test_date_only_ads_request_keeps_connected_account_flow():
    assert not mf.requests_calculation("diagnose my campaigns in the last 30 days")
    assert not mf.requests_calculation("make 3 ads for my business")
    assert not mf.from_message("10,000 impressions, 100 total clicks")
    assert mf.requests_calculation("audit my ads. 30,000 impressions, 174 link clicks")


def test_display_precision_and_uncertainty_do_not_round_into_another_decision():
    def read(imp, clicks):
        return diagnostic.analyse({"ads": {"impressions": imp, "clicks": clicks}})[
            "bottleneck"
        ]

    assert read(10000, 67)["display_pct"] == 0.67
    assert read(10000, 199)["display_pct"] == 1.99
    assert read(10000, 199)["tentative"]
    assert read(50, 0)["tentative"]
    assert not read(10000, 67)["tentative"]
    assert read(10000, 67)["range_pct"][1] < 2
