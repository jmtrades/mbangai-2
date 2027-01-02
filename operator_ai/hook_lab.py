"""methodgap-v1: Hook & headline lab, done for the member.

hooks(brief)     -> up to 50 spoken-video ad hooks: 10 angles x 5, each built on one of 15 proven hook structures, every one through the
                    quality controls (topic named in the line, 8-14 words, has a verb, makes sense alone, not a bare CTA) and the ad
                    compliance check. Structures that are first-person result stories, timed results or invented statistics only run when
                    the member supplies the real proof/stat (programme rule: never invent results), so the default set is claim-free.
headlines(brief) -> page/ad headlines that are broad enough to scale but re-state the click's intent, scored 0-100 with reasons.
score_headline() -> grade the member's own headline with the same rubric and say what to change.

Deterministic (free, repeatable). Optional AI variants go through prompt_library ('hooks.generate', 'headlines.generate') and come back
through the same QC + compliance filter. Internal provenance: a 50-hook system sheet in the ads library (haynes:doc:df71d4976827) and
the programme's creative rules (mbang_method creative.1/4/5/7/12). Member-facing text never names a person."""
import re
from . import ad_compliance as AC

VERSION = "hook_lab@1"
ANGLES = [("problem", "Problem first"), ("solution", "Solution first"), ("contrarian", "Contrarian / pattern interrupt"), ("curiosity", "Curiosity gap"),
          ("authority", "Authority / credibility"), ("data", "Statistic / data"), ("vision", "Outcome vision"), ("objection", "Objection flip"),
          ("mechanism", "Unusual mechanism"), ("risk", "Risk reversal / timing")]
