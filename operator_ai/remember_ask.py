"""B4: "can you remember things in chat?" asks what the assistant can do. It was saved as a note ("things in chat") and answered "Got it".

saves(text)  True when the message states something to keep: "can you remember my webinar is on 3 December?", "remember that I sell to dads".
asks(text)   True when it asks whether or what is remembered: "can you remember files?", "can you remember what I said".
empty(text)  True for "remember this" with nothing after it.
answer()     what is really saved, and where to see and delete it. No model call."""
import re

_ASKING = re.compile(r"^\W*(?:(?:hi|hey|hello|ok(?:ay)?|so|and|but|also|quick question)\W+)*(?:(?:can|could|will|would|do|does|are|did)\s+(?:you|u|it|this|mbang(?:\s+ai)?)\s+(?:able\s+to\s+)?(?:please\s+)?(?:(?:actually|still|also|even|always|ever)\s+)?)"
                     r"(?P<v>remember|recall|keep in mind|note|save|store|forget|retain|don['’]?t forget)\b[:,]?\s*(?:that\s+)?(?P<rest>.*)$", re.I | re.S)
_TELLING = re.compile(r"^\W*(?:please\s+)?(?:remember|note|keep in mind|don['’]?t forget|fyi)\b[:,]?\s*(?:that\s+)?(?P<rest>.*)$", re.I | re.S)
_VAGUE = (r"(?:(?:this|that|all|any|some|the|my|our|your|these|those|previous|past|old|older|earlier|other|different|new|long|whole|entire|full|personal|key|important|uploaded|attached|of)\s+)*"
          r"(?:things?|stuff|anything|everything|something|files?|documents?|docs?|pdfs?|images?|photos?|pictures?|screenshots?|videos?|uploads?|attachments?|chats?|conversations?|threads?|messages?|sessions?|"
          r"details?|info(?:rmation)?|data|facts?|context|history|names?|numbers?|me|us|it|this|that|them|these|those|here|what|when|where|who|why|how|which|if|whether)\b")
_REST_OF_IT = r"(?:\s+(?:in|from|between|across|about|for|of|on|over|within|after|before|next|later|again|too|here|now|we|i|you|i['’]ve|we['’]ve|that|and|or|please|when|if|once|tomorrow|long|forever|permanently|today)\b.*)?"
_VAGUE_ONLY = re.compile(rf"^{_VAGUE}{_REST_OF_IT}\W*$", re.I | re.S)
_SAID = re.compile(r"\b(?:that\s+|which\s+)?(?:i|we|you)(?:\s+(?:have|had|just|already|both)|['’]ve)*\s+(?:told|said|gave|sent|uploaded|attached|shared|mentioned|wrote|asked|showed|typed|discussed|talked|spoke|did|made|built|agreed|write|say|tell|send|upload|share)\b.*", re.I | re.S)
_VERB = re.compile(r"\b(?:is|are|was|were|am|will|won['’]?t|has|have|had|costs?|likes?|loves?|hates?|prefers?|wants?|needs?|sells?|charges?|helps?|works?|lives?|runs?|starts?|ends?|launch(?:es)?|opens?|closes?|makes?|does|do|don['’]?t|doesn['’]?t|"
                   r"never|always|use|avoid|call|means|equals|goes|comes)\b|\b(?:i|we|you|they|he|she|it|that|there)['’](?:m|re|s|ll|ve|d)\b|\w['’]s\s+(?:[A-Z\d£$€]|an?\b|the\b|on\b|in\b|at\b|called\b)|[:=]\s*\S|\d")
WHAT = "What should I remember? Say it in one line, for example \"remember my close rate is 22%\"."


def _states(rest):
    """The words after "remember" say something: a verb, a figure or "x: y"."""
    r = _SAID.sub("", str(rest or "")).strip(" .?!,")
    return bool(re.match(r"to\s+\w+", r, re.I) or _VERB.search(r))


def _question(text):
    m = _ASKING.match(str(text or "").strip())
    if not m or len(m["rest"]) > 300: return None
    rest = m["rest"].strip()
    if re.match(rf"{_VAGUE}\s*(?:[:=]\s*\S|(?:is|are)\s+\w)", rest, re.I) and not re.match(r"(?:what|when|where|who|why|how|which|if|whether)\b", rest, re.I): return None   # "my files are in Dropbox", "this: ..."
    return rest


def asks(text):
    """Whether, or what, the assistant remembers. A question about one named thing ("can you remember my webinar date?") is left to the
    lookup that answers from the saved facts."""
    rest = _question(text)
    if rest is None: return False
    rest = rest.strip(" .?!")
    return not rest or bool(_VAGUE_ONLY.match(rest))


def saves(text):
    rest = _question(text)
    if rest is not None: return not asks(text) and _states(rest)
    return not empty(text)


def empty(text):
    m = _TELLING.match(str(text or "").strip())
    return bool(m) and not re.match(r"\W*fyi\b", str(text), re.I) and bool(re.match(r"^(?:this|that|it|these|those|things?|stuff|everything|anything|something)?(?:\s+(?:please|for me|for later|for next time))*\W*$", m["rest"].strip(), re.I))


