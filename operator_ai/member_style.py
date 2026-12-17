"""Upgrade round, phase D: the member's own writing rules, read from what they have told us, used by every feature.

A member says "I hate emojis" or "keep it short" once, in any chat. That is saved as a preference by member_memory (already). This
module turns the saved preferences, the profile's tone and the brand kit's tone into a small set of rules every builder can use:

    rules(username)  -> {"emoji": False, "length": "short", "tone": "direct", "avoid": ["hustle"], "exclaim": False, "why": {...}}
    line(username)   -> one prompt line with those rules (added to the shared member context, so it is never cut off)
    apply(text, r)   -> the text with the rules that can be enforced by hand enforced (emojis out, avoided words out, "!" out)
    trim(items, r)   -> a list of points cut to the member's preferred length

Nothing here is invented: a rule exists only when a saved preference, the profile or the brand kit says so, and "why" carries the
memory id it came from, so the Memory page can show it and deleting the memory removes the rule. Zero AI."""
import re

FLAG = "memory.style"

def enabled():
    try:
        from . import member_features as MF
        return bool((MF.FEATURES.get(FLAG) or {}).get("visible"))
    except Exception: return False

# Emoji and pictographs (not plain punctuation, arrows used as bullets, or accented letters).
EMOJI = re.compile("[\U0001F000-\U0001FAFF\U00002600-\U000027BF\U00002B00-\U00002BFF\U0001F1E6-\U0001F1FF\U0000FE0F\U0000200D\U000023E9-\U000023FA\U00002190-\U000021FF\U00002900-\U0000297F\U00003030\U0000303D\U00002122\U00002139]+")

_NEG = r"(?:hate|can't stand|cannot stand|don't like|do not like|dislike|don't want|do not want|never want|no|never use|don't use|do not use|stop using|avoid|without|skip|drop|lose|ditch|not a fan of|zero)"
_POS = r"(?:love|like|prefer|want|always use|use|add|include|more)"
R_NO_EMOJI = re.compile(rf"\b{_NEG}\b[^.!?\n]{{0,30}}\bemojis?\b|\bemoji[- ]free\b|\bemojis?\b[^.!?\n]{{0,20}}\b(?:annoy|cringe|unprofessional|tacky|childish)", re.I)
R_YES_EMOJI = re.compile(rf"\b{_POS}\b[^.!?\n]{{0,20}}\bemojis?\b", re.I)
R_SHORT = re.compile(r"\b(?:keep (?:it|things|everything|them|my \w+|answers?|replies|copy|posts?)\s+(?:really\s+|very\s+|super\s+)?(?:short|brief|tight|concise|punchy|snappy|to the point)|short and (?:sweet|punchy|sharp|to the point)|"
                     r"(?:prefer|like|love|want)\s+(?:really\s+|very\s+)?(?:short|brief|concise|punchy|snappy)\b|be (?:brief|concise)|no (?:waffle|fluff|filler|long[- ]winded)|(?:hate|don't like|do not like)\s+(?:long|waffle|fluff|wordy)|"
                     r"less (?:words|wordy|text)|fewer words|straight to the point|get to the point)\b", re.I)
R_LONG = re.compile(r"\b(?:(?:prefer|like|love|want)\s+(?:really\s+|very\s+)?(?:long|detailed|in[- ]depth|thorough)|more detail|go (?:deep|in[- ]depth)|as much detail)\b", re.I)
R_NO_EXCLAIM = re.compile(rf"\b{_NEG}\b[^.!?\n]{{0,25}}\bexclamation (?:marks?|points?)\b", re.I)
R_NO_HYPE = re.compile(rf"\b{_NEG}\b[^.!?\n]{{0,15}}\b(?:hype|hypey|salesy|pushy|cheesy|clickbait)\b|\bno[- ]hype\b", re.I)
# "never say 'crush it'", "don't use the word hustle", "stop saying game-changer", "I hate the word 'journey'"
R_AVOID = re.compile(r"\b(?:never|don't|do not|stop|avoid|please don't|hate|can't stand)\s+(?:ever\s+)?(?:say(?:ing)?|us(?:e|ing)|writ(?:e|ing)|call(?:ing)? (?:it|them|me))?\s*(?:the\s+)?(?:words?|phrases?|term)?\s*"
                     r"[\"'“‘]([^\"'”’\n]{2,40})[\"'”’]|\b(?:never|don't|do not|stop|avoid)\s+(?:ever\s+)?(?:say(?:ing)?|us(?:e|ing))\s+the\s+(?:word|phrase|term)\s+([A-Za-z][\w'-]{1,30}(?:\s+[A-Za-z][\w'-]{1,20})?)"
                     r"|\b(?:never|don't|do not|stop)\s+(?:ever\s+)?say(?:ing)?\s+([A-Za-z][\w'-]{2,30})\s*[.!]?\s*$", re.I)   # "Never say hustle." (one bare word, end of the sentence)
