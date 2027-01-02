"""A document someone downloads, prints or reads in the app names no lesson, module, book or internal source, and carries no filter token.
Used by the .md, Word, PDF and print exports and the saved-piece view, for the owner as well as members (v6 P0-4).

The document's own content stays: real web links in a Sources list, the member's own words, and an ordinary phrase such as
"a 5-day challenge funnel"."""
import re

_ALWAYS = ("Breakthrough Advertising", "Mastering Webinars", "Mastering VSLs", "Mastering Vsls", "Challenge Funnel Mastery")
_SUFFIX = r"(?:\s*\(?\b(?:SOPs?|library|course|programme notes|signed)\b\)?)*"
_PRE = r"(?:[\s,;:–—-]*\b(?i:from|as\s+per|per|see|via|using|in|based\s+on|according\s+to|adapted\s+from|source:?|as\s+taught\s+in|follows?|following)\s+(?:the\s+|our\s+|your\s+)?)"
_BLOCK = re.compile(
    r"(?ims)^[ \t]*(?:\*\*|#{1,6}[ \t]*)(?:sources?|evidence|references?|training)\b[^\n]*"
    r"\((?:owner view|internal|library)\)[^\n]*.*?(?=^[ \t]*#{1,6}[ \t]+|\Z)")


def without_evidence(text, evidence=()):
    """Drop legacy internal footers and verbatim excerpts even across wrapped lines."""
    text = _BLOCK.sub("", text)
    if not evidence:
        return text
    quotes = [" ".join(str(e.get("quote") or "").split()).casefold() for e in evidence if isinstance(e, dict)]
    def copied(m):
        words = " ".join(m[1].split()).casefold()
        return "" if len(words) >= 36 and any(words in q for q in quotes) else m[0]
    text = re.sub(r'(?m)^[ \t]*(?:[-*]\s*)?["“]([^"”]{36,2000})["”](?:[ \t]*\[\w+\])?', copied, text)
    return re.sub(r'(?m)^[ \t]*(?:[-*][ \t]*)?["“]?([^"”\n]{36,})["”]?[ \t]*$', copied, text)


def dedupe_headings(text):
    # A stripped claim must not leave an empty bold field above another section.
    text = re.sub(r"(?m)^[ \t]*\*\*[^*\n]{1,80}:\*\*[ \t]*(?:\n[ \t]*)*(?=\Z|#{1,6} |(?:\*\*[^*\n]+:\*\*))", "", text)
    # The writer sometimes repeats a section title as its first line.
    lines, heading = [], ""
    for line in text.splitlines():
        label = line.strip(" \t#*:")
        if heading and label.casefold() == heading:
            continue
        if line.strip():
            heading = label.casefold() if re.match(r"^\s*(?:#+\s+|\*\*|[A-Z][\w -]{0,40}:?$)", line) else ""
        lines.append(line)
    return "\n".join(lines)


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
    s = re.sub(r"[ \t]+([.,;:!?)])(?!\w)", r"\1", s)
    s = re.sub(r"\(\s*\)", "", s)
    s = re.sub(r"(?m)^([ \t]*(?:[-*]|\d+[.)]))[ \t]*[.,;:]*[ \t]*$\n?", "", s)
    return re.sub(r"\n{3,}", "\n\n", s)


# Match a standalone footer, including older copies already rewritten by
# member_face. Do not trim an ordinary sentence about sources in a campaign.
_UNCITED = re.compile(
    r"^[ \t]*[_*]{0,2}No sources(?: (?:are |were )?(?:cited|used))?(?: for this answer)?"
    r"(?::[ \t]*treat this as best practice[^.\r\n]*)?\.?"
    r"(?:[ \t]+This draft (?:does not|doesn['’]t) rest on a (?:cited )?passage\b[^.\r\n]*\.?)?"
    r"[_*]{0,2}[ \t]*\r?$", re.I | re.M,
)


def _no_names(s, own=""):
    """v8 item 9a: no AI provider, no outside author and no source label in anything handed over, for the owner as well. A name the member
    asked to have in the piece (`own`, their request) is theirs and stays."""
    from . import provider_scrub, source_net
    s = _UNCITED.sub("", s)
    s = source_net.clean(s, own, course=False)
    return provider_scrub.scrub(s, {own} if own else ())


