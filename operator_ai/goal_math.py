"""The arithmetic in "your £15k/mo goal needs 4 clients at £10k each" is checked before it goes out. Only a goal the member stated as their own
in this message or reply, and only "N clients at £X": 4 x £10k is far past £15k, and 1 x £10k is short of it. The count is put right."""
import math
import re

_CUR = r"[£$€]"
_AMT = rf"{_CUR}\s?\d[\d,]*(?:\.\d+)?\s?(?:k|m|thousand|million)?(?![\w%])"
_PER = r"(?:\s*(?:/|per\s+|a\s+|each\s+|every\s+)\s*(?P<{0}>month|mo|mth|year|yr|annum|week|wk)\b|\s*(?P<{0}w>monthly|annually|yearly|weekly)\b)?"
_UNIT = {"month": 1.0, "mo": 1.0, "mth": 1.0, "monthly": 1.0, "year": 1 / 12, "yr": 1 / 12, "annum": 1 / 12, "yearly": 1 / 12, "annually": 1 / 12, "week": 52 / 12, "wk": 52 / 12, "weekly": 52 / 12}
_GOAL = re.compile(rf"\b(?:my|our|your)\s+(?:[\w'’-]+\s+){{0,3}}?(?:goal|target)\s*(?:is|of|=|:|['’]s)?\s*(?:to\s+(?:hit|reach|make|get\s+to|do|earn)\s+)?(?:about\s+|around\s+)?(?P<g>{_AMT})" + _PER.format("gp")
                   + rf"|\b(?:your|my|our)\s+(?P<g2>{_AMT})" + _PER.format("gq") + r"\s+(?:[\w'’-]+\s+){0,2}?(?:goal|target)\b"
                   + rf"|\b(?:i|we)(?:['’]d)?\s+(?:want|need|would\s+like|am\s+aiming|are\s+aiming|plan)\s+(?:to\s+)?(?:hit|reach|make|get\s+to|do|earn|for)\s+(?P<g3>{_AMT})" + _PER.format("gr"), re.I)
_WORD = {w: i for i, w in enumerate("zero one two three four five six seven eight nine ten eleven twelve".split())}
_N = r"\d[\d,]{0,5}|" + "|".join(list(_WORD)[1:])
_PEOPLE = r"(?P<who>(?:(?:new|paying|coaching|high-ticket|premium|monthly|active)\s+)?(?:clients?|members?|customers?|sales?|deals?|closes?|students?|buyers?|sign-?ups?|enrol?ments?|contracts?|projects?))"
_PAIR = re.compile(rf"(?<![\w.,£$€])(?P<n>{_N})\s+{_PEOPLE}\s+(?:at|paying|on|x|×|@|worth)\s+(?:about\s+|around\s+|just\s+|only\s+)?(?P<x>{_AMT})(?P<each>\s+(?:each|apiece))?" + _PER.format("xp"), re.I)
_NEEDS = re.compile(r"\b(?:needs?|takes?|requires?|means?|is|equals?|gets?\s+you|hits?|reach(?:es)?|=|that['’]s|works\s+out|you['’]d\s+need|works\s+out\s+(?:at|to))\b|=", re.I)
_PARTIAL = re.compile(r"\b(?:more|extra|additional|another|already|gap|remaining|left|rest|short|on\s+top|first|after\s+(?:costs?|tax|expenses|ads?)|costs?|expenses|profit|margin|churn|refunds?|plus|buffer|safety|instead\s+of|not|if|either)\b|\+", re.I)
_OTHERS = re.compile(r"\b(?:client['’]s|(?:my|your|the|this|that|a)\s+client\b(?!s)|their|his|her)\b", re.I)
# v7 item 5: "or 10 at the £1.5k + 10% rev-share": an option after "or" needs no "clients", and the "+" there is part of the price
_ALT = re.compile(rf"(?<=\bor\s)(?P<n>{_N})(?P<who>)\s+(?:at|on|x|×|@|paying)\s+(?:about\s+|around\s+|just\s+|only\s+)?(?:(?:the|a|an)\s+)?(?:example\s+)?(?P<x>{_AMT})(?P<each>\s+(?:each|apiece))?" + _PER.format("xp"), re.I)
_DEAL_PLUS = re.compile(rf"(?<=[\dkKmM])(\s*(?:/\s?mo(?:nth)?|a\s+month|per\s+month|each)?)\s*\+\s*(?=\d[\d.]*\s?%|{_CUR}\s?\d|(?:a\s+)?(?:rev|revenue|profit|commission|bonus|performance|setup|share)\b)", re.I)
_EXTRA = re.compile(rf"^(?:\s+(?:each|apiece|retainer|setup|upfront))?\s*(?:\+|plus|and)\s*(?:a\s+)?(?:\d[\d.]*\s?%|{_CUR}\s?\d|(?:rev|revenue|profit|commission|bonus|performance|share)\b)", re.I)
_SENT = re.compile(r"(?<=[.!?])(?=\s)|(?<=\n)")