# id, structure (member wording), template, needs, angles it suits
FRAMEWORKS = [
    (1, "You're doing X wrong, here's the fix", "You're probably getting {action} wrong. Here's how to fix it.", ("action",), ("problem", "contrarian")),
    (2, "Most people fail at X because of one mistake", "Most {audience} struggle with {topic} because of one simple mistake.", ("topic",), ("problem", "contrarian", "curiosity")),
    (3, "The strategy no one talks about", "The {mechanism} for {topic} that almost nobody is talking about.", ("mechanism", "topic"), ("curiosity", "mechanism", "solution")),
    (4, "What if everything you knew was wrong?", "What if everything you've been told about {problem} is wrong?", ("problem",), ("contrarian", "curiosity")),
    (5, "Tired of X? Try this", "Tired of {problem}? Try {a_mechanism} instead. Watch this.", ("problem", "mechanism"), ("problem", "solution", "mechanism")),
    (6, "This one change made X easier", "This one change to {topic} makes everything else easier. Here it is.", ("topic",), ("solution", "vision")),
    (7, "X% of people fail at Y", "{stat} of {audience} struggle with {topic}. Here's what the rest do.", ("stat", "topic"), ("data",)),
    (8, "Here's how I solved X", "Here's how I solved {problem} using {a_mechanism}.", ("problem", "mechanism", "proof"), ("authority", "solution")),
    (9, "Stop doing X, do this instead", "Stop {common_advice}. Do this instead for {topic}.", ("common_advice",), ("contrarian", "objection", "problem")),
    (10, "The simplest way nobody's telling you", "The simplest way to {goal_v} that nobody seems to tell you.", ("goal",), ("solution", "curiosity", "vision")),
    (11, "Here's my routine for X", "Here's the exact routine I use for {topic}. Steal it.", ("topic",), ("authority", "solution", "vision")),
    (12, "How I got X by doing Y", "How I got {outcome} by using {a_mechanism} instead.", ("outcome", "mechanism", "proof"), ("authority", "mechanism")),
    (13, "I tested N options, this one wins", "I tested {tested} options for {topic} and this one wins.", ("tested", "topic", "proof"), ("data", "authority")),
    (14, "I'm an X and tried N things so you don't have to", "As {authority}, I've tried the usual {topic} advice so you don't have to.", ("authority", "topic"), ("authority", "objection")),
    (15, "The only X you'll ever need", "This is the only {mechanism} you'll need for {topic}.", ("mechanism", "topic"), ("mechanism", "solution", "risk")),
]
EXTRA = {   # angle-specific structures so every angle has at least five distinct lines
    "problem": ["If you keep running into {problem}, your {topic} has one gap.", "Struggling with {problem}? It's usually not what {audience} think.",
                "Here's the real reason {audience} keep running into {problem}.", "{problem_cap} isn't bad luck. It's one fixable gap in your {topic}.",
                "Still dealing with {problem}? Watch this before you change your {topic}."],
    "solution": ["Here's a simple way {audience} can {outcome_v} with {a_mechanism}.", "Do this one thing with {topic} and watch what changes.",
                 "The {topic} fix that helps {audience} {outcome_v}.", "Here's the step-by-step {topic} plan that {audience} can copy today.",
                 "A simple {topic} change that helps {audience} {outcome_v}."],
    "contrarian": ["Unpopular opinion: {common_advice} is hurting your {topic}.", "Everyone tells you to keep {common_advice}. Here's why that backfires for {audience}.",
                   "Most {topic} advice for {audience} is backwards. Here's why.", "Forget what you've heard about {topic}. Do this instead.",
                   "The {topic} rule {audience} should break right now."],
    "curiosity": ["There's a reason {audience} keep hitting {problem}. Here it is.", "Why so many {audience} find {topic} hard, and what actually fixes it.",
                  "Nobody explains this part of {topic} to {audience}. So I will.", "The part of {topic} that {audience} almost always miss.",
                  "This is what separates {audience} who get {topic} right."],
    "authority": ["What I'd tell {audience} about {topic}, after years of doing it.", "Here's what working with {audience} taught me about {topic}.",
                  "The {topic} advice I give {audience} first, every single time.", "After years of {topic}, this is the one thing I'd change first.",
                  "If I were starting {topic} from scratch, here's what I'd do."],
    "data": ["The number most {audience} ignore when it comes to {topic}.", "One number tells you whether your {topic} is actually working.",
             "Most {audience} track the wrong number for {topic}. Watch this.", "The {topic} metric that matters more than anything else you track.",
             "Here's the simple maths behind {topic} that {audience} usually skip."],
    "vision": ["Picture {outcome} without {problem}. Here's how it works.", "Imagine {topic} that actually helps you {outcome_v}. Here's how.",
               "What {topic} looks like when it's done properly for {audience}.", "Here's what changes when {audience} finally get {topic} right.",
               "Imagine never worrying about {problem} again. Here's the {topic} plan."],
    "objection": ["Think {objection}? Watch this before you decide on {topic}.", "If you think {topic} needs {objection_short}, watch this first.",
                  "Worried {objection}? Here's how {audience} handle {topic} anyway.", "Tried {topic} before and it didn't work? Here's what was missing.",
                  "Not sure {topic} will work for you? Watch this first."],
    "mechanism": ["The {mechanism} behind {outcome}, explained in under a minute.", "Here's how {a_mechanism} works, and why {audience} are switching to it.",
                  "Why {a_mechanism} beats {common_advice} for {topic}.", "The odd little {mechanism} that makes {topic} so much easier.",
                  "Here's the {mechanism} I'd use for {topic}, step by step."],
    "risk": ["Before you spend another penny on {topic}, watch this first.", "Before you try another {topic} course or programme, watch this.",
             "Don't change anything about {topic} until you've seen this.", "Try this with {topic} first. If it doesn't fit, you've lost nothing.",
             "Watch this before you make your next big {topic} decision."],
}
VERB = re.compile(r"\b(?:is|are|was|were|be|do|does|did|doing|get|got|gets|try|watch|stop|fix|make|makes|use|using|struggle|tested|tried|told|think|steal|handle|looks|works|work|wins|need|keep|keeps|feels|fixes|tells|track|ignore|changed|solved|picture|imagine|spend|lost|explained|switching|backfires|taught|give|matters|happening|seen|decide|running|becomes|seems)\b", re.I)
CTA_ONLY = re.compile(r"^\s*(?:book|buy|click|sign up|register|join|tap|call|get started|apply|download)\b[^.?!]{0,30}[.!]?\s*$", re.I)

