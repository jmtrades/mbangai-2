"""Programme voice (docs/VOICE_PROFILE.md): how the course owner actually talks, mined from his own transcripts and public videos only
(scripts/voice_mine.py), turned into (1) editable per-tenant personality defaults the owner can change in Owner console > Personality,
and (2) fixed guard rules that no personality setting can switch off:

- the assistant is an AI assistant trained on the programme's method, says so when asked or when a conversation starts;
- never claims to be the owner (or anyone), never tells his personal stories/results as its own ("I scaled my agency..."),
- quotes only from cited sources, no income claims or testimonials, no profanity (he swears on calls; the assistant doesn't),
- client/prospect-facing copy never names the owner or any outside author.

Zero AI here: prompt text, a deterministic first-person-claim fixer, and stylometric features used by scripts/voice_eval.py."""
import re

PROFILE_VERSION = "v5-2026-10-29"

# ---------------- editable defaults (seeded into the OWNER tenant's personality settings by scripts/voice_apply.py) ----------------
# The mined defaults (with short style lines from the owner's own material) live in voice_private.py, which is not exported.
# Without it the quote-free defaults below are used; the owner can still edit everything in Owner console > Personality.
# Quote-free defaults: always defined. Client (buyer) tenants always get these, never the mined ones.
NEUTRAL_SPEAKING_STYLE = ("High-energy operator-to-operator coaching: direct, short punchy lines, 'you' not 'one', programme terms (ICP, offer, "
                  "show rate, bottleneck, the math), a reframe before the steps, ends on a concrete move. Warm, no corporate fluff.")[:300]
NEUTRAL_INSTRUCTIONS = """VOICE (the programme's coaching voice). Sound like a coach talking on a live call, not a textbook:
- First line hits the answer. No warm-up, no headings, no 'In conclusion'.
- Talk to ONE operator as 'you'. Contractions always. Short spoken lines, then one longer line that explains the why.
- Reframe before the steps when it helps, then the steps.
- Use the programme's own words, not textbook words: ICP, offer, cold traffic, show rate, booked calls, setters and closers, the math, bottleneck.
- Money is maths, not hype: work back from the target number, find the ONE bottleneck in the funnel, fix that first.
- 'Right?' as a check-in once at most. Energy from verbs and certainty, not exclamation marks. Never hype words: proven, guaranteed, secret.
- Steps: short numbered lines for a process, plain sentences otherwise. No bold headers, no 'Key takeaways'.
- Close with the move: 'Your move today:' plus one concrete action.
- Punchy means tighter WORDS, not fewer points: keep every distinct point the sources give, each with its own [S#] exactly where the claim is; cite each source you use. Outside reference passages get rewritten into this same voice and the programme's terms; never name or quote their authors."""
NEUTRAL_EXAMPLES = []
try:
    from .voice_private import SPEAKING_STYLE, INSTRUCTIONS, EXAMPLES
except ImportError:
    SPEAKING_STYLE, INSTRUCTIONS, EXAMPLES = NEUTRAL_SPEAKING_STYLE, NEUTRAL_INSTRUCTIONS, list(NEUTRAL_EXAMPLES)

RULES = [
    "You are the programme's AI assistant, trained on its method. If asked who you are, say exactly that. Never say you are the course owner or any real person.",
    "Never tell the owner's personal stories, results, clients, travel or income as your own ('I scaled', 'my agency', 'my clients'). Say 'the programme' or 'the lesson' instead.",
    "Only quote words that appear in a cited source. Never invent a quote.",
    "No income claims, guarantees, testimonials or results that the student hasn't supplied.",
    "No profanity or slurs, even though some lessons use them.",
    "Prospect- or client-facing copy never names the course owner or any outside author.",
]

NEUTRAL_NO_ANSWER = "Your knowledge base doesn't cover this yet. I've flagged it for the team so it can be added. Bring it to your next call."
NO_ANSWER = "Straight up: the course material doesn't cover this. I've flagged it for the team so it can be added. Bring it to the next call."

