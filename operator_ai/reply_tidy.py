"""Live 300 (b03ed11a): the last pass over a chat reply, after every guard has run. The guards remove things (a figure nobody gave, a
tool name, a lesson pointer) and sometimes leave a scrap behind: a reply that opened "USD.", "for your skincare brand using s.",
"creators who already –$50k months", "not from your programme:Think about it". This pass only removes or mends such scraps; it never
adds a fact. It also turns a bracket placeholder in an ANSWER ("[your own experience here: ...]") into one plain line asking for it."""
import re

_ORPHAN_PARA = re.compile(r"^\s*(?:(?:USD|GBP|EUR|AUD|CAD|US\$|[$£€]|[A-Za-z])\s*[.!:,;]?|[.!:,;]+)\s*$", re.I)
_DANGLING = re.compile(r"\s+(?:using|with|via|from)\s+[b-hj-z]\s*(?=[.!?](?:\s|$))", re.I)
_HALF_RANGE = re.compile(r"(?<=[a-z])\s[–—](?=[$£€]\d)")
_COLON_GLUE = re.compile(r"(?<=[a-z]):(?=[A-Z][a-z])")
_BRACKET = re.compile(r"\[\s*(?:(?:your|insert|add|proof|placeholder|fill\s+in)\b[^\]\n]{0,160}|[^\]\n]{0,80}\bhere\b[^\]\n]{0,80})\](?!\()\"?", re.I)
_EMPTY_BRACKETS = re.compile(r"\(\s*\)|\[\s*\]")


def _slot(m):
    if re.search(r"(?i)your (?:story here|client['’]s real story)",m[0]):
        return ""
    inner = re.sub(r"^\s*(?:proof|placeholder|insert|add)\s*[:\-]?\s*", "", m.group(0).strip("[]\" "), flags=re.I).strip(" .:")
    inner = re.sub(r"\s*\bhere\b\s*:?\s*", " ", inner, flags=re.I).strip(" :") or "a true detail of your own"
    return f"_(add {inner}; nothing is invented for you)_"


def tidy(text, brackets=True):
    if not isinstance(text, str) or not text.strip(): return text
    paras = text.split("\n\n")
    while len(paras) > 1 and _ORPHAN_PARA.match(paras[0]): paras.pop(0)   # a reply never opens on a scrap ("USD.")
    paras = [p for i, p in enumerate(paras) if i == 0 or not _ORPHAN_PARA.match(p)]
    out = "\n\n".join(paras)
    out = _DANGLING.sub("", out)
    out = _HALF_RANGE.sub(" up to ", out)
    out = _COLON_GLUE.sub(": ", out)
    out = _EMPTY_BRACKETS.sub("", out)
    if brackets: out = _BRACKET.sub(_slot, out)
    out = re.sub(r"[ \t]{2,}", " ", out)
    out = re.sub(r"[ \t]+([.,!?;:])(?=\s|$)", r"\1", out)
    return out
