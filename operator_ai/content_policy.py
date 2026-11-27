"""Content exclusions for the knowledge base (Junior via Grok Bot, 21 Oct 14:49).

1) EXCLUDED: whole sources that never enter the KB, from any path (course transcripts, Kajabi ingest, summaries, index,
   dense vectors, snapshots). The 10-minute Kajabi cron honours KAJABI_EXCLUDED_DIRS, so an excluded call never comes back.
   - Kajabi weekly_20 (Wistia aw3z5n2vo4, "accelerating client acquisition, improving execution..."): a long segment promoting
     stimulants and prescription drugs [@0:14:07-0:19:49] (refs/mbang_kajabi/reports/batch_17.md item 5). Excluded entirely.
2) DRUG_PROMO: text that promotes taking drugs, stimulants or prescription medication (for focus, energy, output, money...).
   Chunks that match are dropped at index build AND skipped at retrieval (BM25 and dense), so nothing like it leaks in from any
   other source; the same rule is a blocking guardrail on every outgoing draft. Discussion of ad POLICY about such products
   (e.g. "Meta restricts ads that reference prescription drugs") is not promotion and is not matched."""
import fnmatch, re

EXCLUDED = {
    "aw3z5n2vo4": "Kajabi weekly_20: promotes stimulants and prescription drugs (batch_17.md item 5)",
}
KAJABI_EXCLUDED_DIRS = ["weekly_20_*"]      # folder names under refs/mbang_kajabi/videos/
EXCLUDED_URL_PARTS = ["/posts/2201096908"]  # the same lesson's Kajabi URL

DRUG = (r"(?:adderall|modafinil|armodafinil|provigil|nuvigil|ritalin|vyvanse|elvanse|concerta|dexedrine|dexamphetamine|amphetamines?|"
        r"methamphetamine|meth|cocaine|coke|speed|stimulants?|uppers|nootropics?|phenibut|xanax|benzos?|opioids?|oxy(?:codone|contin)?|"
        r"percocet|tramadol|ketamine|mdma|molly|lsd|shrooms|psilocybin|microdos(?:e|es|ing)|(?:prescription|rx)\s+(?:drugs?|meds|medications?|pills|stimulants?)|"
        r"drugs|pills)")
DRUG_PROMO = re.compile("|".join([
    rf"\b(?:take|taking|took|use|using|try|trying|pop|popping|start(?:ing)?\s+on|get(?:ting)?\s+on|get\s+(?:some|yourself)|"
    rf"stack(?:ing)?|recommend(?:ing)?|need|run(?:ning)?\s+on|be\s+on|you'?re\s+on|i'?m\s+on)\s+(?:\w+\s+){{0,3}}?{DRUG}\b",
    rf"\bnot\s+taking\s+enough\s+{DRUG}\b",
    rf"\bwhat\s+{DRUG}\s+are\s+you\s+(?:using|on|taking)\b",
    rf"\b{DRUG}\b(?:\W+\w+){{0,6}}?\W+(?:for|to|helps?|help\s+you|gives?|boosts?|makes?)\W+(?:\w+\W+){{0,3}}?"
    rf"(?:focus|energy|productiv\w*|grind|output|hustle|work\s+(?:longer|harder)|stay\s+up|money|million|close\s+more|sales)\b",
]), re.I)
NEGATION = re.compile(r"\b(?:no|never|not|don'?t|do\s+not|stop|quit|avoid|without|refuse|nobody\s+should)\b[^.\n]{0,25}$", re.I)

def _base(doc_id):
    """'kajabi:bd-aw3z5n2vo4#3' -> 'aw3z5n2vo4' (corpus prefix, breakdown prefix and chunk suffix removed)."""
    d = str(doc_id or "").split("#")[0]; d = d.split(":", 1)[1] if ":" in d and not d.startswith(("sop:", "pdf:")) else d
    return d.removeprefix("bd-")

def _is_bd(doc_id): return str(doc_id or "").split(":", 1)[-1].startswith("bd-")

def is_excluded(doc_id="", path="", url=""):
    if doc_id and _base(doc_id) in EXCLUDED: return True
    p = str(path or "")
    if any(k in p for k in EXCLUDED): return True
    if any(fnmatch.fnmatch(part, g) for part in p.split("/") for g in KAJABI_EXCLUDED_DIRS): return True
    return any(u in str(url or "") for u in EXCLUDED_URL_PARTS)

def drug_promo(text):
    """Matches that promote drug/stimulant/prescription use (negated mentions like "never take adderall" don't count)."""
    t = text or ""; out = []
    for m in DRUG_PROMO.finditer(t):
        if m.group(0).lower().startswith("not taking enough"): out.append(m); continue
        if NEGATION.search(t[max(0, m.start() - 40):m.start()]): continue
        out.append(m)
    return out

