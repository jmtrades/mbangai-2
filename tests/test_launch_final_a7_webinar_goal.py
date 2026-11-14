"""Launch FINAL A-7: a webinar goal never 409s on an answer, and a date already in the goal text (or answered in any common
format) is read instead of asked."""
import datetime as dt
from zoneinfo import ZoneInfo
import pytest
from operator_ai import tenancy, goal_engine as GE
from tests.exec_fakes import tenant, OWNER
from tests.test_goal_scenarios import pottery, adapter, _day

LON = ZoneInfo("Europe/London")


def test_needs_input_may_end_incomplete():
    assert "incomplete" in GE.TRANSITIONS["needs_input"]


@pytest.mark.parametrize("text,want", [
    ("2026-11-19 19:00 Europe/London", "2026-11-19T19:00:00+00:00"),
    ("2026-11-19T19:00", "2026-11-19T19:00"),
    ("Thursday 19 November 2026, 7pm", "2026-11-19T19:00"),
    ("19 Nov 2026 at 7:30pm UK", "2026-11-19T19:30:00+00:00"),
    ("2026-07-02 18:00 Europe/London", "2026-07-02T18:00:00+01:00"),
])
def test_extract_formats(text, want):
    assert GE.extract_event_start(text) == want


def test_extract_relative_and_refuses_to_invent():
    now_ts = dt.datetime(2026, 11, 13, 12, 0, tzinfo=LON).timestamp()   # a Friday
    assert GE.extract_event_start("Plan a webinar funnel for my course next Thursday 7pm UK", now_ts=now_ts) == "2026-11-19T19:00:00+00:00"
    assert GE.extract_event_start("Plan a webinar funnel for my course") is None
    assert GE.extract_event_start("next Thursday") is None          # a day with no time is not a start
    assert GE.extract_event_start("at 7pm") is None


def _goal(name, outcome, **res):
    return {"outcome": outcome, "deadline": _day(21, 12).isoformat(), "adapter": name, "resources": {"duration_min": 45, "topic": "centring clay", **res}}


def test_goal_text_date_means_no_question():
    with tenancy.use(tenant()):
        adapter("pottery-A7a", pottery())
        when = _day(10, 19).strftime("%A %d %B %Y") + ", 7pm UK"
        v = GE.intake(OWNER, _goal("pottery-A7a", f"Plan a webinar funnel (free online taster workshop) on {when} that fills our wheel-throwing course"))
        assert v["questions"] == [] and v["status"] in ("executing", "awaiting_approval") and v["plan"], v["status"]


@pytest.mark.parametrize("fmt", ["%Y-%m-%d 19:00 Europe/London", "%Y-%m-%dT19:00", "%A %d %B %Y, 7pm"])
def test_answer_any_format_plans(fmt):
    with tenancy.use(tenant()):
        adapter("pottery-A7b", pottery())
        v = GE.intake(OWNER, _goal("pottery-A7b", "Run a free online taster workshop that fills our first wheel-throwing course"))
        assert v["status"] == "needs_input" and v["questions"][0]["id"] == "q_event_start"
        with pytest.raises(GE.GoalError): GE.answer(OWNER, v["id"], "q_event_start", text="soon-ish")
        v = GE.answer(OWNER, v["id"], "q_event_start", text=_day(10, 19).strftime(fmt))
        assert v["status"] in ("executing", "awaiting_approval") and v["plan"] and not v["questions"], v["status"]