def _value(raw):
    m = re.match(rf"{_CUR}\s?(\d[\d,]*(?:\.\d+)?)\s?(k|m|thousand|million)?", raw.strip(), re.I)
    return float(m[1].replace(",", "")) * {"k": 1e3, "thousand": 1e3, "m": 1e6, "million": 1e6}.get((m[2] or "").lower(), 1)


def goals(text):
    """[(amount a month or None when no period is given, the amount, its currency)] the member states as their own."""
    out = []
    for m in _GOAL.finditer(text or ""):
        start = max((text.rfind(c, 0, m.start()) for c in ".!?\n,;"), default=-1) + 1
        if _OTHERS.search(m[0] if re.match(r"(?:my|our)\s+own\b", m[0], re.I) else text[start:m.end()]): continue   # "my client's target is ..."
        raw = m["g"] or m["g2"] or m["g3"]; per = next((m[k] for k in ("gp", "gpw", "gq", "gqw", "gr", "grw") if m[k]), None)
        out.append((_UNIT[per.lower()] if per else None, _value(raw), raw.strip()[0]))
    return out


def _options(s):
    """Every "N clients at £X" in the sentence, and the "or N at £X" after one, in order."""
    main = list(_PAIR.finditer(s))
    return sorted(main + [m for m in _ALT.finditer(s) if main and not any(p.start() <= m.start() < p.end() for p in main)], key=lambda m: m.start())


def _alternatives(s, opts):
    """Each option is another way to the same goal ("2 at £10k or 10 at £1.5k"), not a part of one total ("2 at £10k and 5 at £1k")."""
    return all(re.search(r"(?:\bor(?:\s+else)?|,|\beither)\s*$", s[a.end():b.start()], re.I) and not re.search(r"\b(?:and|plus|then)\b|\+", _DEAL_PLUS.sub(" ", s[a.start():b.start()]), re.I)
               for a, b in zip(opts, opts[1:])) and (len(opts) < 2 or bool(re.search(r"\bor\b", s[opts[0].end():opts[-1].start()], re.I)))


def _without(s, opts, k):
    """The sentence without option k and the "or" that joined it."""
    end = re.search(r",\s|;|\s+or\s|[.!?]?\s*$", s[opts[k].end():]); stop = opts[k].end() + end.start()
    if k: return re.sub(r"[\s,]*(?:\bor\b)?\s*$", "", s[:opts[k].start()], flags=re.I) + s[stop:]
    return s[:opts[k].start()] + s[opts[1].start():]


def _count(x): return _WORD.get(x.lower()) or int(x.replace(",", ""))


