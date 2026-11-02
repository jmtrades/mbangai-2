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
