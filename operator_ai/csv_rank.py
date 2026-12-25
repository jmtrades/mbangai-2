"""Which campaign has the highest ROAS? Worked out here from the rows of the file, in Decimal, one line per campaign. The writer is given the ranking and
its text is checked against it: a different winner, or a different ROAS or cost per lead for a campaign, is replaced with the worked-out one."""
import re
from decimal import Decimal, InvalidOperation

_CODES = "gbp|usd|eur|sek|nok|dkk|chf|cad|aud|nzd|aed|zar|inr|sgd"
_SYMBOL = {"\u00a3": "GBP", "$": "USD", "\u20ac": "EUR"}
_NAMES = ("campaign name", "campaign", "campaigns", "ad set name", "ad set", "adset name", "adset", "ad group", "ad name", "ad", "creative", "channel", "platform", "source", "offer", "product")
_COUNTS = {"leads": r"(?:total )?leads|results|sign ?ups", "clicks": r"(?:link )?clicks(?: \(all\))?", "impressions": r"impressions"}
_RANK = re.compile(r"\b(?:which|best|worst|highest|lowest|cheapest|top|bottom|strongest|weakest|rank\w*|compare|comparison|breakdown|winn(?:er|ing)|los(?:er|ing)|scale|kill|cut|"
                   r"(?:per|each|every|by)\s+(?:campaign|ad\s?set|ad|channel|platform|source|creative))\b", re.I)
_DAY = re.compile(r"\b(?:which|best|worst|highest|lowest)\s+(?:day|date)\b", re.I)
_METRIC = {"roas": ("ROAS", re.compile(r"\broas\b|\breturn(?:\s+on\s+ad\s+spend)?\b", re.I)), "cpl": ("CPL", re.compile(r"\bcpl\b|\bcost\s+per\s+lead\b|\bcheapest\s+leads?\b", re.I)),
           "cpc": ("CPC", re.compile(r"\bcpc\b|\bcost\s+per\s+click\b", re.I)), "ctr": ("CTR", re.compile(r"\bctr\b|\bclick[- ]through\b", re.I))}
_UP = {"roas": True, "ctr": True, "cpl": False, "cpc": False}   # is a bigger number better?
_WORD = re.compile(r"\b(?:(?P<hi>highest)|(?P<lo>lowest)|(?P<best>best|top|strongest|winner|winning|leading|cheapest|most\s+profitable)|(?P<worst>worst|weakest|poorest|least\s+profitable))\b", re.I)


def plain(name):
    """("spend", "GBP") for "spend_gbp", "GBP spend", "Spend (GBP)" and "Spend (\u00a3)"."""
    t = " ".join(re.sub(r"[_\-]+", " ", (name or "").strip()).split()); code = ""
    m = re.search(rf"\s*\(?\s*\b({_CODES})\b\s*\)?$|\s*\(?\s*([\u00a3$\u20ac])\s*\)?$|^\(?\s*({_CODES})\s*\)?\s+(?=\S)", t, re.I)
    if m and (t[:m.start()] + t[m.end():]).strip():
        code = (m.group(1) or _SYMBOL.get(m.group(2) or "", "") or m.group(3) or "").upper(); t = (t[:m.start()] + t[m.end():]).strip()
    return t.lower(), code


def label_column(fields, ask=""):
    """The column that names each row: the one the question names, else campaign before ad set before ad and so on."""
    named = {plain(f)[0]: f for f in reversed(fields)}
    asked = next((n for n in ("ad set name", "ad set", "adset name", "adset", "ad name", "channel", "platform", "source", "creative", "offer", "product")
                  if n in named and re.search(r"\bwhich\s+" + n.replace(" name", "").replace("ad set", r"ad\s?set") + r"\b", ask or "", re.I)), None)
    return named.get(asked) or next((named[n] for n in _NAMES if n in named), None)


