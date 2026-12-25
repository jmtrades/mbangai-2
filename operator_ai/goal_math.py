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
# another way to get there in the same sentence, with no word for who: "... or 10 at the £1.5k + 10% rev-share structure"
_ALT = re.compile(rf"(?P<pre>(?:,\s*(?:or\s+)?|\s+or\s+|\s*/\s*)(?:about\s+|around\s+|just\s+|maybe\s+)?)(?P<n>{_N})\s+(?P<who>)(?:at|paying|on|x|×|@|worth)\s+(?:the\s+|an?\s+)?(?P<x>{_AMT})(?P<each>\s+(?:each|apiece))?" + _PER.format("xp"), re.I)
_SHARE = re.compile(r"(?<=[\dkKmMhdr])\s*(?:\+|plus|and)\s*(?:an?\s+)?\d+(?:\.\d+)?\s?%(?:\s+(?:of\s+[\w-]+|rev(?:enue)?[- ]share|commission|performance|of\s+(?:ad\s+)?spend|profit\s+share))?", re.I)   # part of a price, not of the goal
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


def _count(x): return _WORD.get(x.lower()) or int(x.replace(",", ""))


def _fixed(sentence, goal):
    """The sentence with each count that cannot be right corrected, or None when a total in it was built on the wrong count."""
    unit, amount, cur = goal; out, last, wrong = [], 0, []
    for m in _PAIR.finditer(sentence):
        if m["x"].strip()[0] != cur: continue
        price = _value(m["x"]); per = m["xp"] or m["xpw"]; n = _count(m["n"])
        if not price or not n: continue
        need = amount
        if per and unit: need, price = amount * unit, price * _UNIT[per.lower()]   # both to a month
        elif per and not unit: continue
        elif unit and unit != 1.0: need = amount if unit * 12 == 1 and re.search(r"\b(?:year|yr|annual\w*|annum)\b", sentence, re.I) else amount * unit
        if n * price >= need and (n - 1) * price < need: continue
        right = math.ceil(round(need / price, 6))
        who = m["who"]; who = re.sub(r"s$", "", who) if right == 1 else who if who.lower().endswith("s") else who + "s"
        tail = sentence[m.end("who"):m.end()]
        if right == 1: tail = re.sub(r"\s+(?:each|apiece)\b", "", tail, flags=re.I)
        out += [sentence[last:m.start()], f"{right} {who}{tail}"]; last = m.end(); wrong.append(n * price)
    if not wrong: return sentence
    new = "".join(out) + sentence[last:]
    left = [_value(x[0]) for x in re.finditer(_AMT, sentence[last:])]
    return None if any(abs(v - w) < 1 for v in left for w in wrong) else new   # "4 clients at £10k, so £40k": the total goes with it


def _options(s):
    """Every "N clients at £X" in one sentence, in order, or [] when they are not alternatives ("2 at £5k and 5 at £1k" is a sum)."""
    first = _PAIR.search(s)
    if not first: return []
    got = [first]; at = first.end()
    while True:
        a, p = _ALT.search(s, at), _PAIR.search(s, at)
        m = min((x for x in (a, p) if x), key=lambda x: x.start("n"), default=None)
        if not m: break
        gap = s[at:m.start("n")]
        if not re.search(r"\bor\b|/", gap, re.I) and not (gap.strip(" ") == "," and re.search(r"\bor\b", s[m.end():], re.I)): return []
        if re.search(r"\b(?:and|then)\b", gap, re.I): return []
        got.append(m); at = m.end()
    return got


def _checked(sentence, goal):
    """A sentence with alternatives: a wrong count is put right, an option that can't be checked safely goes. None: nothing is left of it."""
    unit, amount, cur = goal; opts = _options(sentence); parts, who, wrong = [], "clients", []
    for i, m in enumerate(opts):
        who = m["who"] or who; end = len(sentence.rstrip().rstrip(".!")) if i == len(opts) - 1 else opts[i + 1].start("pre") if "pre" in opts[i + 1].groupdict() else opts[i + 1].start()
        body = sentence[m.end("n"):end]; share = bool(_SHARE.match(sentence, m.end("x")) or _SHARE.match(sentence, m.end()))
        same = m["x"].strip()[0] == cur; per = m["xp"] or m["xpw"]; n = _count(m["n"]); price = _value(m["x"]); need = amount
        if per and unit: need, price = amount * unit, price * _UNIT[per.lower()]
        elif unit and unit != 1.0: need = amount if unit * 12 == 1 and re.search(r"\b(?:year|yr|annual\w*|annum)\b", sentence, re.I) else amount * unit
        if not same or not price or not n or (per and not unit): parts.append(None); continue
        if n * price >= need and (n - 1) * price < need: parts.append((m["n"], body)); continue
        if n * price < need and share: parts.append(None); continue   # the share on top may or may not cover the rest
        right = math.ceil(round(need / price, 6)); wrong.append(n * price)
        if m["who"]:
            w = re.sub(r"s$", "", m["who"]) if right == 1 else m["who"] if m["who"].lower().endswith("s") else m["who"] + "s"
            body = body.replace(m["who"], w, 1)
        if right == 1: body = re.sub(r"\s+(?:each|apiece)\b", "", body, count=1, flags=re.I)
        parts.append((str(right), body))
    keep = [p for p in parts if p]
    if not keep: return None
    n, body = keep[0]
    if not re.match(rf"\s+{_PEOPLE}\b", body, re.I): body = f" {who if n not in ('1', 'one') else re.sub(r's$', '', who)}" + body
    bare = lambda b: re.sub(r"(?:\s*,)?(?:\s+or)?\s*$", "", b, flags=re.I)
    said = [n + bare(body)] + [n + bare(b) for n, b in keep[1:]]
    end = len(sentence.rstrip().rstrip(".!"))
    new = sentence[:opts[0].start()] + (" or ".join(said) if len(said) < 3 else ", ".join(said[:-1]) + " or " + said[-1]) + sentence[end:]
    if any(abs(_value(x[0]) - w) < 1 for x in re.finditer(_AMT, sentence[opts[-1].end():]) for w in wrong): return None
    return new


