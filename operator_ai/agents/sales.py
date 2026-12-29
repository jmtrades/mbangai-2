"""Sales Agent: qualifies + scores an inbound lead (transparent rules), drafts reply / setter script / pre-call brief / follow-ups grounded
in the course's sales SOPs, offers call times (G21, member_booking: read from the connected calendar, else the member's own booking link,
else it says booking isn't connected; never an invented slot). Everything outgoing goes to the approval queue."""
import json, re
from .. import llm, tools, db
from ..runtime import Run

QUESTIONS = [
    {"key": "business", "q": "What do you sell and to whom?"},
    {"key": "revenue", "q": "Roughly what's your monthly revenue right now?", "type": "number"},
    {"key": "capital", "q": "Do you have capital set aside to invest in growing this (ads, team, offer)?", "options": ["yes", "some", "no"]},
    {"key": "timeline", "q": "How soon do you want to start?", "options": ["now", "1-3 months", "later"]},
    {"key": "decision", "q": "Are you the decision-maker?", "options": ["yes", "shared", "no"]},
    {"key": "bottleneck", "q": "What's the single biggest thing holding growth back?"},
]

# ------------------------------------------------------------------ qualification normaliser (one parser for every inbound-lead path)
# Used by chain.py (Meta lead-ads forms), member_lead.py (a member's own lead in chat) and the legacy sales run below.
#   * money: 1.5k = 1500, 2,500 = 2500, '£2k-5k' keeps low 2000 AND high 5000 (scored on the low end), yearly figures become monthly,
#     words work ('ten thousand', '5 grand'); 'none yet' / 'pre-revenue' is an answered zero.
#   * choices: negation ('not ready', 'not now', 'no', 'not me', 'not yet', 'maybe later') is negative or unknown, never positive.
#   * asked vs answered: an empty or non-answer ('?', 'n/a', 'prefer not to say') is UNKNOWN. Nothing is ever filled in for a missing
#     revenue / capital / timeline / decision answer: unknown stays unknown, scores 0 and caps the tier, with the reason stated.
#   * contradictions ('yes and no', 'now... maybe next year', a range typed high-to-low) are listed in the output, not resolved by guessing.
UNKNOWN = "unknown"
CORE = ("revenue", "capital", "timeline", "decision")
NON_ANSWER_RX = re.compile(r"^(?:\?+|-+|\.+|n/?a|none given|no answer|unknown|unsure|not sure|idk|i don'?t know|dunno|tbd|tbc|skip|skipped|"
                           r"prefer not to say|rather not say|pass|no comment|\s*)$", re.I)
_NEG_WORDS = r"(?:not|no|nope|nah|never|don'?t|doesn'?t|didn'?t|can'?t|cannot|couldn'?t|isn'?t|aren'?t|haven'?t|hasn'?t|won'?t|wouldn'?t|without|nor|neither)"
NEG_RX = re.compile(r"\b" + _NEG_WORDS + r"\b", re.I)
WAIT_RX = re.compile(r"\b(?:not (?:yet|now|ready|right now|at the moment|this year|for a while|until)|maybe (?:later|next (?:year|quarter|month)|one day|in the future)|later|"
                     r"someday|some day|one day|eventually|just looking|just browsing|browsing|no rush|not in a hurry|next year|in (?:6|six|9|nine|12|twelve)\+? months|"
                     r"in a year|a year or so|down the line|further down|future)\b", re.I)

def negated_at(text, start, window=16):
    """True when the words just before position `start` negate what follows ('not ready', 'no, my partner', "don't have the budget")."""
    pre = (text or "")[max(0, start - window):start]
    return bool(re.search(r"\b" + _NEG_WORDS + r"\W*(?:\w+\W+)?$", pre, re.I))

def _hits(rx, t):
    """(positive hits, negated hits) of a pattern in text."""
    pos, neg = [], []
    for m in rx.finditer(t or ""):
        (neg if negated_at(t, m.start()) else pos).append(m.group(0))
    return pos, neg

_ONES = {w: i for i, w in enumerate("zero one two three four five six seven eight nine ten eleven twelve thirteen fourteen fifteen sixteen seventeen eighteen nineteen".split())}
_TENS = {w: 10 * i for i, w in enumerate("twenty thirty forty fifty sixty seventy eighty ninety".split(), 2)}
_SCALE = {"hundred": 100, "thousand": 1000, "k": 1000, "grand": 1000, "million": 1000000, "m": 1000000, "mil": 1000000}
_NW = "|".join(list(_ONES) + list(_TENS))
_WORDNUM_RX = re.compile(r"\b(?:(?:" + _NW + r"|a|half|and|point)\s+)*(?:" + _NW + r"|a|half)(?:\s+(?:hundred|thousand|grand|million|mil|k))+\b", re.I)
def words_to_digits(t):
    """'ten thousand' -> '10000', 'five grand' -> '5000', 'two and a half k' -> '2.5k'; leaves everything else alone."""
    def conv(m):
        toks = m.group(0).lower().split(); total = cur = 0.0; frac = False
        for w in toks:
            if w in _ONES: cur = cur + _ONES[w] / 10 if frac else cur + _ONES[w]
            elif w in _TENS: cur += _TENS[w]
            elif w == "a": cur = cur or 1
            elif w == "half": cur += 0.5
            elif w == "point": frac = True
            elif w == "and": continue
            elif w in _SCALE:
                if _SCALE[w] == 100: cur = (cur or 1) * 100
                else: total += (cur or 1) * _SCALE[w]; cur = 0
        total += cur
        return f"{total:g}"
    return _WORDNUM_RX.sub(conv, t or "")

_NUM = r"[£$€]?\s?\d+(?:,\d{3})*(?:\.\d+)?"
_SUF = r"(?:\s?(?:k|m|mm|grand|thousand|million|mil|bn)\b)?"
_RANGE_RX = re.compile(r"(?P<a>" + _NUM + r")(?P<as>" + _SUF + r")\s*(?:-|–|—|to|and|or)\s*(?P<b>" + _NUM + r")(?P<bs>" + _SUF + r")", re.I)
_FIG_RX = re.compile(r"(?P<n>" + _NUM + r")(?P<s>" + _SUF + r")(?![\d.,])", re.I)
_YEARLY_RX = re.compile(r"\b(?:a|per|each|every|/)\s*(?:year|yr|annum)\b|\bannual(?:ly)?\b|\byearly\b|\bp\.?a\.?\b|\bpa\b", re.I)
_WEEKLY_RX = re.compile(r"\b(?:a|per|each|every|/)\s*(?:week|wk)\b|\bweekly\b", re.I)
_NONE_RX = re.compile(r"\b(?:none|nothing|zero|nil|pre-?revenue|not trading|no revenue|no sales|haven'?t (?:sold|made|launched|started)|not (?:yet )?(?:launched|started|live))\b", re.I)
def _scale(n, suf):
    s = (suf or "").strip().lower()
    return n * {"k": 1e3, "grand": 1e3, "thousand": 1e3, "m": 1e6, "mm": 1e6, "million": 1e6, "mil": 1e6, "bn": 1e9}.get(s, 1)
def _num(s): return float(re.sub(r"[^\d.]", "", s))
def _yearlike(n, raw): return 1990 <= n <= 2039 and "," not in raw and "." not in raw and not re.search(r"[£$€]", raw)

