"""fix6 (online Spanish coach for expats walk) regressions."""
from operator_ai import funnel_math as FM


def test_course_plus_monthly_shortfall_paid_by_monthly():
    f = FM.parse("My numbers: cost per lead £18, 40% of leads book a call, 60% show up, I close 25% of shows. What's my cost per client and should I scale spend?")
    split = FM.split_price("£297 for the course plus £49 a month for group coaching")
    assert split == (297.0, False, 49.0)
    r = FM.compute(f, *split); t = FM.text(r)
    assert "lose about" not in t and "Don't scale" not in t
    assert "£3 short" in t and "£49 a month covers the gap in the first month" in t
    assert r["ok"]


def test_one_off_only_loss_still_flagged():
    f = FM.parse("cost per lead £18, 40% book, 60% show, close 25%. cost per client?")
    t = FM.text(FM.compute(f, 297.0, False, None))
    assert "lose about £3" in t and "Don't scale yet" in t


def test_monthly_too_slow_with_big_gap():
    f = FM.parse("cost per lead £50, 20% book, 50% show, close 10%. cost per client?")  # cac 5000
    t = FM.text(FM.compute(f, 297.0, False, 49.0))
    assert "too slow" in t
