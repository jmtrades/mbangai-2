"""Member-output boundary. Source material stays internal and executable data is never rewritten."""

import re
import unicodedata

from ..rubrics import AI_WORDS

GENERIC = re.compile(r"\b(?:" + "|".join(map(re.escape, AI_WORDS)) + r")\b", re.I)

WRAPPER = re.compile(
    r"earlier in this chat the (?:owner|member) said|locked names from the offer|\b(?:MEMBER MEMORY|SYSTEM PROMPT|SAVED PROFILE)\s*:",
    re.I,
)
INTERNAL = re.compile(
    r"\s*\(?(?:deliverable\s*#\d+,?\s*)?/api/(?:assistant|mbang)/deliverables/\d+\)?|\s*\bLessons:\s*.*$",
    re.I | re.M,
)
LEAK = re.compile(
    r"\b(?:Claude|GPT(?:-?\d+)?|Grok|Anthropic|OpenAI|xAI|GoHighLevel|HighLevel|GHL|Jeremy Haynes|Haynes|SOPs?|citations?|cited)\b|course passage|the course['’]s|programme(?:['’]s method| library)|your your CRM|Activation:\s*commit",
    re.I,
)
SLOP = re.compile(
    r"\b(?:stop guessing|treat the symptom,? not the cause|unlock|elevate|game[- ]changer|seamless|revolutioni[sz]e|empower|free DEMO)\b|\[(?:PROOF|Your Name|X years|Video not recorded)[^\]]*\]",
    re.I,
)
CLAIMS = re.compile(
    r"\b(?:doubl(?:ing|ed)|tripl(?:ing|ed)|guaranteed)\s+(?:your |our |their )?(?:profit|revenue|income|results|sales)|\d+(?:\.\d+)?\s*%",
    re.I,
)


def boundary(text, n):
    t = " ".join(str(text or "").split())
    if len(t) <= n:
        return t
    return t[: n - 1].rsplit(" ", 1)[0].rstrip(" ,:-") + "…"


def display(text, default="", limit=160):
    t = WRAPPER.split(str(text or ""), 1)[0]
    t = INTERNAL.sub("", t).strip()
    return boundary(t or default, limit)


def normalized(text):
    s = unicodedata.normalize("NFKC", text).casefold().replace("’", "'")
    return re.sub(r"[^\w%£€$]+", " ", s).strip()


def inspect(text, proof=""):
    issues = []
    if not isinstance(text, str) or not text.strip():
        return ["empty"]
    if LEAK.search(text) or INTERNAL.search(text) or WRAPPER.search(text):
        issues.append("internal wording")
    if (
        SLOP.search(text)
        or GENERIC.search(text)
        or text.count("—") > max(2, len(text) // 500)
    ):
        issues.append("generic or unfinished wording")
    supplied = {
        " ".join(match[0].casefold().split()) for match in CLAIMS.finditer(str(proof))
    }
    if any(
        " ".join(match[0].casefold().split()) not in supplied
        for match in CLAIMS.finditer(text)
    ):
        issues.append("unsupported outcome")
    if text.rstrip().endswith(("…", "...", ":", "**_")) or text.count("```") % 2:
        issues.append("unfinished copy")
    return issues


def checked(generate, proof=""):
    issues = []
    for _ in range(3):
        candidate = generate(issues)
        issues = inspect(candidate, proof)
        if not issues:
            return candidate
    return None


def ad_line(value, proof="", fallback=""):
    """Accept only public, complete, grounded copy in paid and included renders."""
    s = re.sub(
        r"\[(?:proof|video not recorded|your name)[^]]*\]",
        "",
        str(value or ""),
        flags=re.I,
    )
    s = re.sub(r"\b(?:free\s+)?DEMO\s+(?=[A-Z])", "", s)
    s = re.sub(r"(?<!\w)(\*\*?|_)([^\n]+?)\1(?!\w)", r"\2", s)
    s = " ".join(s.split())
    return s if not inspect(s, proof) else fallback


def progress(text):
    t = str(text or "")
    if re.search(
        r"\b(?:course['’]s|course passage|programme['’]s method|course rules|citations?)\b",
        t,
        re.I,
    ):
        return "Checking the recommendations"
    return t


def coach_answer(text):
    """Preserve the coverage decision without describing internal material to a member."""
    return re.sub(
        r"(?i)the programme doesn['’]t cover [^.!?\n]{1,200}\.",
        "I don’t have enough reliable information to answer that yet. Share a concrete example or the figures you’re working with.",
        text or "",
    )
