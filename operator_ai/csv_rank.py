"""Item 4: which campaign in an uploaded sheet has the highest ROAS is worked out here, never by the writer. The totals were exact and the
campaign named as the best one was wrong (6.67x instead of 12x), because the ranking was left to the model."""
import csv
import io
import re
from decimal import ROUND_HALF_UP, Decimal, InvalidOperation

CODES = "GBP|USD|EUR|AUD|CAD|NZD|CHF|SEK|NOK|DKK|PLN|AED|ZAR|INR|SGD|HKD|JPY"
_SIGN = {"£": "GBP", "$": "USD", "€": "EUR"}
SPEND = r"(?:total )?(?:amount spent|ad spend|spend|cost)"
REVENUE = r"(?:total )?(?:revenue|sales value|purchases? conversion value)"
CLOSES = r"(?:total )?(?:closes|closed(?: deals| customers| sales)?|sales|customers|purchases)"
LEADS = r"(?:total )?leads"
CLICKS = r"(?:link )?clicks"
VIEWS = r"impressions"
NAMES = (r"(?:ad |creative )?angle(?: name)?", r"campaigns?(?: name)?", r"ad ?set(?: name)?", r"ad(?: name)?|creative(?: name)?")
_UNIT = rf"(?:{CODES}|[£$€])"
TOTAL_ROW = re.compile(
    r"(?:(?:grand\s+|overall\s+)?totals?|sub[ -]?totals?|summary|average|avg\.?|mean|all campaigns)"
    rf"(?:\s*:?(?:\s*\(\s*({_UNIT})\s*\)|\s*\[\s*({_UNIT})\s*\]|(?:\s*[:–—-]\s*|\s+(?:in\s+)?)({_UNIT})))?\s*:?"
    # Export footnotes and VAT qualifiers are still part of the footer label.
    r"(?:\s+(?:incl\.?|including|excl\.?|excluding)\s+VAT)?"
    r"(?:\s*(?:[*†‡]{1,3}|\[\d{1,3}\]|[–—-]))?",
    re.I,
)
RANK_ASK = re.compile(r"\b(?:which|what|top|best|worst|highest|lowest|strongest|weakest|rank\w*|compare|per|by|each|every)\b[^.?!\n]{0,60}\b(?:campaigns?|ad ?sets?|ads?|creatives?)\b"
                      r"|\b(?:campaigns?|ad ?sets?|ads?|creatives?)\b[^.?!\n]{0,40}\b(?:best|worst|highest|lowest|strongest|weakest|ranked|ranking)\b", re.I)
RATE_ASK = re.compile(r"\b(?:cpl|cac|cpa|cost per acquisition|cost per lead|total leads|how many leads)\b", re.I)


def base(name):
    """'spend_gbp' -> ('spend', 'GBP'); 'Amount spent (GBP)' -> ('amount spent', 'GBP'); 'gbp_spend' and 'Spend £' too."""
    s = re.sub(r"[_\s]+", " ", str(name or "").strip().strip("\ufeff")).strip()
    for rx in (rf"(?P<n>.+?) ?\((?P<c>[A-Za-z]{{3}}|[£$€])\)", rf"(?P<n>.+?) (?P<c>{CODES}|[£$€])", rf"(?P<c>{CODES}) (?P<n>.+)", r"(?P<n>.+?)(?P<c>[£$€])"):
        m = re.fullmatch(rx, s, re.I)
        if m: return m["n"].strip().lower(), _SIGN.get(m["c"], m["c"].upper())
    return s.lower(), ""


def column(fields, pattern):
    """The one column with this meaning, None without one. Two of them ("spend_gbp", "spend_usd") is a ValueError: no guess."""
    hits = [k for k in fields if re.fullmatch(pattern, base(k)[0], re.I)]
    if len(hits) > 1: raise ValueError("Ambiguous column")
    return hits[0] if hits else None


def _maybe(fields, pattern):
    try: return column(fields, pattern)
    except ValueError: return None


def number(s):
    s = (s or "").strip()
    negative = s.startswith("-")
    if negative: s = s[1:].strip()
    s = re.sub(rf"\s+(?:{CODES})$", "", s, flags=re.I)
    if not re.fullmatch(r"[$£€]?\s?(?:\d{1,3}(?:,\d{3})+|\d+)(?:\.\d+)?", s): raise ValueError("not a number")
    return (-1 if negative else 1) * Decimal(s.lstrip("$£€ ").replace(",", ""))


