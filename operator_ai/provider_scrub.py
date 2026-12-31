"""Junior's standing rule: member-facing copy never names the AI model or provider behind it, and never carries lesson citations.

Model / provider names ('GPT', 'Claude', 'OpenAI', 'Gemini', 'Grok', 'Tavus', ...) become 'the AI'. Lesson citations
('[Source: webinar transcript 12]', 'As MBang teaches in lesson 4, ...', 'See the course module 3 (step 27) ...') are dropped.
A name the member used themselves in this turn (member_data_guard spans) is left alone: a member who asks about ChatGPT ads gets an
answer about ChatGPT. Words that are also ordinary words or names ('Runway', 'a llama', 'Claude' as a person) change only in an AI
context. Code blocks are untouched."""
from __future__ import annotations
import re
import contextlib, contextvars

_P = (r"ffmpeg|gpt-image(?:-\d+)?|sora\s*\d*|veo\s*\d*|seedance|nano[\s-]*banana|ChatGPT|GPT(?:-[0-9](?:\.[0-9])?o?)?(?:\s+Image)?|OpenAI|Open AI|"
      r"Claude(?:\s+(?:Opus|Sonnet|Haiku)(?:\s+[0-9](?:\.[0-9])?)?)?|Anthropic|"
      r"Gemini|Grok(?:\s+[0-9](?:\.[0-9])?)?|xAI|Tavus|LLaMA|Llama(?:\s*[0-9])?|Mistral|DeepSeek|Copilot|Higgsfield|Kling(?:\s*[0-9](?:\.[0-9])?)?|"
      r"ElevenLabs|HeyGen|Midjourney|RunwayML|Runway|Flux|Perplexity|DALL[-· ]?E(?:\s*\d*)?")
_SEP = r"\s*(?:,\s*(?:and\s+)?|and|&|/|\+)\s*"
_PROV = re.compile(r"(?<![\w-])(?:" + _P + r")(?:'s|’s)?(?![\w])(?:-style\b)?", re.I)
_CHAIN = re.compile(r"(?<![\w-])(?:(?:" + _P + r")(?:'s|’s)?)(?:" + _SEP + r"(?:the\s+)?(?:" + _P + r")(?:'s|’s)?)+(?![\w])", re.I)
_AMBIG = {"grok", "claude", "gemini", "llama", "copilot", "runway", "flux"}
_AI_CTX = re.compile(r"\b(?:AI|model|models|assistant|chatbot|written|generated|powered|language model|LLM|bot|prompt)\b", re.I)
_LEAD_VERB = re.compile(r"\b(?:written|generated|created|made|built|produced|drafted|powered|composed)\s+(?:by|with|using|via)\s+(?:the\s+)?$", re.I)

_SRC_BRACKET = re.compile(r"[ \t]*[\[(]\s*(?:sources?|refs?|references?|citations?|cited)\s*[:\-–][^\]\)\n]*[\])]", re.I)
_CITE_LESSON = (r"(?:the\s+)?(?:course\s+|programme\s+)?(?:lesson|module|sop)\s+#?\d+(?:\s*\((?:step\s+)?\d+\)|\s*,?\s*step\s+\d+)?")
_LESSON_LEAD = re.compile(r"(?:(?<=^)|(?<=[.!?]\s)|(?<=\n))[ \t]*(?:as\s+)?(?:(?!(?:as|and|but)\b)[\w'’-]+\s+){0,3}?(?:teaches|taught|says|said|covers|covered|"
                          r"shows|shown|explains|explained)\s+in\s+" + _CITE_LESSON + r"(?:\s*:\s*[A-Za-z][^,.\n]{0,80}?)?\s*[,:]\s*", re.I)
