"""Junior's standing rule: member-facing copy never names the AI model or provider behind it, and never carries lesson citations.

Model / provider names ('GPT', 'Claude', 'OpenAI', 'Gemini', 'Grok', 'Tavus', ...) become 'the AI'. Lesson citations
('[Source: webinar transcript 12]', 'As MBang teaches in lesson 4, ...', 'See the course module 3 (step 27) ...') are dropped.
A name the member used themselves in this turn (member_data_guard spans) is left alone: a member who asks about ChatGPT ads gets an
answer about ChatGPT. Words that are also ordinary words or names ('Runway', 'a llama', 'Claude' as a person) change only in an AI
context. Code blocks are untouched."""
from __future__ import annotations
import re

_P = (r"ChatGPT|GPT(?:-[0-9](?:\.[0-9])?o?)?(?:\s+Image)?|OpenAI|Open AI|Claude(?:\s+(?:Opus|Sonnet|Haiku)(?:\s+[0-9](?:\.[0-9])?)?)?|Anthropic|"
      r"Gemini|Grok(?:\s+[0-9](?:\.[0-9])?)?|xAI|Tavus|LLaMA|Llama(?:\s*[0-9])?|Mistral|DeepSeek|Copilot|Higgsfield|Kling(?:\s*[0-9](?:\.[0-9])?)?|"
      r"ElevenLabs|HeyGen|Midjourney|RunwayML|Perplexity|DALL[-· ]?E(?:\s*[0-9])?")
_SEP = r"\s*(?:,\s*(?:and\s+)?|and|&|/|\+)\s*"
_PROV = re.compile(r"(?<![\w-])(?:" + _P + r")(?:'s|’s)?(?![\w])(?:-style\b)?", re.I)
_CHAIN = re.compile(r"(?<![\w-])(?:(?:" + _P + r")(?:'s|’s)?)(?:" + _SEP + r"(?:the\s+)?(?:" + _P + r")(?:'s|’s)?)+(?![\w])", re.I)
_AMBIG = {"grok", "claude", "gemini", "llama", "copilot"}
_AI_CTX = re.compile(r"\b(?:AI|model|models|assistant|chatbot|written|generated|powered|language model|LLM|bot|prompt)\b", re.I)
_LEAD_VERB = re.compile(r"\b(?:written|generated|created|made|built|produced|drafted|powered|composed)\s+(?:by|with|using|via)\s+(?:the\s+)?$", re.I)

_SRC_BRACKET = re.compile(r"[ \t]*[\[(]\s*(?:sources?|refs?|references?|citations?|cited)\s*[:\-–][^\]\)\n]*[\])]", re.I)
_CITE_LESSON = (r"(?:the\s+)?(?:course\s+|programme\s+)?(?:lesson|module)\s+\d+(?:\s*\((?:step\s+)?\d+\)|\s*,?\s*step\s+\d+)?")
_LESSON_LEAD = re.compile(r"(?:(?<=^)|(?<=[.!?]\s)|(?<=\n))[ \t]*(?:as\s+)?(?:(?!(?:as|and|but)\b)[\w'’-]+\s+){0,3}?(?:teaches|taught|says|said|covers|covered|"
                          r"shows|shown|explains|explained)\s+in\s+" + _CITE_LESSON + r"\s*[,:]\s*", re.I)
_SEE_LESSON = re.compile(r"(?:(?<=^)|(?<=[.!?]\s)|(?<=\n)|(?<=,\s))[ \t]*(?:see|check|refer to)\s+" + _CITE_LESSON + r"(?:\s+for\s+[^.!?\n]{0,60})?[.!]?[ \t]*", re.I)
# the meaning guard can put back a dropped citation with its 'module' / 'lesson' word gone: '3 (step 27) for the hook formula.'
_ORPHAN_STEP = re.compile(r"(?:(?<=^)|(?<=[.!?]\s)|(?<=\n))[ \t]*\d+\s*\(\s*step\s+\d+\s*\)(?:\s+for\s+[^.!?\n]{0,60})?[.!?]?[ \t]*", re.I)
_PAREN_LESSON = re.compile(r"\s*\((?:see\s+|from\s+|in\s+)?" + _CITE_LESSON + r"\)", re.I)
_TRAIL_LESSON = re.compile(r"\s*[,;–-]?\s*\b(?:see|from|in|per)\s+" + _CITE_LESSON + r"(?=\s*[.!?]|\s*$)", re.I)


def _member_named(name, spans):
    n = re.sub(r"(?:'s|’s)$", "", name.lower()).strip()
    return any(n and n in str(s).lower() for s in (spans or ()))


def _line(l, spans):
    l = _SRC_BRACKET.sub("", l)
    if _ORPHAN_STEP.search(l): l = _ORPHAN_STEP.sub("", l)
    if re.search(r"\b(?:lesson|module)\s+\d", l, re.I):
        l2 = _SEE_LESSON.sub("", l)
        if l2 != l and re.search(r",\s*$", l2) and not l.rstrip().endswith(","): l2 = re.sub(r",\s*$", ".", l2)
        l = l2
        l = _LESSON_LEAD.sub("", l)
        l = _PAREN_LESSON.sub("", l)
        l = _TRAIL_LESSON.sub("", l)
    if not _PROV.search(l): return l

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
        if _member_named(base, spans): return w
        if base.lower() in _AMBIG and not _AI_CTX.search(l): return w
        poss = w != base
        before = l[:m.start()]
        if _LEAD_VERB.search(before):
            return "the AI" + ("'s" if poss else "")
        if re.search(r"-style$", w, re.I): return "AI-style"
        return "the AI" + ("'s" if poss else "")
    l = _PROV.sub(one, l)
    l = re.sub(r"\b(the AI)\s*\((?:the AI)\)", r"\1", l)
    l = re.sub(r"\ba (AI\b)", r"an \1", l)
    return l


def scrub(text, spans=None):
    if not text or not isinstance(text, str): return text
    if spans is None:
        try:
            from . import member_data_guard
            spans = member_data_guard.current()
        except Exception: spans = ()
    if not (_PROV.search(text) or _SRC_BRACKET.search(text) or _ORPHAN_STEP.search(text) or re.search(r"\b(?:lesson|module)\s+\d", text, re.I)): return text
    out, fence = [], False
    for line in text.split("\n"):
        if line.strip().startswith("```"): fence = not fence; out.append(line); continue
        if fence: out.append(line); continue
        l = _line(line, spans)
        if l != line:
            l = re.sub(r"\bthe AI(?:'s)?(?:\s*(?:,|and|&|/)\s*(?:the\s+)?the AI(?:'s)?)+", "the AI", l)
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