def leads(text, pattern=LEADS):
    """Total leads over the detail rows, None when the sheet has no complete leads column."""
    try:
        data = csv.DictReader(io.StringIO(text.lstrip("\ufeff")), strict=True); fields = data.fieldnames or []
        col = _maybe(fields, pattern)
        if not col: return None
        return sum((number(r[col]) for r in data if not _is_total(r)), Decimal(0))
    except (ValueError, InvalidOperation, AttributeError, KeyError, csv.Error): return None


def label_columns(fields):
    return [k for k in fields if k and any(re.fullmatch(p, base(k)[0], re.I) for p in (*NAMES, "date", "day", "reporting starts", "name", "label"))]


def _is_total(row):
    return any(TOTAL_ROW.fullmatch((row[k] or "").strip()) for k in label_columns(row))


def rows(text):
    """[{"name", "spend", "revenue", "leads", "clicks", "views", "roas", "cpl", "cpc", "ctr"}] with each campaign's rows added up first,
    highest ROAS first. A ratio with nothing to divide by is None. [] when the sheet has no campaigns or no clean figures."""
    try:
        data = csv.DictReader(io.StringIO(text.lstrip("\ufeff")), strict=True); fields = data.fieldnames or []
        name = next((c for c in (_maybe(fields, p) for p in NAMES) if c), None)
        cols = {"spend": column(fields, SPEND), "revenue": column(fields, REVENUE), "leads": _maybe(fields, LEADS), "closed": _maybe(fields, CLOSES), "clicks": _maybe(fields, CLICKS), "views": _maybe(fields, VIEWS)}
        if not name or not cols["spend"] or not cols["revenue"]: return []
        out = {}
        for r in data:
            if _is_total(r): continue
            who = " ".join(r[name].split())
            if not who: return []
            got = out.setdefault(who.casefold(), {"name": who, **{k: Decimal(0) if c else None for k, c in cols.items()}})
            for k, c in cols.items():
                if c and got[k] is not None:
                    try: got[k] += number(r[c])
                    except (ValueError, InvalidOperation):
                        if k in ("spend", "revenue"): raise
                        got[k] = None   # an empty leads cell leaves that campaign without a CPL, not the whole sheet without a ranking
    except (ValueError, InvalidOperation, AttributeError, KeyError, TypeError, csv.Error): return []
    ratio = lambda a, b, by=1: a * by / b if a is not None and b else None
    got = [{**x, "roas": ratio(x["revenue"], x["spend"]), "cpl": ratio(x["spend"], x["leads"]), "cpa": ratio(x["spend"], x["closed"]), "cpc": ratio(x["spend"], x["clicks"]), "ctr": ratio(x["clicks"], x["views"], 100)} for x in out.values()]
    return sorted(got, key=lambda x: (x["roas"] is None, -(x["roas"] or 0), x["name"]))


def _top(got, key, low=False):
    have = [x for x in got if x[key] is not None and not (key == "cpl" and not x["spend"])]
    if not have: return []
    best = (min if low else max)(round(x[key], 2) for x in have)
    return [x for x in have if round(x[key], 2) == best]


def _two(v): return f"{v.quantize(Decimal('0.01'), ROUND_HALF_UP):,}"   # 15.625 is 15.63, the way a spreadsheet shows it
def _money(v, unit): return "n/a" if v is None else unit + _two(v)
def _names(xs): return xs[0]["name"] if len(xs) == 1 else ", ".join(x["name"] for x in xs[:-1]) + " and " + xs[-1]["name"]