_ACCORDING_LESSON = re.compile(r"\b(?:according\s+to|as\s+per)\s+" + _CITE_LESSON + r"\s*[:,]\s*", re.I)
_LESSON_ABOUT = re.compile(r"(?:(?<=^)|(?<=[.!?]\s)|(?<=\n))[ \t]*(?:lesson|module|sop)\s+#?\d+\s+is\s+about\s+", re.I)
_TRAINED_LESSON = re.compile(r"\btrained\s+on\s+(?:the\s+)?(?:lesson|module|sop)\s+#?\d+\s+content\b", re.I)
_SEE_LESSON = re.compile(r"(?:(?<=^)|(?<=[.!?]\s)|(?<=\n)|(?<=,\s)|(?<=[\"'{\[:]))[ \t]*(?:see|check|refer\s+to)\s+" + _CITE_LESSON + r"(?:\s*:\s*[A-Za-z][^,.\n]{0,60})?(?:\s+for\s+[^.!?\n]{0,60})?[.!\"]?[ \t]*", re.I)
_AND_CITE = re.compile(r"\s+\band\s+(?:the\s+)?(?:lesson|module|sop)\s+#?\d+\b", re.I)
# the meaning guard can put back a dropped citation with its 'module' / 'lesson' word gone: '3 (step 27) for the hook formula.'
_ORPHAN_STEP = re.compile(r"(?:(?<=^)|(?<=[.!?]\s)|(?<=\n))[ \t]*\d+\s*\(\s*step\s+\d+\s*\)(?:\s+for\s+[^.!?\n]{0,60})?[.!?]?[ \t]*", re.I)
_PAREN_LESSON = re.compile(r"\s*\((?:see\s+|from\s+|in\s+)?" + _CITE_LESSON + r"\)", re.I)
# mid-sentence, after a joining word: 'Start with a hook and see lesson 4 for the formula, then add proof.' -> 'Start with a hook, then add proof.'
_MID_SEE = re.compile(r"(?<=\w)(?:\s*[,;]\s*|\s+)(?:and\s+then|and|then|or|but|so|plus)\s+(?:you\s+(?:can|should|could)\s+)?(?:also\s+)?(?:see|check|refer\s+to)\s+"
                      + _CITE_LESSON + r"(?:\s+for\s+[^,.!?\n]{0,60})?", re.I)
# a whole sentence that is only a pointer: 'If you want the detail see lesson 12 on objections.' / 'For more, check module 3.' goes entirely
_POINTER_SENT = re.compile(r"(?:(?<=^)|(?<=[.!?]\s)|(?<=\n))[ \t]*(?:if|for|when|to)\b[^.!?\n]{0,50}?[,;]?\s+(?:see|check|refer\s+to)\s+"
                           + _CITE_LESSON + r"(?:\s+(?:for|on|about)\s+[^.!?\n]{0,60})?[.!](?:[ \t]+|$)", re.I)
# what an earlier scrub leaves of the same citation: 'Open with the pain then (step 27) and close' -> 'Open with the pain and close'
_DANGLING_STEP = re.compile(r"(?<=\w)\s+(?:and\s+then|then|and|so)\s+\(\s*step\s+\d+\s*\)(?=\s+(?:and|then|or|but)\b|\s*[,.;!?]|\s*$)", re.I)
# an outside author's named playbook: 'According to the Hormozi playbook, ...' -> 'According to this playbook, ...' (the chat wording);
# 'As Alex Hormozi says, the offer ...' -> 'The offer ...'. The names are runtime.SOURCE_SCRUB's (one list for chat and generators).
_WORK = r"(playbook|method|framework|approach|model|formula|system|book|rule|rules|principle|principles|strategy|script|structure|style|way)"
_SAYS = r"(?:says?|said|puts?\s+it|teach(?:es)?|taught|explains?|explained|recommends?|suggests?|advises?|notes?|argues?|writes?|wrote)"
_AUTH = {}
_DOMAINISH = re.compile(r"[\w-]\.[a-z]{2,}/", re.I)