# item 17: an amount is one word, however it is typed ("4 000 €", "4\u202f000 €", "€4,000", "4.000 EUR")
_NUMBER = r"\d{1,3}(?:[ \u00a0\u202f\u2009.,']\d{3})+(?:[.,]\d{1,2})?|\d+(?:[.,]\d+)?"
_AMOUNT = rf"(?:(?:[£$€]|(?:GBP|USD|EUR|CHF|SEK|NOK|DKK|PLN)\s)\s?(?:{_NUMBER})(?:\s?[kKmM]\b)?|(?:{_NUMBER})(?:\s?[kKmM]\b)?\s?(?:[£$€]|(?:GBP|USD|EUR|CHF|SEK|NOK|DKK|PLN|kr|zł)\b))"
_PRICE_TAIL = re.compile(rf"\s*(?:[,(:–-]\s*)?(?:\b(?:at|for|from|priced at|costing|à|a|pour|für|zu|por|per|voor|till|för|til|za|da|de)\s+)?{_AMOUNT}\)?(?:\s*(?:/|per|a|par|pro|al|por)\s*\w+)?\s*$", re.I)


def _clean(v, n=60):
    s = re.sub(r"\s+", " ", str(v or "")).strip().strip(".")
    if len(s) <= n: return s
    for m in re.finditer(_AMOUNT, s):   # the cut never lands inside an amount: "4 000 €" goes whole or stays whole
        if m.start() < n < m.end(): return s[:m.start()].rstrip()
    return s[:n]


def _no_price(v):
    """The name of the thing without its price: "accompagnement à 4 000 €" -> "accompagnement". Left alone when nothing else is there."""
    return _PRICE_TAIL.sub("", v or "").strip() or (v or "")


def _lc(v): v = _clean(v); return v[:1].lower() + v[1:] if v and not re.match(r"^[A-Z]{2,}|^I\b", v) else v

_NOT_TOPIC = re.compile(r"^(?:it|this|that|them|these|those|one|mine|ours|the (?:ad|ads|creative|headline|headlines|hook|hooks|offer|thing|one)|my (?:ad|ads|offer|thing))$", re.I)

def brief_from(d):
    b = {k: _clean(d.get(k)) for k in ("topic", "audience", "outcome", "problem", "mechanism", "common_advice", "action", "goal", "objection", "authority", "stat", "proof", "tested", "offer")}
    if _NOT_TOPIC.match(b["topic"]): b["topic"] = ""   # audit 596 item 8: "it" is not a topic (it made "The it plan for business owners")
    if not b["topic"]: b["topic"] = b["offer"] or b["mechanism"] or ""
    b["topic"], b["mechanism"] = _no_price(b["topic"]), _no_price(b["mechanism"])   # item 17: a hook is about the offer, not its price tag
    if b["mechanism"].lower() == b["topic"].lower(): b["mechanism"] = ""
    if not b["topic"]: raise ValueError("Tell me the core topic (what the offer is about), e.g. 'getting dental patients from ads'.")
    from . import business_fit as _bf   # audit 596 item 8: who it is for comes from the member's own facts; a business that serves the public is never "business owners"
    said = " ".join(str(d.get(k) or "") for k in ("topic", "offer", "mechanism", "outcome", "problem", "business_name", "business", "niche", "avatar"))
    public = _bf.kind(said) == "consumer"
    b["audience"] = b["audience"] or _bf.audience({k: d.get(k) for k in ("niche", "avatar", "icp", "offer", "business_name")}, said, default="business owners")
    b["outcome"] = _lc(b["outcome"]) or ("the right help" if public else "more of the right customers")
    b["problem"] = _lc(b["problem"]) or ("guesswork" if public else "inconsistent results")
    b["goal"] = _lc(b["goal"]) or _lc(b["outcome"])
    b["action"] = _lc(b["action"]) or b["topic"]
    b["mechanism"] = re.sub(r"^(?:a|an|the|my|our|your)\s+", "", _lc(b["mechanism"]), flags=re.I) or "simple system"   # templates add their own article
    b["common_advice"] = _lc(b["common_advice"]) or "copying what everyone else does"
    b["objection"] = _lc(b["objection"]) or "it takes too much time"
    b["objection_short"] = re.sub(r"^(?:it\s+)?(?:takes|needs|costs)\s+", "", b["objection"]) or b["objection"]
    b["stat"] = b["stat"] if re.search(r"\d", b["stat"] or "") else ""
    b["tested"] = b["tested"] if re.search(r"\d", b["tested"] or "") else ""
    b["proof"] = b["proof"] if b["proof"] and len(b["proof"]) > 8 else ""
    b["authority"] = b["authority"] if b["authority"] else ""
    return b

