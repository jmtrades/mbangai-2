"""bot-fix N-2: monthly ordinals and calendar dates in schedule requests."""
from datetime import datetime
from operator_ai import agent_schedules as S

NOW = datetime(2026, 12, 2, 11, 0, tzinfo=S.TZ).timestamp()

def _dt(ts): return datetime.fromtimestamp(ts, S.TZ)

def test_nth_day_of_each_month():
    p = S.parse("Send me my numbers summary on the 15th of each month at 9am")
    assert p["freq"] == "monthly" and p["dom"] == 15 and p["hour"] == 9
    assert S.label(p).startswith("15th of each month")
    n = _dt(S.next_run(p, NOW)); assert (n.month, n.day, n.hour) == (12, 15, 9)
    r = S.parse("Remind me on the 3rd of every month to pay the VA")
    assert r["dom"] == 3 and "3rd" not in r["title"] and "pay the VA" in r["title"]

def test_31st_runs_on_last_day_in_short_months():
    p = S.parse("Every month on the 31st send me a pipeline report")
    assert p["dom"] == 31
    feb = datetime(2027, 2, 1, 10, 0, tzinfo=S.TZ).timestamp()
    n = _dt(S.next_run(p, feb)); assert (n.month, n.day) == (2, 28)

def test_last_and_first_weekday_of_month():
    p = S.parse("Send me a pipeline review on the last Friday of each month at 4pm")
    assert p["freq"] == "monthly" and p["week"] == -1 and p["dow"] == 4 and p["hour"] == 16
    assert S.label(p).startswith("Last Friday of each month")
    n = _dt(S.next_run(p, NOW)); assert (n.month, n.day, n.weekday()) == (12, 25, 4)
    q = S.parse("Send me my numbers on the first Monday of every month")
    n = _dt(S.next_run(q, NOW)); assert (n.year, n.month, n.day) == (2026, 12, 7)   # 1 Dec 2026 is a Tuesday

def test_one_off_calendar_dates():
    p = S.parse_once("On 15 December at 5pm send me a summary of my pipeline", NOW)
    d = _dt(p["at"]); assert p["freq"] == "once" and (d.month, d.day, d.hour) == (12, 15, 17)
    assert "December" not in p["title"]
    r = S.parse_once("Remind me on 15 December at 5pm to call Sam", NOW)
    assert _dt(r["at"]).day == 15 and r["title"] == "Reminder: call Sam"
    f = S.parse_once("Remind me on the last day of February to file my accounts", NOW)
    d = _dt(f["at"]); assert (d.year, d.month, d.day) == (2027, 2, 28)
    assert S.parse_once("Remind me on 30 February to call Sam", NOW) is None
