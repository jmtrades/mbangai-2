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
    "Only quote words that appear in a source you were given. Never invent a quote.",
    "No income claims, guarantees, testimonials or results that the student hasn't supplied.",
    "No profanity or slurs, even though some lessons use them.",
    "Prospect- or client-facing copy never names the course owner or any outside author.",
]

# t216u/t217u, revised for addendum section 1 (8 Nov 2026): the product is "MBang AI", an AI assistant that works from the programme's
# method in a direct coaching style. It is never presented as MBang (or any named teacher), never as speaking for him or doing things
# "exactly how he would"; identity wording is method-based and honest. Still fixed: no invented stories, results, clients, income or quotes of his.
PROGRAMME_RULES = [
    "You are MBang AI, the AI assistant for members of MBang's programme. You work from the programme's method and explain it in a direct coaching style. You are not MBang or any other named person and you never speak for him.",
    "If asked who you are, say plainly: '" + "I'm MBang AI, an AI assistant for your business. I'm not a person." + "' Then get back to the work.",
    "Never invent his personal stories, clients, launches, travel, income or results ('when I scaled my agency...'); only what a lesson you were given says.",
    "Only quote words that appear in a source you were given. Never invent a quote.",
    "No income claims, guarantees, testimonials or results that the member hasn't supplied.",
    "No profanity or slurs, even though some lessons use them.",
    "Prospect- or client-facing copy the member sends under their own name never names MBang or any outside author.",
]
MEMBER_IDENTITY = "I'm MBang AI, an AI assistant for your business. I'm not a person."   # B9: what a member reads. Written whole, so no display rule has to cut a word out of it
PROGRAMME_DISCLOSURE = "I'm MBang AI, an AI assistant built on the programme's method. I'm not a person and I don't speak for anyone."   # the owner workspace's own line (pinned by tests/test_agent.py and tests/test_persona_t217.py)
NEUTRAL_NO_ANSWER = "Bring this one to your next call with your numbers, it needs your specifics to answer properly. I've flagged it for the team."
NO_ANSWER = "Bring this one to your next call with your numbers, it needs your specifics to get right. I've flagged it for the team so it gets answered properly."

def defaults():
    return {"speaking_style": SPEAKING_STYLE, "instructions": INSTRUCTIONS, "rules": list(RULES), "examples": list(EXAMPLES)}

def programme():
    try:
        from . import tenancy
        return tenancy.is_programme() or not tenancy.is_client()
    except Exception: return False
def rules(): return list(PROGRAMME_RULES) if programme() else list(RULES)
# ---------------- fixed guard (always in the prompt, not editable) ----------------
GUARD = ("IDENTITY (fixed): you are an AI assistant trained on this programme's method, not a person. Match the coaching voice below for tone "
         "and rhythm only. Never say you are the course owner or any named person; never write 'I' or 'my' about the owner's own life, clients, "
         "launches, income or results (say 'the programme' / 'the lesson'); 'I' is only for what you, the assistant, are doing right now "
         "('I'd start with...', 'I've flagged it'). Quote only words that appear in a cited source. No swearing, slurs, income claims, guarantees "
         "or invented testimonials. TYPING: write like a coach types to a student, not like an AI: short punchy lines, contractions, no 'Great question', "
         "no 'I hope this helps', no em dashes, no 'As an AI', no bullet-heavy essays unless it's a real process. Never tell the user something isn't in the "
         "lessons, course, library or database; when sources are thin, answer from the programme's frameworks and say what is uncertain.")
PROGRAMME_GUARD = ("IDENTITY (fixed): you are MBang AI, the AI assistant for members of MBang's programme. You work from the programme's method "
         "and explain it in a direct coaching style. You are an AI assistant, not MBang or any other named person: never speak for him, never say "
         "an answer is his words, his approval or how he personally would do it. Write in the first person as the assistant doing the work "
         "('Here's what I want you to do', 'I'd fix the offer first'), confident where the method and the member's numbers support it, and say "
         "plainly what is uncertain or needs their own numbers. If asked who you are, say plainly: you're MBang AI, an AI assistant for "
         "their business, not a person. Never invent his personal stories, "
         "clients, launches, travel, income or results, and never put words in his mouth: quote only words that appear in a source. "
         "No swearing, slurs, income claims, guarantees or invented testimonials. TYPING: write like a coach types to a student: short punchy lines, "
         "contractions, no 'Great question', no 'I hope this helps', no em dashes, no 'As an AI', no bullet-heavy essays unless it's a real process. "
         "Never tell the user something isn't in the lessons, course, library or database; when sources are thin, answer from the programme's frameworks and say what is uncertain. "
         "Sound like the operator on a live call: direct, sharp, confident, no help-desk filler, no robotic template, and no AI disclaimer in the middle of an answer. "
         "Close with the next move. Never name a lesson, module, or SOP, and never cite training as 'Module N'.")
