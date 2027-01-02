"""Canonical builder values. Labels belong to the view, never to the field."""
import re

_LABEL = re.compile(r"^(?:(?:offer|(?:target )?audience|price|budget|location|channel|tools)\s*:\s*)+", re.I)
_ARTICLE = re.compile(r"\ba\s+(?=8(?:\b|0|8)|(?:11|18)\b|hour|honest|honou?r|heir|a|e(?!ur)|i|o(?!ne\b)|u(?:n[aeiou]|rg|p))", re.I)


def value(key, raw):
    if key not in {"offer", "avatar", "audience", "price", "budget", "location", "channel", "tools", "outcome"} or not isinstance(raw, str):
        return raw
    text = _LABEL.sub("", raw.strip())
    text = re.sub(r"\b([Aa])n\s+(?!(?i:hour|honest|honou?r|heir))(?=[bcdfghjklmnpqrstvwxyz][a-z])", r"\1 ", text)
    return _ARTICLE.sub(lambda m: "An " if m[0][0].isupper() else "an ", text)


def clean(data):
    return {k: value(k, v) for k, v in data.items()}


def invalid_audience(who, brand=""):
    name = (who or "").strip().casefold()
    return bool(name and (name == (brand or "").strip().casefold() or name.startswith("demo ")))


def clip_words(text, limit):
    if len(text) <= limit:
        return text
    prefix = text[:limit - 1]
    if not text[limit - 1].isspace():
        prefix = re.sub(r"\S+$", "", prefix)
    while prefix.count("(") > prefix.count(")"):
        prefix = prefix.rsplit("(", 1)[0]
    return prefix.rstrip(" ,;:–-") + "…"
