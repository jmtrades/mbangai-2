"""fix7 (t221): 'next <weekday>' = the nearest upcoming one (Mon 2 Nov: next Thursday = 5 Nov); only 'Thursday next week' moves a week."""
import datetime as dt
from zoneinfo import ZoneInfo
from operator_ai import sites, webinar_system
from operator_ai.areas import booking
from operator_ai.dates import days_ahead
UK = ZoneInfo("Europe/London"); MON = dt.datetime(2026, 11, 2, 9, 0, tzinfo=UK); SAT = dt.datetime(2026, 11, 7, 9, 0, tzinfo=UK)

def test_rule():
    assert days_ahead(3, 0) == 3 and days_ahead(3, 0, True) == 10      # Mon: Thursday=5th, Thursday next week=12th
    assert days_ahead(3, 5) == 5 and days_ahead(3, 3) == 7               # Sat: next Thursday=12th; Thu: 'Thursday'=a week on
    assert days_ahead(0, 6) == 1                                          # Sun: next Monday = tomorrow

def test_sites_parse_when():
    assert sites.parse_when("webinar next Thursday 7pm", MON)["label"].startswith("Thursday 5 November")
    assert sites.parse_when("webinar Thursday next week 7pm", MON)["label"].startswith("Thursday 12 November")
    assert sites.parse_when("webinar this Thursday 7pm", MON)["label"].startswith("Thursday 5 November")
    assert sites.parse_when("webinar on Thursday at 7pm", MON)["label"].startswith("Thursday 5 November")
    assert sites.parse_when("next Thursday 7pm", SAT)["label"].startswith("Thursday 12 November")

def test_webinar_and_booking():
    ts, picked = webinar_system.parse_start("next Thursday 7pm", now=MON.timestamp())
    assert picked and dt.datetime.fromtimestamp(ts, UK).date() == dt.date(2026, 11, 5)
    ts, _ = webinar_system.parse_start("Thursday week at 7pm", now=MON.timestamp()); assert dt.datetime.fromtimestamp(ts, UK).date() == dt.date(2026, 11, 12)
    ts, _ = webinar_system.parse_start("Thursday 7pm", now=MON.timestamp()); assert dt.datetime.fromtimestamp(ts, UK).date() == dt.date(2026, 11, 5)
    assert booking.parse_when("next thursday 10:30", now=MON).date() == dt.date(2026, 11, 5)
    assert booking.parse_when("thursday next week 10:30", now=MON).date() == dt.date(2026, 11, 12)
    assert booking.parse_when("thursday 10:30", now=MON).date() == dt.date(2026, 11, 5)

def test_webinar_edit_fills_leftover_slots():
    from operator_ai import agent
    md = "Live on Thursday 12 November · 7pm UK time.\nYour webinar is tomorrow at [TIME] UK.\nSee you [DATE] at [TIME]."
    out = agent._fill_when(md)
    assert "[TIME]" not in out and "tomorrow at 7pm UK" in out and "See you Thursday 12 November at 7pm." in out
    assert agent._fill_when("Live on [DATE] at [TIME]") == "Live on [DATE] at [TIME]"
