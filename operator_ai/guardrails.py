"""Guardrails applied to every piece of client-facing copy BEFORE it can enter the approval queue.
0) Banned outreach phrases from the house style guide (research/haynes_pitch_style.md, RULES 4-5).
1) Pricing/fee language (owner rule: no setup fees or pricing/fee wording in anything we produce).
2) Hype/income claims and guarantees.
3) Impersonation of named people / the course provider's personal name."""
import re

PRICING = [
    (r"\bset[\s-]?up\s+fees?\b", "setup fee"),
    (r"\bone[\s-]?(?:time|off)\s+(?:fee|payment|charge)s?\b", "one-time fee"),
    (r"\bretainers?\b", "retainer"),
    (r"\brev(?:enue)?[\s-]?share\b|\brevshare\b|\bprofit[\s-]?share\b", "revenue/profit share"),
    (r"\b(?:monthly|annual|management|onboarding|agency|service|joining|signup|sign-up|consulting|booking|deposit)\s+(?:fee|fees|charge)\b", "fee wording"),
    (r"\bfees?\b", "fee wording"),
    (r"\b(?:pricing|price\s+(?:is|of|point|tier)|our\s+price|costs?\s+(?:just|only)|per\s+month\s+(?:fee|plan)|payment\s+plans?|deposit)\b", "pricing wording"),
    (r"(?:[$£€]\s?\d[\d,.]*\s?[kKmM]?)[^.\n]{0,40}\b(?:fee|price|cost(?!\s+per\b)|invest(?:ment)?|pay|upfront|charge)\b", "money amount tied to fee/price"),
    (r"\b(?:fee|price|cost(?!\s+per\b)|invest(?:ment)?|pay|upfront|charge)\b[^.\n]{0,40}(?:[$£€]\s?\d[\d,.]*\s?[kKmM]?)", "money amount tied to fee/price"),
    (r"\b\d{1,2}\s?%\s+(?:of\s+)?(?:revenue|profit|sales|cash collected)\b", "percentage pricing"),
]
CLAIMS = [
    (r"\bguarantee[ds]?\b|\bguaranteeing\b|\brisk[\s-]?free\b|\bno[\s-]?risk\b", "guarantee"),
    (r"\b(?:we|i)\s+(?:have\s+)?(?:made|generated|added|brought\s+in|did)\s+[$£€]?\s?\d[\d,.]*\s?[kKmM]?\b[^.\n]{0,40}\bfor\s+(?:our\s+|my\s+)?(?:clients?|students?|customers?)\b", "unsourced past-result claim"),
    (r"\b(?:our|my)\s+(?:clients?|students?)\s+(?:have\s+)?(?:made|make|earned|earn|generated|added)\b", "unsourced past-result claim"),
    (r"\b(?:make|making|made|earn|earning)\s+(?:you\s+)?[$£€]\s?\d", "income claim"),
    (r"\b(?:\d+|six|seven)[\s-]?figures?\b", "income claim"),
    (r"\b(?:only|just)\s+\d+\s+spots?\s+left\b|\blast\s+chance\b", "scarcity pressure"),
]
# From research/haynes_pitch_style.md section 7 RULES 4 and 5 (banned pricing words + weak outreach phrases).
PRICING += [
    (r"\bset-up\b", "set-up wording"),
    (r"\bcost\b(?!\s+per\b)|\bcosts\b(?!\s+per\b)", "cost wording (\"cost per X\" metric is allowed)"),
    (r"\binvestment\b", "investment wording"),
    (r"\bdiscount(?:s|ed)?\b", "discount wording"),
    (r"[$£€]\s?\d[\d,.]*\s?[kKmM]?\s+to\s+start\b", "\"$X to start\""),
]
CLAIMS += [
    (r"\byou\s+will\s+(?:make|earn|add|get)\b", "'you will make' promise"),
    (r"\bproven\b", "'proven' claim"),
    (r"\bwe(?:'ve| have)\s+done\s+this\s+for\b", "unsourced past-result claim"),
]
STYLE = [
    (r"\bi'?m\s+reaching\s+out\s+because\b", "weak opener: reaching out because"),
    (r"\bi\s+was\s+impressed\s+by\b", "weak opener: impressed by"),
    (r"\bjust\s+checking\s+in\b", "needy follow-up: just checking in"),
    (r"\blet\s+me\s+know\s+your\s+thoughts\b", "vague CTA: let me know your thoughts"),
    (r"\bcircle\s+back\b", "filler: circle back"),
    (r"\bhope\s+you(?:'re|\s+are)\s+(?:well|doing\s+well)\b", "soft warm-up: hope you're well"),
    (r"\b(?:did\s+you\s+see\s+my\s+(?:last\s+)?message|bumping\s+this)\b", "needy follow-up"),
    (r"\[(?:TARGET|insert|INSERT|BRAND|Brand|X|owner)[^\]]*\]", "unfilled placeholder"),
]
NAMES = [(r"\bm\s?bang\b", "course provider personal name"), (r"\bjeremy\s+haynes\b|\bjeremy\s+ai\b", "named third party"),
         (r"\bi\s+am\s+(?:jeremy|david)\b", "impersonation")]

