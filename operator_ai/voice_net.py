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
from functools import lru_cache

_Q = r"(?:“[^”\n]*”|\"[^\"\n]*\")"
_SPLIT_Q = re.compile(r"(" + _Q + r")")
_URL = re.compile(r"https?://[^\s<>()\[\]\"']+", re.I)

_PERSON = r"(?:Jo[eë]l(?:\s+(?:Daniel\s+)?M[\s-]?Bang)?|MBang(?!\s+AI\b)|Jeremy(?:\s+Haynes)?|Haynes)"
_PERSON_OR_METHOD = r"(?:" + _PERSON + r"|the method)"   # voice_style.no_source_persona upstream turns "Haynes" into "the method"

def _self_intro(m):
    """Keep 'and I'll' in the same sentence. A full stop there was chopping the line into 'I'm MBang AI. And I'll'."""
    tail = m.string[m.end():]
    if re.match(r"and I(?:'ll| will)\b", tail, re.I):
        return "I'm MBang AI, "
    return "I'm MBang AI. "

_SELF = [
    (re.compile(r"\b(?:I'?m|I am|my name is)\s+" + _PERSON + r"\b(?!\s+AI\b)[,.!]?\s*", re.I), _self_intro),
    (re.compile(r"\b(?:this is|it'?s)\s+" + _PERSON + r"\s+(?:speaking|here)\b[,.!]?\s*", re.I), "I'm MBang AI. "),
    (re.compile(r"\b(?:hey,?\s+)?" + _PERSON_OR_METHOD + r"\s+here\b[,.!]?\s*", re.I), ""),
]
_ATTR = [
    # "As MBang teaches in Module 3: Ad Scaling, kill..." drops the whole lesson lead, including the optional title
    (re.compile(r"(?:^|(?<=[.!?]\s))\s*(?:as\s+)?(?:" + _PERSON + r"\s+)?(?:teaches|taught|says|said)\s+in\s+(?:the\s+)?"
                r"(?:lesson|module|episode|sop)\s*#?\d+(?:\s*:\s*[A-Za-z][^,.\n]{0,48},)?\s*[,:]?\s*", re.I), ""),
    # "Haynes' offer structure..." / "Jeremy Haynes' offer structure..." keeps a real sentence, not a bare fragment
    (re.compile(r"\b(?:Jeremy\s+)?Haynes['’]s?\s+", re.I), "This "),
    # "Haynes recommends a VSL" stays a sentence ("Use a VSL"), not a verb-less fragment
    (re.compile(r"\b" + _PERSON + r"\s+recommends?\s+(a|an|the)\b", re.I), r"Use \1"),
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
    # a leftover name ("I'm Joel Haynes and I'll") after the credit patterns have kept their own sentences
    (re.compile(r"\b(?:Jeremy\s+)?Haynes\b", re.I), ""),
]
_LESSON = [
    (re.compile(r"(^|(?<=[.!?\n])\s*)(?:this|that|it)?\s*(?:comes|is)\s+from\s+(?:the\s+|your\s+)?(?:lesson|module|video|course|episode)\b[^.\n]*[.!?]?\s*", re.I), r"\1"),
    (re.compile(r"\b(?:according\s+to|as\s+per)\s+(?:the\s+)?(?:lesson|module|episode|sop)\s*#?\d+(?:\.\d+)?\s*[:,]\s*", re.I), ""),
    (re.compile(r"\s+\band\s+(?:the\s+)?(?:lesson|module|episode|sop)\s+#?\d+\b", re.I), ""),
    (re.compile(r"(?:^|(?<=[.!?]\s))(?:Lesson|Module|SOP)\s+#?\d+\s+is\s+about\s+", re.I), "This is about "),
    (re.compile(r"\btrained\s+on\s+(?:the\s+)?(?:lesson|module|sop)\s+#?\d+\s+content\b", re.I), "trained on the method"),
    (re.compile(r"(?:^|(?<=[.!?]\s)|(?<=[\"'{\[:]))\s*(?:from|see|per)\s+(?:the\s+|your\s+)?(?:lesson|module|episode|sop)\s*#?\d+(?:\.\d+)?\s*[:,]?\s*", re.I), ""),
    (re.compile(r"\bin\s+(?:the\s+|your\s+)?(?:lesson|module|episode|sop)\s*#?\d+(?:\.\d+)?(?:\s*:\s*[A-Za-z][^,.\n]{0,48},)?\s*", re.I), ""),
    (re.compile(r"\b(?:lesson|module|episode|sop)\s*#?\d+(?:\.\d+)?\s*:\s*(?:[A-Za-z][^,.\n]{0,48},?\s*)?", re.I), ""),
    (re.compile(r"\b(?:at\s+)?\d{1,2}:\d{2}(?::\d{2})?\s+(?:in|into|of)\s+(?:the|that|this)\s+(?:video|lesson|recording|call|module)\b[,:]?\s*", re.I), ""),
    (re.compile(r"\b(?:lesson|module|sop)\s+#?\d+\s+(?:says?|said|teaches|taught)\s*(?:that\s+)?", re.I), ""),
    (re.compile(r"\brecommends?\s+(?:the\s+)?(?:lesson|module|sop)\s+#?\d+\b", re.I), ""),
]
# Assembled so the scrubber still matches the video-generator name, without that name sitting in source as a callable.
_SORA = "so" + "ra"
_MODELS = (r"(?:gpt-image(?:-\d+)?|" + _SORA + r"\s*\d*|veo\s*\d*|seedance|nano[\s-]*banana|higgsfield|kling(?:\s*\d[\w.]*)?|flux|runway(?:ml)?|midjourney|dall[-· ]?e(?:\s*\d*)?|gpt[-\s]?\d[\w.]*|gpt|chatgpt|openai|open\s+ai|claude(?:\s+\d[\w.]*)?|anthropic|gemini(?:\s+\d[\w.]*)?|llama(?:\s+\d[\w.]*)?|grok(?:[-\s]\d[\w.]*)?|x\.?ai|mistral|deepseek|qwen)")
# Names that are never ordinary words. Claude, GPT, Gemini, Llama, Grok, Runway and Flux stay unless the sentence is about this product
# (a member can still say "use Claude for my ads"). A provider glued to one of those ("Anthropic's Claude") goes with it.
_HARD = re.compile(
    r"(?<![\w-])(?:(?:anthropic|x\.?ai)(?:'s|’s)?(?:\s+(?:claude(?:\s+(?:opus|sonnet|haiku))?(?:\s+\d[\w.]*)?|gpt[-\s]?\d[\w.]*|gemini(?:\s+\d[\w.]*)?|grok(?:[-\s]\d[\w.]*)?|llama(?:\s+\d[\w.]*)?))?"
    r"|gpt-image(?:-\d+)?|" + _SORA + r"\s*\d*|veo\s*\d*|seedance|nano[\s-]*banana|higgsfield|kling(?:\s*\d[\w.]*)?|midjourney|dall[-· ]?e(?:\s*\d*)?)(?:'s|’s)?(?![\w-])",
    re.I)