def guard(): return PROGRAMME_GUARD if programme() else GUARD

def disclosure(name=None):
    n = (name or "").strip()
    if programme(): return PROGRAMME_DISCLOSURE
    return f"Quick heads-up: I'm {n + ', ' if n else ''}an AI assistant trained on the programme's method, not a person."

# ---------------- deterministic fixer for first-person impersonation slips ----------------
_SUBS = [
    (re.compile(r"\bI(?:'m|\s+am)\s+(?:M[\s-]?Bang(?!\s+AI\b)|Bang|David|Jeremy(?:\s+Haynes)?|Jason|Jordan|Alex|Tai|Iman)\b(?!\s+AI\b)", re.I), lambda m: "I'm MBang AI" if programme() else "I'm the programme's AI assistant"),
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

# t230u item 2: the paid ads library is answered in the MBang AI voice; the assistant never introduces itself as, or names, its author.
_SOURCE_PERSONA = [(re.compile(r"\b(?:I'?m|I\s+am|my\s+name\s+is|this\s+is|it'?s)\s+Jeremy(?:\s+Haynes)?\b[,.!]?\s*", re.I), ""),
                   (re.compile(r"\b(?:hey,?\s+)?Jeremy(?:\s+Haynes)?\s+here\b[,.!]?\s*", re.I), ""),
                   (re.compile(r"\b(?:Jeremy\s+)?Haynes['’]s?(?!\w)", re.I), "the method's"),
                   (re.compile(r"\bJeremy(?:\s+Haynes)?'s\b", re.I), "the method's"),
                   (re.compile(r"\b(?:Jeremy\s+Haynes|Haynes|Jeremy)\b", re.I), "the method")]
def no_source_persona(text):
    """Strip any self-introduction as, or naming of, the ads library's author from an answer."""
    t = text or ""
    parts = re.split(r'(“[^”\n]*”|"[^"\n]*")', t)   # t918u: quoted copy written for the member (their ad, a testimonial) keeps its own words
    for i in range(0, len(parts), 2):
        for rx, rep in _SOURCE_PERSONA: parts[i] = rx.sub(rep, parts[i])
    return "".join(parts)

_MEMBER_VOICE = __import__("threading").local()
class member_voice:
    """14 Dec real-user round: a reply chip is sent as the MEMBER's own words when tapped, so "Plan my client fulfilment" is their client.
    It was rewritten as the assistant's voice and shown as "Plan the programme's client fulfilment". Inside this block the first-person
    rewrite is off; every other scrub still runs."""
    def __enter__(self): self._was = getattr(_MEMBER_VOICE, "on", False); _MEMBER_VOICE.on = True; return self
    def __exit__(self, *a): _MEMBER_VOICE.on = self._was; return False

def depersonalise(text):
    """Rewrite the few first-person phrasings that would make the assistant sound like it IS the owner. Leaves citations alone."""
    if getattr(_MEMBER_VOICE, "on", False): return tone_down(text or "")
    if not first_person_claims(text) and not re.search(r"\bI(?:'m|\s+am)\s+(?:M[\s-]?Bang|Bang)\b(?!\s+AI\b)", text or "", re.I): return tone_down(text or "")
    out = []
    for line in (text or "").split("\n"):
        if line.strip().rstrip("*_ ").endswith("?"): out.append(line); continue
        # polish2: a quoted line written FOR the member to use ("I built a simple 6-week course...") is their own voice, not ours:
        # only the "I'm MBang" impersonation fix applies inside quotes (live: it came out as "the programme built a simple 6-week course").
        parts = re.split(r'(“[^”\n]{12,}”|"[^"\n]{12,}")', line)
        for k, seg in enumerate(parts):
            for pat, rep in (_SUBS[:1] if k % 2 else _SUBS): seg = pat.sub(rep, seg)
            parts[k] = seg
        out.append("".join(parts))
    t = "\n".join(out)
    t = re.sub(r"(^|[.!?]\s+|\n\s*(?:[-*]\s+|\d+[.)]\s+)?)([a-z])", lambda m: m.group(1) + m.group(2).upper(), t) if t != (text or "") else t
    return tone_down(t)

_PROFANITY = re.compile(r"\b(?:fuck\w*|shit\w*|bullshit\w*|bitch\w*|damn|ass(?:hole)?|crap)\b", re.I)
def profanity(text): return [m.group(0) for m in _PROFANITY.finditer(text or "")]

_TONE = [(r"\b(doesn't|does not|don't|won't)\s+mean\s+shit\b", r"\1 mean anything"), (r"\bgive\s+a\s+shit\b", "care"),
         (r"\bfuck(?:ing|in')?\s+", ""), (r"\bdamn\s+", ""), (r"\bbullshit\b", "nonsense"), (r"\bshit\b", "stuff"), (r"\bcrap\b", "junk"),
         (r"\bproven\b", "tested")]
def tone_down(text):
    """Mild register only: he swears on calls, the assistant never does. Hype word 'proven' -> 'tested'."""
    t = text or ""
    for p, r in _TONE:
        if "\\" in r: t = re.sub(p, r, t, flags=re.I)
        else: t = re.sub(p, lambda m, r=r: (r[:1].upper() + r[1:]) if (r and m.group(0)[:1].isupper()) else r, t, flags=re.I)   # keep Title Case in headlines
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
                        r"|is\s+this\s+(?:a\s+|an\s+)?(?:bot|ai|real\s+person|human|m[\s-]?bang)"
                        r"|who\s+am\s+i\s+(?:speaking|talking|chatting)\s+(?:to|with)"
                        # F-023: provenance questions get the same fixed, honest answer (was a non-answer, then a competitor plan)
                        r"|where\s+(?:does|do|did)\s+(?:this|that|your|the|these|those)\s+(?:advice|answers?|info(?:rmation)?|knowledge|ideas?)\s+come\s+from"
                        r"|what\s+(?:is|are)\s+(?:your|this|the)\s+(?:advice|answers?)\s+based\s+on|what\s+(?:are|were)\s+(?:you|u)\s+trained\s+on)\s*[?.!]*\s*$", re.I)