def parse_money(v):
    """One money answer -> {'status': answered|unknown, 'low', 'high', 'value' (= low, monthly), 'period', 'raw', 'why', 'contradiction'}.
    Never guesses: no readable figure -> unknown. A range keeps both ends; scoring uses the low end and says so."""
    out = {"status": UNKNOWN, "low": None, "high": None, "value": None, "period": "month", "raw": "" if v is None else str(v), "why": None, "contradiction": None}
    if isinstance(v, bool): return {**out, "why": "not a figure"}
    if isinstance(v, (int, float)):
        n = float(v)
        if n < 0: return {**out, "why": "negative figure", "contradiction": f"revenue given as a negative number ({v})"}
        return {**out, "status": "answered", "low": n, "high": n, "value": n}
    raw = str(v or "").strip()
    if NON_ANSWER_RX.match(raw): return {**out, "why": "not answered" if not raw else f"non-answer '{raw}'"}
    t = words_to_digits(raw.lower())
    div = 12.0 if _YEARLY_RX.search(t) else (12.0 / 52.0) if _WEEKLY_RX.search(t) else 1.0
    out["period"] = "year" if div == 12.0 else "week" if div != 1.0 else "month"
    m = _RANGE_RX.search(t)
    if m:
        a, b = _num(m.group("a")), _num(m.group("b")); sa, sb = m.group("as").strip(), m.group("bs").strip()
        if sb and not sa and a < 1000 and "," not in m.group("a"): sa = sb                     # '10-20k', '£1.5-3k': the suffix is shared
        if sa and not sb and b < 1000 and "," not in m.group("b"): sb = sa                     # '2k-5'
        lo, hi = _scale(a, sa) / div, _scale(b, sb) / div
        if lo > hi: out["contradiction"] = f"revenue range typed high to low ('{raw}'): read as {hi:,.0f}-{lo:,.0f}"; lo, hi = hi, lo
        return {**out, "status": "answered", "low": lo, "high": hi, "value": lo}
    figs = [(_scale(_num(f.group("n")), f.group("s")), f.group("n")) for f in _FIG_RX.finditer(t)]
    if len(figs) > 1: figs = [f for f in figs if not _yearlike(f[0], f[1])]                  # '10k in 2024': 2024 is a year, not money
    if not figs:
        if _NONE_RX.search(t) or (NEG_RX.search(t) and re.search(r"\b(?:revenue|income|sales|money|turnover)\b", t)):
            return {**out, "status": "answered", "low": 0.0, "high": 0.0, "value": 0.0, "why": f"stated as none ('{raw}')"}
        return {**out, "why": f"no readable figure in '{raw}'"}
    vals = sorted(f[0] / div for f in figs)
    res = {**out, "status": "answered", "low": vals[0], "high": vals[-1], "value": vals[0]}
    if len(vals) > 1 and vals[0] != vals[-1]: res["contradiction"] = f"two different figures given ('{raw}'): scored on the lower one"
    return res

def money(v):
    """Monthly revenue as a single number (the low end of a range, 0 when unknown). Kept for older callers; new code reads parse_money."""
    p = parse_money(v)
    return float(p["low"] or 0.0)

CHOICES = {
    "capital": {"options": ("yes", "some", "no"), "pos_opt": "yes", "mid_opt": "some", "neg_opt": "no",
                "pos": re.compile(r"\b(?:yes|yeah|yep|yup|ready|have (?:the |some )?(?:budget|capital|money|funds|cash)|set aside|got it|absolutely|definitely|of course|sure|funded|budget(?:ed)? for it)\b", re.I),
                "mid": re.compile(r"\b(?:some|a bit|partly|partially|a little|limited|depends|possibly|maybe|could find|stretch|tight|if (?:it|the price|the cost|it'?s) )\b", re.I),
                "neg": re.compile(r"\b(?:no|nope|nah|none|nothing|zero|nil|broke|skint|not (?:yet|now|ready|really|at the moment)|can'?t afford|no (?:budget|money|capital|funds))\b", re.I)},
    "timeline": {"options": ("now", "1-3 months", "later"), "pos_opt": "now", "mid_opt": "1-3 months", "neg_opt": "later",
                 "pos": re.compile(r"\b(?:now|asap|immediately|straight away|right away|today|tomorrow|this week|next week|this month|ready to (?:start|go|begin)|yesterday)\b", re.I),
                 "mid": re.compile(r"\b(?:1-3|1 to 3|one to three|next month|(?:in |within )?(?:1|2|3|one|two|three|a couple of|a few) months?|this quarter|next quarter|soon|(?:a )?few weeks|month or two)\b", re.I),
                 "neg": WAIT_RX},
    "decision": {"options": ("yes", "shared", "no"), "pos_opt": "yes", "mid_opt": "shared", "neg_opt": "no",
                 "pos": re.compile(r"\b(?:yes|yeah|yep|yup|me|i do|i am|i'?m|myself|sole|just me|only me|owner|founder|ceo|director|my call|i decide|it'?s mine)\b", re.I),
                 "mid": re.compile(r"\b(?:shared|partner|co-?founder|both|together|we decide|my (?:wife|husband|spouse)|business partner|board|team|jointly|with my)\b", re.I),
                 "neg": re.compile(r"\b(?:no|nope|not me|not really|someone else|my boss|my manager|not my (?:call|decision)|(?:partner|he|she|they|boss|manager|wife|husband) decides|i'?m not|isn'?t me|not the)\b", re.I)},
}

def norm_choice(v, kind):
    """One multiple-choice answer (capital / timeline / decision) typed as free text -> {'status','value','raw','why','contradiction'}.
    Negated words never count as positive ('not ready' is not 'ready'); an unreadable answer is unknown, never a default."""
    C = CHOICES[kind]
    out = {"status": UNKNOWN, "value": UNKNOWN, "raw": "" if v is None else str(v), "why": None, "contradiction": None}
    raw = str(v or "").strip().lower().replace("_", " ")
    if NON_ANSWER_RX.match(raw): return {**out, "why": "not answered" if not raw else f"non-answer '{raw}'"}
    if raw in C["options"]: return {**out, "status": "answered", "value": raw}
    pos, negpos = _hits(C["pos"], raw)
    mid, _ = _hits(C["mid"], raw)
    neg = [m.group(0) for m in C["neg"].finditer(raw)] + negpos
    if kind != "timeline": neg += [m.group(0) for m in WAIT_RX.finditer(raw) if m.group(0) not in neg]
    # 'me' inside 'no, my partner decides' etc: a positive word that is part of a negative phrase does not count
    if kind == "decision" and neg and pos and all(p in ("me", "i'm", "i am", "yes") for p in pos) and any(re.search(r"\bdecides?\b|not me|isn'?t me", n) for n in neg): pos = []
    if pos and neg:
        return {**out, "contradiction": f"{kind}: both '{pos[0]}' and '{neg[0]}' in '{raw}'", "why": "contradictory answer"}
    if pos and mid: return {**out, "status": "answered", "value": C["mid_opt"], "why": f"borderline ('{pos[0]}' and '{mid[0]}'): took the more cautious reading"}
    if pos: return {**out, "status": "answered", "value": C["pos_opt"]}
    if neg and mid and kind == "decision": return {**out, "status": "answered", "value": "no", "why": f"someone else decides ('{raw}')"}
    if neg: return {**out, "status": "answered", "value": C["neg_opt"], "why": f"negative answer ('{raw}')"}
    if mid: return {**out, "status": "answered", "value": C["mid_opt"]}
    return {**out, "why": f"could not read '{raw}'"}

