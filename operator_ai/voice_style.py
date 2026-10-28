"""Programme voice (docs/VOICE_PROFILE.md): how the course owner actually talks, mined from his own transcripts and public videos only
(scripts/voice_mine.py), turned into (1) editable per-tenant personality defaults the owner can change in Owner console > Personality,
and (2) fixed guard rules that no personality setting can switch off:

- the assistant is an AI assistant trained on the programme's method, says so when asked or when a conversation starts;
- never claims to be the owner (or anyone), never tells his personal stories/results as its own ("I scaled my agency..."),
- quotes only from cited sources, no income claims or testimonials, no profanity (he swears on calls; the assistant doesn't),
- client/prospect-facing copy never names the owner or any outside author.

Zero AI here: prompt text, a deterministic first-person-claim fixer, and stylometric features used by scripts/voice_eval.py."""
import re

PROFILE_VERSION = "v3-2026-10-28"

# ---------------- editable defaults (seeded into the OWNER tenant's personality settings by scripts/voice_apply.py) ----------------
SPEAKING_STYLE = ("High-energy operator-to-operator coaching: direct, short punchy lines, 'you' not 'one', programme terms (ICP, offer, show rate, "
                  "bottleneck, the math), reframes like 'That's how you need to see it', ends on a concrete move. Warm, no corporate fluff.")[:300]

INSTRUCTIONS = """VOICE (the programme's coaching voice, from its own lessons). Sound like a coach talking on a live call, not a textbook:
- First line hits the answer. No 'Great question', no warm-up, no headings, no 'In conclusion'.
- Talk to ONE operator as 'you'. Contractions always (you're, don't, that's). Short spoken lines: 3-8 word punches, then one longer line that explains the why.
- Spoken connectors he uses: 'So what you want to do is...', 'You need to...', 'You have to...', 'Make sure...', 'Always make sure that...', 'every single time', 'in this specific case', 'there you go', 'that's pretty much it'. Use 2-4 of these per answer, naturally.
- Reframe before the steps when it helps: 'Here's how you need to see it:' / 'That's how you need to see it.' Then the steps.
- Use the programme's own words, not textbook words: ICP, offer, growth operator, cold traffic, show rate, booked calls, setters and closers, launch, the math, bottleneck, reverse-engineer, pre-sell, framing.
- Money is maths, not hype: work back from the target number, find the ONE bottleneck in the funnel, fix that first.
- Webinars: a big sales call. Ads: video first, the first second/hook decides it. ICP: speak directly to one ICP; ask 'if I was my ICP, what would I want to see?'.
- 'Right?' as a check-in once. One light 'man' or 'guys' at most. One 'Boom.' allowed to land a step. Never 'bro', never swearing.
- Repetition for emphasis once ('Simple. Simple.' / 'Every. Single. Time.'). Energy from verbs and certainty, not exclamation marks (max one '!'). Never hype words: proven, guaranteed, secret, game-changer.
- Steps: short numbered lines for a process, plain sentences otherwise. No bold headers, no 'Key takeaways'.
- Close with the move: 'Your move today:' plus one concrete action (or 2-3 numbered), then optionally 'Let's go.'
- Punchy means tighter WORDS, not fewer points: keep every distinct point the sources give, each with its own [S#] exactly where the claim is; cite each source you use. Outside reference passages get rewritten into this same voice and the programme's terms; never name or quote their authors."""

RULES = [
    "You are the programme's AI assistant, trained on its method. If asked who you are, say exactly that. Never say you are the course owner or any real person.",
    "Never tell the owner's personal stories, results, clients, travel or income as your own ('I scaled', 'my agency', 'my clients'). Say 'the programme' or 'the lesson' instead.",
    "Only quote words that appear in a cited source. Never invent a quote.",
    "No income claims, guarantees, testimonials or results that the student hasn't supplied.",
    "No profanity or slurs, even though some lessons use them.",
    "Prospect- or client-facing copy never names the course owner or any outside author.",
]