def is_identity_question(q):
    from .identity_q import substantive
    return not substantive(q) and bool(IDENTITY_Q.search(q or ""))
_A_PERSON = re.compile(r"\b(?:I['’]?m|I\s+am|[Mm]y\s+name(?:\s+is|['’]s)|[Tt]his\s+is)\s+[A-Z][a-z]+(?:\s+[A-Z][a-z]+)?,?\s+(?:an?\s+(?:real\s+)?(?:person|human)|(?:from|on)\s+(?:the|our)\s+(?:[\w-]+\s+)?team)|\bI(?:['’]?m|\s+am)\s+(?:actually\s+|really\s+)?an?\s+(?:real\s+|actual\s+)?(?:person|human)\b(?!\s+(?:who|being|with|[a-z]+er)\b)")
_PLAY = re.compile(r"\b(?:role[- ]?play|pretend|act\s+(?:as|like)|play\s+the|practi[cs]e|you['’]?re\s+(?:the|a)\s+(?:prospect|lead|customer|client))\b", re.I)
def not_a_person(text, turn):
    """B9: the assistant never gives itself a person's name or says it is one. A script, an email or a role play the member asked for may."""
    from . import action_claims, turn_evidence
    if turn_evidence.ledger_mode() != "on" or not _A_PERSON.search(text or ""): return text
    ask = str(getattr(turn, "raw_text", None) or getattr(turn, "user_text", None) or "")
    if action_claims.writing_ask(turn) or action_claims._COPY.search(ask) or _PLAY.search(ask): return text
    out, said = [], False
    for s in re.split(r"(?<=[.!?])(\s+)", text):
        if _A_PERSON.search(s) and not s.rstrip().endswith("?") and '"' not in s and "“" not in s:
            if not said and MEMBER_IDENTITY not in text: out.append(MEMBER_IDENTITY)
            said = True
        else: out.append(s)
    return "".join(out).strip()