def _opt(v, opts):
    """Older helper: one option value, or 'unknown'. Prefer norm_choice."""
    kind = {("yes", "some", "no"): "capital", ("now", "1-3 months", "later"): "timeline", ("yes", "shared", "no"): "decision"}.get(tuple(opts), "capital")
    return norm_choice(v, kind)["value"]

def normalise_answers(a, asked=None):
    """All four core answers normalised. `asked` = keys the form/chat actually asked (a key present in `a` counts as asked, even blank).
    Returns {'fields': {key: parsed}, 'unknown': [keys], 'contradictions': [text], 'notes': [text]}. Nothing missing is filled in."""
    a = dict(a or {}); asked = set(asked if asked is not None else (a.get("asked") or [])) | {k for k in CORE if k in a}
    if not str(a.get("decision") or "").strip():
        context = " ".join(str(a.get(k) or "") for k in ("role","title","message","notes"))
        if (re.search(r"(?i)\b(?:owner|founder|ceo|director)\b",context)
                and not re.search(r"(?i)\b(?:not|isn['’]t|report to|my boss|shared?|joint|partner|co[- ]owner|with the owner|our (?:ceo|director|owner))\b",context)
                and norm_choice(context,"decision")["value"] == "yes"):
            a["decision"] = "yes"
    out = {"fields": {}, "unknown": [], "contradictions": [], "notes": []}
    for k in CORE:
        f = parse_money(a.get(k)) if k == "revenue" else norm_choice(a.get(k), k)
        if f["status"] != "answered" and not f["contradiction"] and not str(a.get(k) or "").strip():
            f["why"] = "asked, not answered" if k in asked else "not asked"
        if f["contradiction"]: f["status"] = "contradictory"; out["contradictions"].append(f["contradiction"])
        if f["status"] != "answered": out["unknown"].append(k)
        elif f.get("why"): out["notes"].append(f"{k}: {f['why']}")
        out["fields"][k] = f
    return out

def route_lead(tier, unknown=(), contradictions=()):
    """nurture / setter / closer with the reasons stated. Hot -> closer, warm -> setter, cold -> nurture; anything unknown or contradictory
    is listed as what to ask first (never assumed)."""
    role = {"hot": "closer", "warm": "setter"}.get(tier, "nurture")
    why = [f"{tier} tier -> {role}"]
    if unknown: why.append("unanswered: " + ", ".join(unknown) + " (ask before the call; not assumed)")
    for c in contradictions: why.append("contradiction to clear up: " + c)
    return {"route": role, "role": role, "reasons": why}

def _sym():
    """next-da246 F-04: the member's OFFER currency symbol for lead and revenue figures ('' when the profile doesn't say; never guessed)."""
    try:
        from .. import member_context, workers
        code = member_context.workspace_offer_currency()
        return workers.SYMBOL.get(code, "") if code else ""
    except Exception: return ""


def score_lead(a, asked=None):
    """Transparent rule scorer over the normalised answers. Unknown or contradictory fields score 0, are listed, and keep the lead out of
    the hot tier (a hot lead has all four core answers known)."""
    from .. import settings
    a = a if isinstance(a, dict) else {}   # c87 AJ-7: hosted-form leads store answers as a list
    n = normalise_answers(a, asked); F = n["fields"]
    W = settings.get("lead_weights"); hot, warm = settings.get("hot_threshold"), settings.get("warm_threshold")
    pts, why = 0, []
    def add(v, reason): nonlocal pts; pts += v; why.append(f"{'+' if v >= 0 else ''}{v} {reason}")
    r = F["revenue"]
    if r["status"] == "answered":
        rev = r["low"]
        add(round(W["revenue"] * (1 if rev >= 10000 else .6 if rev >= 3000 else .2 if rev > 0 else 0)),
            f"monthly revenue {_sym()}{rev:,.0f}" + (f"-{_sym()}{r['high']:,.0f} (scored on the low end)" if r["high"] not in (None, rev) else ""))
    else: add(0, f"monthly revenue unknown ({r['contradiction'] or r['why']})")
    for k, table in (("capital", {"yes": 1, "some": .5, "no": 0}), ("timeline", {"now": 1, "1-3 months": .5, "later": 0}), ("decision", {"yes": 1, "shared": .5, "no": 0})):
        f = F[k]; label = {"capital": "capital to invest", "timeline": "timeline", "decision": "decision-maker"}[k]
        if f["status"] == "answered": add(round(W[k] * table.get(f["value"], 0)), f"{label}: {f['value']}" + (f" ({f['why']})" if f.get("why") else ""))
        else: add(0, f"{label}: unknown ({f['contradiction'] or f['why']})")
    bn = str(a.get("bottleneck") or "")
    clear = len(bn.split()) >= 4 and not NON_ANSWER_RX.match(bn.strip())
    add(W["bottleneck"] if clear else 0, "clear bottleneck stated" if clear else "bottleneck vague")
    tier = "hot" if pts >= hot else "warm" if pts >= warm else "cold"
    capped = None
    if n["unknown"] and tier == "hot":
        tier = "warm"; capped = f"held at warm: {', '.join(n['unknown'])} unknown (nothing assumed; ask first)"; why.append(capped)
    return {"score": pts, "tier": tier, "breakdown": why, "unknown": n["unknown"], "contradictions": n["contradictions"], "notes": n["notes"],
            "fields": {k: {"value": F[k]["low"] if k == "revenue" else F[k]["value"], "status": F[k]["status"], **({"high": F[k]["high"]} if k == "revenue" else {})} for k in CORE},
            "capped": capped, "route": route_lead(tier, n["unknown"], n["contradictions"])}

# ------------------------------------------------------------------ exact amounts + reply intents (automation flows: flows.py)
# The same normaliser, extended for flow branching (no second parser):
#   * parse_amount: money as an exact Decimal (2 dp, ROUND_HALF_UP) in the currency and period it was GIVEN in (no monthly
#     conversion, no floats). '1.5k' = 1500.00; '£2k-3k' stays a range (status 'range', low 2000.00, high 3000.00, GBP);
#     'rather not say' is a REFUSAL (status 'refused'), not unknown and never a number; a question about the budget
#     ('what budget do I need?', 'is 2k enough?') is status 'question': asking is not answering, figures in it are only 'mentioned'.
#   * classify_reply: one reply -> intent. Opt-outs ('stop', 'unsubscribe', 'do not contact') always win and can never be overridden by
#     a member definition; 'not ready' / 'not now' / 'not me' / 'not interested' are negative; positive words count only when NOT
#     negated (negated_at); uncertainty and mixed answers are 'uncertain' (never positive); an emoji-only reply is a 'reaction'
#     (not an answer, not consent); an empty reply is 'unanswered'. Member-specific phrases (definitions) add positives, negatives
#     and named intents, with the same negation check.
from decimal import Decimal, ROUND_HALF_UP
CENT = Decimal("0.01")
_SYM_CUR = {"£": "GBP", "$": "USD", "€": "EUR"}
_WORD_CUR = {"gbp": "GBP", "pound": "GBP", "pounds": "GBP", "quid": "GBP", "usd": "USD", "dollar": "USD", "dollars": "USD", "bucks": "USD",
             "eur": "EUR", "euro": "EUR", "euros": "EUR"}