R_SPELL_UK = re.compile(r"\b(?:british|uk|english \(uk\))\s+(?:english|spelling)\b", re.I)
R_SPELL_US = re.compile(r"\b(?:american|us|u\.s\.)\s+(?:english|spelling)\b", re.I)
TONES = [("direct", r"\b(?:blunt|direct|no[- ]nonsense|straight[- ]talk\w*|straight|tough|bold|punchy|to the point)\b"),
         ("playful", r"\b(?:playful|fun|cheeky|light[- ]hearted|humou?r\w*|casual|chatty|witty|funny)\b"),
         ("warm", r"\b(?:warm|friendly|kind|gentle|caring|supportive|empath\w*|encouraging|calm|nurturing)\b"),
         ("expert", r"\b(?:professional|formal|expert|authoritative|corporate|polished|premium|clinical)\b")]
TONE_WORDS = {"direct": "direct and plain-spoken", "playful": "light and playful", "warm": "warm and encouraging", "expert": "professional and precise"}
LIMITS = {"short": {"points": 3, "words": 12}, "long": {"points": 6, "words": 26}, None: {"points": 5, "words": 18}}


def _prefs(username):
    """The member's live preference rows, newest first: [(id, text)]. Their own workspace only (member_memory is per workspace + username)."""
    try:
        from . import member_memory as MM
        rows = MM.list_(username, kinds=("preference",), limit=200)
        return [(r["id"], str(r.get("text") or "")) for r in sorted(rows, key=lambda r: -(r.get("at") or 0))]
    except Exception: return []

def _tone_sources(username):
    out = []
    try:
        from . import member_context as MC
        t = str((MC.profile(username, settings_fallback=True) or {}).get("tone") or "").strip()
        if t: out.append(("profile", t))
    except Exception: pass
    try:
        from . import brand_kit as BK
        t = str((BK.get(username) or {}).get("tone") or "").strip() if hasattr(BK, "get") else ""
        if t: out.append(("brand kit", t))
    except Exception: pass
    return out

def read(texts, tones=()):
    """Rules from [(source, text)] newest first. The newest statement about a thing wins ("I love emojis" after "no emojis")."""
    r = {"emoji": None, "length": None, "tone": None, "exclaim": None, "hype": None, "spelling": None, "avoid": [], "why": {}}
    def put(k, v, src):
        if r[k] is None: r[k] = v; r["why"][k] = src
    for src, t in texts:
        if R_NO_EMOJI.search(t): put("emoji", False, src)
        elif R_YES_EMOJI.search(t): put("emoji", True, src)
        if R_SHORT.search(t): put("length", "short", src)
        elif R_LONG.search(t): put("length", "long", src)
        if R_NO_EXCLAIM.search(t): put("exclaim", False, src)
        if R_NO_HYPE.search(t): put("hype", False, src)
        if R_SPELL_UK.search(t): put("spelling", "UK", src)
        elif R_SPELL_US.search(t): put("spelling", "US", src)
        for m in R_AVOID.finditer(t):
            w = re.sub(r"\s+", " ", (m.group(1) or m.group(2) or m.group(3) or "")).strip(" .,;:!?").lower()
            if w and w not in ("emoji", "emojis", "it", "that", "this") and len(w) >= 3 and w not in r["avoid"] and len(r["avoid"]) < 12:
                r["avoid"].append(w); r["why"]["avoid:" + w] = src
        for name, rx in TONES:
            if re.search(r"\b(?:tone|voice|sound|write|writing|style|copy)\b", t, re.I) and re.search(rx, t, re.I): put("tone", name, src)
    for src, t in tones:
        for name, rx in TONES:
            if re.search(rx, t, re.I): put("tone", name, src); break
        if R_NO_HYPE.search(t): put("hype", False, src)
        if R_NO_EMOJI.search(t): put("emoji", False, src)
    return r

def is_rule(sentence):
    """True when one sentence states a writing rule ("Keep it short.", "No emojis please.", "Never say 'hustle'")."""
    return any_rule(read([(0, str(sentence or ""))]))

def rules(username):
    """This member's writing rules. Empty (all None) when they have said nothing, or when the feature is off."""
    if not username or not enabled(): return read([])
    return read(_prefs(username), _tone_sources(username))