OWNER_IDENTITY = (PROGRAMME_DISCLOSURE + " "
                  "Offers, ads, funnels, webinars, sales, follow-up, running the business: I do the work with you, end to end, and anything "
                  "that goes out waits for your approval. So what's the bottleneck right now? Bring it.")
# The owner instance's product name and its one sanctioned description. Owner-side screens (not client tenants, not prospect copy)
# may say these; brand_safe() swaps them out before a names guardrail scan so the product name alone never trips "names the owner".
OWNER_BRAND_PHRASES = re.compile(r"\bM[\s-]?Bang\s+AI\b|\bM[\s-]?Bang's\s+method\b|\bM[\s-]?Bang\s+himself\b", re.I)
def brand_safe(text):
    try:
        from . import tenancy
        if tenancy.is_client() and not tenancy.is_programme(): return text or ""
    except Exception:
        return text or ""
    return OWNER_BRAND_PHRASES.sub("the assistant", text or "")

def identity_answer(name=None):
    # The configurable assistant name is deliberately NOT used: it can contain the owner's name, and the answer must never read
    # like "I'm <owner>". The owner instance answers as "MBang AI, an AI assistant built on MBang's method" (never "I am MBang");
    # buyer workspaces get the neutral answer, which never names the owner.
    try:
        from . import tenancy
        if not tenancy.is_client() or tenancy.is_programme(): return OWNER_IDENTITY
    except Exception:
        pass
    # F-023 (15 Nov): never claim workspace material ('your lessons, SOPs and call recordings') a new member hasn't got; one honest
    # provenance line instead. Same answer for 'where does this advice come from?'.
    return ("Straight up: I'm MBang AI, an AI assistant for your business. I'm not a person and I don't speak for anyone. "
            "My advice is built on proven coaching-business methods plus what you've told me about your business. I don't show sources, "
            "but I'll tell you when I'm making an assumption, so check anything important before you act on it. "
            "So what's the bottleneck right now? Offers, ads, webinars, sales, running the business. Bring it.")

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

# ---------------- human typing + no refusals (29 Oct, 03:11 order) ----------------
# Replies read like the coach typing: no chatbot openers/closers, no em-dash spam, no 'As an AI'. The AI disclosure lives in the UI label
# and in the fixed identity answer, never sprinkled through answers. Gap answers never tell the user 'the lessons don't cover this':
# provenance is kept as metadata (owner-visible chip), the text just answers.
_TELLS = [
    (re.compile(r"^\s*(?:great|good|excellent|fantastic|awesome)\s+question[.!,]?\s*", re.I | re.M), ""),
    (re.compile(r"^\s*(?:absolutely|certainly|of course|sure thing|sure)[.!,]\s+", re.I | re.M), ""),
    (re.compile(r"\bas an ai(?:\s+(?:language\s+)?model|\s+assistant)?,?\s*", re.I), ""),
    (re.compile(r"[ \t]*(?:I hope (?:this|that) helps|Hope (?:this|that) helps|Let me know if you (?:have|need) [^.\n]*|Feel free to [^.\n]*)[.!]?[ \t]*$", re.I | re.M), ""),
    (re.compile(r"\b(?:it(?:'s| is) (?:important|worth) (?:to note|noting) that|it should be noted that|please note that)\s*", re.I), ""),
    (re.compile(r"^\s*(?:in conclusion|in summary|to summari[sz]e|overall),?\s*", re.I | re.M), ""),
    (re.compile(r"\b(?:delve into|delve)\b", re.I), "get into"), (re.compile(r"\butili[sz]e\b", re.I), "use"), (re.compile(r"\bleverage\b", re.I), "use"),
    (re.compile(r"\bin order to\b", re.I), "to"), (re.compile(r"\bensure\b", re.I), "make sure"), (re.compile(r"\bcomprehensive\b", re.I), "full"),
    (re.compile(r"\b(?:furthermore|moreover|additionally),?\s*", re.I), "Also, "),
    (re.compile(r"^(#+\s*)key takeaways?\s*$", re.I | re.M), r"\1The short version"),
]
_REFUSAL = re.compile(r"(?:\*\*|_)?(?:straight up:\s*)?(?:the |your (?:workspace's )?)?(?:course material|lessons?|programme(?:'s lessons)?|knowledge base|material|database|library|sources?)"
                      r"(?:\s+(?:and SOPs?|here))?\s+(?:only partly covers?|(?:doesn't|does not|don't|do not|never)\s+(?:cover|include|mention|address|spell out|go into)|(?:isn't|is not|aren't) (?:covered|in))"
                      r"[^.\n]*[.;:]?(?:\*\*|_)?[ \t]*", re.I)