_STOP = {"the", "and", "for", "you", "our", "get", "all", "any", "can", "new", "way", "how", "who", "why", "not", "out", "own", "with", "your", "from", "that", "this", "more", "using", "into", "have", "they", "people", "owners", "business", "better", "results", "simple", "system"}
def _anchors(b):
    return sorted({w for k in ("topic", "audience", "mechanism") for w in re.findall(r"[a-z0-9]{3,}", (b.get(k) or "").lower()) if w not in _STOP})

def _cut(v, n):
    c = re.split(r"\s+(?:on|in|at|during|when|because|while|every)\s+", v or "")[0]
    return c if len(c.split()) >= 2 or len((v or "").split()) <= 1 else v

def _art(m):
    return m if re.match(r"^(?:a|an|the|my|our|your)\b", m, re.I) or m.endswith("s") else ("an " if m[:1].lower() in "aeiou" else "a ") + m

_DURATION = re.compile(r"^(?:(?:a|an|the|my|our|your)\s+)?(?:\d{1,3}[- ](?:week|day|month|minute)s?|\d{1,3}-?(?:wk|d))\s+", re.I)


def short_topic(topic):
    """C-08: a shorter topic that still reads naturally: leading article / duration dropped ("12-week fat loss programme" -> "fat loss
    programme"); never cut inside the noun phrase ("loss programme" was the live failure)."""
    t = _DURATION.sub("", (topic or "").strip()).strip()
    t = re.sub(r"^(?:a|an|the|my|our|your)\s+", "", t, flags=re.I)
    return t or topic


def truncated(line, topic):
    """C-08: True when a hook uses the end of the topic without the words in front of it ("loss programme" without "fat")."""
    full = short_topic(topic).lower(); w = full.split()
    if len(w) < 3: return False
    low = (line or "").lower()
    for k in range(2, len(w)):
        tail = " ".join(w[-k:])
        if tail in low and full not in low and not re.search(r"\b" + re.escape(" ".join(w[-k - 1:])) + r"\b", low): return True
    return False


def grade(line, b):
    """C-08: one score per hook (0-100): the ad compliance score, 0 when a quality control fails or the topic is cut short."""
    ok, _why = qc(line, b.get("topic"), _anchors(b), b)
    if not ok or truncated(line, b.get("topic")): return 0
    return int(AC.check(line)["score"])


_NUMW = {"one": 1, "two": 2, "three": 3, "four": 4, "five": 5, "six": 6, "seven": 7, "eight": 8, "nine": 9, "ten": 10, "a dozen": 12, "twenty": 20, "fifty": 50}


def requested_count(text):
    """C-08: "Write me 3 Meta ad hooks" -> 3; None when no count was asked for."""
    m = re.search(r"\b(\d{1,3}|one|two|three|four|five|six|seven|eight|nine|ten|a dozen|twenty|fifty)\s+(?:[\w-]+\s+){0,4}?hooks?\b", text or "", re.I)
    if not m:
        from .write_ask import short_ask
        want = short_ask(text)
        return want[0] if want and want[2] == "hook" else None
    v = m.group(1).lower(); n = int(v) if v.isdigit() else _NUMW.get(v)
    return n if n and 1 <= n <= 100 else None


def pick(hooks_, b, n):
    """C-08: the n best hooks by grade (>= 85 only), one angle at a time so the set isn't rewordings of one idea."""
    scored = [dict(h, grade=grade(h["hook"], b)) for h in hooks_]
    good = sorted([h for h in scored if h["grade"] >= 85], key=lambda h: -h["grade"])
    out, by = [], {}
    for h in good: by.setdefault(h["angle"], []).append(h)
    while len(out) < n and any(by.values()):
        for a in list(by):
            if by[a] and len(out) < n: out.append(by[a].pop(0))
    return out


