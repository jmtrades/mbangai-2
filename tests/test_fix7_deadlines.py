"""fix7 t221: coaching never prints a made-up early-bird window or a close date that has already passed."""
import datetime as dt
from operator_ai import agent

def test_early_bird_day_count_replaced():
    out = agent._no_invented_deadline("Set a 14-day early-bird window at £297 that ends on a real date.")
    assert "14-day" not in out and "real deadline" in out

def test_given_day_count_kept():
    assert "14-day early-bird window" in agent._no_invented_deadline("Run your 14-day early-bird window.", "my 14-day early bird")

def test_past_close_date_removed():
    t = dt.date(2026, 11, 2)
    out = agent._no_past_dates("Say: 'Doors close 31 October – join at £297.'", today=t)
    assert "31 October" not in out and "[your real close date]" in out
    assert "13 November" in agent._no_past_dates("Doors close 13 November.", today=t)
    assert "31 October" in agent._no_past_dates("You launched on 31 October.", today=t)   # not a deadline: left alone

def test_bare_early_bird_day_count_replaced():
    out = agent._no_invented_deadline("1. Set a 7-day early bird at £297 that ends on a date you pick.")
    assert "7-day" not in out

def test_webinar_reminder_preview_fills_placeholders_and_cuts_on_words():
    import pathlib, re
    src = (pathlib.Path(agent.__file__).parent / "areas" / "webinar.py").read_text()
    ns = {"re": re, "title": "My Webinar"}
    body = src.split("def _pv(m, n):", 1)[1].split("\n        lines", 1)[0]
    exec("def _pv(m, n):" + body, ns)
    assert ns["_pv"]({"subject": "Tomorrow: {title}"}, 70) == "Tomorrow: My Webinar"
    out = ns["_pv"]({"body": "{first_name}, we start in 1 hour: {room_url} Reply STOP to opt out."}, 50)
    assert "{" not in out and "[first name]" in out and out.endswith("…") and not out.endswith("o…")

def test_replacement_reads_cleanly():
    out = agent._no_invented_deadline("For your programme, set a fixed 14-day early-bird window that ends on a specific date you will keep. Announce a super early bird at £297 for the first 7 days only, then more.")
    assert "fixed a real" not in out and "([deadline you set]) that ends" not in out
    assert "first 7 days" not in out and "until your real close date" in out
    assert "first 7 days" in agent._no_invented_deadline("Keep it for the first 7 days only.", "I give 7 days")
