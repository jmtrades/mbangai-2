"""t980u: a member asking WHERE something is taught ("which lesson covers pricing?", "in which video does he talk about hooks?") is asking for
the substance. Members never get lesson, module or video pointers, so the question is rewritten to the substance and answered straight
(the live answers named a lesson and a title, or left a broken sentence behind once the title was removed)."""
import re

NOTE = "I don't point you to a specific lesson. Here's the answer straight, tailored to your business."
_LOC = re.compile(
    r"^\W*(?:(?:hey|ok|okay|so)[,\s]+)?(?:(?:can|could|would)\s+you\s+)?(?:please\s+)?(?:(?:point|direct|link|send|show|tell)\s+me\s+(?:to\s+)?)?"
    r"(?:which|what|where(?:'s| is| are)?(?:\s+in)?(?:\s+the)?)\s+(?:(?:part|bit|section)\s+of\s+(?:the\s+)?(?:course|programme|program|training)|lessons?|modules?|videos?|class(?:es)?|sections?|episodes?|calls?|sop)\s*"
    r"(?:(?:that|where|which)\s+)?(?:(?:does\s+)?(?:he|she|they|mbang|the (?:coach|course|programme|program|training)|it)\s+)?(?:(?:does|do)\s+)?"
    r"(?:covers?|teach(?:es)?|talks?\s+about|explain(?:s|ed)?|discuss(?:es)?|goes?\s+(?:over|through)|is\s+(?:about|on)|deal(?:s)?\s+with)\s+(?P<topic>.+?)[?.!\s]*$", re.I)
_LOC2 = re.compile(
    r"^\W*(?:(?:can|could|would)\s+you\s+)?(?:please\s+)?(?:point|direct|link|send)\s+me\s+(?:to\s+)?(?:the\s+)?(?:lesson|module|video|part of the course|section|class)\s+"
    r"(?:where|that|which)\s+(?:(?:he|she|they|it)\s+)?(?:covers?|teach(?:es)?|talks?\s+about|explain(?:s|ed)?|discuss(?:es)?)\s+(?P<topic>.+?)[?.!\s]*$", re.I)
_IN = re.compile(
    r"^\W*in\s+(?:which|what)\s+(?:lesson|module|video|class|episode|section)\s+(?:does|do|did|is|are)\s+(?:(?:he|she|they|it|the \w+)\s+)?(?:talks?\s+about|explain(?:s|ed)?|cover(?:s|ed)?|teach(?:es)?|discuss(?:es)?|)?\s*(?P<topic>.+?)[?.!\s]*$", re.I)


def rewrite(text):
    """-> the question about the substance, or None when this is not a where-is-it-taught question."""
    t = str(text or "").strip()
    if not t or len(t) > 240: return None
    m = _LOC.match(t) or _LOC2.match(t) or _IN.match(t)
    if not m: return None
    topic = re.sub(r"^(?:about|on|how to|how)\s+", "", m.group("topic").strip(), flags=re.I).strip(" ,")
    topic = re.sub(r"^(?:he|she|they|it)\s+(?:talks?\s+about|explains?|covers?|teaches?)\s+", "", topic, flags=re.I)
    if len(topic.split()) < 1 or len(topic) < 3: return None
    return f"What's the best way to handle {topic} in my business, step by step?"