def short_brief(b):
    s = dict(b)
    s["topic"] = short_topic(b["topic"])   # C-08: was the last two words ("loss programme")
    s["outcome"] = _cut(b["outcome"], 4); s["goal"] = _cut(b["goal"], 4); s["problem"] = _cut(b["problem"], 3)
    mw = b["mechanism"].split(); s["mechanism"] = " ".join(mw[-2:]) if len(mw) > 2 else b["mechanism"]
    s["common_advice"] = b["common_advice"]; s["objection"] = _cut(b["objection"], 4); s["action"] = s["topic"]
    return s

def qc(line, topic, anchors=None, evidence=""):
    """The quality controls every hook must pass. -> (ok, [reasons])"""
    why = []
    from . import claim_check
    _, unsupported = claim_check.check(line, member_text=str(evidence or topic or ""))
    if unsupported or any(m[0].lower() not in str(evidence or topic).lower() for m in
                          re.finditer(r"(?i)[£$€]\s*[\d,.]+k?|\b\d+(?:\.\d+)?k\b|\b(?:banked|lost)\s+\d+|\d+\s+(?:new )?(?:clients|bookings|calls)\b",line)):
        why.append("unsupported result")
    w = len(re.findall(r"[A-Za-z0-9'’£$%-]+", line))
    if not 8 <= w <= 14: why.append(f"{w} words (needs 8-14)")
    tw = anchors if anchors is not None else [x for x in re.findall(r"[a-z0-9]{3,}", (topic or "").lower()) if x not in _STOP]
    if tw and not any(x in line.lower() for x in tw): why.append("doesn't name the topic")
    if not VERB.search(line): why.append("no verb")
    if CTA_ONLY.match(line): why.append("is only a call to action")
    if re.search(r"\{|\}", line): why.append("unfilled slot")
    c = AC.check(line)
    if c["score"] < 85 or any(i["severity"] == "high" for i in c["issues"]): why.append("compliance: " + ", ".join(i["area"] for i in c["issues"][:2]))
    return (not why), why

def _fill(tpl, b):
    try: s = tpl.format(**b)
    except (KeyError, IndexError): return ""
    s = re.sub(r"\s+", " ", s).strip()
    return s[:1].upper() + s[1:]

def hooks(d, per_angle=5):
    b = brief_from(d)
    have = {k for k, v in b.items() if v}
    anchors = _anchors(b)
    sb = short_brief(b)
    for x in (b, sb): x["a_mechanism"] = _art(x["mechanism"]); x["goal_v"] = _verbify(x["goal"]); x["outcome_v"] = _verbify(x["outcome"]); x["problem_cap"] = x["problem"][:1].upper() + x["problem"][1:]
    variants = [b, sb]
    aw = b["audience"].split()
    if len(aw) > 2:   # C-08: a shorter audience ("dental clinics" for "private dental clinics"); the topic itself is never cut
        sa = dict(sb, audience=" ".join(aw[-2:])); variants.append(sa)
    used = set()
    out, seen, rejected = [], set(), 0
    for aid, alabel in ANGLES:
        cands = []
        for fid, fname, tpl, needs, angles in FRAMEWORKS:
            if aid in angles and set(needs) <= have: cands.append((fid, fname, tpl))
        for i, tpl in enumerate(EXTRA.get(aid, [])): cands.append((f"{aid}{i+1}", "angle structure", tpl))
        for fid, fname, tpl, needs, _a in FRAMEWORKS:   # then any structure that fits, for variety
            if set(needs) <= have and all(fid != c[0] for c in cands): cands.append((fid, fname, tpl))
        got = []
        for fid, fname, tpl in cands:
            if tpl in used: continue
            line, ok = "", False
            for bb in variants:
                line = _fill(tpl, bb)
                key = re.sub(r"[^a-z]", "", line.lower())
                if not line or key in seen: line = ""; continue
                ok, why = qc(line, b["topic"], anchors)
                if ok: break
            if not line: continue
            if not ok: rejected += 1; continue
            seen.add(key); used.add(tpl); got.append({"angle": aid, "angle_label": alabel, "framework": fid, "structure": fname, "hook": line})
            if len(got) >= per_angle: break
        out += got
    skipped = [f[1] for f in FRAMEWORKS if "proof" in f[3] and not b["proof"]] + ([FRAMEWORKS[6][1]] if not b["stat"] else [])
    return {"version": VERSION, "brief": {k: b[k] for k in ("topic", "audience", "outcome", "problem", "mechanism")}, "hooks": out, "count": len(out),
            "angles": len({h["angle"] for h in out}), "rejected_by_qc": rejected,
            "skipped_structures": skipped, "skipped_note": ("Result-story and statistic structures were left out because they need your real, provable result or a real statistic. "
                                                              "Give me one and I'll add them.") if skipped else "",
            "qc": ["names the topic", "8-14 words", "has a verb", "makes sense on its own", "not just a call to action", "passes the ad compliance check"],
            "how_to_use": "Pair each hook with a body that argues the same one reason to buy (don't bolt many hooks onto one body). Launch several angles, not rewordings of one."}