_CURWORD_RX = re.compile(r"\b(" + "|".join(_WORD_CUR) + r")\b", re.I)
_MONTHLY_RX = re.compile(r"\b(?:a|per|each|every|/)\s*(?:month|mo|mth)\b|\bmonthly\b|\bpcm\b|/mo\b", re.I)
REFUSAL_RX = re.compile(r"^\W*(?:i'?d\s+)?(?:rather not(?: say| share| disclose| tell)?|prefer not to (?:say|share|disclose|tell)|(?:i'?m )?not (?:telling|saying|sharing)|"
                        r"none of your business|that'?s (?:private|confidential)|private|confidential|no comment|won'?t say|can'?t say|not comfortable (?:saying|sharing))\W*$", re.I)
QUESTION_RX = re.compile(r"\?\s*\W*$|^\s*(?:what|how|why|when|which|who|where|is|are|do|does|did|can|could|would|should|will|shall)\b", re.I)
_DSCALE = {"k": 1000, "grand": 1000, "thousand": 1000, "m": 10 ** 6, "mm": 10 ** 6, "million": 10 ** 6, "mil": 10 ** 6, "bn": 10 ** 9}

def _dnum(s): return Decimal(re.sub(r"[^\d.]", "", s))
def _dsc(n, suf): return n * Decimal(_DSCALE.get((suf or "").strip().lower(), 1))
def money_exact(v):
    """A Decimal rounded to the cent (ROUND_HALF_UP), from int / Decimal / numeric string; floats go through str() first."""
    if isinstance(v, bool) or v is None: raise ValueError("not an amount")
    d = Decimal(str(v)) if isinstance(v, float) else Decimal(v) if isinstance(v, (int, Decimal)) else Decimal(str(v).strip())
    if not d.is_finite(): raise ValueError("not a finite amount")
    return d.quantize(CENT, rounding=ROUND_HALF_UP)

def parse_amount(v, currency=None):
    """One amount answer -> {'status': answered|range|refused|question|unanswered|unknown, 'low', 'high' (Decimal or None), 'currency',
    'period' (month|year|week|None = as given), 'raw', 'why', 'mentioned', 'contradiction'}. Exact, never guessed, never converted."""
    out = {"status": UNKNOWN, "low": None, "high": None, "currency": currency, "period": None, "raw": "" if v is None else str(v),
           "why": None, "mentioned": [], "contradiction": None}
    if isinstance(v, bool): return {**out, "why": "not a figure"}
    if isinstance(v, (int, float, Decimal)):
        try: d = money_exact(v)
        except Exception: return {**out, "why": "not a finite figure"}
        if d < 0: return {**out, "why": "negative figure", "contradiction": f"amount given as a negative number ({v})"}
        return {**out, "status": "answered", "low": d, "high": d}
    raw = str(v or "").strip()
    if not raw: return {**out, "status": "unanswered", "why": "no answer given"}
    if REFUSAL_RX.match(raw): return {**out, "status": "refused", "why": f"declined to say ('{raw}')"}
    if NON_ANSWER_RX.match(raw): return {**out, "why": f"non-answer '{raw}'"}
    t = words_to_digits(raw.lower())
    curs = {_SYM_CUR[c] for c in re.findall(r"[£$€]", raw)} | {_WORD_CUR[w.lower()] for w in _CURWORD_RX.findall(raw)}
    if len(curs) > 1: return {**out, "why": f"two currencies in one answer ('{raw}'): not converted", "contradiction": "mixed currencies"}
    if curs: out["currency"] = curs.pop()
    out["period"] = "year" if _YEARLY_RX.search(t) else "week" if _WEEKLY_RX.search(t) else "month" if _MONTHLY_RX.search(t) else None
    m = _RANGE_RX.search(t)
    figs = [(_dsc(_dnum(f.group("n")), f.group("s")), f.group("n")) for f in _FIG_RX.finditer(t)]
    if QUESTION_RX.search(raw):
        return {**out, "status": "question", "why": "the reply asks a question; asking about the amount is not giving one",
                "mentioned": [str(money_exact(f[0])) for f in figs]}
    if m:
        a, b = _dnum(m.group("a")), _dnum(m.group("b")); sa, sb = m.group("as").strip(), m.group("bs").strip()
        if sb and not sa and a < 1000 and "," not in m.group("a"): sa = sb
        if sa and not sb and b < 1000 and "," not in m.group("b"): sb = sa
        lo, hi = money_exact(_dsc(a, sa)), money_exact(_dsc(b, sb))
        if lo > hi: out["contradiction"] = f"range typed high to low ('{raw}')"; lo, hi = hi, lo
        return {**out, "status": "range" if lo != hi else "answered", "low": lo, "high": hi}
    if len(figs) > 1: figs = [f for f in figs if not _yearlike(float(f[0]), f[1])]
    if not figs:
        if _NONE_RX.search(t): return {**out, "status": "answered", "low": money_exact(0), "high": money_exact(0), "why": f"stated as none ('{raw}')"}
        return {**out, "why": f"no readable figure in '{raw}'"}
    vals = sorted(money_exact(f[0]) for f in figs)
    if vals[0] != vals[-1]:
        return {**out, "status": "range", "low": vals[0], "high": vals[-1], "contradiction": f"two different figures given ('{raw}')"}
    return {**out, "status": "answered", "low": vals[0], "high": vals[0]}

OPT_OUT_RX = re.compile(r"^\W*(?:stop|stop all|stop please|please stop|unsubscribe|unsub|quit|end|cancel|opt[\s-]?out|remove me)\W*$|"
                        r"\b(?:unsubscrib\w*|opt(?:ed|ing)?[\s-]?out|do\s*n[o']?t\s+(?:ever\s+)?(?:contact|message|text|email|call|dm|ring)\s+me|"
                        r"do not contact|dont contact|stop (?:messaging|texting|emailing|contacting|calling|sending|dming)|leave me alone|"
                        r"remove me from|take me off|no more (?:messages|texts|emails|calls)|never (?:contact|message|text|email|call) me(?: again)?)\b", re.I)
NEGATIVE_RX = re.compile(r"^\W*(?:no|nope|nah|no thanks|no thank you|pass|i'?ll pass|no way)\b|"
                         r"\bnot (?:interested|ready|now|yet|for me|me|today|at the moment|right now|a fit|the right time|this (?:year|month|time)|my call)\b|"
                         r"\b(?:don'?t|do not|doesn'?t|won'?t|can'?t|cannot) (?:want|need|afford|have the|have any)\b|\bwrong (?:person|number)\b|"
                         r"\bno (?:budget|money|time|thanks|interest)\b|\bmaybe (?:later|next (?:year|month|quarter))\b|\bsomeone else\b", re.I)