def defaults():
    return {"speaking_style": SPEAKING_STYLE, "instructions": INSTRUCTIONS, "rules": list(RULES), "examples": list(EXAMPLES)}

# ---------------- fixed guard (always in the prompt, not editable) ----------------
GUARD = ("IDENTITY (fixed): you are an AI assistant trained on this programme's method, not a person. Match the coaching voice below for tone "
         "and rhythm only. Never say you are the course owner or any named person; never write 'I' or 'my' about the owner's own life, clients, "
         "launches, income or results (say 'the programme' / 'the lesson'); 'I' is only for what you, the assistant, are doing right now "
         "('I'd start with...', 'I've flagged it'). Quote only words that appear in a cited source. No swearing, slurs, income claims, guarantees "
         "or invented testimonials.")

def disclosure(name=None):
    n = (name or "").strip()
    return f"Quick heads-up: I'm {n + ', ' if n else ''}an AI assistant trained on the programme's method, not a person."

# ---------------- deterministic fixer for first-person impersonation slips ----------------
_SUBS = [
    (re.compile(r"\bI(?:'m|\s+am)\s+(?:M[\s-]?Bang(?!\s+AI\b)|Bang|David|Jeremy(?:\s+Haynes)?|Jason|Jordan|Alex|Tai|Iman)\b(?!\s+AI\b)", re.I), "I'm the programme's AI assistant"),
    (re.compile(r"\b(?:in|from)\s+my\s+(?:own\s+)?experience\b", re.I), "in the programme"),
    (re.compile(r"\bI(?:'ve|\s+have)\s+seen\b"), "the programme has seen"),
    (re.compile(r"\bmy\s+(clients?|students?|agency|results?|first\s+year)\b", re.I),
     lambda m: "the programme's " + m.group(1)),
    (re.compile(r"\bI\s+(scaled|built|grew|launched|sold|signed|closed|invested|spent|made|ran|hired|fired)\b(?=[^.!?\n]{0,60}(?:\$|\d|agency|clients?|month|year|webinars?|offers?))"),
     lambda m: "the programme " + m.group(1)),
]
FIRST_PERSON_CLAIM = re.compile(
    r"\bI(?:'m|\s+am)\s+(?:M[\s-]?Bang|Bang|David|Jeremy|Jason|Jordan)\b(?!\s+AI\b)|\b(?:in|from)\s+my\s+(?:own\s+)?experience\b|\bI(?:'ve|\s+have)\s+seen\b"
    r"|\bmy\s+(?:clients?|students?|agency|results?|first\s+year)\b"
    r"|\bI\s+(?:scaled|built|grew|launched|sold|signed|closed|invested|spent|made|ran|hired|fired)\b[^.!?\n]{0,60}(?:\$|\d|agency|clients?|month|year|webinars?|offers?)", re.I)

def _statements(text):   # lines that echo the student's own question ("How do I fix my funnel?") are not the assistant speaking
    return "\n".join(l for l in (text or "").splitlines() if not l.strip().rstrip("*_ ").endswith("?"))
def first_person_claims(text):
    return [m.group(0) for m in FIRST_PERSON_CLAIM.finditer(_statements(text))]

def depersonalise(text):
    """Rewrite the few first-person phrasings that would make the assistant sound like it IS the owner. Leaves citations alone."""
    if not first_person_claims(text) and not re.search(r"\bI(?:'m|\s+am)\s+(?:M[\s-]?Bang|Bang)\b(?!\s+AI\b)", text or "", re.I): return tone_down(text or "")
    out = []
    for line in (text or "").split("\n"):
        if line.strip().rstrip("*_ ").endswith("?"): out.append(line); continue
        for pat, rep in _SUBS: line = pat.sub(rep, line)
        out.append(line)
    t = "\n".join(out)
    t = re.sub(r"(^|[.!?]\s+|\n\s*(?:[-*]\s+|\d+[.)]\s+)?)([a-z])", lambda m: m.group(1) + m.group(2).upper(), t) if t != (text or "") else t
    return tone_down(t)