# ---------------- hook claim scan (Package 21) ----------------
AUTHORITY = re.compile(r"#\s?1\b|\b(?:number one|no\.?\s?1|leading|award[- ]winning|world[- ]class|top[- ]rated|best[- ]selling|certified|trusted by|recommended by|"
                       r"featured in|as seen (?:on|in)|experts?|industry leader|years of experience|as (?:a|an) (?:[a-z-]+ )?[a-z-]+(?:ist|ant|or|er|ian))\b", re.I)

def claim_scan(line, evidence_text="", authority=""):
    """Reject the things a hook may not assert without the member's evidence: a number not in the evidence, an authority claim not in the
    member's stated authority, and any scarcity/urgency the compliance and house rules flag. -> {ok, rejections[]}"""
    t = line or ""; out, review = [], []
    ev = {x.strip(".,").replace(",", "") for x in re.findall(r"\d[\d,.]*", evidence_text or "")}
    for n in re.findall(r"\d[\d,.]*", t):
        k = n.strip(".,").replace(",", "")
        if k and k not in ev: out.append({"type": "unverified_number", "match": n, "fix": "Use only a figure that is in your profile or proof, or drop it."})
    auth_words = set(re.findall(r"[a-z]{4,}", (authority or "").lower()))
    for m in AUTHORITY.finditer(t):
        words = set(re.findall(r"[a-z]{4,}", m.group(0).lower())) - {"seen", "featured", "trusted", "recommended", "years", "experience", "leading"}
        if not authority or not (words and words <= auth_words):
            out.append({"type": "unverified_authority", "match": m.group(0), "fix": "Say what you do and for whom; add credentials only from your profile's authority line."})
    c = AC.check(t)
    for i in c["issues"]:
        if i["rule"] == "fake_scarcity": out.append({"type": "scarcity", "match": (i["quotes"] or [t])[0][:80], "fix": i["fix"]})
    try:
        from . import guardrails as _G
        for f in _G.deception_flags(t):
            if f["rule"] == _G.T_SCARCE: out.append({"type": "scarcity", "match": f["match"], "fix": "Only a true deadline or limit with its basis stated."})
        for f in _G.review_flags(t):
            if f["rule"] == _G.REVIEW_RULE: review.append({"type": "deadline_needs_basis", "match": f["match"], "fix": "A person confirms this deadline or limit is real and states its basis before approval."})
    except Exception: pass
    seen, dedup = set(), []
    for r in out:
        k = (r["type"], r["match"].lower())
        if k not in seen: seen.add(k); dedup.append(r)
    return {"ok": not dedup, "rejections": dedup, "review": review}