def any_rule(r): return any(r.get(k) is not None for k in ("emoji", "length", "tone", "exclaim", "hype", "spelling")) or bool(r.get("avoid"))

def describe(r):
    """The rules as short plain sentences, for the Memory page and the prompt: [{rule, text, from}]."""
    out = []; why = r.get("why") or {}
    def add(k, text, w=None): out.append({"rule": k, "text": text, "from": why.get(w or k)})
    if r.get("emoji") is False: add("emoji", "No emojis")
    elif r.get("emoji") is True: add("emoji", "Emojis are welcome")
    if r.get("length") == "short": add("length", "Keep it short")
    elif r.get("length") == "long": add("length", "More detail is welcome")
    if r.get("tone"): add("tone", "Tone: " + TONE_WORDS[r["tone"]])
    if r.get("exclaim") is False: add("exclaim", "No exclamation marks")
    if r.get("hype") is False: add("hype", "No hype")
    if r.get("spelling"): add("spelling", f"{r['spelling']} spelling")
    for w in r.get("avoid") or []: add("avoid", f"Never say \"{w}\"", "avoid:" + w)
    return out

def line(username):
    """One line for a prompt. "" when there is nothing to say."""
    try:
        d = describe(rules(username))
    except Exception: return ""
    if not d: return ""
    if len(d) == 1 and d[0]["text"].startswith("Tone:"): return d[0]["text"] + "."
    return "HOW THIS MEMBER WANTS THINGS WRITTEN (their own rules, follow every one): " + "; ".join(x["text"] for x in d) + "."

_HYPE = re.compile(r"\b(?:game[- ]?chang(?:er|ing)|revolutionary|mind[- ]?blowing|insane|crazy|unbelievable|skyrocket(?:s|ed|ing)?|explosive|jaw[- ]dropping|life[- ]changing|secret sauce|10x)\b", re.I)
_HYPE_SWAP = {"skyrocket": "grow", "skyrockets": "grows", "skyrocketed": "grew", "skyrocketing": "growing"}

def apply(text, r):
    """The text with the member's rules enforced where that can be done without changing meaning. Text without a rule to apply comes back as it was."""
    if not isinstance(text, str) or not text or not r or not any_rule(r): return text
    t = text
    if r.get("emoji") is False and EMOJI.search(t):
        t = EMOJI.sub("", t)
        t = re.sub(r"[ \t]{2,}", " ", t); t = re.sub(r"(?m)^[ \t]+(?=\S)", lambda m: m.group(0) if len(m.group(0)) > 1 else "", t); t = re.sub(r"[ \t]+([,.;:!?])", r"\1", t); t = re.sub(r"(?m)[ \t]+$", "", t)
    if r.get("exclaim") is False and "!" in t: t = re.sub(r"!+", ".", t); t = re.sub(r"\?\.", "?", t)
    for w in r.get("avoid") or []:
        rx = re.compile(r"(?<![\w-])" + re.escape(w) + r"(?![\w-])", re.I)
        if rx.search(t):
            t = rx.sub("", t); t = re.sub(r"[ \t]{2,}", " ", t); t = re.sub(r"[ \t]+([,.;:!?])", r"\1", t); t = re.sub(r"(?m)^[ \t,;:]+(?=\S)", "", t)
    if r.get("hype") is False and _HYPE.search(t):
        t = _HYPE.sub(lambda m: _HYPE_SWAP.get(m.group(0).lower(), ""), t); t = re.sub(r"[ \t]{2,}", " ", t); t = re.sub(r"[ \t]+([,.;:!?])", r"\1", t)
    return t if re.search(r"\w", t) else text

def apply_all(obj, r):
    """apply() over every string inside a dict/list (a copy deck, a slide list). Keys are left alone."""
    if not r or not any_rule(r): return obj
    if isinstance(obj, str): return apply(obj, r)
    if isinstance(obj, list): return [apply_all(x, r) for x in obj]
    if isinstance(obj, tuple): return tuple(apply_all(x, r) for x in obj)
    if isinstance(obj, dict): return {k: apply_all(v, r) for k, v in obj.items()}
    return obj

def limits(r): return LIMITS[(r or {}).get("length")]

def trim(items, r, floor=2):
    """A list of points at the length this member asked for (short: three points). Never below `floor`, never reordered."""
    items = list(items or [])
    if (r or {}).get("length") != "short": return items
    return items[:max(floor, LIMITS["short"]["points"])]

def view(username):
    """For the Memory page: the rules in plain words and which saved memory each came from."""
    r = rules(username)
    return {"rules": describe(r), "on": enabled()}