def versioned(d, body):
    import time
    version = int((d.get("meta") or {}).get("version") or 1)
    stamp = time.strftime("%Y-%m-%d %H:%M:%S UTC",time.gmtime(d["created"])) if d.get("created") else ""
    if (d.get("meta") or {}).get("ai") is False:
        from .mbang import template_footer
        body = template_footer(body)
    heading, sep, rest = body.partition("\n")
    version_line = f"v{version} · {stamp}"
    if heading.startswith("# "):
        return f"{heading}\n\n{version_line}\n\n{rest.lstrip()}"
    return f"{version_line}\n\n{body}"


def bonus_count(request):
    words = "one two three four five six seven eight nine ten".split()
    m = re.search(r"(?i)\b(\d{1,2}|" + "|".join(words) + r")\s+(?:[\w-]+\s+){0,3}bonuses\b", request or "")
    return (int(m[1]) if m[1].isdigit() else words.index(m[1].lower()) + 1) if m else 0


def _bonuses(text, count):
    if not count:
        return text
    heading = re.compile(r"(?im)^#{1,5}[ \t]+(?:\d+\.? )?(?:practical |proposed )?bonuses[ :]*\n(.*?)(?=^#|\Z)", re.S)
    match = heading.search(text)
    items = re.findall(r"(?m)^\s*(?:[-*•]|\d+[.)])\s+(.+)", match[1]) if match else []
    resources = ("Preparation checklist — what to gather before starting.",
                 "Milestone tracker — record progress and decide what to adjust.",
                 "Review worksheet — compare the starting point with the latest results.",
                 "Handover guide — document decisions, responsibilities and next steps.",
                 "Planning calendar — map the work to available time.",
                 "Priority worksheet — rank the tasks by effort and impact.",
                 "Decision log — keep the reasons for each change in one place.",
                 "Troubleshooting checklist — identify blockers before the next milestone.",
                 "Progress summary — capture what changed and what still needs work.",
                 "Maintenance checklist — decide what to keep doing after the programme.")
    for resource in resources:
        if len(items) >= count:
            break
        if resource not in items:
            items.append(resource)
    block = "## Bonuses\n\n" + "\n".join(f"{i}. {item}" for i, item in enumerate(items[:count], 1))
    return heading.sub(lambda _: block + "\n\n", text, count=1) if match else text.rstrip() + "\n\n" + block


def prune_empty_headings(text):
    # Preserve parents of populated subsections. Ignore heading-like code.
    stack, drop, fenced = [], set(), False
    lines = text.splitlines()
    for i, line in enumerate(lines):
        if line.lstrip().startswith(("~~~", chr(96) * 3)):
            fenced = not fenced
        heading = None if fenced else re.match(r"^ {0,3}(#{1,6})\s+", line)
        if heading:
            level = len(heading[1])
            while stack and stack[-1][0] >= level:
                drop.add(stack.pop()[1])
            stack.append((level, i))
        elif line.strip() and line.strip() != "---":
            stack.clear()
    drop.update(i for _, i in stack)
    return "\n".join(line for i, line in enumerate(lines) if i not in drop)