# ---------------- headlines ----------------
JARGON = re.compile(r"\b(?:synerg\w*|leverag\w*|paradigm|holistic|ecosystem|integrators?|ninja|guru|rockstar|disrupt\w*|next[- ]level|game[- ]chang\w*|10x|unlock(?:ing)? your|quantum|alchemy|blueprint to (?:abundance|freedom))\b", re.I)
HL_T = [
    "How {audience} {outcome_v} without {problem}",
    "The {mechanism} that helps {audience} {outcome_v}",
    "For {audience}: {outcome_v}, without {problem}",
    "Why most {audience} struggle with {topic} (and the simple fix)",
    "Free training: how {audience} can {outcome_v}",
    "{audience_cap}: a simpler way to {outcome_v}",
    "The {topic} plan for {audience} who want to {outcome_v}",
    "Get {outcome_n} with a {mechanism} built for {audience}",
    "Stop guessing with {topic}. Here's how {audience} {outcome_v}",
    "What every one of {audience} should know before trying {topic}",
]

def _verbify(o):
    o = _lc(o)
    if re.match(r"^(?:get|win|fill|book|grow|land|sign|attract|build|double|increase|cut|reduce|stop|find|launch|scale|hire|sell|close|make)\b", o): return o
    return "get " + o

def headlines(d, n=10, ad_promise=""):
    b = brief_from(d)
    b["outcome_v"] = _verbify(b["outcome"]); b["outcome_n"] = re.sub(r"^(?:get|win)\s+", "", b["outcome_v"]); b["audience_cap"] = b["audience"][:1].upper() + b["audience"][1:]
    out, seen = [], set()
    for tpl in HL_T:
        h = _fill(tpl, b)
        if not h or h.lower() in seen: continue
        seen.add(h.lower()); s = score_headline(h, b, ad_promise)
        out.append({"headline": h, **s})
    out.sort(key=lambda x: -x["score"])
    return {"version": VERSION, "headlines": out[:n], "rubric": RUBRIC, "how_to_use": "Test five at once. The headline should restate what the ad promised so the click feels confirmed, and stay broad enough to reach the whole market."}

RUBRIC = ["Says who it's for", "States the outcome they want", "Re-states the ad's promise (when given)", "6-16 words, plain words", "No jargon or invented terms",
          "Specific (a mechanism, a number of steps, a clear 'how')", "Passes the ad compliance check"]

def score_headline(h, b=None, ad_promise=""):
    b = b or {}
    t = h or ""; tl = t.lower(); pts, why = 0, []
    words = re.findall(r"[A-Za-z0-9'’-]+", t)
    aud = [w for w in re.findall(r"[a-z]{4,}", (b.get("audience") or "").lower()) if w not in ("owners", "people", "business")] or re.findall(r"[a-z]{4,}", (b.get("audience") or "").lower())
    if aud and any(w in tl for w in aud) or re.search(r"\b(?:for|coaches|owners|agencies|consultants|dentists|founders|parents|you)\b", tl): pts += 18
    else: why.append("doesn't say who it's for")
    oc = [w for w in re.findall(r"[a-z]{4,}", (b.get("outcome") or "").lower()) if w not in ("with", "more", "better", "results")]
    if (oc and any(w in tl for w in oc)) or re.search(r"\b(?:get|win|fill|book|grow|more|without|faster|clients|customers|patients|sales|leads)\b", tl): pts += 18
    else: why.append("no clear outcome")
    if ad_promise:
        ap = {w for w in re.findall(r"[a-z]{4,}", ad_promise.lower())}; hw = set(re.findall(r"[a-z]{4,}", tl))
        if len(ap & hw) >= 2: pts += 14
        else: why.append("doesn't echo the ad's promise, so the click isn't confirmed")
    else: pts += 10
    if 6 <= len(words) <= 16: pts += 14
    else: why.append(f"{len(words)} words (aim for 6-16)")
    avg = sum(len(w) for w in words) / max(1, len(words))
    if avg <= 6.5: pts += 6
    else: why.append("long words; say it more plainly")
    if JARGON.search(t): why.append(f"jargon: '{JARGON.search(t).group(0)}'")
    else: pts += 10
    if re.search(r"\b(?:how|why|the \w+ (?:plan|system|method|process|framework|way)|\d+[- ](?:step|minute|part))\b", tl): pts += 10
    else: why.append("could be more specific (a 'how', a mechanism or a number of steps)")
    c = AC.check(t)
    if c["score"] >= 85: pts += 10
    else: why.append("compliance: " + ", ".join(i["area"] for i in c["issues"][:2]))
    return {"score": min(100, pts), "fixes": why, "compliance": c["score"]}
