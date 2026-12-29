"""Use display values as phrases without changing the stored fields."""
import re


def phrase(value):
    s = str(value or "").strip()
    return s[0].lower() + s[1:] if re.match(r"^[A-Z][a-z]+(?:\s|$)",s) and not re.match(r"^I\b",s) else s


def goal(value):
    s = phrase(value)
    if re.match(r"more (?:effective|efficient|productive|resilient|successful|confident)\b", s):
        return "build " + s
    return s
