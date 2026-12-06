"""t918u (Junior t915u/t918u, 4 Dec 2026): the last member-facing voice net. One voice, Joel's programme voice, with nothing that
credits a person, a lesson or a model. Applied to a member's assistant text on the way out (chat stream, saved reply, member JSON):

- speaks as a person: "I'm <Name>", "This is <Name> speaking", "<Name> here"  -> "I'm MBang AI" / dropped (never a person, never the owner himself)
- third-person credit: "<Name> says", "According to <Name>,", "As <Name> teaches", "the course teaches", "the lesson says"
  -> removed, so the advice stands as the method's own advice
- lesson pointers in prose: "From lesson 12:", "this comes from lesson 4", "in module 3", "at 04:15 in the video"
  -> removed (members are never told which lesson advice comes from)
- the product's own model / provider: "I'm powered by Claude", "built on GPT-4", "I run on Gemini", "my model is Llama"
  -> "powered by AI" etc. Only when the sentence is about the product itself; a member asking about Claude for their business keeps it.

Quoted lines (the member's own copy, in "..." or curly quotes) are left alone. URLs are never touched."""
import re

_Q = r"(?:“[^”\n]*”|\"[^\"\n]*\")"
_SPLIT_Q = re.compile(r"(" + _Q + r")")
_URL = re.compile(r"https?://[^\s<>()\[\]\"']+", re.I)

_PERSON = r"(?:Jo[eë]l(?:\s+(?:Daniel\s+)?M[\s-]?Bang)?|Jeremy(?:\s+Haynes)?|Haynes)"
_PERSON_OR_METHOD = r"(?:" + _PERSON + r"|the method)"   # voice_style.no_source_persona upstream turns "Haynes" into "the method"
_SELF = [
    (re.compile(r"\b(?:I'?m|I am|my name is)\s+" + _PERSON + r"\b(?!\s+AI\b)[,.!]?\s*", re.I), "I'm MBang AI. "),
    (re.compile(r"\b(?:this is|it'?s)\s+" + _PERSON + r"\s+(?:speaking|here)\b[,.!]?\s*", re.I), "I'm MBang AI. "),
    (re.compile(r"\b(?:hey,?\s+)?" + _PERSON_OR_METHOD + r"\s+here\b[,.!]?\s*", re.I), ""),
]
_ATTR = [
    # "According to Joel, fix the offer" / "As Haynes teaches, scale slowly" / "Per Jeremy, ..."
    (re.compile(r"(^|(?<=[.!?\n])\s*|\b)(?:according to|as taught by|as|per)\s+" + _PERSON_OR_METHOD + r"(?:\s+(?:says?|said|teaches|taught|puts it|recommends?))?\s*[,:]\s*(\w)", re.I),
     lambda m: m.group(1) + m.group(2).upper()),
    # "Jeremy says test three hooks" / "Joel recommends a VSL" / "the course teaches you to test hooks"
    (re.compile(r"\b(?:" + _PERSON + r"|(?:the|this|that)\s+(?:course|lesson|module|programme|program|library|playbook))\s+"
                r"(?:says?|said|teaches|taught|recommends?|suggests?|explains?|advises?|puts it)\s*(?:that\s+)?(?:you\s+(?:should\s+|need\s+to\s+|have\s+to\s+)?(?:to\s+)?)?", re.I), ""),
    # voice_style.no_source_persona turns "Jeremy says" into "the method says" upstream: drop that credit too
    (re.compile(r"\bthe method(?:'s|’s)\s+(?:framework|method|playbook|rule|approach|advice)\s*(?:says?|is|:)?\s*[,:]?\s*", re.I), ""),
    (re.compile(r"\bthe method\s+(?:says?|said|teaches|taught|recommends?|suggests?|explains?|advises?)\s*(?:that\s+)?(?:you\s+(?:should\s+|need\s+to\s+|have\s+to\s+)?(?:to\s+)?)?", re.I), ""),
    # "Jeremy's framework says ..." / "Joel's method:"
    (re.compile(r"\b" + _PERSON + r"(?:'s|’s)\s+(?:framework|method|playbook|rule|approach|advice)\s*(?:says?|is|:)?\s*[,:]?\s*", re.I), ""),
]
_LESSON = [
    (re.compile(r"(^|(?<=[.!?\n])\s*)(?:this|that|it)?\s*(?:comes|is)\s+from\s+(?:the\s+|your\s+)?(?:lesson|module|video|course|episode)\b[^.\n]*[.!?]?\s*", re.I), r"\1"),
    (re.compile(r"\b(?:from|in|see|per)\s+(?:the\s+|your\s+)?(?:lesson|module|episode)\s*#?\d+(?:\.\d+)?\s*[:,]?\s*", re.I), ""),
    (re.compile(r"\b(?:lesson|module|episode)\s*#?\d+(?:\.\d+)?\s*[:]\s*", re.I), ""),
    (re.compile(r"\b(?:at\s+)?\d{1,2}:\d{2}(?::\d{2})?\s+(?:in|into|of)\s+(?:the|that|this)\s+(?:video|lesson|recording|call|module)\b[,:]?\s*", re.I), ""),
]
_MODELS = r"(?:gpt[-\s]?\d[\w.]*|gpt|chatgpt|openai|claude(?:\s+\d[\w.]*)?|anthropic|gemini(?:\s+\d[\w.]*)?|llama(?:\s+\d[\w.]*)?|grok(?:[-\s]\d[\w.]*)?|x\.?ai|mistral|deepseek|qwen)"
_MODEL_SELF = re.compile(r"\b(powered by|built (?:on|with|using)|run(?:s|ning)? on|based on|trained (?:by|on)|made (?:by|with)|backed by|under the hood[:,]?|"
                         r"my (?:underlying )?model is|the (?:model|llm) (?:behind|powering) (?:me|this|us) is|(?:I|we)(?:'m| am| are)? (?:actually )?(?:use|using))\s+(?:the\s+)?"
                         + _MODELS + r"(?:\s+(?:model|llm|api))?\b", re.I)
