"""One weekday rule for every date parser. 'Thursday', 'this Thursday' and 'next Thursday' all mean the nearest
upcoming Thursday from today (never today itself): on Monday 2 Nov each of them is Thursday 5 Nov, and on Thursday 5 Nov
each is Thursday 12 Nov. fix7 (t221): 'next Thursday' said on a Monday used to jump a week to 12 Nov; members mean the 5th.
Only an explicit 'Thursday next week' / 'Thursday week' / 'the week after' moves it on a week.
Every reply prints the resolved date in full, so a member can correct it by saying the date."""
import re
_LATER = re.compile(r"\b(?:next week|the week after|week after next|(?:mon|tues|wednes|thurs|fri|satur|sun)day week)\b", re.I)

def week_later(text):
    return bool(_LATER.search(text or ""))

def days_ahead(target, today_wd, later=False):
    return ((target - today_wd) % 7 or 7) + (7 if later else 0)