def _author_rx():
    if not _AUTH:
        from .runtime import SOURCE_SCRUB
        n = r"(?:" + SOURCE_SCRUB.pattern + r")"
        _AUTH["work"] = re.compile(r"\b(according\s+to|per|following|based\s+on|using|from|with|in)\s+(?:the\s+)?" + n + r"(?:'s|’s)?\s+" + _WORK + r"\b", re.I)
        _AUTH["as"] = re.compile(r"\bas\s+" + n + r"\s+" + _SAYS + r"\s*[,:]\s*(\w)", re.I)
        _AUTH["acc"] = re.compile(r"\baccording\s+to\s+" + n + r"\s*[,:]\s*(\w)", re.I)
        _AUTH["poss"] = re.compile(r"(?<![\w-])(?:the\s+)?" + n + r"(?:'s|’s)?\s+" + _WORK + r"\b", re.I)
        _AUTH["name"] = re.compile(n, re.I)
    return _AUTH


def _authors(l, spans):
    """Named outside authors behind a citation. A name the member typed this turn stays (their own words)."""
    try: rx = _author_rx()
    except Exception: return l
    if not rx["name"].search(l): return l
    def named(m): return any(_member_named(x.group(0), spans) for x in rx["name"].finditer(m.group(0)))
    l = rx["work"].sub(lambda m: m.group(0) if named(m) else m.group(1) + " this " + m.group(m.lastindex), l)
    l = rx["as"].sub(lambda m: m.group(0) if named(m) else m.group(m.lastindex).upper(), l)
    l = rx["acc"].sub(lambda m: m.group(0) if named(m) else m.group(m.lastindex).upper(), l)
    l = rx["poss"].sub(lambda m: m.group(0) if named(m) else "this " + m.group(m.lastindex), l)
    return l


_TRAIL_LESSON = re.compile(r"\s*[,;–-]?\s*\b(?:see|from|in|per)\s+" + _CITE_LESSON + r"(?=\s*[.!?]|\s*$)", re.I)


def _member_named(name, spans):
    n = re.sub(r"(?:'s|’s)$", "", name.lower()).strip()
    return any(n and n in str(s).lower() for s in (spans or ()))


def _persona(l, spans):
    """Haynes never reaches a member. A name the member typed this turn stays. Joel stays for the voice net, which keeps the sentence."""
    if not re.search(r"\bhaynes\b", l, re.I): return l
    if _member_named("haynes", spans) or _member_named("jeremy haynes", spans): return l
    l = re.sub(r"\b(?:Jeremy\s+)?Haynes\s+recommends?\s+(a|an|the)\b", r"Use \1", l, flags=re.I)
    l = re.sub(r"(^|(?<=[.!?\n])\s*)(?:according to|as|per)\s+(?:Jeremy\s+)?Haynes(?:\s+(?:says?|said|teaches|taught))?\s*[,:]\s*(\w)",
               lambda m: m.group(1) + m.group(2).upper(), l, flags=re.I)
    l = re.sub(r"\b(?:Jeremy\s+)?Haynes\s+(?:says?|said|teaches|taught|recommends?|suggests?)\s*(?:that\s+)?(?:you\s+(?:should\s+)?)?", "", l, flags=re.I)
    l = re.sub(r"\b(?:Jeremy\s+)?Haynes(?:'s|’s|'|’)\s+", "This ", l, flags=re.I)
    l = re.sub(r"\b(use|using|follow|apply|alongside|with) (?:Jeremy\s+)?Haynes\b(?: method)?", r"\1 the recommended approach", l, flags=re.I)
    before = l
    l = re.sub(r"\b(?:Jeremy\s+)?Haynes\b", "", l, flags=re.I)
    if before != l:
        l = re.sub(r"\s+\b(?:alongside|with|from|by)\s*(?=[.,;!?]|$)", "", l, flags=re.I)
    return l