def offer_copy(text, request):
    """Finalise after slot generation. Do not invent refund or service terms."""
    from .claim_check import NO_GUARANTEE
    if not re.search(r"(?i)\b(?:extra plays|next steps)\b", request):
        text = re.sub(r"(?ims)^##[ \t]+(?:extra plays|next steps)[ \t]*(?:\n|\Z).*?(?=^#{1,2} |\Z)", "", text)
    text = re.sub(r"(?i)_\(add [^\n]*?\)_", "", text)
    text = re.sub(r"(?im)^[ \t]*before sending, add your actual guarantee terms[^\n]*", "", text)
    if re.search(r"[£$€]\s*\d", request) and not re.search(r"(?i)\b(?:rais\w*|increas\w*|chang\w*|reconsider)\b.{0,24}\bprice\b", request):
        text = re.sub(r"(?i)\b(?:you (?:need to|should|must) |first,? )?(?:raise|increase|double) (?:the |your )?price\b[^.!?\n]*[.!?]?", "", text)
        text = re.sub(r"(?im)(?:^|(?<=[.!?]) )[ \t]*[^.!?\n]*\bneeds? too many\b[^.!?\n]*\bto move the needle[.!]?", "", text)
        text = re.sub(r"(?i)\bthat['’]s the frame[.!]\s*flip it[.!]?", "", text)
    # Do not add access to a private community as an invented inclusion.
    if request and not re.search(r"(?i)\b(?:group|community|forum)\b", request):
        text = re.sub(r"(?im)^[^\n]*\bprivate (?:[\w-]+ ){0,4}(?:group|community|forum)\b[^\n]*$", "", text)
    for inclusion in (r"(?:member|client|online) portal", r"Slack channel", r"Discord server"):
        if not re.search(inclusion, request, re.I):
            text = re.sub(r"(?im)(?:^[ \t]*(?:[-*] |\d+\. )?|(?<=[.!?]) )[^.!?\n]*\b" + inclusion + r"s?\b[^.!?\n]*[.!?]?", "", text)
    text = _bonuses(text, bonus_count(request))
    risk = re.compile(r"(?im)^(#{1,5}[ \t]+[^\n]*?risk[ -]reversal[^\n]*)\n?(.*?)(?=^#|\Z)", re.S)
    guidance = "Agree on the scope and a first milestone before committing. Review progress together at that point and decide whether to continue."
    def section(m):
        body = m[2].strip()
        if NO_GUARANTEE.search(request):
            body = re.sub(r"(?im)^.*\b(?:money.back|guaranteed?|refund\w*)\b.*$", "", body)
        return m[1] + "\n\n" + (body.strip() if re.search(r"\w", body) else guidance) + "\n\n"
    if re.search(r"(?i)\brisk[ -]reversal\b", request) and not risk.search(text):
        text = text.rstrip() + "\n\n## Risk reversal\n"
    return prune_empty_headings(risk.sub(section, text)).strip()


def clean(md, user=None, own="", *, verbatim_spans=None):
    """The whole document, ready to hand over."""
    if not isinstance(md, str) or not md: return md
    from . import attribution, claim_clean, member_face, source_net
    if verbatim_spans:
        from .member_data_guard import guarded_image_lines
        return guarded_image_lines(lambda s: clean(s, user, own), md, verbatim_spans)
    from .guardrails import strip_result_promises
    from . import slide_copy
    from .clean_text import without_refs
    md = slide_copy.clean(without_refs(without_evidence(md)))
    if re.search(r"(?im)^#{1,4}[ \t]+[^\n]*risk[ -]reversal", md) or re.search(r"(?i)\b(?:build|create|strengthen|stronger|write|draft)\b.{0,70}\boffer\b", own or ""):
        md = offer_copy(md, own or "")
    md = member_face.strip_story_slots(md)
    md = re.sub(r"(?i)\bneedto\b", "need to", md)
    md = re.sub(r"(?im)^[ \t]*(?:make sure you frame (?:it|this) (?:exactly )?like that[^.!?\n]*[.!]?\s*)?(?:simple[.!]\s*)?volume before tweaks[.!]?[ \t]*$", "", md)
    md = re.sub(r"(?im)^[ \t]*make sure you frame (?:it|this) (?:exactly )?like that[^.!?\n]*[.!]?[ \t]*$", "", md)
    md = member_face.public_prose(_UNCITED.sub("", md), before_guards=True)
    md = re.sub(r"(?i)\[paste your ([\w -]+) here: this was written without it\]",
                lambda m: f"I don't have your {m[1]} on file. Paste it here to adapt the draft.", md)
    md = strip_result_promises(md, grounded=own or "")
    s = claim_clean.strip(member_face.scrub(source_net.clean(md, own, course=False)))
    s = member_face.no_method_sources(s)
    s = source_names(s)
    s = attribution._REF_MARK.sub("", s)
    s = _DISCLOSED.sub("from your profile", s)
    s = member_face.ready_copy(member_face.scrub(_no_names(s, own)))
    if user is not None: s = member_face.published_text(s)
    s = dedupe_headings(prune_empty_headings(s))
    return re.sub(r"\n{3,}", "\n\n", s).strip() + "\n"


def title(t, user=None, own=""):
    from . import member_face
    t = re.sub(r"\s+", " ", member_face.scrub(_no_names(source_names(str(t or "")), own))).strip(" -:,")
    return member_face.published_text(t) or "Document"