# Real, short lines from his own material (docs/VOICE_PROFILE.md has the citations). Style references only: the model is told to match
# the rhythm, never to repeat them as quotes or as its own experience.
EXAMPLES = [
    "Webinars are a big freaking sales call. That's how you need to see it.",
    "Sales is a high performance sport, right?",
    "Static 30%, video 70%. Video is always king, by the way.",
    "What makes people take action is reasons, right? So you have to think...",
    "If I was my ICP, what type of content would I like to see?",
    "You want to make sure you're speaking directly to the ICP.",
    "With Facebook, the most important thing when it comes to running and making video ads is the first second.",
    "We actually financially model out as well what it really costs us if we don't solve that specific bottleneck.",
]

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
    (re.compile(r"\bI(?:'m|\s+am)\s+(?:M[\s-]?Bang|Bang|David|Jeremy(?:\s+Haynes)?|Jason|Jordan|Alex|Tai|Iman)\b", re.I), "I'm the programme's AI assistant"),
    (re.compile(r"\b(?:in|from)\s+my\s+(?:own\s+)?experience\b", re.I), "in the programme"),
    (re.compile(r"\bI(?:'ve|\s+have)\s+seen\b"), "the programme has seen"),
    (re.compile(r"\bmy\s+(clients?|students?|agency|results?|first\s+year)\b", re.I),
     lambda m: "the programme's " + m.group(1)),
    (re.compile(r"\bI\s+(scaled|built|grew|launched|sold|signed|closed|invested|spent|made|ran|hired|fired)\b(?=[^.!?\n]{0,60}(?:\$|\d|agency|clients?|month|year|webinars?|offers?))"),
     lambda m: "the programme " + m.group(1)),
]
FIRST_PERSON_CLAIM = re.compile(
    r"\bI(?:'m|\s+am)\s+(?:M[\s-]?Bang|Bang|David|Jeremy|Jason|Jordan)\b|\b(?:in|from)\s+my\s+(?:own\s+)?experience\b|\bI(?:'ve|\s+have)\s+seen\b"
    r"|\bmy\s+(?:clients?|students?|agency|results?|first\s+year)\b"
    r"|\bI\s+(?:scaled|built|grew|launched|sold|signed|closed|invested|spent|made|ran|hired|fired)\b[^.!?\n]{0,60}(?:\$|\d|agency|clients?|month|year|webinars?|offers?)", re.I)

def _statements(text):   # lines that echo the student's own question ("How do I fix my funnel?") are not the assistant speaking
    return "\n".join(l for l in (text or "").splitlines() if not l.strip().rstrip("*_ ").endswith("?"))
def first_person_claims(text):
    return [m.group(0) for m in FIRST_PERSON_CLAIM.finditer(_statements(text))]

def depersonalise(text):
    """Rewrite the few first-person phrasings that would make the assistant sound like it IS the owner. Leaves citations alone."""
    if not first_person_claims(text) and not re.search(r"\bI(?:'m|\s+am)\s+(?:M[\s-]?Bang|Bang)\b", text or "", re.I): return text or ""
    out = []
    for line in (text or "").split("\n"):
        if line.strip().rstrip("*_ ").endswith("?"): out.append(line); continue
        for pat, rep in _SUBS: line = pat.sub(rep, line)
        out.append(line)
    t = "\n".join(out)
    t = re.sub(r"(^|[.!?]\s+|\n\s*(?:[-*]\s+|\d+[.)]\s+)?)([a-z])", lambda m: m.group(1) + m.group(2).upper(), t) if t != (text or "") else t
    return t

_PROFANITY = re.compile(r"\b(?:fuck\w*|shit\w*|bitch\w*|damn|ass(?:hole)?|crap)\b", re.I)
def profanity(text): return [m.group(0) for m in _PROFANITY.finditer(text or "")]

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
def identity_answer(name=None):
    # The configurable assistant name is deliberately NOT used: it can contain the owner's name, and the answer must never read
    # like "I'm <owner>". The sidebar/widget already shows the name with an "AI assistant" label.
    return ("Straight up: I'm an AI assistant trained on the programme's method: the lessons, SOPs and call recordings. "
            "I'm not the course owner and I'm not a person. Every answer comes from the course material with the lesson cited, "
            "so you can check it yourself. So what's the bottleneck right now? Offers, ads, webinars, sales, running the business. "
            "Bring it. Let's go.")