def scan(text):
    flags = []
    t = text or ""
    for group, rules in (("pricing", PRICING), ("claims", CLAIMS), ("style", STYLE), ("identity", NAMES)):
        for pat, label in rules:
            for m in re.finditer(pat, t, re.I):
                flags.append({"group": group, "rule": label, "match": m.group(0)[:80], "at": m.start()})
    # dedupe overlapping matches
    seen, out = set(), []
    for f in sorted(flags, key=lambda f: f["at"]):
        k = (f["group"], f["at"])
        if k in seen: continue
        seen.add(k); out.append(f)
    return out

# Outcome TARGETS ("~$55k a month is sitting in Brand's webinars") are allowed in hedged form: they are not prices/fees.
# They must be framed as a target, never a guarantee or a past result; the claims rules above catch those.

# ---- Prospect/client-facing money rule (Junior, 17 Oct 13:48) ----
# In prospect-facing copy the ONLY dollar figure allowed is the income we will ADD to their business, $10k-$100k per month.
# No price for our service, no leak-size figures, no their-offer prices, no illustrative revenue. Internal notes/maths are exempt.
ADD_MIN, ADD_MAX = 10_000, 100_000
MONEY = re.compile(r"(?:[$£€]|\busd\s?)\s?(\d[\d,]*(?:\.\d+)?)\s?(k\b|m\b|mm\b|thousand\b|million\b)?|\b(\d[\d,]*(?:\.\d+)?)\s?(k|m|thousand|million)?\s?(?:dollars|usd|bucks)\b", re.I)
PER_MONTH = re.compile(r"^[^.\n]{0,25}?(?:\ba\s+month\b|\bper\s+month\b|/\s?mo(?:nth)?\b|\bmonthly\b|\beach\s+month\b|\bevery\s+month\b|\ba\s+mo\b|\bper\s+mo\b)", re.I)
# Junior 13:51: the figure must be HEDGED, never definitive. Allowed: '~$55k a month is sitting in X', 'could add $60k a month', 'likely'.
DEFINITIVE_BEFORE = re.compile(r"(?:\b(?:we(?:'re|\s+are)\s+going\s+to\s+add|going\s+to\s+add|will\s+add|(?:it|this|that)\s+adds|adds|added|fixing\s+(?:it|this|that)\s+adds|you(?:'ll|\s+will)\s+(?:make|add|get|earn|see)|guarantee[sd]?)\b)[^.\n]{0,25}$", re.I)
DEFINITIVE_AFTER = re.compile(r"^[^.\n]{0,40}?\b(?:guaranteed|for\s+sure|will\s+be\s+added|you(?:'ll|\s+will)\s+(?:make|add|get|earn))\b", re.I)
HEDGE_BEFORE = re.compile(r"(?:~\s?$|\b(?:could|can|might|may)\s+(?:likely\s+)?add\b[^.\n]{0,15}$|\blikely\b[^.\n]{0,25}$|\b(?:roughly|around|about|potentially)\s*~?\s?$)", re.I)
HEDGE_AFTER = re.compile(r"^[^.\n]{0,30}?\b(?:is\s+(?:likely\s+|probably\s+)?sitting\s+in|(?:is\s+)?likely|could\s+be)\b", re.I)
def _value(num, unit):
    v = float(num.replace(",", "")); u = (unit or "").lower()
    return v * (1_000 if u in ("k", "thousand") else 1_000_000 if u in ("m", "mm", "million") else 1)

def money_flags(text):
    """Prospect copy: the only $ figure allowed is the income we could add, $10k-$100k a month, in hedged wording."""
    out = []
    for m in MONEY.finditer(text or ""):
        num, unit = (m.group(1), m.group(2)) if m.group(1) else (m.group(3), m.group(4))
        v = _value(num, unit)
        before, after = text[max(0, m.start() - 60):m.start()], text[m.end():m.end() + 50]
        flag = lambda why: out.append({"group": "money", "rule": f"dollar amount in prospect-facing copy ({why})", "match": m.group(0)[:80], "at": m.start()})
        if not (ADD_MIN <= v <= ADD_MAX and PER_MONTH.search(after)):
            flag("only an income figure of $10k-$100k a month is allowed"); continue
        if DEFINITIVE_BEFORE.search(before) or DEFINITIVE_AFTER.search(after):
            flag("definitive outcome wording: hedge it, e.g. '~$X a month is sitting in', 'could add', 'likely'"); continue
        if not (HEDGE_BEFORE.search(before) or HEDGE_AFTER.search(after)):
            flag("unhedged figure: use '~$X', 'could add', 'likely' or 'is sitting in'")
    return out