def _fixed(sentence, goal):
    """The sentence with each count that cannot be right corrected, or None when a total in it was built on the wrong count."""
    unit, amount, cur = goal; out, last, wrong = [], 0, []
    opts = _options(sentence)
    for k, m in enumerate(opts):
        if m["x"].strip()[0] != cur: continue
        price = _value(m["x"]); per = m["xp"] or m["xpw"]; n = _count(m["n"])
        if not price or not n: continue
        need = amount
        if per and unit: need, price = amount * unit, price * _UNIT[per.lower()]   # both to a month
        elif per and not unit: continue
        elif unit and unit != 1.0: need = amount if unit * 12 == 1 and re.search(r"\b(?:year|yr|annual\w*|annum)\b", sentence, re.I) else amount * unit
        if n * price >= need and (n - 1) * price < need: continue
        if _EXTRA.match(sentence[m.end():]):   # a fixed price plus a share: the share is unknown, so a count can't be checked against it
            if len(opts) > 1: return _fixed(_without(sentence, opts, k), goal)
            continue
        right = math.ceil(round(need / price, 6))
        who = m["who"]; who = re.sub(r"s$", "", who) if right == 1 or not who else who if who.lower().endswith("s") else who + "s"
        tail = sentence[m.end("who"):m.end()]
        if right == 1: tail = re.sub(r"\s+(?:each|apiece)\b", "", tail, flags=re.I)
        out += [sentence[last:m.start()], f"{right} {who}{tail}" if who else f"{right}{tail}"]; last = m.end(); wrong.append(n * price)
    if not wrong: return sentence
    new = "".join(out) + sentence[last:]
    left = [_value(x[0]) for x in re.finditer(_AMT, sentence[last:])]
    return None if any(abs(v - w) < 1 for v in left for w in wrong) else new   # "4 clients at £10k, so £40k": the total goes with it


def fix(text, asked=""):
    """`text` with every wrong count for the member's own goal put right. One goal only: with two, which one a sentence means is a guess."""
    if not text or not _PAIR.search(text): return text
    out = []
    mine = goals(asked)
    for s in _SENT.split(text):
        here = goals(s) or mine
        if not _PAIR.search(s) or not here or len({(g[0], g[1]) for g in here}) != 1 or not _NEEDS.search(s) or _PARTIAL.search(_DEAL_PLUS.sub(r"\1 ", s)) or _OTHERS.search(s) or s.rstrip().endswith("?") or not _alternatives(s, _options(s)):
            out.append(s); continue
        if not goals(s) and not re.search(r"\b(?:goal|target|that|this|it|you)\b", s, re.I): out.append(s); continue
        new = _fixed(s, here[0])
        if new is None: new = "\n" if s.endswith("\n") else ""
        out.append(new)
    return re.sub(r"\n{3,}", "\n\n", "".join(out)).strip() if "".join(out) != text else text


_LABELLED = re.compile(r"\b(?:example\s+(?:price|figure|number)|if\s+you\s+(?:charged?|price|sold|sell)|say\s+[£$€]|hypothetical|illustrat\w+|you\s+could\s+charge)", re.I)


def priced(text, asked=""):
    """The reply works out the member's own goal with a price per client in it."""
    return bool(text and _PAIR.search(text) and (goals(asked) or goals(text)))


def label(text, asked="", known="", proof=None):
    """A price for each client that the member never gave is called an example, once, after the sentence that uses it."""
    have = {_value(m[0]) for m in re.finditer(_AMT, known or "")}
    if proof is not None: have |= {v for (v, _u), src in proof.facts.items() if src & {"member_said", "saved_profile", "tool_result"} and v not in proof.foreign}
    if not priced(text, asked) or _LABELLED.search(text): return text
    parts = _SENT.split(text)
    for i, s in enumerate(parts):
        if not _PAIR.search(s) or not _NEEDS.search(s) or _OTHERS.search(s) or s.rstrip().endswith("?") or not (goals(s) or re.search(r"\b(?:goal|target|that|this|it|you)\b", s, re.I)): continue
        share = lambda m, s=s: re.match(r"\s*\+\s*\d[\d.]*\s?%", s[m.end():])
        new = list(dict.fromkeys(m["x"].strip() + (re.sub(r"^\s*\+\s*", " + ", share(m)[0]) if share(m) else "") for m in _options(s) if _value(m["x"]) not in have))
        if not new: continue
        body = s.rstrip(); body = re.sub(r",\s*for example(?=[.!]?$)", "", body)
        names = new[0] if len(new) == 1 else ", ".join(new[:-1]) + " and " + new[-1]
        note = f"({names} is an example price, not one you've given me.)" if len(new) == 1 else f"({names} are example prices, not ones you've given me.)"
        parts[i] = body + ("" if body[-1:] in ".!:" else ".") + " " + note + s[len(s.rstrip()):]
        return "".join(parts)
    return text