def count_columns(fields):
    out = {}
    for f in fields:
        for k, rx in _COUNTS.items():
            if k not in out and re.fullmatch(rx, plain(f)[0]): out[k] = f
    return out


def whole(v):
    s = (v or "").strip().replace(",", "")
    try: return Decimal(s) if re.fullmatch(r"\d+(?:\.\d+)?", s) else None
    except InvalidOperation: return None


def group(rows, name_col, counts, spend, revenue):
    """rows: [(raw row, spend, revenue or None)] -> one dict per campaign, a repeated campaign summed, in file order."""
    out = {}
    for r, x, y in rows:
        name = " ".join(r[name_col].split())
        if not name: return []
        g = out.setdefault(name.casefold(), {"name": name, "spend": Decimal(0), "revenue": Decimal(0) if revenue else None, **{k: Decimal(0) for k in counts}})
        g["spend"] += x
        if revenue: g["revenue"] += y
        for k, col in counts.items():
            n = whole(r[col])
            g[k] = None if n is None or g[k] is None else g[k] + n
    for g in out.values():
        s = g["spend"]; get = lambda k, g=g: g.get(k) or None
        g["roas"] = g["revenue"] / s if revenue and s else None
        g["cpl"] = s / g["leads"] if get("leads") and s else None
        g["cpc"] = s / g["clicks"] if get("clicks") and s else None
        g["ctr"] = 100 * g["clicks"] / g["impressions"] if get("clicks") is not None and get("impressions") else None
    return list(out.values())


def show(metric, v, unit):
    return f"{v:.2f}x" if metric == "roas" else f"{v:.2f}%" if metric == "ctr" else f"{unit}{v:,.2f}"


def ends(groups, metric):
    """(names with the highest value, that value, names with the lowest value, that value). Ties are named together, to the penny shown."""
    have = [(round(g[metric], 2), g["name"]) for g in groups if g.get(metric) is not None]
    if not have: return None
    hi, lo = max(v for v, _ in have), min(v for v, _ in have)
    return [n for v, n in have if v == hi], hi, [n for v, n in have if v == lo], lo


def _join(names): return names[0] if len(names) == 1 else ", ".join(names[:-1]) + " and " + names[-1]


def best_line(groups, metric, unit, high):
    e = ends(groups, metric)
    if not e: return ""
    names, v = (e[0], e[1]) if high else (e[2], e[3])
    return f"{'Highest' if high else 'Lowest'} {_METRIC[metric][0]}: {_join(names)} {show(metric, v, unit)}" + (" (tied)" if len(names) > 1 else "")


def table(groups, unit, label="Campaign"):
    """The ranked table and the lines under it."""
    if len(groups) < 2: return ""
    has = lambda k: any(g.get(k) is not None for g in groups)
    by = next((m for m in ("roas", "cpl", "cpc") if has(m)), None)
    if not by: return ""
    rows = sorted(groups, key=lambda g: (g[by] is None, -(g[by] or 0) if _UP[by] else (g[by] or 0)))
    cell = lambda v, m: "n/a" if v is None else show(m, v, unit)
    cols = [(label, lambda g: g["name"].replace("|", "/")), ("Spend", lambda g: f"{unit}{g['spend']:,.2f}")]
    if has("leads"): cols += [("Leads", lambda g: "n/a" if g["leads"] is None else f"{g['leads']:,.0f}"), ("CPL", lambda g: cell(g["cpl"], "cpl"))]
    if has("clicks"): cols.append(("CPC", lambda g: cell(g["cpc"], "cpc")))
    if has("ctr"): cols.append(("CTR", lambda g: cell(g["ctr"], "ctr")))
    if has("revenue"): cols += [("Revenue", lambda g: f"{unit}{g['revenue']:,.2f}"), ("ROAS", lambda g: cell(g["roas"], "roas"))]
    out = ["| " + " | ".join(c for c, _ in cols) + " |", "|" + " --- |" * len(cols)] + ["| " + " | ".join(f(g) for _, f in cols) + " |" for g in rows]
    lines = [x for x in (best_line(groups, "roas", unit, True), best_line(groups, "cpl", unit, False)) if x]
    no_spend = [g["name"] for g in groups if not g["spend"]]; no_leads = [g["name"] for g in groups if g["spend"] and "leads" in g and not g["leads"]]
    if no_spend: lines.append(f"Left out of the ranking, no spend: {_join(no_spend)}")
    if no_leads: lines.append(f"No cost per lead, no leads: {_join(no_leads)}")
    return "\n".join(out) + "\n\n" + "\n\n".join(lines)