CLAUSE_END = re.compile(r"[,;:!?\u2014\u2013]|\.(?!\d)|\s-\s")
PLEASANTRY = re.compile(r"^\s*(?:hi|hey|hello|dear|thanks|thank you|hope|quick question|just)\b|\bhope (?:you're|you are|all is)\b|\bhappy (?:monday|friday)\b", re.I)
def opener_flags(text):
    """One-line opener (Junior/parent 14:08): the dollar figure sits in the FIRST CLAUSE of the first line, and the whole
    message carries exactly ONE dollar amount. e.g. 'Let me make Acme ~$60k a month through webinars, starting with ...' passes;
    '..., and fixing it adds $55k a month to X.' fails."""
    t = text or ""
    first = next((l for l in t.splitlines() if l.strip()), "")
    end = CLAUSE_END.search(first); clause = first[:end.start()] if end else first
    out = []
    if not MONEY.search(clause):
        out.append({"group": "money", "rule": "opener: the dollar figure must be in the first clause (e.g. 'Let me make [Brand] ~$X a month through ...')", "match": first[:80], "at": 0})
    if "?" in first:
        out.append({"group": "style", "rule": "opener: line 1 is one statement, no questions", "match": first[:80], "at": 0})
    if PLEASANTRY.search(first):
        out.append({"group": "style", "rule": "opener: no pleasantries in line 1 (lead with the figure)", "match": PLEASANTRY.search(first).group(0), "at": 0})
    n = len(MONEY.findall(t))
    if n > 1:
        out.append({"group": "money", "rule": f"opener: exactly one dollar figure allowed ({n} found)", "match": first[:80], "at": 0})
    return out

def report_flags(text):
    """Client performance reports (student -> their client) are exempt from the outreach $-rule, but every $ shown must be
    labelled DEMO data on the same line (Junior, 14:16)."""
    out = []
    for line in (text or "").splitlines():
        if MONEY.search(line) and "DEMO" not in line:
            m = MONEY.search(line); out.append({"group": "money", "rule": "report: $ figure not labelled DEMO data", "match": line[:80], "at": 0})
    return out

def check_item(meta, subject, body):
    """One place that decides which rules apply to a queued item (used on enqueue AND on approval)."""
    if meta.get("opener"):
        g = check(body, prospect=True, opener=True); g2 = check(subject, prospect=True)
        return {**g, "flags": g["flags"] + g2["flags"], "blocked": g["blocked"] or g2["blocked"]}
    return check(f"{subject}\n{body}", prospect=bool(meta.get("prospect_facing")), report=bool(meta.get("report")))

def check(text, prospect=False, opener=False, report=False):
    """Return dict(blocked: bool, flags: [...]). Pricing and identity flags block; claims flags block too (owner must rewrite).
    prospect=True adds the money rule: any dollar amount other than an 'add $10k-$100k a month' figure blocks."""
    f = scan(text)
    if prospect or opener:
        f = f + money_flags(text)
    if opener:
        f = f + opener_flags(text)
    if report:
        f = f + report_flags(text)
    f = sorted(f, key=lambda x: x["at"])
    return {"blocked": bool(f), "flags": f, "prospect_facing": bool(prospect or opener), "opener": bool(opener)}

# Invented results inside suggested fixes/rewrites (e.g. 'Last month we generated 47 booked calls for a home services client').
RESULT_PLACEHOLDER = "[insert a real, verifiable result]"
INVENTED = re.compile(r"(?:\b(?:last|this|past)\s+(?:month|week|year|quarter)\b|\brecently\b|\bin\s+\d+\s+days\b)[^.!?\n]{0,80}\b(?:we|i|our\s+(?:team|agency|clients?))\b[^.!?\n]{0,60}\b(?:generated|booked|made|got|added|helped|drove|delivered|produced|closed|scaled)\b[^.!?\n]*"
                      r"|\b(?:we|i|our\s+(?:team|agency))\s+(?:have\s+)?(?:generated|booked|made|got|added|helped|drove|delivered|produced|closed|scaled)\b[^.!?\n]{0,60}\d[^.!?\n]*"
                      r"|\b(?:helped|took)\s+(?:a|one|our)\s+[\w\s-]{0,30}client[^.!?\n]{0,40}\d[^.!?\n]*", re.I)
def strip_invented_results(text):
    """Replace any sentence-fragment that asserts a specific past result with a placeholder the student must fill truthfully."""
    return INVENTED.sub(RESULT_PLACEHOLDER, text or "")
CLAIMS.append((INVENTED.pattern, "invented past result"))

PROSPECT_AGENTS = {"sales", "webinar_ops", "ads_ops"}
PROSPECT_KINDS = {"ad copy", "outreach", "opener", "pitch"}
def is_opener(agent, kind):
    k = (kind or "").lower()
    return (agent == "sales" and (k == "reply" or k.startswith("follow-up"))) or k in ("outreach", "opener")
def is_prospect_facing(agent, kind):
    k = (kind or "").lower()
    return (agent in PROSPECT_AGENTS and not k.endswith("-change")) or k in PROSPECT_KINDS