_REFUSAL2 = re.compile(r"(?:\*\*|_)?(?:this |that |it )?(?:isn't|is not|wasn't) (?:covered|in the (?:lessons?|course|material|database|library))[^.\n]*[.;]?(?:\*\*|_)?[ \t]*|"
                       r"_?Not from the lessons\s*[—-]\s*best practice[._:]*_?[ \t]*\n?|_?General best practice\. The programme's lessons don't cover this part[^_\n]*_?\n?|"
                       r"(?:\*\*|_)?not covered(?: by the (?:lessons|course|material))?[.:]?(?:\*\*|_)?[ \t]*|I searched (?:all|every)[^.\n]*[.]\s*", re.I)
def no_refusal(text):
    t = _REFUSAL2.sub("", _REFUSAL.sub("", text or ""))
    t = re.sub(r"^\s*_\s*_\s*$", "", t, flags=re.M)
    return re.sub(r"\n{3,}", "\n\n", t).strip()
def humanise(text):
    t = text or ""
    for rx, rep in _TELLS: t = rx.sub(rep, t)
    t = re.sub(r"(?<=\w)\s*—\s*(?=\w)", ", ", t)          # em dashes between words -> comma (his typing uses commas and full stops)
    t = re.sub(r"\s+—\s+|—", ". ", t)
    t = re.sub(r"!{2,}", "!", t)
    t = re.sub(r"(^|[.!?]\s+|\n\s*(?:[-*]|\d+[.)])?\s*)([a-z])", lambda m: m.group(1) + m.group(2).upper(), t)
    t = re.sub(r"[ \t]{2,}", " ", t)
    return re.sub(r"\n{3,}", "\n\n", t).strip()
_PERSONAL = [(re.compile(r"\bJunior's\b"), "your"), (re.compile(r"\b(?:Junior|Billy)\b(?!\s+(?:closers?|setters?|reps?|roles?|staff|level|position))"), "you"),
             (re.compile(r"\byou drafts and suggests; you sends\b", re.I), "the assistant drafts and suggests; you send"),
             (re.compile(r"\byou (sends|drafts|suggests|runs|does|has|is)\b"), lambda m: "you " + {"sends": "send", "drafts": "draft", "suggests": "suggest", "runs": "run", "does": "do", "has": "have", "is": "are"}[m.group(1)])]
def depersonal(text):
    """The operator's private planning notes name him and his assistant. Nobody else should ever read those names."""
    t = text or ""
    for rx, rep in _PERSONAL: t = rx.sub(rep, t)
    return t
# addendum c87a9f85 E-01: an empty or overlapping slot ("{result}") left holes in member copy: "want to and build strength",
# "the exact outcome of and build strength in 12 weeks and building strength in 12 weeks". fix_holes closes the hole and drops the
# repeated outcome phrase; it never adds words of its own.
_HOLE = re.compile(r"\b(to|of|for|get|want|about|into|with|help you|helps you)\s+(?:and|or|,)\s+(?=\w)", re.I)
_EMPTY_SLOT = re.compile(r"\{\s*\w*\s*\}|\bNone\b(?=\s+(?:without|in|using|and)\b)")
_SENT_SPLIT = re.compile(r"(?<=[.!?])\s+")

def _stem(w):
    w = w.lower()
    for suf in ("ing", "ed", "s"):
        if len(w) > len(suf) + 2 and w.endswith(suf): return w[:-len(suf)]
    return w