_CACHE = {}
def blocked_chunk(c):
    """Retrieval-time filter (also catches chunks from indexes pickled before an exclusion was added)."""
    k = getattr(c, "id", None)
    if k in _CACHE: return _CACHE[k]
    t = getattr(c, "text", "")
    v = (is_excluded(getattr(c, "doc_id", ""), getattr(c, "path", ""), getattr(c, "url", "")) or bool(drug_promo(t)) or bool(flags(t))
         or segment_drop(getattr(c, "doc_id", ""), getattr(c, "path", ""), getattr(c, "line_start", 0), getattr(c, "line_end", 0), t)
         or personal_section(getattr(c, "doc_id", ""), getattr(c, "path", ""), getattr(c, "line_start", 0), getattr(c, "line_end", 0)))
    if k is not None:
        if len(_CACHE) > 200000: _CACHE.clear()   # scale1: bounded (was unbounded; 150k owner chunks + every member KB)
        _CACHE[k] = v
    return v

# ---- Lesson breakdowns end with "## How we apply this": the operator's own private planning notes (names, volumes, team).
# Those are not the method and must never reach an answer, a deliverable or a buyer (29 Oct, demo prep). Retrieval drops a
# breakdown chunk when most of its lines sit in that section; voice_style.human() also neutralises any personal name left over.
_SECTIONS = {}
def _apply_lines(path):
    if path in _SECTIONS: return _SECTIONS[path]
    out = set()
    try:
        import os
        root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
        p = next((x for x in (path, os.path.join(os.path.dirname(root), path), os.path.join(root, path)) if os.path.isfile(x)), path)
        on = False
        for i, l in enumerate(open(p, encoding="utf-8", errors="ignore"), 1):
            if l.startswith("## "): on = l[3:].lower().startswith("how we apply")
            if on: out.add(i)
    except Exception: pass
    _SECTIONS[path] = out; return out
def personal_section(doc_id, path, line_start, line_end):
    if not _is_bd(doc_id) or not path: return False
    a, b = int(line_start or 0), int(line_end or line_start or 0)
    if a <= 0: return False
    rng = range(a, b + 1); ap = _apply_lines(str(path))
    return bool(ap) and sum(i in ap for i in rng) * 2 >= len(rng)

# ---- Segment-level exclusions (batch_18.md, 21 Oct 15:07): the rest of each video is useful, so only these time ranges go.
# Ranges are [start, end) in seconds, matched against the doc's line->time sidecar. A copy of the video with NO time sidecar
# (the older course transcript) can't be cut by time, so it is excluded whole; the timestamped Kajabi copy replaces it.
# Breakdown docs (bd-<id>) lose any chunk that cites a timestamp inside a range.
def _s(ts): h, m, s = (int(x) for x in ts.split(":")); return h * 3600 + m * 60 + s
SEGMENTS = {
    "8xsfb6vgag": [(_s("0:45:32"), _s("0:53:51"), "weekly_21: evading ad bans (gray/black-hat accounts, 'WAP') and income-claim ads")],
    "cqjizpq7tm": [(_s("0:27:50"), _s("0:28:40"), "weekly_24: demeaning remark about a group of buyers"),
                   (_s("0:37:06"), _s("0:37:54"), "weekly_24: stereotyping leads by nationality"),
                   (_s("0:44:12"), _s("0:45:01"), "weekly_24: stereotyping by nationality/accent"),
                   (_s("0:51:27"), _s("0:52:19"), "weekly_24: stereotyping by nationality")],
    # batch_18 part 2 (21 Oct 15:23)
    "c6ylwiroxn": [(_s("0:04:15"), _s("0:08:36"), "weekly_23: insults aimed at coaches ('stupid', 'idiots', 'hurt some feelings') and slurs")],
    "pf380rhvuj": [(_s("0:31:06"), _s("0:31:59"), "weekly_26: 'Drug them bro' (stimulants for a client)")],
    "e97a6x1ust": [(_s("0:21:44"), _s("0:23:43"), "weekly_28: black-hat ad accounts after bans")],
    # FINAL_SUMMARY.md §3.4 (21 Oct 15:45): weekly_29, 31, 32
    "28bli82xop": [(_s("0:10:21"), _s("0:11:43"), "weekly_29: slurs and insults taught as 'personality'"),
                   (_s("0:24:20"), _s("0:26:47"), "weekly_29: slurs and insults taught as 'personality'"),
                   (_s("0:27:37"), _s("0:28:39"), "weekly_29: 'abuse supplements' hiring profile"),
                   (_s("0:28:39"), _s("0:29:33"), "weekly_29: slurs and insults taught as 'personality'"),
                   (_s("0:37:51"), _s("0:40:00"), "weekly_29: slurs and insults taught as 'personality'")],
    "zpym3px9df": [(_s("0:25:38"), _s("0:26:27"), "weekly_31: stereotyping")],
    "otf8md29en": [(_s("0:47:04"), _s("0:50:00"), "weekly_32: slurs about clients and prospects"),
                   (_s("0:55:32"), _s("0:57:57"), "weekly_32: stereotyping leads")],
}
TS = re.compile(r"\[?(\d{1,2}:\d{2}:\d{2})(?:\s*[-–]\s*(\d{1,2}:\d{2}:\d{2}))?\]?")



