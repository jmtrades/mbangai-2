"""B3: a hosted build (VSL funnel, webinar) starts only when the member asks for one.

The word "VSL" or "webinar" near any verb used to open the set-up card, so "just give me a headline for my VSL funnel page" and
"rate this offer on their VSL page, I want it blunt" got a build card in place of an answer. asks() needs the verb to act on the thing
itself: "build me a VSL funnel", not "give me a headline for the VSL funnel". leaves() is the other half: a "no", a "just the copy" or an
opinion asked for while the card is open closes the card. No model call."""
import re

# A piece of writing, an opinion or a sum. Asked for by name it is answered in the chat.
PIECE = (r"(?:sub[- ]?)?headlines?|titles?|names?|copy|words?|wording|text|hooks?|openers?|openings?|ctas?|call to action|buttons?|captions?|taglines?|bullets?|scripts?|outlines?|"
         r"sections?|paragraphs?|lines?|emails?|ideas?|angles?|examples?|options?|versions?|tips?|advice|help|feedback|thoughts?|opinions?|takes?|reviews?|ratings?|scores?|critiques?|teardowns?|roast|audits?|"
         r"maths?|numbers?|sums?|calculations?|rates?|plans?|checklists?|questions?|answers?|summary|breakdown")
_STRONG = r"build|building|make|create|set\s?up|setup|launch|spin\s+up|put\s+together|design|generate|done[- ]for[- ]you"
_WEAK = r"need|want|get|give|do|start|like"
_GAP = rf"(?:[\s,]+(?!(?:for|on|about|of|with|in|from|to|help|using|into|at|by|it|{PIECE})\b)[\w'’%£$€.-]+){{0,8}}?[\s,]+"
_NOT_IT = rf"(?![\s-]+(?:{PIECE}|shorter|longer|better|cleaner|clearer|faster|convert|simpler|stronger|punchier|sound|look|load|work|more|less|numbers?)\b)"
_NEG = re.compile(r"\b(?:don['’]?t|do not|didn['’]?t|did not|not|no|never|stop|without|instead of|rather than|before (?:you|we|i))\b[^,.;!?\n]*$", re.I)
_WHETHER = re.compile(r"\b(?:do|should|would|could|did|does|must|if|whether|when|why|how|before|after|once)\s+(?:i|we|they|he|she|my|our|you)\b[^,.;!?\n]*$", re.I)
_CAN_YOU = re.compile(r"\b(?:can|could|would|will)\s+(?:you|we)\b[^,.;!?\n]*$", re.I)


def asks(text, thing, page=None, verbs=""):
    """True when a verb in `text` asks for the thing itself. thing, page: patterns. A plain "need" or "want" has to name the page or
    the funnel when `page` is given ("I need a VSL funnel"), because "I need a VSL" is a script."""
    t = str(text or "")
    strong = _STRONG + (("|" + verbs) if verbs else "")
    noun = rf"(?:{thing})" + (rf"(?:[\s-]+(?:{page})|(?![\s-]+(?:{page})))" if page else "")
    pairs = [(strong, noun)]
    if page: pairs += [(strong, page), (_WEAK, rf"(?:{thing})[\s-]+(?:\w+[\s-]+)?(?:{page})"), (_WEAK, page)]
    else: pairs += [(_WEAK, noun)]
    for verb, obj in pairs:
        for m in re.finditer(rf"\b(?:{verb})\b{_GAP}(?:{obj})\b{_NOT_IT}", t, re.I):
            before = t[:m.start()]
            if _NEG.search(before) or _WHETHER.search(before) and not _CAN_YOU.search(before): continue
            return True
    if page and re.match(rf"^\W*(?:a|an|my|the|new|please|full|whole)?\s*(?:{thing})[\s-]+(?:{page})\b{_NOT_IT}(?![^?]*\?)", t, re.I):
        return len(t.split()) <= 14 and not re.search(rf"\b(?:{PIECE})\b", t, re.I)      # "VSL funnel for my coaching", said on its own
    return False


_STOP = re.compile(r"^\W*(?:(?:no|nope|nah|stop|cancel|never\s?mind|forget (?:it|that|this)|not (?:now|that|this|yet, stop)|leave it|enough)(?:[\s,.!]+(?:thanks?|thank you|please|it|that|this|now|stop|the (?:funnel|webinar|set-?up|card)))*\W*$"
                   r"|(?:cancel|stop|never\s?mind|forget (?:it|that|this))\b)", re.I)
_REFUSE = re.compile(r"\b(?:i\s+)?(?:don['’]?t|do not|didn['’]?t|did not|never)\s+(?:want|need|ask(?:ed)?(?: you)?(?: for| to)?|build|make|create|start)\b[^.!?\n]{0,40}\b(?:funnel|page|webinar|site|build|card|set-?up|one|it|that|this|anything)\b"
                     r"|\bno\s+(?:vsl|funnel|webinar|page|build|card)\b(?!\s+(?:yet|so far))|\bstop (?:building|asking|with|showing)\b|\bnot (?:asking|looking) (?:for|to)\b", re.I)
_WORDS = re.compile(rf"\b(?:just|only|simply)\b[^.!?\n]{{0,40}}\b(?:{PIECE})\b"
                    rf"|^\W*(?:please\s+|no[,.!]?\s+|ok(?:ay)?[,.!]?\s+)?(?:can you\s+|could you\s+|i\s+(?:want|need)\s+(?:you to\s+)?)?(?:give|write|send|get|do|show|draft|need|want)?\s*(?:me\s+)?(?:an?|the|some|your|\d+)?\s*(?:\w+\s+)?(?:{PIECE})\s+(?:for|on|about|of)\b"
                    r"|\b(?:rate|review|critique|score|grade|roast|tear down|judge)\s+(?:my|our|this|that|the|his|her|their|it|these|[A-Z])"
                    r"|\bbackwards?\b|\bwork out\b|\bcalculate\b|\bdo the maths?\b|\bblunt(?:ly)?\b|\bhonest (?:opinion|view|take)\b|\bwhat do you think\b", re.I)


def leaves(text):
    """What a message says to an open set-up card: 'stop' (they want it closed), 'other' (they asked for something else) or '' (an answer)."""
    t = str(text or "").strip()
    if not t: return ""
    if _WORDS.search(t): return "other"
    m = _STOP.match(t)
    if m: return "stop" if len(t[m.end():].split()) < 4 else "other"
    if _REFUSE.search(t): return "stop" if len(t.split()) <= 14 else "other"
    return ""