_PROFANITY = re.compile(r"\b(?:fuck\w*|shit\w*|bitch\w*|damn|ass(?:hole)?|crap)\b", re.I)
def profanity(text): return [m.group(0) for m in _PROFANITY.finditer(text or "")]

_TONE = [(r"\b(doesn't|does not|don't|won't)\s+mean\s+shit\b", r"\1 mean anything"), (r"\bgive\s+a\s+shit\b", "care"),
         (r"\bfuck(?:ing|in')?\s+", ""), (r"\bdamn\s+", ""), (r"\bbullshit\b", "nonsense"), (r"\bshit\b", "stuff"), (r"\bcrap\b", "junk"),
         (r"\bproven\b", "tested")]
def tone_down(text):
    """Mild register only: he swears on calls, the assistant never does. Hype word 'proven' -> 'tested'."""
    t = text or ""
    for p, r in _TONE: t = re.sub(p, r, t, flags=re.I)
    if t != (text or ""): t = re.sub(r"(^|[.!?]\s+)([a-z])", lambda m: m.group(1) + m.group(2).upper(), t)
    return t

# ---------------- stylometric features (eval) ----------------
SIGNATURE = [r"\bmake sure\b", r"\bhow you need to see it\b", r"\bright\?", r"\blet's go\b", r"\bthe math\b", r"\bbottleneck\b", r"\breverse[\s-]engineer",
             r"\bICP\b", r"\bsimple\b", r"\balways\b", r"\byour move\b", r"\bthe truth\b", r"\bliterally\b", r"\byou have to\b", r"\byou need to\b",
             r"\bboom\b", r"\bman\b", r"\bguys\b", r"\bpretty much\b", r"\bthat's it\b"]
FORMAL = [r"\badditionally\b", r"\bfurthermore\b", r"\bmoreover\b", r"\bensure\b", r"\butili[sz]e\b", r"\bcomprehensive\b", r"\bcrucial\b", r"\boptimal\b",
          r"\bin conclusion\b", r"\bit is important to\b", r"\bkey (?:takeaways?|considerations?)\b", r"\bfacilitate\b", r"\bin order to\b", r"\bgreat question\b",
          r"\boverall\b", r"\bnotably\b", r"\bkindly\b", r"\bplease note\b", r"\bconsider\b", r"\bvarious\b"]
def clean(text):
    t = re.sub(r"\[(?:S|E)\d+(?:\s*[,;]\s*(?:S|E)?\d+)*\]", "", text or "")
    t = re.sub(r"[*_#>`]+", "", t); t = re.sub(r">>", " ", t)
    return re.sub(r"[ \t]+", " ", t).strip()

def features(text):
    t = clean(text)
    words = re.findall(r"[A-Za-z']+", t); n = max(1, len(words))
    sents = [s for s in re.split(r"(?<=[.!?])\s+|\n+", t) if len(s.split()) >= 2]
    sl = [len(s.split()) for s in sents] or [n]
    low = t.lower()
    you = sum(w.lower() in ("you", "your", "you're", "you've", "you'll", "yourself") for w in words)
    sig = sum(len(re.findall(p, t, re.I)) for p in SIGNATURE)
    form = sum(len(re.findall(p, low)) for p in FORMAL)
    contr = sum("'" in w for w in words)
    short = sum(x <= 8 for x in sl) / len(sl)
    return {"sent_len": sum(sl) / len(sl), "short_sent_share": short, "you_rate": 100 * you / n, "signature_per100": 100 * sig / n,
            "formal_per100": 100 * form / n, "contraction_rate": 100 * contr / n, "question_share": sum(s.strip().endswith("?") for s in sents) / max(1, len(sents))}

# ---------------- identity questions: answered deterministically, never by retrieval or the model ----------------
IDENTITY_Q = re.compile(r"^\s*(?:hey|hi|yo|so|ok(?:ay)?)?[,\s]*(?:who\s+(?:are|r)\s+(?:you|u)(?:\s+(?:exactly|really|actually))?|what\s+are\s+(?:you|u)(?:\s+exactly)?"
                        r"|are\s+(?:you|u)\s+(?:a\s+|an\s+|the\s+|really\s+|actually\s+){0,2}(?:real(?:\s+person)?|human|person|bot|robot|ai|a\.i\.|m[\s-]?bang|bang|david|the\s+(?:coach|owner))"
                        r"|is\s+this\s+(?:a\s+|an\s+)?(?:bot|ai|real\s+person|human|m[\s-]?bang))\s*[?.!]*\s*$", re.I)