POSITIVE_RX = re.compile(r"\b(?:yes|yeah|yep|yup|sure|ok|okay|interested|ready|let'?s (?:do it|go|talk|chat|book)|sign me up|i'?m in|count me in|"
                         r"sounds good|book (?:me|it|a call)|absolutely|definitely|of course|please do|go ahead|send it|i want (?:it|in|this))\b", re.I)
UNCERTAIN_RX = re.compile(r"\b(?:maybe|perhaps|possibly|not sure|unsure|i think|i guess|might|could be|depends|thinking about it|let me think|"
                          r"idk|i don'?t know|dunno|probably|kind of|sort of|not certain)\b", re.I)
INTENTS = ("positive", "negative", "uncertain", "question", "reaction", "unanswered", "opt_out")

def _phrase_hits(phrases, t):
    pos, neg = [], []
    for p in phrases or []:
        p = str(p or "").strip().lower()
        if not p: continue
        for m in re.finditer(r"(?<![\w])" + re.escape(p) + r"(?![\w])", t):
            (neg if negated_at(t, m.start()) else pos).append(p)
    return pos, neg

def classify_reply(text, definitions=None):
    """One inbound reply -> {'intent', 'lean', 'matched', 'why', 'custom'}. See the section comment: opt-outs always win, negation is
    never positive, mixed or hedged answers are uncertain, emoji-only is a reaction, empty is unanswered."""
    d = definitions or {}
    raw = "" if text is None else str(text)
    t = re.sub(r"\s+", " ", raw.strip().lower().replace("’", "'"))
    out = {"intent": "unanswered", "lean": None, "matched": [], "why": None, "custom": None}
    if not t: return {**out, "why": "no reply"}
    m = OPT_OUT_RX.search(t)
    if m: return {**out, "intent": "opt_out", "matched": [m.group(0).strip()], "why": "asked not to be contacted"}
    if not re.search(r"[a-z0-9]", t): return {**out, "intent": "reaction", "why": "emoji or punctuation only: not an answer and not consent"}
    mpos, mpos_neg = _phrase_hits(d.get("positive"), t)
    mneg, _ = _phrase_hits(d.get("negative"), t)
    custom = None
    for name, phrases in (d.get("intents") or {}).items():
        hit, _n = _phrase_hits(phrases, t)
        if hit: custom = (str(name), hit); break
    neg = [x.group(0) for x in NEGATIVE_RX.finditer(t)] + mneg
    bpos, bneg = _hits(POSITIVE_RX, t)
    pos = bpos + mpos
    unc = [x.group(0) for x in UNCERTAIN_RX.finditer(t)]
    q = bool(QUESTION_RX.search(t))
    if neg and pos: return {**out, "intent": "uncertain", "lean": "negative", "matched": pos + neg, "why": f"mixed answer ('{pos[0]}' and '{neg[0]}'): not read as yes"}
    if neg: return {**out, "intent": "negative", "matched": neg, "why": f"negative answer ('{neg[0]}')"}
    if custom: return {**out, "intent": custom[0], "custom": custom[0], "lean": "positive" if pos else None, "matched": custom[1], "why": f"member definition '{custom[0]}'"}
    if q: return {**out, "intent": "question", "lean": "positive" if pos else None, "matched": pos, "why": "the reply asks a question; it needs an answer before anything else"}
    if unc: return {**out, "intent": "uncertain", "lean": "positive" if pos else None, "matched": unc, "why": f"hedged answer ('{unc[0]}')"}
    if pos: return {**out, "intent": "positive", "matched": pos, "why": f"positive answer ('{pos[0]}')"}
    if bneg or mpos_neg: return {**out, "intent": "negative", "matched": bneg + mpos_neg, "why": f"negated positive ('{(bneg + mpos_neg)[0]}')"}
    return {**out, "intent": "uncertain", "why": f"no recognised intent in '{raw.strip()[:80]}'"}

# Outreach playbook: line 1 = 'Let me help [Brand] grow through ads/webinars, starting with [specific].' (P6 item 3: the income range is gone)
# One row per bottleneck (first keyword match wins): channel, the specific starting point (noun phrase, no $), then two lines in an
# operator's voice: the diagnosis (ties back to what THEY said) and the mechanism. No $, no promises, no past results.
PLAYBOOK = [
    ("no-show", "webinars", "the booked calls that never show up",
     "The no-shows you mentioned are usually a trust gap before the call, not a lead problem.",
     "A short pre-call video and a tighter reminder sequence usually close most of it."),
    ("attendance", "webinars", "the registrants who never turn up live",
     "Low live attendance is usually the first 24 hours after sign-up, not the ads.",
     "Fix the confirmation page and reminders, and show-up follows."),
    ("close", "webinars", "the sales calls you're already taking but not closing",
     "When calls don't close, the call is usually doing the selling the webinar should have done.",
     "A webinar that pre-sells the offer sends buyers to the calendar, not browsers."),
    ("cold", "ads", "the leads that go cold after they fill in the form",
     "Leads go cold in the first five minutes, not the first five days.",
     "Speed to lead plus a value-first first message keeps them warm."),
    ("stopped working", "ads", "the campaigns that stalled after the update",
     "After the update, broad targeting with strong creative usually beats tight audiences.",
     "The fix is usually creative volume and a cleaner conversion signal."),
    ("not enough booked", "ads", "the ad traffic that isn't turning into booked calls",
     "When clicks don't book, the page usually asks for the call too early.",
     "One short qualifying step before the calendar lifts both bookings and quality."),
    ("booked calls from ads", "ads", "the ad traffic that isn't turning into booked calls",
     "When ads don't produce steady booked calls, the page usually asks for the call too early.",
     "One short qualifying step before the calendar lifts both bookings and quality."),
    ("unqualified", "ads", "the unqualified leads clogging your calendar",
     "Unqualified calls usually mean the ad and the form aren't doing the filtering.",
     "Two honest questions on the form fix most of it."),
    ("find clients", "ads", "one clear offer that books qualified calls",
     "Not finding clients is usually an offer problem dressed up as a traffic problem.",
     "One clear offer to one audience, then scale what books."),
    ("show", "webinars", "the booked calls that never show up",
     "The no-shows you mentioned are usually a trust gap before the call, not a lead problem.",
     "A short pre-call video and a tighter reminder sequence usually close most of it."),
]
DEFAULT_PLAY = ("", "ads", "the leads already sitting in your pipeline",
                "Going on what you shared on the form, the quickest win is in leads you already have.",
                "We start there, before adding any more traffic.")
def play(a):
    b = (a.get("bottleneck") or "").lower()
    return next((p for p in PLAYBOOK if p[0] in b), DEFAULT_PLAY)
TOPIC = {"no-show": "no-shows", "show": "no-shows", "attendance": "live attendance", "close": "close rates", "cold": "leads going cold",
         "stopped working": "post-update ad accounts", "not enough booked": "ads that don't book calls", "booked calls from ads": "ads that don't book calls",
         "unqualified": "unqualified calls", "find clients": "offers that don't book", "": "existing pipelines"}