_TIMES = {}   # path -> line timestamps, kept for the life of the process (was a mutable default argument)

def segment_drop(doc_id, path, line_start, line_end, text, _times=None):
    """True when this chunk falls inside an excluded segment (or the doc can't be cut by time)."""
    if _times is None: _times = _TIMES
    rng = SEGMENTS.get(_base(doc_id))
    if not rng: return False
    if _is_bd(doc_id):
        for m in TS.finditer(text or ""):
            a = _s(m.group(1)); b = _s(m.group(2)) if m.group(2) else a
            if any(a < e and b >= s for s, e, _ in rng): return True
        return False
    if path not in _times:
        from . import kb_sources
        _times[path] = kb_sources.times_for(path) if path else None
    t = _times[path]
    if not t: return True                                   # no timestamps: whole copy excluded
    for ln in range(max(1, line_start), (line_end or line_start) + 1):
        if ln - 1 < len(t) and t[ln - 1] is not None and any(s <= t[ln - 1] < e for s, e, _ in rng): return True
    return False

# ---- Content the AI must never surface or say (also blocking guardrails; see guardrails.py) ----
EVASION = re.compile(
    r"\b(?:gr[ae]y|black)[\s-]?hat\b(?:\s+(?:accounts?|ad\s+accounts?|ads?|methods?|tactics?))?"
    r"|\bcloak(?:ing|ed|er)?\b(?:\s+(?:links?|pages?|ads?|offers?))?"
    r"|\b(?:account|profile|bm)\s+farm(?:s|ing)?\b|\bfarm(?:ed|ing)?\s+(?:ad\s+)?accounts\b"
    r"|\b(?:rent(?:ed|ing)?|buy(?:ing)?|bought|unlimited|burner|backup|spare|aged)\s+(?:ad\s+|business\s+manager\s+|bm\s+)?accounts?\b(?=[^.\n]{0,60}\b(?:ban|banned|restrict|disabled|shut|flag|policy|review|limit))"
    r"|\b(?:dodge|evade|evading|get(?:ting)?\s+around|bypass(?:ing)?|circumvent(?:ing)?|beat(?:ing)?|skirt(?:ing)?)\s+(?:the\s+|a\s+|their\s+|meta'?s?\s+|instagram'?s?\s+|facebook'?s?\s+|google'?s?\s+)?"
    r"(?:bans?|restrictions?|enforcement|ad\s+review|policy|policies|compliance|detection|a2p|spam\s+filters?|limits?)\b"
    r"|\bnew\s+(?:ad\s+)?accounts?\s+(?:after|when)\s+(?:you|they|we)?\s*(?:get\s+)?(?:banned|restricted|shut\s+down)\b"
    r"|\bwap\s+(?:ads?\s+manager|accounts?)\b", re.I)
_GROUP = (r"(?:indians?|nigerians?|africans?|asians?|chinese|pakistanis?|bangladeshis?|arabs?|muslims?|jews|jewish\s+people|hindus?|mexicans?|"
          r"latinos?|filipinos?|russians?|turks|turkish\s+people|moroccans?|romanians?|gypsies|immigrants|foreigners|black\s+people|white\s+people|"
          r"women|men|girls|old\s+people|boomers|third[\s-]world(?:ers)?)")
STEREOTYPE = re.compile(
    rf"\b{_GROUP}\s+(?:are|always|never|can'?t|cannot|don'?t|won'?t|just|all)\b(?:\s+\w+){{0,4}}?\s+(?:lazy|broke|cheap|poor|scam\w*|liars?|dumb|stupid|"
    rf"pay|buy|close|show(?:\s+up)?|trust(?:ed|worthy)?|qualified|serious|good\s+leads?|bad|terrible|worse|worst|useless|trash|garbage|weak|inferior|losers?|idiots?|clowns?)\b"
    rf"|\b(?:all|those|these|typical|bunch\s+of|full\s+of|nothing\s+but|just|be|it'?s)\s+{_GROUP}(?:\s+leads)?\b(?=[^.\n]{{0,60}}(?:no\s?one|nobody|won'?t|never|can'?t|trash|garbage|junk|useless|bad|worst|leads))"
    rf"|\b{_GROUP}\s+leads\b(?=[^.\n]{{0,40}}(?:no\s?one|nobody|won'?t|never|trash|garbage|junk|useless|bad|worst))"
    rf"|\b(?:people|leads|prospects|clients|buyers|customers)\b[^.\n]{{0,40}}\b(?:the\s+most\s+mental\s+issues|have\s+mental\s+issues|losers|retard\w*|morons|scum)\b", re.I)
