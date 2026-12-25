"""A document someone downloads, prints or reads in the app names no lesson, module, book or internal source, and carries no filter token.
Used by the .md, Word, PDF and print exports and the saved-piece view, for the owner as well as members (v6 P0-4).

The document's own content stays: real web links in a Sources list, the member's own words, and an ordinary phrase such as
"a 5-day challenge funnel"."""
import re

_ALWAYS = ("Breakthrough Advertising", "Mastering Webinars", "Mastering VSLs", "Mastering Vsls", "Challenge Funnel Mastery")
_SUFFIX = r"(?:\s*\(?\b(?:SOPs?|library|course|programme notes|signed)\b\)?)*"
_PRE = r"(?:[\s,;:–—-]*\b(?i:from|as\s+per|per|see|via|using|in|based\s+on|according\s+to|adapted\s+from|source:?|as\s+taught\s+in|follows?|following)\s+(?:the\s+|our\s+|your\s+)?)"
_BLOCK = re.compile(r"(?im)^[ \t]*(?:\*\*|#{1,6}[ \t]*)(?:sources?|evidence|references?|training)\b[^\n]*\((?:owner view|internal|library)\)[^\n]*\n(?:[ \t]*(?:[-*]|\d+[.)])[^\n]*\n?)*")
_LINE = re.compile(r"(?im)^[ \t]*[>\-*]?[ \t]*[_*]{0,2}(?:from your (?:playbook|programme|program)|related (?:from your programme|lessons)|where this comes from|sources? used|training used|lessons?(?: used)?:|modules?(?: used)?:|SOPs? used|built from (?:the )?(?:lessons?|SOPs?)|method sources?)\b[^\n]*\n?")
_DISCLOSED = re.compile(r"(?i)\bfrom your profile and (?:the course playbook|the built-in growth method|the programme['’]s method)")
_CHALLENGE = re.compile(r"\bChallenge Funnel(?! Mastery)(?:\s*\(?\bSOPs?\b\)?)?(\s+(?:structure|framework|model|format|approach|layout|flow|page|funnel))?\b")   # a lesson's name; the plain phrase "challenge funnel" stays
_titles = None


def _rx():
    """The lesson and SOP titles in the method catalogue, matched as titles (capitalised) and only where the text is citing them."""
    global _titles
    if _titles is not None: return _titles
    from . import attribution
    got = attribution.catalogue_titles()
    cap = sorted({t for t in got | {"Challenge Funnel", "Show Rate", "If This Then That", "If-This-Then-That", "Ad Scaling"} if len(t) >= 9 and len(re.findall(r"\b[A-Z]", t)) >= 2}, key=len, reverse=True)
    body = "|".join(re.escape(t) for t in cap)
    always = "|".join(re.escape(t) for t in _ALWAYS)
    q = "[\"“”'‘’_*]*"; inside = rf"\s*\((?:(?:from|per|see|source:?)\s+(?:the\s+)?)?{q}(?:{body}|{always}){q}{_SUFFIX}[^()\n]{{0,40}}\)"
    _titles = (re.compile(inside),
               re.compile(rf"{_PRE}?{q}(?:{always}){q}{_SUFFIX}"),
               re.compile(rf"{_PRE}{q}(?:{body}){q}{_SUFFIX}|\b(?:{body})\s+(?:\(?SOPs?\)?|lesson|module|training)\b"))
    return _titles


def source_names(text):
    """The text without the names of the lessons, books and SOPs behind it."""
    if not isinstance(text, str) or not text: return text
    s = _LINE.sub("", _BLOCK.sub("", text))
    s = _CHALLENGE.sub(lambda m: ("Challenge-style" if m[0][:1] in "_*#" or not s[:m.start()].rstrip(" \t*_#>-") or s[:m.start()].rstrip(" \t*_#>-")[-1:] in ".!?\n" else "challenge-style") + (m[1] or " funnel"), s)
    for rx in _rx():
        s = re.sub(rx.pattern + r"(?:\s*(?:,|,?\s*(?:and|or|&))\s*(?=" + rx.pattern + "))", "", s)   # "from A and B": the joining word goes with the first name
        s = rx.sub("", s)
    if s == text: return text
    s = re.sub(r"(?m)^([ \t]*(?:(?:[-*>]|\d+[.)]|#{1,6})[ \t]+)?)[,;:][ \t]*([A-Za-z])", lambda m: m[1] + m[2].upper(), s)   # "Based on <book>, lead with..." -> "Lead with..."
    s = re.sub(r"(?<=[.!?])[ \t]*[,;:][ \t]*([a-z])", lambda m: " " + m[1].upper(), s)
    s = re.sub(r"(?mi)(^|(?<=[.!?])[ \t]+)(?:see[ \t]+)?for (?:more|details?|reference)[ \t]*[.!]", r"\1", s)
    s = re.sub(r"[ \t]+(?:and|or|&)[ \t]*(?=[.!?](?:\s|$))", "", s)
    s = re.sub(r"[ \t]+([.,;:!?)])", r"\1", s)
    s = re.sub(r"\(\s*\)", "", s)
    s = re.sub(r"(?m)^([ \t]*(?:[-*]|\d+[.)]))[ \t]*[.,;:]*[ \t]*$\n?", "", s)
    return re.sub(r"\n{3,}", "\n\n", s)


_UNCITED = re.compile(r"(?im)[ \t>]*[_*]*(?<![A-Za-z])No sources (?:are |were )?cited\b(?:\.[ \t]*This draft does not rest on a cited passage;[^.\n]*\.|[^.\n]*\.?)[_*]*")


# what brand_copy puts in place of the author when a member opens a piece: "The library material recommends ..."
_STAND_IN = re.compile(r"\b[Tt]he library material(?=\s+(?:recommend|suggest|advise|teach|taught|sa(?:ys|id)\b|explain|believe|argue|tells\b))|(?<=[Aa]ccording to )the library material\b")


def _face(s):
    """v7 item 9a: the wording a member reads in the app, in the file too. Every download, whoever saves it: a file is passed on."""
    from . import member_face, provider_scrub
    s = _STAND_IN.sub("Haynes", s)
    return member_face.scrub(provider_scrub.scrub(member_face.no_author(s)))   # the author first: provider_scrub takes the bare name and leaves "as taught."


def clean(md, user=None):
    """The whole document, ready to hand over."""
    if not isinstance(md, str) or not md: return md
    from . import attribution, claim_clean, member_face
    s = claim_clean.strip(_UNCITED.sub("", md))
    s = member_face.no_method_sources(s)
    s = source_names(s)
    s = attribution._REF_MARK.sub("", s)
    s = _DISCLOSED.sub("from your profile", s)
    s = _face(s)
    return re.sub(r"\n{3,}", "\n\n", s).strip() + "\n"


def title(t, user=None):
    t = re.sub(r"\s+(?:with|by|via|using|from)\s+Claude(?=\s*$|\s+and\b)", "", str(t or ""))   # in a name nothing else says which Claude is meant
    t = re.sub(r"\s+", " ", _face(source_names(_UNCITED.sub("", str(t or ""))))).strip(" -:,")
    return t or "Document"