def _line(l, spans):
    lead = re.match(r"^([^\w\n]+)(\w.*)$", l or "")
    if lead:
        fixed = _line(lead.group(2), spans)
        if fixed != lead.group(2):
            return (lead.group(1) + fixed).rstrip() if fixed else fixed
    l = _SRC_BRACKET.sub("", l)
    if _ORPHAN_STEP.search(l): l = _ORPHAN_STEP.sub("", l)
    l = _DANGLING_STEP.sub("", l)
    if re.search(r"\b(?:lesson|module|sop)\s+#?\d", l, re.I):
        l = _ACCORDING_LESSON.sub("", l)
        l = _LESSON_ABOUT.sub("This is about ", l)
        l = _TRAINED_LESSON.sub("trained on the method", l)
        l2 = _SEE_LESSON.sub("", l)
        if l2 != l and re.search(r",\s*$", l2) and not l.rstrip().endswith(","): l2 = re.sub(r",\s*$", ".", l2)
        l = l2
        l = _LESSON_LEAD.sub("", l)
        l = _PAREN_LESSON.sub("", l)
        l = _MID_SEE.sub("", l)
        l = _POINTER_SENT.sub("", l)
        l = _TRAIL_LESSON.sub("", l)
        l = _AND_CITE.sub("", l)
        l = re.sub(r"\b(?:lesson|module|sop)\s+#?\d+\s+(?:says?|said|teaches|taught)\s*(?:that\s+)?", "", l, flags=re.I)
        l = re.sub(r"\brecommends?\s+(?:the\s+)?(?:lesson|module|sop)\s+#?\d+\b", "", l, flags=re.I)
    l = _persona(l, spans)
    l = _authors(l, spans)
    if not _PROV.search(l): return l

    def owned_model(m):
        if any(_member_named(p, spans) for p in _PROV.findall(m.group(0))): return m.group(0)
        return "the AI"
    # "Anthropic's Claude" is one name, not a provider prefix left in front of the model
    l = re.sub(r"(?<![\w-])(?:OpenAI|Anthropic|Google|Meta|xAI)(?:'s|’s)\s+(?:" + _P + r")(?:'s|’s)?(?![\w])", owned_model, l, flags=re.I)

    def chain(m):
        parts = [p for p in re.split(_SEP, m.group(0)) if p.strip()]
        if any(_member_named(p.strip(), spans) for p in parts): return m.group(0)
        return "the AI"
    # "OpenAI's GPT-4": the provider's own model name goes with it
    l = re.sub(r"(?<![\w-])(?:OpenAI|Anthropic|Google|Meta|xAI)(?:'s|’s)\s+(?=(?:" + _P + r")(?![\w]))", "", l, flags=re.I)
    l = _CHAIN.sub(chain, l)

    def one(m):
        w = m.group(0)
        base = re.sub(r"(?:'s|’s)$", "", w)
        if _member_named(base, spans) or _in_link(l, m): return w
        poss = w != base
        before = l[:m.start()]
        if base.lower() in _AMBIG and not _AI_CTX.search(l) and not _LEAD_VERB.search(before): return w
        if _LEAD_VERB.search(before):
            return "the AI" + ("'s" if poss else "")
        if re.search(r"-style$", w, re.I): return "AI-style"
        return "the AI" + ("'s" if poss else "")
    l = _PROV.sub(one, l)
    l = re.sub(r"\b(the AI)\s*\((?:the AI)\)", r"\1", l)
    l = re.sub(r"\bthe AI(?:'s|’s)?(?:\s+the AI(?:'s|’s)?)+", "the AI", l)
    l = re.sub(r"\bthe AI-image-\d+\b", "the AI", l)
    l = re.sub(r"\bthe the AI\b", "the AI", l)
    l = re.sub(r"\ba (AI\b)", r"an \1", l)
    return l


SOURCED = contextvars.ContextVar("provider_scrub_sourced", default="")   # a cited web answer and its source titles: third-party text


@contextlib.contextmanager
def sourced(text):
    """Company names in a cited live-web answer (and its source titles) are the sources' own words, not a description of this product,
    so they stay for the calls inside this block. A link is never rewritten in any case."""
    tok = SOURCED.set(((SOURCED.get() or "") + "\n" + str(text or ""))[:200000])
    try: yield
    finally: SOURCED.reset(tok)


def _in_link(l, m):
    a = l.rfind(" ", 0, m.start()) + 1
    b = l.find(" ", m.end()); b = len(l) if b < 0 else b
    tok = l[a:b]
    return "://" in tok or tok.lower().startswith("www.") or bool(_DOMAINISH.search(tok))


