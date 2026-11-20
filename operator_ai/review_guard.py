"""MASTER_FINAL A16: reviewer output only flags what is IN the submitted text, carries no verbal tics or [placeholders], and its rewrites
go through the same claim/story/hygiene pass as every other member output (output_guard). No model call."""
import re

TIC = re.compile(r"(?:(?<=[.!?:])|^)[ \t]*\b(?:Right|Make sense|You know|See|Got it|Okay|OK)\?(?=\s|$)[ \t]*", re.M)
# an accusation that the draft USES a tactic (advice to add a real deadline is not an accusation)
_ACCUSE = {
    "scarcity": re.compile(r"\b(?:false|fake|manufactured|artificial|pressure|invented)\s+(?:scarcity|urgency|deadline)|"
                           r"\b(?:uses?|has|relies on|leans on|contains?|includes?|adds?|with)\b[^.!?\n]{0,40}\b(?:scarcity|urgency|countdown)", re.I),
    "guarantee": re.compile(r"\b(?:uses?|has|makes?|contains?|includes?|promises?|relies on|false|blanket)\b[^.!?\n]{0,30}\bguarantee", re.I),
    "income": re.compile(r"\b(?:uses?|has|makes?|contains?|includes?)\b[^.!?\n]{0,30}\b(?:income|earnings) claims?", re.I),
    "testimonial": re.compile(r"\b(?:fake|invented|unverified|made-up)\s+(?:testimonials?|reviews?|social proof|case stud(?:y|ies))", re.I),
}
_CUES = {
    "scarcity": re.compile(r"\bonly \d+\b|\b(?:spots?|places?|seats?) (?:left|remaining)\b|\blimited\b|\blast chance\b|\bclos(?:es|ing)\b|"
                           r"\bdeadline\b|\bends? (?:tonight|today|soon|friday|midnight)\b|\bhurry\b|\brunning out\b|\bcountdown\b|\bexpir|\bbefore (?:midnight|it'?s gone)\b|\bfew (?:spots|places)\b", re.I),
    "guarantee": re.compile(r"\bguarantee", re.I),
    "income": re.compile(r"[$£€]\s?\d|\b\d+\s?k\b|\bper (?:month|year)\b|\b/mo\b|\bsix[- ]figure|\b7[- ]figure", re.I),
    "testimonial": re.compile(r"\btestimonial|\bsaid\b|\breview|\bcase stud|\"[^\"]{10,}\"\s*[-–—]", re.I),
}
_SENT = re.compile(r"(?<=[.!?])\s+")
_PH = re.compile(r"\[\s*(insert|add|your|booking|calendar|book(?:ing)?\s*link|link|cta|url|name|result|mechanism|testimonial)\b([^\]\n]{0,100})\]", re.I)


def _norm(s):
    return re.sub(r"[^a-z0-9£$€% ]+", "", re.sub(r"\s+", " ", str(s or "").lower().replace("’", "'"))).strip()


def absent_tactics(sentence, asset):
    return [k for k, rx in _ACCUSE.items() if rx.search(sentence or "") and not _CUES[k].search(asset or "")]


def clean_finding(text, asset):
    """Drop sentences that accuse the draft of a tactic it doesn't contain; strip verbal tics."""
    if not text or not isinstance(text, str): return text
    keep = [s for s in _SENT.split(TIC.sub(" ", text)) if s.strip() and not absent_tactics(s, asset)]
    return re.sub(r"[ \t]{2,}", " ", " ".join(keep)).strip()


def quote_present(quote, asset):
    q = _norm(quote)
    return not q or q in _norm(asset)


def placeholders(text, profile=None):
    """[Insert a real result here] / [Booking Link] -> the member's real link from the profile, or a marked 'Add:' slot (Needs your input)."""
    if not text or not isinstance(text, str): return text
    prof = profile or {}
    link = next((str(prof[k]).strip() for k in ("booking_link", "booking_url", "calendar_link", "calendar_url") if prof.get(k)), "")
    def rep(m):
        head, rest = m.group(1).lower(), (m.group(2) or "").strip(" :-")
        whole = (head + " " + rest).lower()
        if re.search(r"book|calendar|link|url|cta", whole):
            return link or "_(add your booking link)_"
        what = re.sub(r"^(?:insert|add)\s+", "", (head + " " + rest).strip(), flags=re.I)
        what = re.sub(r"\s+here$", "", what, flags=re.I).strip() or "the real detail"
        return f"_(add {what[0].lower() + what[1:]})_"
    return _PH.sub(rep, text)


_SCENE = re.compile(r"^\W*(?:you(?:'ve| have)?(?: already)?|you're|maybe you)\s+(?:\w+\s+){0,2}?(?:tried|spent|been|grind|ground|come home|came home|"
                    r"wake|woke|sat|watched|bought|paid|felt|struggled|juggle|drag|dragged|fall|fell|crash|crashed|quit|stopped|started|binge|skip|skipped)\b", re.I)
SCENE_SLOT = "_(add your client's real situation, in their words)_"
_STOP = {"that", "this", "with", "your", "you've", "have", "from", "into", "they", "them", "then", "than", "just", "what", "when", "were", "been", "after"}


def _words(s):   # crude stems (first 5 letters) so "training" matches "train", "meetings" matches "meeting"
    return {w[:5] for w in re.findall(r"[a-z']{4,}", (s or "").lower()) if w not in _STOP}