def report(text, unit=""):
    """The computed ranking as markdown: the winners first (ties named together), then every campaign. '' with fewer than two campaigns."""
    got = rows(text)
    if len(got) < 2: return ""
    out = []
    best, cheap = _top(got, "roas"), _top(got, "cpl", True)
    if best: out.append(f"**Highest ROAS:** {_names(best)}, {_two(best[0]['roas'])}x" + (" each (a tie)" if len(best) > 1 else ""))
    if cheap: out.append(f"**Lowest CPL:** {_names(cheap)}, {_money(cheap[0]['cpl'], unit)}" + (" each (a tie)" if len(cheap) > 1 else ""))
    cols = [("Spend", lambda x: _money(x["spend"], unit)), ("Leads", lambda x: "n/a" if x["leads"] is None else f"{x['leads']:,}"), ("CPL", lambda x: _money(x["cpl"], unit)),
            ("Clicks", lambda x: "n/a" if x["clicks"] is None else f"{x['clicks']:,}"), ("CPC", lambda x: _money(x["cpc"], unit)), ("CTR", lambda x: "n/a" if x["ctr"] is None else _two(x['ctr']) + "%"),
            ("Revenue", lambda x: _money(x["revenue"], unit)), ("ROAS", lambda x: "n/a" if x["roas"] is None else _two(x['roas']) + "x")]
    if any(x["closed"] is not None for x in got):
        cols[3:3] = [("Closed", lambda x: "n/a" if x["closed"] is None else f"{x['closed']:,}"),
                     ("CPA", lambda x: _money(x["cpa"], unit))]
    need = {"Leads": "leads", "CPL": "cpl", "Clicks": "cpc", "CPC": "cpc", "CTR": "ctr"}
    cols = [c for c in cols if c[0] not in need or any(x[need[c[0]]] is not None for x in got)]
    clean = lambda s: s.replace("|", "/")
    out += ["", "| Campaign | " + " | ".join(c for c, _ in cols) + " |", "|---|" + "---|" * len(cols)]
    out += [f"| {clean(x['name'])} | " + " | ".join(f(x) for _, f in cols) + " |" for x in got[:40]]
    dry = [x for x in got if not x["spend"]]
    none = [x for x in got if x["leads"] is not None and not x["leads"] and x["spend"]]
    notes = ([f"{_names(dry)} had no spend, so there is no ROAS for {'it' if len(dry) == 1 else 'them'}."] if dry else []) + (
        [f"{_names(none)} had no leads, so there is no CPL for {'it' if len(none) == 1 else 'them'}."] if none else [])
    return "\n".join(out + ([""] + [" ".join(notes)] if notes else []))


# ------------------------------------------------------------------ what the writer said about it
_BEST = re.compile(r"\b(?:highest|best|top|winn(?:er|ing)|strongest|leads? the|number one|most (?:efficient|profitable)|out-?performs?|came out ahead)\b", re.I)
_CHEAP = re.compile(r"\b(?:lowest|cheapest)\b[^.!?\n]{0,30}\b(?:cpl|cost per lead|leads?)\b|\b(?:cpl|cost per lead)\b[^.!?\n]{0,30}\b(?:lowest|cheapest)\b", re.I)
_SENT = re.compile(r"[^\n]*?(?:[.!?](?=\s|$)|$)[ \t]*", re.M)


def _words(name): return re.findall(r"\w+", name.casefold())


def _named(sentence, got):
    """The campaign a sentence is about: by its own words ("Cold Traffic"), the longest match first."""
    shared = set.intersection(*(set(_words(x["name"])) for x in got)) if len(got) > 1 else set()
    said = set(_words(sentence)); hits = []
    for x in got:
        own = [w for w in _words(x["name"]) if w not in shared] or _words(x["name"])
        if all(w in said for w in own): hits.append((len(own), x))
    return [x for n, x in hits if n == max(k for k, _ in hits)]


def fix(reply, texts):
    """The writer's text without a sentence that calls the wrong campaign the best one. -> (text, changed)"""
    original = reply
    for sheet in texts:
        total, leads_n, closed = (leads(sheet, p) for p in (SPEND, LEADS, CLOSES))
        if total and leads_n and closed is not None and closed != leads_n:
            cpl = _two(total/leads_n).replace(",", "")
            def relabel(m, cpl=cpl):
                if m["amount"].replace(",", "") != cpl: return m[0]
                return "Blended CPL: " + (m["unit"] or "") + m["amount"]
            reply = re.sub(r"(?i)\b(?:blended\s+)?(?:cpa|cac)\b[ \t*]*(?:[:=]|is|of)?[ \t*]*(?P<unit>[£$€]|[A-Z]{3} )?(?P<amount>\d[\d,]*\.\d{2})(?!\d)", relabel, reply or "")
    got = [x for t in texts for x in rows(t)]
    if len(got) < 2: return reply, reply != original
    best, cheap = [x["name"] for x in _top(got, "roas")], [x["name"] for x in _top(got, "cpl", True)]
    def keep(m):
        s = m[0]
        if not s.strip(): return s
        low = bool(_CHEAP.search(s))
        if not low and not _BEST.search(s): return s
        named = [x["name"] for x in _named(s, got)]
        ok = cheap if low else best if re.search(r"\broas\b|return on ad spend", s, re.I) else best + cheap
        return "" if named and not any(n in ok for n in named) else s
    out = re.sub(r"\n{3,}", "\n\n", _SENT.sub(keep, reply or "")).strip()
    return out, out != (original or "").strip()