# a price nobody but us put forward, in the language of the reply
_EXAMPLES = {"en": ("an example price", "example prices"), "sv": ("ett exempelpris", "exempelpriser"), "da": ("en eksempelpris", "eksempelpriser"), "no": ("en eksempelpris", "eksempelpriser"),
             "de": ("ein Beispielpreis", "Beispielpreise"), "nl": ("een voorbeeldprijs", "voorbeeldprijzen"), "fr": ("un prix d’exemple", "des prix d’exemple"), "es": ("un precio de ejemplo", "precios de ejemplo"),
             "it": ("un prezzo di esempio", "prezzi di esempio"), "pt": ("um preço de exemplo", "preços de exemplo"), "fi": ("esimerkkihinta", "esimerkkihintoja"), "pl": ("przykładowa cena", "przykładowe ceny")}
_MARKED = re.compile(r"\b(?:for\s+example|example|e\.g\.|say|hypothetical\w*|illustrat\w+|if|suppose|imagine|one\s+option)\b|exempel|eksempel|Beispiel|voorbeeld|exemple|ejemplo|esempio|exemplo|esimerk|przykład", re.I)
_BUYERS = r"(?:kunder|klienter|Kunden|Klienten|klanten|clients?|clientes|clienti|asiakas\w*|klient\w*)"
_ABROAD = re.compile(rf"(?<![\w.,])\d{{1,4}}\s+{_BUYERS}\b[^.!?\n]{{0,25}}?(?P<x>{_AMT}|\d[\d ., ]*\s?(?:€|kr|SEK|DKK|NOK|zł|EUR|GBP|USD)(?!\w))", re.I)


def label_examples(text, asked, proof=None):
    """In a sentence about reaching the member's goal, a price they never gave is marked once as an example. The sentence itself is kept as it is."""
    if not text or not (_PAIR.search(text) or _ABROAD.search(text)): return text
    from . import claim_check, translate
    known = (asked or "") + "\n" + claim_check.WORKED.get()
    if proof is not None:
        if callable(proof.past): proof.past = proof.past()
        known += "\n" + "\n".join(t for t in (proof.past or ((),))[0] if t)
    digits = lambda t: {float(re.sub(r"\D", "", d)) for d in re.findall(r"\d[\d.,\u00a0 ]*\d{3}(?!\d)|\d{3,}", t)}
    flat = lambda x: {round(_value(x), 2)} if re.match(_CUR, x) else digits(x)
    have = {round(_value(m[0]), 2) for m in re.finditer(_AMT, known)} | digits(known); mine = bool(goals(asked)); out, done = [], False
    for s in _SENT.split(text):
        new = [m["x"] for rx in (_PAIR, _ALT, _ABROAD) for m in rx.finditer(s) if not flat(m["x"]) & have]
        aim = goals(s) or mine and (_NEEDS.search(s) or _ABROAD.search(s)) and re.search(r"\b(?:goal|target|that|this|it|you|m[åa]l|ziel|doel|objectif|objetivo|meta|obiettivo|tavoite\w*|cel\w*)\b", s, re.I)
        if done or not new or not aim or _MARKED.search(s) or _OTHERS.search(s) or s.rstrip().endswith("?"): out.append(s); continue
        done = True; one, many = _EXAMPLES.get(translate.detect(text) or "en", _EXAMPLES["en"])
        body = s.rstrip(); tail = s[len(body):]; stop = re.search(r"[.!:]+$", body); cut = stop.start() if stop else len(body)
        out.append(f"{body[:cut]} ({one if len(set(new)) == 1 else many}){body[cut:]}{tail}")
    return "".join(out)


def fix(text, asked=""):
    """`text` with every wrong count for the member's own goal put right. One goal only: with two, which one a sentence means is a guess."""
    if not text or not _PAIR.search(text): return text
    out = []
    mine = goals(asked)
    for s in _SENT.split(text):
        here = goals(s) or mine
        plain = _SHARE.sub("", s); many = len(_options(s)) > 1
        if many: plain = re.sub(r"\beither\s+", "", plain, flags=re.I)
        if not _PAIR.search(s) or not here or len({(g[0], g[1]) for g in here}) != 1 or not _NEEDS.search(s) or _PARTIAL.search(plain) or _OTHERS.search(s) or s.rstrip().endswith("?") or (len(_PAIR.findall(s)) > 1 and not many):
            out.append(s); continue
        if not goals(s) and not re.search(r"\b(?:goal|target|that|this|it|you)\b", s, re.I): out.append(s); continue
        new = _checked(s, here[0]) if many else _fixed(s, here[0])
        if new is None: new = "\n" if s.endswith("\n") else ""
        out.append(new)
    return re.sub(r"\n{3,}", "\n\n", "".join(out)).strip() if "".join(out) != text else text