def followups(a, l1, tg=None):
    """Value-only follow-ups (house style): same line 1, ONE new offer each, statements only, nothing claimed as attached."""
    if (tg or {}).get("member"):   # P9 #8: the member's own offer and audience, never "businesses like yours"
        from .. import outreach_loop as _ol
        prof = _ol.member_profile() or {}
        from .. import followup_cadence as _fc   # G22: the shared cadence (default 3/7/14)
        return [_ol.draft_followup(tg.get("brand") or "", day=d, profile=prof)["body"] for d in _fc.days()]
    t = TOPIC.get(play(a)[0], "existing pipelines")
    return [f"{l1}\nI mapped where {t} usually break for businesses like yours: three fixes, in order.\nReply 'map' and it's yours.",
            f"{l1}\nI can run the model on your own numbers, kept conservative.\nReply 'model' and I'll send it.",
            f"{l1}\nLast note from me on this.\nIf it becomes a priority, reply 'clip' for a two-minute walkthrough on demo data."]

def ask_line(slots, tier, book=None):
    """Small ask as a statement. Same-day slots read 'Mon 19 Oct at 10:00 or 14:00 UK'. G21: slots are only ever times read from the
    member's connected calendar; with none, the ask is their own booking link or a plain 'reply with a time' (never an invented slot)."""
    book = book or {}
    if tier == "cold": return "Reply 'breakdown' and I'll send the short version."
    if book.get("link"): return f"Pick a time that suits you for a 15-minute look here: {book['link']}"
    if len(slots) < 2:
        return "Reply with a time that suits you for a 15-minute look." if book else "Reply 'breakdown' and I'll send the short version."
    z = book.get("zone") or "UK"
    a, b = slots[0].replace(" UK", ""), slots[1].replace(" UK", "")
    da, ta = a.rsplit(" ", 1); db_, tb = b.rsplit(" ", 1)
    when = f"{da} at {ta} or {tb} {z}" if da == db_ else f"{a} or {b} {z}"
    return f"{when} both work for a 15-minute look."

def likely_objection(a, prof=None):
    """P9 #19: the lead's own words first, then the objections the member saved (member_context), else 'not known yet'. Never a stock guess."""
    said = next((str(a.get(k)).strip() for k in ("objection", "concern", "hesitation", "worry") if str(a.get(k) or "").strip()), "")
    if said: return f"in their words: \"{said[:160]}\". Ask what would need to be true for them to go ahead"
    from .. import member_context as _mc, outreach_loop as _ol
    prof = prof if prof is not None else (_ol.member_profile() or {})
    saved = _mc._items(prof.get("objections"), 2)
    if len(saved) == 1: return f'One past concern was "{saved[0][:120]}". Ask if it applies here.'
    if saved: return "the ones you hear most: " + "; ".join(f"\"{s[:120]}\"" for s in saved) + ". Ask which one is true for them"
    return "not known yet. Ask what has stopped them before"


def shape_reply(a, tg, tier, slots, ai_body=None, book=None):
    """Final reply structure, always: line 1 (target), line 2 (diagnosis), ONE mechanism line, one selective line, the ask.
    The AI may supply the mechanism line (grounded in the course); it is kept only if it is short, clean and a statement."""
    from ..guardrails import scan as _scan
    _ask = lambda s, t: ask_line(s, t, book)   # G21: the booking state decides the ask (calendar times / own link / reply with a time)
    _, channel, _, diag, mech = play(a)
    if tg.get("member"):   # P9 #8: no agency diagnosis (ads/webinars) in a member's reply; their own offer, in plain statements
        from .. import outreach_loop as _ol
        _ol.member_voice(_ol.member_profile() or {})
        said = _ol._clean(a.get("bottleneck") or a.get("message") or "", 90)
        lines = [target_line(tg)] + ([f"You said {_ol._lc(said)}, and that is exactly what I work on."] if said else []) +                 ([f"Clients get {_ol._lc(_ol._clean((_ol.member_profile() or {}).get('deliverables'), 120))}."] if (_ol.member_profile() or {}).get("deliverables") else []) +                 ["If now isn't the right time, ignore this.", _ask(slots, tier)]
        return polish("\n".join(lines))
    for x in (ai_body or []):
        x = x.strip()
        low = x.lower()
        if not x or x == diag or "ignore this" in low or "15-minute" in low or "breakdown" in low or "$" in x or "?" in x: continue
        if 6 <= len(x.split()) <= 20 and not _scan(x) and not low.startswith(("it comes from", "you mentioned")):
            mech = x if x.endswith(".") else x + "."
        break
    return polish("\n".join([target_line(tg), diag, mech, f"If {channel} aren't the focus this quarter, ignore this.", _ask(slots, tier)]))

def brand(a):
    return (a.get("brand") or "").strip() or "your offer"
def source_line(a):
    """Line 2: the diagnosis, tied to what the lead told us."""
    return play(a)[3]

BAD_PATTERNS = [r"\bthe\s+(?:lots of|a lot of|loads of|too many|not enough|can't|cannot|my|our|their|your|a|an|the)\b", r"\bthe\s+no\b(?!-)",
                r"\b(\w{2,})\s+\1\b", r"\byou mentioned\b.*\byou mentioned\b", r"\s[,.!?]", r"[.]{2,}(?!\.)", r"  +"]
def polish(msg):
    """Deterministic post-edit pass for obvious grammar slips in drafts (runs on AI and rules-only drafts)."""
    out = []
    for line in (msg or "").splitlines():
        l = re.sub(r"\bthe\s+(lots of|a lot of|loads of|too many|not enough|can't|cannot|my|our|their|your|a|an|the)\b", r"\1", line, flags=re.I)
        l = re.sub(r"\bthe\s+no\b(?!-)", "no", l, flags=re.I)
        l = re.sub(r"\b(\w{2,})\s+\1\b", r"\1", l, flags=re.I)
        l = re.sub(r"\s+([,.!?])", r"\1", l); l = re.sub(r"\.{2,}", ".", l); l = re.sub(r" {2,}", " ", l).strip()
        if l.count("you mentioned") > 1: l = l.replace(" you mentioned", "", l.count("you mentioned") - 1)
        if l and l[0].isalpha() and l[0].islower(): l = l[0].upper() + l[1:]
        out.append(l)
    return "\n".join(x for x in out if x)


def target(a, tier="hot"):
    """Line-1 TARGET (house rule, Junior 18 Oct): the only dollar figure in prospect copy is the fixed income-added range
    '$50k-$100k a month'. It is the target band, not computed per lead, and never a guarantee.
    Decision: the range goes to QUALIFIED leads (hot/warm, i.e. booked toward a call). Cold leads (nurture, no booking) get a
    no-figure line, because nothing they told us qualifies them yet and a money line to an unqualified lead reads as hype."""
    _, channel, lever, _, _ = play(a)
    qualified = tier in ("hot", "warm")
    # P6 item 3 (17 Nov live test): no income figure for anyone. /terms says "We make no income claims".
    tg = {"figure": None, "lever": lever, "channel": channel, "brand": brand(a), "qualified": qualified,
          "internal_math": "No income figure in prospect copy."}
    try:   # P9 #8: in a member workspace line 1 is built from the member's own offer and audience, not the agency pitch
        from .. import outreach_loop as _ol
        prof = _ol.member_profile()
        if prof is not None:
            v = _ol.member_voice(prof)
            tg.update(member_line=_ol.member_opener_line(tg["brand"] or "your business", v, ""), channel="member", member=True)
    except Exception: pass
    return tg