# v7 item 7: "... has a 42% show rate. Don't build anything yet, just confirm." The last part is for this message, not something to keep. A
# standing rule ("don't use emojis", "never send anything on a Sunday") is what they want remembered, so only words about this one reply match.
_DO = r"(?:build|make|create|do|write|start|change|send|launch|run|generate|draft|design|reply|respond|answer|add|plan|suggest|say|publish|act on|work on)"
_THIS_TURN = (r"(?:(?:please|pls|and|but|so|then|now|ok(?:ay)?)\s+)*(?:"
              rf"(?:don['\u2019]?t|do\s+not|no\s+need\s+to|you\s+don['\u2019]?t\s+(?:need|have)\s+to)\s+{_DO}\b(?:\s+(?:up|out))?(?:\s+(?:me\s+)?(?:anything|any\s+of\s+(?:it|this)|it|this|that|a\s+thing|more))?(?:\s+(?:else|more|yet|for\s+now|now|right\s+now|just\s+yet|at\s+this\s+(?:stage|point)|with\s+(?:it|this|that)|until\s+i\s+(?:say|ask|tell)\b[^.!?;]*))*"
              rf"|(?:don['\u2019]?t|do\s+not|no\s+need\s+to)\s+{_DO}\b[^.!?;,]{{0,50}}?\b(?:yet|for\s+now|right\s+now|just\s+yet|at\s+this\s+(?:stage|point))"
              r"|(?:just|only|simply)\s+(?:confirm|acknowledge|say|reply|respond|answer|tell\s+me|let\s+me\s+know|save|store|note|remember|keep)\b[^.!?;]*"
              r"|(?:confirm|acknowledge)(?:\s+(?:it|this|that|back|receipt|please|once|when|you|to\s+me)\b[^.!?;]*)?"
              r"|(?:reply|respond|answer)\s+(?:(?:to\s+(?:me|this)\s+)?(?:only|just)|with|only\s+with)\b[^.!?;]*"
              r"|for\s+now,?\s+(?:just|only|simply|tell|confirm|save|remember|leave|wait|hold)\b[^.!?;]*"
              r"|(?:nothing|not\s+anything)\s+(?:else|more)(?:\s+(?:for\s+now|yet|needed|please|right\s+now))*|that['\u2019]?s\s+(?:all|it)(?:\s+for\s+now)?|no\s+(?:reply|response|answer|action)\s+(?:needed|required|necessary)"
              r"|(?:let\s+me\s+know|tell\s+me)\s+(?:when|once)\s+(?:it['\u2019]?s|that['\u2019]?s|you['\u2019]?ve|you\s+have|done|saved)\b[^.!?;]*|say\s+(?:ok(?:ay)?|done|got\s+it|saved|yes|noted)\b[^.!?;]*"
              r"|wait\s+(?:for\s+(?:me|my)|until\s+i)\b[^.!?;]*|i['\u2019]?ll\s+(?:tell|ask|let)\s+you\s+(?:when|what|know|later)\b[^.!?;]*|thanks|thank\s+you|cheers|please|got\s+it"
              r")(?:\s+(?:please|thanks|thank\s+you))?")
_ALL_THIS_TURN = re.compile(rf"^\W*{_THIS_TURN}(?:\s*(?:[,;\u2013\u2014-]|\band\b)\s*{_THIS_TURN})*\W*$", re.I)
_TAIL = re.compile(rf"(?:\s*[,;\u2013\u2014]\s*|\s+-\s+|\s+(?=(?:and|but|so|then)\s)|\s*\((?=[^()]*\)?$)){_THIS_TURN}\W*$", re.I)
NO_FACT = "I haven't saved anything, because there was no fact in that to keep. Tell me it in one line, for example \"remember my close rate is 22%\"."


def fact_only(text):
    """What they asked to have remembered, without the words that only tell the assistant how to handle this message. '' when nothing else is there."""
    t = re.sub(r"\s+", " ", str(text or "")).strip()
    parts = [s for s in re.split(r"(?<=[.!?;])\s+", t) if s.strip()]
    keep = [s for s in parts if not _ALL_THIS_TURN.match(s)]
    out = " ".join(keep)
    while True:
        cut = _TAIL.sub("", out).strip()
        if cut == out: break
        out = cut
    if out == t: return t
    out = out.strip(" ,;-\u2013\u2014")
    if out and len(keep) < len(parts): out = out.rstrip(".")
    return "" if len(out) < 3 or _ALL_THIS_TURN.match(out) or empty("remember " + out) else out


def answer(user, client=None):
    lead = "Yes. In this chat I can read back over what we've said. Across chats I keep what you tell me about your business and a short note of what we did. A file stays with the chat you attached it in. "
    if client:
        from . import client_memory
        row = client_memory.get(user, client); details = client_memory.profile_text(row) if row else ""
        return lead + ("For the client you've selected I have:\n\n" + details if details else "Nothing is saved for the client you've selected yet.") + "\n\nOpen the client's notes to change or delete any of it."
    from . import memory_recall
    _, said = memory_recall.answer(user)
    if said == memory_recall.NOTHING: return lead + "Nothing is saved about you yet. To add something, say \"remember my close rate is 22%\". You can see, edit or delete what's saved in your memory settings (Office > Memory)."
    return lead + "Here's what is saved now:\n\n" + said