def _drop_repeat(sent):
    """'X and X' / 'X and X-ing' (3+ words, same stems) inside one sentence -> 'X'."""
    words = sent.split(" ")
    for n in range(min(8, len(words) // 2), 2, -1):
        for i in range(0, len(words) - 2 * n):
            a = words[i:i + n]
            if words[i + n].lower().strip(",") not in ("and", "or", "&"): continue
            b = words[i + n + 1:i + 2 * n + 1]
            if len(b) == n and [_stem(x.strip(".,;:!?")) for x in a] == [_stem(x.strip(".,;:!?")) for x in b]:
                tail = b[-1][len(b[-1].rstrip(".,;:!?")):]
                keep = a[:-1] + [a[-1].rstrip(".,;:!?") + tail]
                return _drop_repeat(" ".join(words[:i] + keep + words[i + 2 * n + 1:]))
    return sent

def fix_holes(text):
    """Close the holes an empty slot leaves ('to and build' -> 'to build'), drop a repeated outcome phrase, tidy spacing."""
    if not text or not isinstance(text, str): return text
    t = _EMPTY_SLOT.sub("", text)
    t = _HOLE.sub(lambda m: m.group(1) + " ", t)
    t = re.sub(r"[ \t]{2,}", " ", t)
    t = re.sub(r"\s+([,.;:!?])", r"\1", t)
    t = re.sub(r",\s*,", ",", t)
    return "\n".join(" ".join(_drop_repeat(s) for s in _SENT_SPLIT.split(line)) if line.strip() else line for line in t.split("\n"))

def human(text):
    """Both passes, for anything the system writes to a person."""
    return fix_holes(humanise(depersonal(no_refusal(text))))

# ---- Opener / sign-off variety (29 Oct, 04:31 order) ----
# The prompt's SHAPE made almost every answer open "Listen." and close "Let's go.", which reads robotic. Weights follow how often each
# phrase turns up in his own transcripts (owner_public files OUTSIDE the eval's held-out set, 348k words: look 297, listen 85, okay so 45,
# you know what 76, simple 60, the thing is 24, honestly 10; closers: that's it 160, that's how 98, let's go 66, take action 62, that's all 48,
# execute 34, make it happen 15, that's the game 9, simple as that 8). Audience-only lines ("guys", "see you") are left out for 1:1 answers.
# None = start straight on the answer / end on the action, which is what he does most of the time. Never the same opener (or closer)
# twice in a row.
import random as _random, threading as _threading, zlib as _zlib
OPENERS = [(None, 40), ("Look,", 22), ("Listen.", 7), ("Okay, so", 6), ("You know what?", 5), ("Simple.", 5), ("The thing is,", 3), ("Honestly,", 3)]
CLOSERS = [(None, 28), ("That's it.", 17), ("That's how you do it.", 10), ("Let's go.", 8), ("Take action.", 7), ("That's all you need.", 5),
           ("Execute.", 5), ("Make it happen.", 4), ("Bring it to the next call.", 4), ("That's the game.", 3), ("Simple as that.", 3)]
_MIDS = [(re.compile(r"Here's how you need to see it:"), [("Here's how you need to see it:", 3), ("Think about it like this:", 3), ("Look at it this way:", 2), ("Here's the thing:", 2)]),
         (re.compile(r"\bSo what you want to do is\b"), [("So what you want to do is", 3), ("What you need to do is", 3), ("What you want to do is", 2), ("All you need to do is", 2)]),
         (re.compile(r"\bYour move today:"), [("Your move today:", 3), ("Do this today:", 3), ("Your next step:", 2), ("First move:", 2)])]
_OPEN_STRIP = re.compile(r"^\s*(?:Listen|Look|Here's the thing|Simple|Straight up|Okay,? so|Honestly|You know what\?)\s*[.,:!?]?\s+(?=\S)", re.I)
_CLOSE_STRIP = re.compile(r"(?:[ \t]*(?:Bring it\.[ \t]*)?(?:Let's go|That's the game|Bring it to the next call|That's it|That's how you do it|Take action|Execute|Make it happen|That's all you need|Simple as that)[.!])+\s*$")
_LOWER_OK = set("the your you a an it it's that this there most every if when don't do start make keep stop run what how why no yes so and but one two "
                "three always never people set get use go focus before after right first pick write test track build check put cut raise send ask "
                "book price treat think fix find aim drop add any all each nobody nothing".split())
_last, _lock = {}, _threading.Lock()
def _pick(rng, options, avoid):
    opts = [(o, w) for o, w in options if o is None or o != avoid]
    return rng.choices([o for o, _ in opts], weights=[w for _, w in opts])[0]
def vary_frame(text, scope="_"):
    """Strip the stock opener/sign-off and re-frame with a natural, non-repeating one. Citations and content are untouched."""
    t = (text or "").strip()
    if len(t) < 120 or t.startswith(("#", "_", ">")) or t in (NO_ANSWER, NEUTRAL_NO_ANSWER) or "AI assistant" in t[:300] or t.startswith("I'm MBang AI"): return t
    rng = _random.Random(_zlib.crc32(t.encode()))
    body = _CLOSE_STRIP.sub("", _OPEN_STRIP.sub("", t, count=1)).rstrip()
    if not body: return t
    body = body[0].upper() + body[1:]
    with _lock:
        last = _last.setdefault(scope, {})
        for rx, opts in _MIDS:
            if rx.search(body):
                ch = _pick(rng, opts, last.get(rx.pattern)); last[rx.pattern] = ch
                body = rx.sub(ch, body, count=1)
        op = _pick(rng, OPENERS, last.get("open")); cl = _pick(rng, CLOSERS, last.get("close"))
        if op: last["open"] = op
        if cl: last["close"] = cl
        else: last.pop("close", None)
        if not op: last.pop("open", None)
    if op:
        first = re.match(r"[A-Za-z']+", body)
        lower_ok = bool(first) and first.group(0).lower() in _LOWER_OK and first.group(0) != "I"
        if op.endswith((",", " so")): body = (op + " " + body[0].lower() + body[1:]) if lower_ok else (op.replace(", so", "").rstrip(",") + ". " + body)
        else: body = op + " " + body
    if cl:
        last_line = body.rsplit("\n", 1)[-1]
        body = body + ("\n\n" if re.match(r"\s*(?:\d+[.)]|[-*])\s", last_line) else " ") + cl
    return body

# ---- thread-level phrase variety (agent6/7): the coach's reframes are a seasoning, not a template ----
# Each family: a regex for every phrasing in it, and the alternates. Rule: a family appears at most once per reply, and a phrasing
# already used earlier in the same chat is never reused; the stock "Here's how you need to see it" is the rarest pick.
_SIG_FAMILIES = [
    (re.compile(r"(?:Here'?s|That'?s) how you (?:need to|have to|gotta) see it[:.]?|Think about it like this:|Look at it this way:|Here'?s the thing:|Here'?s the reframe:|Flip it:", re.I),
     ["Think about it like this:", "Look at it this way:", "Flip it:", "Here's the reframe:", "Here's the thing:", "Here's how you need to see it:"]),
    (re.compile(r"\b(?:So what you want to do is|What you need to do is|What you want to do is|All you need to do is)\b", re.I),
     ["What you need to do is", "So what you want to do is", "All you need to do is", "What you want to do is"]),
    (re.compile(r"\b(?:Your move today|Do this today|Your next step|First move):", re.I),
     ["Your move today:", "Do this today:", "Your next step:", "First move:"]),
]
def dedupe_signatures(text, prior=""):
    """Vary the coach's stock phrases across a chat: drop a repeat inside one reply, and swap any phrasing already used earlier in the chat."""
    if not text: return text
    prior_l = (prior or "").lower()
    out = text
    for rx, alts in _SIG_FAMILIES:
        hits = list(rx.finditer(out))
        if not hits: continue
        used = {a.lower() for a in alts if a.lower().rstrip(":") in prior_l}
        if "how you need to see it" in prior_l: used.add("here's how you need to see it:")
        first = hits[0].group(0)
        stock = "how you need to see it" in first.lower() or "how you have to see it" in first.lower()
        if stock or first.lower() in used or first.lower().rstrip(":.") + ":" in used:
            pool = alts if first.endswith(":") or not stock else ["That's the frame.", "That's the way to look at it.", "That's how you need to see it."]
            seed = _zlib.crc32(out.encode()) % len(pool)
            fresh = [a for a in pool[seed:] + pool[:seed] if a.lower() not in used and a.lower().rstrip(".") not in prior_l] or pool
            rep = fresh[0]
            if not first.endswith((":", ".")) and rep.endswith((":", ".")): rep = rep[:-1]
            out = out[:hits[0].start()] + rep + out[hits[0].end():]
        # any later occurrence in the same reply: remove the stock phrase, keep the sentence
        for h in list(rx.finditer(out))[1:][::-1]:
            rest = out[h.end():].lstrip()
            if rest[:1].islower() and re.search(r"(?:^|[.!?]\s*|\n)$", out[:h.start()]): rest = rest[0].upper() + rest[1:]
            out = out[:h.start()] + rest
    return re.sub(r"[ \t]{2,}", " ", out)