_MODEL_Q = re.compile(r"\b(?:which|what)\s+(?:ai\s+)?(?:model|llm|provider)\b[^?\n]*\?", re.I)

_HINT = re.compile(r"the method|jo[eë]l|jeremy|haynes|lesson|module|episode|\d:\d\d|course|programme|program|playbook|gpt|chatgpt|openai|claude|anthropic|gemini|llama|grok|x\.?ai|mistral|deepseek|qwen", re.I)


def _fix(seg):
    for rx, rep in _SELF: seg = rx.sub(rep, seg)
    for rx, rep in _ATTR: seg = rx.sub(rep, seg)
    for rx, rep in _LESSON: seg = rx.sub(rep, seg)
    seg = _MODEL_SELF.sub(lambda m: "I'm an AI assistant" if re.match(r"(?:my|the) ", m.group(1), re.I) else m.group(1) + " AI", seg)
    return seg


def clean(text):
    """Member-facing assistant text with person / lesson / model credit removed. Never raises."""
    if not isinstance(text, str) or not text or not _HINT.search(text): return text
    try:
        keep = []
        def k(m): keep.append(m.group(0)); return f"\x00vn{len(keep) - 1}\x00"
        t = _URL.sub(k, text)
        parts = _SPLIT_Q.split(t)
        out = "".join(p if i % 2 else _fix(p) for i, p in enumerate(parts))
        out = re.sub(r"[ \t]{2,}", " ", out)
        out = re.sub(r"(^|[.!?]\s+|\n\s*(?:[-*]\s+|\d+[.)]\s+)?)([a-z])", lambda m: m.group(1) + m.group(2).upper(), out) if out != t else out
        return re.sub(r"\x00vn(\d+)\x00", lambda m: keep[int(m.group(1))], out) if keep else out
    except Exception:
        return text


def clean_obj(o, _key=None):
    """Same, over a JSON value: the member's own words (role user) and URL fields are left alone."""
    if isinstance(o, str):
        return o if _key in ("url", "href", "link", "user_text", "prompt", "query", "title", "thread_title") else clean(o)
    if isinstance(o, dict):
        mine = str(o.get("role", "")).lower() in ("user", "student", "caller", "member")
        return {k: (v if mine and k in ("text", "content") else clean_obj(v, k)) for k, v in o.items()}
    if isinstance(o, list): return [clean_obj(v, _key) for v in o]
    return o