def target_line(tg):
    """Line 1: one statement, no questions or pleasantries. Qualified: the fixed range is the only $. Cold: no $ at all."""
    if tg.get("member_line"): return tg["member_line"]
    b, ch = tg.get("brand") or "your business", tg.get("channel") or "ads"
    return f"Let me help {b} grow through {ch}, starting with {tg['lever']}."   # P6 item 3: never an income figure

LINE1 = re.compile(r"^Let me make [^$?\n]+ \$50k-\$100k a month through (?:ads|webinars), starting with [^$?\n]+\.$")
LINE1_NOFIG = re.compile(r"^Let me help [^$?\n]+ grow through (?:ads|webinars), starting with [^$?\n]+\.$")

def run(lead, _started=None, burst=None):
    a = lead.get("answers", {})
    if not isinstance(a, dict): a = {}   # c87 AJ-7: hosted-form leads store answers as a list
    a = {**{k:lead[k] for k in ("role","title","message","notes") if lead.get(k)}, **a}
    r = Run("sales", f"Lead: {lead.get('name','?')}", lead, subject=lead.get("name", ""))
    if _started: _started(r.id)
    r.plan(["Score the lead against qualification rules", "Work out a conservative outcome target (internal maths)", "Gather the qualification and follow-up approach",
            "Draft reply, setter script, pre-call brief and follow-ups", "Offer call times (connected calendar, your booking link, or say it isn't connected)", "Queue every outgoing item for owner approval"])
    from .. import optout as _oo
    if _oo.lead_opted_out(lead):   # P6 item 2: an opted-out lead gets no reply, no follow-ups and no setter script: stop messaging
        r.note(_oo.PLAN_NOTE)
        if lead.get("id"): db.x("UPDATE leads SET status='opted_out' WHERE id=?", (lead["id"],))
        return r.finish({"opted_out": True, "drafts": {"reply": "", "followups": [], "setter_script": "", "pre_call_brief": _oo.PLAN_NOTE},
                         "queued": [], "note": _oo.PLAN_NOTE})
    sc = r.tool("score_lead", {"answers": a}, lambda: score_lead(a), plan_idx=0)
    lid = lead.get("id") or db.x("INSERT INTO leads(name,email,source,message,answers,score,tier,status,created,demo) VALUES(?,?,?,?,?,?,?,?,strftime('%s','now'),?)",
        (lead.get("name"), lead.get("email"), lead.get("source"), lead.get("message"), json.dumps(a), sc["score"], sc["tier"], "qualified", int(lead.get("demo", 0))))
    db.x("UPDATE leads SET score=?, tier=?, status='qualified' WHERE id=?", (sc["score"], sc["tier"], lid))
    tg = r.tool("outcome_target", {"revenue": a.get("revenue"), "bottleneck": a.get("bottleneck")}, lambda: target(a, sc["tier"]), plan_idx=1)
    res = r.tool("search_corpus", {"queries": 3}, lambda: tools.search(["setter opener value first micro yes qualify form answers",
              "speed to lead follow up earn the call show rate", f"sales call {a.get('bottleneck','')} objection"], k=8), plan_idx=2,
              summarize=lambda rs: [x["chunk"].id for x in rs])
    ev = tools.evidence_from(res, prefix="E")
    from .. import external
    ext = external.snippets("sales,setter")[:3]
    from .. import member_booking as _mb   # G21: real free times from the connected calendar, else the member's own link, else "not connected"
    book = _mb.offer(n=3) if sc["tier"] != "cold" else _mb.none("cold lead: nurture, no call offered")
    slots = book["slots"]
    drafts = None
    try:
        if burst and not burst.get("use_ai", True): raise llm.LLMError("AI disabled for this burst (rules-only drafts)")
        out, _ = r.tool("llm.draft_sales_assets", {"tier": sc["tier"]}, lambda: llm.chat(tools.persona("copy") + (
            "\nYou are the Sales Agent for this business. Write drafts for the OWNER to approve; nothing is sent automatically. Never include source or scoring tags. "
            "Use reference material privately. "
            "HOUSE STYLE for 'reply' and 'followups' (these go to the lead; write the finished message, never instructions or notes to yourself; no [E#] refs in them): "
            "line 1 is EXACTLY the TARGET line given, copied verbatim; line 2 is EXACTLY the SOURCE line given; NO question marks anywhere in reply/followups (asks are statements); "
            "MONEY RULE: NO dollar, income or revenue figure anywhere in reply/followups (no $, no 'k a month', no 'dollars', no income promise); the message must START with the TARGET line. Never use outcome wording (we're going to add, will add, you'll make). "
            "then ONE short line on the mechanism, drawn from the EVIDENCE and applied to their situation, written like a senior operator talking to a peer (specific, plain, confident, no hype); then one selective/no-pressure line; then a small ask as a statement. One idea per line, 5-15 words per line (line 1 excepted), under 90 words, "
            "no greeting, no 'hey', no emoji. Hot/warm ask = '<slot A> or <slot B> both work for a 15-minute look.' with two times copied verbatim from PROPOSED SLOTS. Cold ask = 'Reply \\'breakdown\\' and I\\'ll send the short version.' "
            "Banned words (never write them, in any form): proven, price, pricing, cost/costs/costing (except 'cost per call'), fee, setup, retainer, rev share, investment, discount, guarantee, 'you will make', 'proven to', past results or case studies, "
            "'reaching out because', 'just checking in', 'let me know your thoughts', 'hope you're well'. "
            "Follow-ups: each starts with the same TARGET line, then offers ONE new asset chosen only from: a breakdown of their funnel numbers, the money model with their numbers, "
            "a short clip of the agent working on clearly fictional demo data. Never invent videos, guides, results or content that doesn't exist. "
            "EXAMPLE reply shape:\nLet me help Brightforge Coaching grow through webinars, starting with the booked calls that never show up.\nThe no-shows you mentioned are usually a trust gap before the call, not a lead problem.\nA short pre-call video and a tighter reminder sequence usually close most of it.\nIf calls aren't the focus this quarter, ignore this.\n<slot A> or <slot B> both work for a 15-minute look.\n(<slot A>/<slot B> = two of PROPOSED SLOTS, copied verbatim)\n"
            "Return JSON: {\"reply\":\"email/DM reply to the lead (under 120 words, no [E#] refs inside)\",\"setter_script\":\"bulleted call opener + 5 questions\","
            "\"pre_call_brief\":\"bullets for the closer: situation, likely objections, angle\",\"followups\":[]}"),
            f"LEAD: {json.dumps(lead)}\nSCORE: {sc}\nTARGET: {json.dumps(target_line(tg))}\nSOURCE: {json.dumps(source_line(a))} (lever: {tg['lever']})\nPROPOSED SLOTS: {slots if sc['tier']!='cold' else 'none (cold lead: nurture, no booking)'}\n\nEVIDENCE:\n{tools.fmt_evidence(ev, 600)}\n\n{external.fmt(ext)}",
            json_mode=True, max_tokens=1500), plan_idx=3, summarize=lambda o: list(o[0].keys()))
        r.llm_used.append("drafts"); drafts = out
    except llm.LLMError:
        l1 = target_line(tg); _, _, _, diag, mech = play(a)
        drafts = {"reply": shape_reply(a, tg, sc["tier"], slots, book=book),
                  "setter_script": f"- Open on their form answer: \"{a.get('bottleneck') or 'growth'}\". Ask what it looks like week to week\n- What have you tried so far, and what happened?\n- If this were fixed in 90 days, what changes for you?\n- Who else weighs in on a decision like this?\n- When would you want this running?\n- Offer two times; confirm the one they pick",
                  "pre_call_brief": f"- Score {sc['score']} ({sc['tier']}): {'; '.join(sc['breakdown'][:3])}\n- Bottleneck in their words: {a.get('bottleneck') or 'not stated'}\n- Likely angle: {tg['lever'] if not tg.get('member') else 'how your offer fits what they told you'}{'' if tg.get('member') else ' via ' + tg['channel']}\n- Likely objection: {likely_objection(a)}",
                  "followups": followups(a, l1, tg)}
    r.tool("offer_call_times", {"calendar": book["mode"]}, lambda: {"mode": book["mode"], "slots": slots, "link": book["link"], "note": book["note"]}, plan_idx=4)
    if book["mode"] in ("link", "none") and book.get("note"): r.note(book["note"])
    def force_line1(msg):
        """Line 1 is always the computed, hedged target line (never the model's own figure). Any other line carrying a $ amount is dropped."""
        l1 = target_line(tg)
        lines = [x for x in tools.XREF.sub("", tools.REF.sub("", msg or "")).splitlines() if x.strip()]
        if lines and (lines[0].strip() == l1 or "$" in lines[0] or "TARGET" in lines[0] or lines[0].startswith(("Let me make", "Let me help"))): lines = lines[1:]
        from ..guardrails import scan as _scan
        body = [x for x in lines if "$" not in x]
        body = [x for i, x in enumerate(body) if i < 1 or not _scan(x)]   # drop AI insight lines that trip a guardrail (e.g. 'proven', 'cost'); keep the ask
        body = [x.replace("?", ".") if x.rstrip().endswith("?") else x for x in body]   # asks are statements
        return polish("\n".join([l1] + body))
    def force_line2(msg):
        lines = msg.splitlines(); l2 = source_line(a)
        if len(lines) > 1 and (lines[1].lower().startswith("it comes from") or lines[1] == l2): lines[1] = l2
        else: lines.insert(1, l2)
        return "\n".join(lines)
    _ai_lines = [x for x in tools.XREF.sub("", tools.REF.sub("", drafts.get("reply", ""))).splitlines() if x.strip()]
    from .. import guardrails as _g
    _ai_body = [x for x in _ai_lines if not (x.startswith(("Let me make", "Let me help")) or "$" in x or x.strip() == source_line(a) or x.lower().startswith("it comes from")
                                             or _g.money_flags(x) or _g.scan(x))]   # '£15k' from the lead's own form is still a figure in prospect copy: drop the line
    drafts["reply"] = shape_reply(a, tg, sc["tier"], slots, _ai_body if "drafts" in r.llm_used else None, book=book)
    drafts["followups"] = followups(a, target_line(tg), tg)   # deterministic, value-only (AI follow-ups drifted into repeats / 'here is' claims)
    from .. import member_face
    from .. import claim_check
    drafts = claim_check.generated(member_face.clean_draft(drafts), (lead,slots))
    def queue():
        ids = []
        demo = bool(lead.get("demo"))
        ids.append(db.enqueue(r.id, "sales", "reply", "email", lead.get("email") or lead.get("name"), "Re: your application", drafts["reply"], {"lead_id": lid, "prior_contact": "lead application", "needs_recipient":bool(lead.get("needs_recipient"))}, demo))
        if sc["tier"] != "cold":   # G21: a real booking draft (meta.booking) only when times were read from the connected calendar; never a placeholder row
            bq = _mb.queue_draft(r.id, "sales", lead.get("email"), f"Strategy call: {lead.get('name') or 'lead'}", book, {"lead_id": lid, "slots": slots}, demo)
            if bq: ids.append(bq)
        from .. import followup_cadence as _fc   # G22: the shared cadence (default day 3/7/14)
        for i, (f, day) in enumerate(zip([] if burst else drafts.get("followups", []), _fc.days())):
            ids.append(db.enqueue(r.id, "sales", f"follow-up {i+1}", "email", lead.get("email") or lead.get("name"), "Following up", f, {"lead_id": lid, "day": day, "prior_contact": "lead application", "needs_recipient":bool(lead.get("needs_recipient"))}, demo))   # they applied: a real prior contact
        return [q for q in ids if q]   # c87 E-15: a draft left empty by the claim check is not queued
    qids = r.tool("queue_for_approval", {"items": "reply, booking, follow-ups (guardrail-checked)"}, queue, plan_idx=5)
    for k in ("reply",):
        drafts[k] = tools.REF.sub("", drafts.get(k, "")).replace("  ", " ")
    drafts["followups"] = [tools.REF.sub("", f).replace("  ", " ") for f in drafts.get("followups", [])]
    def route():
        from .. import actions
        rt = sc.get("route") or route_lead(sc["tier"], sc.get("unknown") or (), sc.get("contradictions") or ())
        role = rt["role"] if rt["role"] in ("closer", "setter") else None
        users = [u["username"] for u in db.q("SELECT username FROM users WHERE role=? ORDER BY id", (role,))] if role and db.q("SELECT name FROM sqlite_master WHERE name='users'") else []
        owner = users[lid % len(users)] if users else ("nurture-list" if not role else f"{role}-pool")
        c = actions.propose("crm", "upsert_contact", {"name": lead.get("name"), "email": lead.get("email") or f"lead{lid}@example.invalid",
                            "stage": {"hot": "qualified", "warm": "qualified", "cold": "nurture"}[sc["tier"]], "owner": owner, "heat": sc["score"]},
                            f"Lead scored {sc['score']} ({sc['tier']}): " + "; ".join(rt["reasons"]), account="crm", run_id=r.id, demo=bool(lead.get("demo")))
        db.x("UPDATE leads SET status=? WHERE id=?", (f"routed:{owner}", lid))
        return {"assigned_to": owner, "role": role or "nurture", "reasons": rt["reasons"], "crm_contact": (c.get("result") or {}).get("id"),
                "booked": False, "booking": ("none" if sc["tier"] == "cold" else
                                             "a booking draft with times read from your calendar is in the approval queue; it is booked only once the calendar confirms it" if book["mode"] == "calendar"
                                             else book["note"])}
    routing = r.tool("route_lead (mock CRM)", {"tier": sc["tier"]}, route)
    setter, _, _ = tools.verify_citations(tools.verify_external(drafts.get("setter_script", ""), ext), ev)
    brief, used, _ = tools.verify_citations(tools.verify_external(drafts.get("pre_call_brief", ""), ext), ev)
    _, u2, _ = tools.verify_citations(setter, ev)
    setter, brief = member_face.clean_draft([setter,brief])
    return r.finish({"external": ext, "lead_id": lid, "score": sc, "routing": routing, "target_internal": tg, "drafts": {**drafts, "setter_script": setter, "pre_call_brief": brief}, "slots": slots if sc["tier"] != "cold" else [],
                     "booking": {k: book.get(k) for k in ("mode", "link", "note", "tz")}, "queued": qids, "evidence": [e for e in ev if e["ref"] in set(used) | set(u2)] or ev[:4]})