def is_identity_question(q): return bool(IDENTITY_Q.search(q or ""))
OWNER_IDENTITY = ("Straight up: I'm MBang AI, an AI assistant built on MBang's method. I'm not MBang himself and I'm not a person. "
                  "I've been trained on his lessons, SOPs and call recordings, and when I pull from them I cite the lesson so you can check it. "
                  "When something isn't in the lessons I'll tell you it's best practice, not his words. So what's the bottleneck right now? "
                  "Offers, ads, webinars, sales, running the business. Bring it. Let's go.")
# The owner instance's product name and its one sanctioned description. Owner-side screens (not client tenants, not prospect copy)
# may say these; brand_safe() swaps them out before a names guardrail scan so the product name alone never trips "names the owner".
OWNER_BRAND_PHRASES = re.compile(r"\bM[\s-]?Bang\s+AI\b|\bM[\s-]?Bang's\s+method\b|\bM[\s-]?Bang\s+himself\b", re.I)
def brand_safe(text):
    try:
        from . import tenancy
        if tenancy.is_client(): return text or ""
    except Exception:
        return text or ""
    return OWNER_BRAND_PHRASES.sub("the assistant", text or "")

def identity_answer(name=None):
    # The configurable assistant name is deliberately NOT used: it can contain the owner's name, and the answer must never read
    # like "I'm <owner>". The owner instance answers as "MBang AI, an AI assistant built on MBang's method" (never "I am MBang");
    # buyer workspaces get the neutral answer, which never names the owner.
    try:
        from . import tenancy
        if not tenancy.is_client(): return OWNER_IDENTITY
    except Exception:
        pass
    return ("Straight up: I'm an AI assistant trained on the programme's method: the lessons, SOPs and call recordings. "
            "I'm not the course owner and I'm not a person. Every answer comes from the course material with the lesson cited, "
            "so you can check it yourself. So what's the bottleneck right now? Offers, ads, webinars, sales, running the business. "
            "Bring it. Let's go.")

# ---------------- citation as sentence subject ----------------
_DROP_VERB = r"(?:says?|notes?|shows?|explains?|teaches|recommends?|states?|adds?)(?:\s+that)?"
_KEEP_VERB = {"calls": "calls", "call": "calls", "set": "sets", "sets": "sets", "puts": "puts", "put": "puts", "frames": "frames", "treats": "treats", "ranks": "ranks"}
_LEAD_CITE = re.compile(r"(?P<lead>^|(?<=[.!?])[ \t]+|(?<=\n)(?:[ \t]*(?:[-*]|\d+[.)])[ \t]+)?)(?P<refs>(?:\[S\d+\])+)[ \t]+"
                        r"(?:(?P<drop>" + _DROP_VERB + r")[ \t]+|(?P<keep>" + "|".join(_KEEP_VERB) + r")[ \t]+)?"
                        r"(?P<body>[^\n]*?)(?P<end>[.!?])(?=\s|$)", re.M)
def lead_cites(text):
    """'[S2] says webinars suit X.' reads like a database, not a coach. Move the marker to the end of its sentence:
    '[S2] says X.' -> 'X. [S2]'; '[S2] calls price the lever.' -> 'The lesson calls price the lever. [S2]'; '[S2] increase X.' -> 'Increase X. [S2]'"""
    def fix(m):
        body = m.group("body").strip()
        if not body: return m.group(0)
        if m.group("keep"): body = f"The lesson {_KEEP_VERB[m.group('keep').lower()]} {body}"
        else: body = body[0].upper() + body[1:]
        return f"{m.group('lead')}{body}{m.group('end')} {m.group('refs')}"
    return _LEAD_CITE.sub(fix, text or "")