def asks_ranking(text): return bool(_RANK.search(_DAY.sub(" ", text or "")))


# ---- the writer's own words, held against the ranking
_PART = re.compile(r"(?<=[.!?])(?=\s+[\"'*_(]*[A-Z0-9])|(?<=\n)")


def _mentioned(s, groups):
    """The campaigns a sentence names, in full or by the words only that campaign has ("Cold Traffic")."""
    low = " " + " ".join(re.findall(r"\w+", s.lower())) + " "
    toks = {g["name"]: re.findall(r"\w+", g["name"].lower()) for g in groups}
    often = {}
    for t in toks.values():
        for w in set(t): often[w] = often.get(w, 0) + 1
    hits = {}
    for n, t in toks.items():
        own = [w for w in t if often[w] == 1] or [w for w in t if often[w] < len(toks)]
        short = bool(own) and " " + " ".join(own) + " " in low and (len(own) > 1 or bool(re.search(rf"\b{re.escape(own[0].capitalize())}\b|\b{re.escape(own[0].upper())}\b", s)))   # one plain word ("leads") counts only as a name
        if " " + " ".join(t) + " " in low or short: hits[n] = set(own)
    return [n for n, own in hits.items() if not any(own < other for m, other in hits.items() if m != n)]   # "Cold" inside "Cold UK" is the longer one


def correct(text, groups, unit, ask=""):
    """The text with every wrong winner and every wrong per-campaign ROAS or CPL put right."""
    if len(groups) < 2 or not text: return text
    wanted = next((m for m, (_, rx) in _METRIC.items() if rx.search(ask or "")), None); out, said = [], set()
    for s in _PART.split(text):
        if s.lstrip().startswith("|"): out.append(s); continue
        names = _mentioned(s, groups); w = _WORD.search(s)
        metric = next((m for m, (_, rx) in _METRIC.items() if rx.search(s)), None) or (wanted if w and (w["best"] or w["worst"]) else None)
        if names and w and metric and ends(groups, metric):
            high = bool(w["hi"]) or (bool(w["best"]) and _UP[metric]) or (bool(w["worst"]) and not _UP[metric])
            e = ends(groups, metric); right = e[0] if high else e[2]
            if not set(names) & set(right):
                line = best_line(groups, metric, unit, high)
                if line not in said: said.add(line); out.append(re.match(r"\s*(?:[-*\u2022]\s+|\d+[.)]\s+)?", s)[0] + line + "." + ("\n" if s.endswith("\n") else ""))
                elif s.endswith("\n"): out.append("\n")
                continue
        if len(names) == 1:
            g = next(g for g in groups if g["name"] == names[0])
            for m, rx in (("roas", r"(\bROAS\b\s*(?:is|was|of|at|=|:|\()?\s*(?:of\s+)?)(\d+(?:\.\d+)?)(x\b)?"), ("roas", r"()(\d+(?:\.\d+)?)(x\s+ROAS\b)")):
                if g[m] is not None:
                    s = re.sub(rx, lambda k, g=g, m=m: k[0] if abs(Decimal(k[2]) - g[m]) <= Decimal("0.051") else k[1] + f"{g[m]:.2f}" + (k[3] or "x"), s, flags=re.I)
        out.append(s)
    return "".join(out)