def scenarios(text, asset):
    """A15/A16: a rewrite may not invent the reader's backstory ("You've tried quick apps and weekend bursts", "you grind through
    meetings, come home wrecked"). A second-person experience sentence stays only when its specifics come from the member's draft."""
    if not text: return text
    have = _words(asset); out, slotted = [], False
    for line in text.split("\n"):
        new = []
        for s in _SENT.split(line):
            w = _words(s) - {"tried", "spent", "felt", "come", "home", "came"}
            if _SCENE.match(s) and w and len(w & have) < 0.6 * len(w):
                if not slotted: new.append(SCENE_SLOT); slotted = True
                continue
            new.append(s)
        out.append(" ".join(x for x in new if x.strip()) if new or not line.strip() else "")
    return "\n".join(out)


_NW = {"one": 1, "two": 2, "three": 3, "four": 4, "five": 5, "six": 6, "seven": 7, "eight": 8, "nine": 9, "ten": 10, "eleven": 11,
       "twelve": 12, "fifteen": 15, "twenty": 20, "thirty": 30, "forty": 40, "fifty": 50, "sixty": 60, "seventy": 70, "eighty": 80, "ninety": 90}
_WORDS_AMT = re.compile(r"\b((?:(?:" + "|".join(_NW) + r"|hundred|thousand|and)[\s-]+)*(?:" + "|".join(_NW) + r"|hundred|thousand))\s+"
                        r"(pounds?|dollars?|euros?|quid|bucks)\b", re.I)
_SYM_AMT = re.compile(r"(US\$|A\$|C\$|NZ\$|[£$€])\s?(\d[\d,]*(?:\.\d+)?)(\s?[kK]\b)?")


def _words_value(w):
    total, cur = 0, 0
    for t in re.split(r"[\s-]+", w.lower()):
        if t in _NW: cur += _NW[t]
        elif t == "hundred": cur = (cur or 1) * 100
        elif t == "thousand": total += (cur or 1) * 1000; cur = 0
    return total + cur


def keep_currency(text, source):
    """A17: a rewrite never converts or translates the member's currency: '$2,000' stays '$2,000' (not '£2,000', not 'two thousand
    pounds'). Only amounts the member wrote with a symbol are restored; nothing else is touched."""
    if not text or not source: return text
    mine = {}
    for m in _SYM_AMT.finditer(source):
        v = float(m.group(2).replace(",", "")) * (1000 if m.group(3) else 1)
        mine.setdefault(v, m.group(0).strip())
    if not mine: return text
    def words(m):
        v = _words_value(m.group(1)); return mine.get(float(v), m.group(0))
    def sym(m):
        v = float(m.group(2).replace(",", "")) * (1000 if m.group(3) else 1)
        own = mine.get(v)
        return own if own and not own.startswith(m.group(1)) else m.group(0)
    return _SYM_AMT.sub(sym, _WORDS_AMT.sub(words, text))


def clean_rewrite(text, asset, profile=None):
    """A reviewer fix / rewrite: no tics, no [placeholders], no invented stories, scenarios, results, guarantees or scarcity
    (the member's own draft counts as their words, so lines they wrote are kept)."""
    if not text or not isinstance(text, str): return text
    t = keep_currency(scenarios(placeholders(TIC.sub(" ", text), profile), asset), asset)
    try:
        from . import output_guard
        t = output_guard.guard(t, profile, member_text=asset or "")[0]
    except Exception:
        pass
    return re.sub(r"[ \t]{2,}", " ", t).strip()


def clean_review(out, asset, profile=None):
    """In place over a reviewer result: criteria issues/quotes/fixes, summary, top fixes, rewrite and the deep review."""
    for c in out.get("criteria") or []:
        if c.get("quote") and not quote_present(c["quote"], asset):
            c["quote"] = ""; c["issue"] = clean_finding(c.get("issue"), asset)   # the quoted span isn't in the draft: the finding goes
            c["issue"] = c["issue"] or "No specific line in your draft was found for this point."
        else:
            c["issue"] = clean_finding(c.get("issue"), asset)
        c["fix"] = clean_rewrite(c.get("fix"), asset, profile)
    out["summary"] = clean_finding(out.get("summary"), asset)
    out["top_fixes"] = [x for x in (clean_rewrite(clean_finding(str(f), asset), asset, profile) for f in out.get("top_fixes") or []) if x]
    if out.get("rewrite"): out["rewrite"] = clean_rewrite(out["rewrite"], asset, profile)
    d = out.get("deep")
    if isinstance(d, dict):
        if d.get("verdict"): d["verdict"] = clean_finding(str(d["verdict"]), asset)
        if d.get("rewrite"): d["rewrite"] = clean_rewrite(str(d["rewrite"]), asset, profile)
        fx = []
        for f in d.get("fixes") or []:
            if not isinstance(f, dict): continue
            if f.get("before") and not quote_present(f["before"], asset): continue   # a fix for a line that isn't in the draft
            if f.get("why"): f["why"] = clean_finding(str(f["why"]), asset)
            if f.get("title") and absent_tactics(str(f["title"]), asset): continue
            if f.get("after"): f["after"] = clean_rewrite(str(f["after"]), asset, profile)
            fx.append(f)
        if "fixes" in d: d["fixes"] = fx
        if d.get("next_moves"): d["next_moves"] = [clean_finding(str(x), asset) for x in d["next_moves"] if clean_finding(str(x), asset)]
    return out