def scrub(text, spans=None):
    if not text or not isinstance(text, str): return text
    if spans is None:
        try:
            from . import member_data_guard
            spans = member_data_guard.current()
        except Exception: spans = ()
    src = SOURCED.get()
    if src: spans = set(spans or ()) | {src}
    try: authored = bool(_author_rx()["name"].search(text))
    except Exception: authored = False
    if not (authored or _PROV.search(text) or _SRC_BRACKET.search(text) or _ORPHAN_STEP.search(text) or _DANGLING_STEP.search(text) or re.search(r"\b(?:lesson|module|sop)\s+#?\d|\bhaynes\b", text, re.I)): return text
    out, fence = [], False
    for line in text.split("\n"):
        if line.strip().startswith("```"): fence = not fence; out.append(line); continue
        if fence: out.append(line); continue
        l = _line(line, spans)
        if l != line:
            l = re.sub(r"\bthe AI(?:'s|’s)?(?:\s*(?:,|and|&|/)\s*(?:the\s+)?the AI(?:'s|’s)?)+", "the AI", l)
            l = re.sub(r"\bthe AI(?:'s|’s)?(?:\s+(?:via|and|or|plus)\s+the AI(?:'s|’s)?)+", "the AI", l)
            l = re.sub(r"\bthe AI(?:'s|’s)?(?:\s+the AI(?:'s|’s)?)+", "the AI", l)
            l = re.sub(r"\bthe AI-image-\d+\b", "the AI", l)
            l = re.sub(r"\bthe the AI\b", "the AI", l)
            l = re.sub(r"[ \t]{2,}", " ", l)
            l = re.sub(r"\s+([,.!?;:])", r"\1", l)
            l = l.rstrip() if not line.endswith(" ") else l
            if line[:1].isspace(): l = line[:len(line) - len(line.lstrip())] + l.lstrip()
            else: l = l.lstrip()
            lead = r"^(\s*(?:[-*>]\s+|\d+[.)]\s+)?)"
            m0 = re.match(lead + r"(\w)", l); mo = re.match(lead + r"(\w)", line)
            if m0 and mo and m0.group(2).islower() and mo.group(2).isupper(): l = l[:m0.start(2)] + l[m0.start(2)].upper() + l[m0.start(2) + 1:]
            if not l.strip(): continue
        out.append(l)
    return "\n".join(out)


# Structured creative metadata has no user-authored exceptions, citation markup
# or vendor names. Identifiers used to open an asset are handled by the caller.
_CREATIVE_NAMES = re.compile(
    r"(?i)\b(?:Higgsfield|Kling(?:-video)?|Veo|Sora|Wan|Seedance|Nano[ _-]*Banana|GPT|Claude|Grok|Anthropic|"
    r"OpenAI|xAI|ElevenLabs|Topaz|GoHighLevel|HighLevel|GHL|Jeremy Haynes|Haynes|flare|sunburst|"
    r"(?:MBang(?: AI)? )?(?:course|training)|lessons?|modules?|transcripts?|SOPs?|citations?)"
    r"(?:[ _-]?v?\d+(?:[._]\d+)*)?\b"
)


def creative_text(value):
    from . import name_scrub, output_guard
    from . import higgsfield_registry
    DATA=higgsfield_registry.DATA
    if not isinstance(value,str) or not value:
        return value
    ids={x["id"].lower() for x in (DATA.get("catalogue") or []) if isinstance(x,dict) and isinstance(x.get("id"),str) and x.get("id")!="auto"}
    value=re.sub(r"\b[a-zA-Z][\w]+\b",lambda m:"studio" if m[0].lower() in ids else m[0],value)
    if not (_CREATIVE_NAMES.search(value) or _PROV.search(value) or _SRC_BRACKET.search(value)):
        return value
    clean=_CREATIVE_NAMES.sub("studio",scrub(value))
    return name_scrub.scrub(output_guard.hygiene(clean)[0])