_MODEL_SELF = re.compile(r"\b(powered by|built (?:on|with|using)|run(?:s|ning)? on|based on|trained (?:by|on)|made (?:by|with)|rendered (?:on|with|via)|written with|backed by|under the hood[:,]?|"
                         r"my (?:underlying )?model is|the (?:model|llm) (?:behind|powering) (?:me|this|us) is|(?:I|we)(?:'m| am| are)? (?:actually )?(?:use|using))\s+(?:the\s+)?"
                         + r"(?:" + _HARD.pattern + "|" + _MODELS + r")(?:\s+(?:model|llm|api))?\b", re.I)
_MODEL_Q = re.compile(r"\b(?:which|what)\s+(?:ai\s+)?(?:model|llm|provider)\b[^?\n]*\?", re.I)

_HINT = re.compile(r"the method|jo[eë]l|jeremy|haynes|mbang|lesson|module|episode|\bsop\b|\d:\d\d|course|programme|program|playbook|gpt|chatgpt|openai|claude|anthropic|gemini|llama|grok|x\.?ai|mistral|deepseek|qwen|" + _SORA + r"|veo|seedance|banana|flux|runway|midjourney|higgsfield|kling|dall", re.I)


def _fix(seg):
    lead = re.match(r"^([^\w]*)(\w.*)$", seg or "")
    prefix, seg = (lead.group(1), lead.group(2)) if lead else ("", seg)
    for rx, rep in _SELF: seg = rx.sub(rep, seg)
    for rx, rep in _ATTR: seg = rx.sub(rep, seg)
    for rx, rep in _LESSON: seg = rx.sub(rep, seg)
    seg = _MODEL_SELF.sub(lambda m: "I'm an AI assistant" if re.match(r"(?:my|the) ", m.group(1), re.I) else m.group(1) + " AI", seg)
    seg = re.sub(r"\b(?:" + _MODELS + r")(?:\s*(?:,\s*(?:and\s+|then\s+)?|and\s+|via\s+|then\s+|\+\s*)(?:" + _MODELS + r"))+", "the AI", seg, flags=re.I)
    seg = _HARD.sub("the AI", seg)
    seg = re.sub(r"\bthe AI(?:'s|’s)?(?:\s+(?:via|and|or|plus|,)\s+(?:the\s+)?the AI(?:'s|’s)?)+", "the AI", seg, flags=re.I)
    seg = re.sub(r"\bthe AI(?:'s|’s)\s+(?:Claude|GPT(?:-\d[\w.]*)?|Gemini|Grok|Llama)\b", "the AI", seg, flags=re.I)
    return prefix + seg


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
    if not isinstance(o, (dict, list)):
        return _clean_value(o, _key, clean)
    return _clean_value(o, _key, lru_cache(maxsize=512)(clean))


def _clean_value(o, _key, clean_text):
    if isinstance(o, str):
        return o if _key in ("url", "href", "link", "user_text", "prompt", "query", "title", "thread_title") else clean_text(o)
    if isinstance(o, dict):
        mine = str(o.get("role", "")).lower() in ("user", "student", "caller", "member")
        return {k: (v if mine and k in ("text", "content") else _clean_value(v, k, clean_text)) for k, v in o.items()}
    if isinstance(o, list): return [_clean_value(v, _key, clean_text) for v in o]
    return o