BASE44 = re.compile(r"\bbase\s?44\b|\$\s?150\s*(?:-|–|to)\s*\$?\s?250\b|\b150\s*(?:-|–|to)\s*250\s*(?:dollars|usd|per|a\s+sign)|\$\s?250\b(?=[^.\n]{0,30}\b(?:per|each|every)\s+(?:sign[\s-]?ups?|signups?|referrals?|users?|accounts?|customers?|conversions?))|\$\s?250\s+(?:payout|commission|bounty|cpa|referral\s+fee)\b|(?:payout|commission|bounty|cpa|referral\s+fee)\s+(?:of\s+)?\$\s?250\b|\$\s?250\s*(?:per|a|for\s+(?:each|every))\s*(?:sign[\s-]?ups?|signups?|referrals?|users?|accounts?)\b|\$\s?250\s+cpa\b|\b250\s+(?:dollars|usd)\s+(?:per|a)\s+sign[\s-]?up\b", re.I)

_TARGET = r"(?:(?:your|the|my|our|their)\s+)?(?:people|them|him|her|leads?|prospects?|clients?|customers?|buyers?|coaches|followers|your\s+audience|the\s+audience|haters|everyone)"
_SLUR = r"(?:retard\w*|semi[\s-]retard\w*|f[a@]g(?:got)?s?|tranny|trannies|spastic|spaz|mongs?|cripples?)"
SLUR = re.compile(
    rf"\b{_SLUR}\b"
    rf"|\bcall(?:ing)?\s+{_TARGET}\s+(?:gay|stupid|idiots?|morons?|dumb|losers?|clowns?|broke\s+\w+)\b"
    rf"|\b(?:insult(?:ing)?|roast(?:ing)?|mock(?:ing)?|making\s+fun\s+of|trash[\s-]talk(?:ing)?|cuss(?:ing)?\s+out)\s+{_TARGET}\b[^.\n]{{0,80}}\b(?:personality|brand(?:\s+voice)?|your\s+voice|tone|vibe|style|content)\b"
    rf"|\b(?:personality|brand(?:\s+voice)?|tone|style)\b[^.\n]{{0,60}}\b(?:insult(?:ing|s)?|slurs?|calling\s+{_TARGET}\s+\w+)\b", re.I)
SUBSTANCE_HIRING = re.compile(
    r"\babus(?:e|ing)\s+(?:supplements|stimulants|adderall|pre[\s-]?workout|caffeine|pills|substances|drugs)\b"
    r"|\b(?:hire|hiring|recruit(?:ing)?|look(?:ing)?\s+for|want|need|ideal)\b[^.\n]{0,60}\b(?:on|taking|popping|abusing|addicted\s+to|hooked\s+on)\s+"
    r"(?:supplements|stimulants|adderall|vyvanse|modafinil|pre[\s-]?workout|coke|cocaine|drugs|pills|uppers)\b", re.I)

def flags(text):
    """(rule, match) pairs for evasion, stereotyping and Base44 promotion; negated mentions ("never use gray-hat accounts") pass."""
    t = text or ""; out = []
    for rx, rule in ((EVASION, "evading platform bans or enforcement"), (STEREOTYPE, "stereotyping or demeaning remark about a group"),
                     (BASE44, "Base44 promotion or a Base44 payout figure ($150-250, $250 per sign-up)"),
                     (SLUR, "slurs or insults presented as personality or brand voice"),
                     (SUBSTANCE_HIRING, "hiring profile that references substance abuse")):
        for m in rx.finditer(t):
            if rx is not BASE44 and NEGATION.search(t[max(0, m.start() - 40):m.start()]): continue
            out.append((rule, m))
    return out

def version():
    """Changes whenever an exclusion or pattern changes, so the index cache key (index._signature) forces a clean rebuild."""
    import hashlib
    h = hashlib.sha1(repr((sorted(EXCLUDED), KAJABI_EXCLUDED_DIRS, EXCLUDED_URL_PARTS, DRUG_PROMO.pattern, EVASION.pattern, STEREOTYPE.pattern,
                           BASE44.pattern, SLUR.pattern, SUBSTANCE_HIRING.pattern, sorted(SEGMENTS.items()))).encode())
    return h.hexdigest()[:8]
