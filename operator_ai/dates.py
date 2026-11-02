"""fix5q: one weekday rule for every date parser. 'Thursday' / 'this Thursday' = the next Thursday from today (never today);
'next Thursday' said while that day is still ahead THIS week (Mon-Sun) = the Thursday of the following week (UK usage:
on Monday 2 Nov, 'next Thursday' is 12 Nov, 'this Thursday' is 5 Nov)."""
def days_ahead(target, today_wd, nxt=False):
    a = (target - today_wd) % 7 or 7
    if nxt and today_wd + a <= 6: a += 7
    return a
