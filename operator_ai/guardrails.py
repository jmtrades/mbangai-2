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
    (r"(?:[$£€]\s?\d[\d,.]*\s?[kKmM]?)[^.\n]{0,40}\b(?:fee|price|cost|invest(?:ment)?|pay|upfront|charge)\b", "money amount tied to fee/price"),
    (r"\b(?:fee|price|cost|invest(?:ment)?|pay|upfront|charge)\b[^.\n]{0,40}(?:[$£€]\s?\d[\d,.]*\s?[kKmM]?)", "money amount tied to fee/price"),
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

# Outcome TARGETS ("We're going to add $40,000/month to Brand") are allowed: they are not prices/fees.
# They must be framed as a target, never a guarantee or a past result; the claims rules above catch those.

def check(text):
    """Return dict(blocked: bool, flags: [...]). Pricing and identity flags block; claims flags block too (owner must rewrite)."""
    f = scan(text)
    return {"blocked": bool(f), "flags": f}
