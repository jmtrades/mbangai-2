"""Member-facing wording. Owner-workspace pages may name a provider, a lesson or a source. A member never sees those words.
Web references ([1], https links) stay. The word is removed or replaced; the sentence around it stays."""
import re

_URL = re.compile(r"https?://\S+|www\.\S+")
_NEEDS_THE = frozenset("follow use run write read see open share build make create update save send with from per in into of to by on for and or as is are was follows using following".split())


def _sop(m):
    """"your SOP" -> "your process", "an SOP" -> "a process", "onboarding SOP" -> "onboarding process", "Follow SOP 3" -> "Follow the process 3"."""
    word, gap, many = m[1] or "", m[2] or "", bool(m[3]); noun = "processes" if many else "process"
    if not word:
        start = not m.string[:m.start()].rstrip(" \t*#->").strip() or m.string[:m.start()].rstrip(" \t*#->")[-1:] in ".!?:\n"
        return ("The " if start else "the ") + noun
    if word.lower() == "an": return ("A" if word[0] == "A" else "a") + gap + noun
    if word.lower() in _NEEDS_THE: return word + gap + "the " + noun
    return word + gap + noun


# Order matters: longer names first. "cited" is dropped. A CRM the research found is "their CRM", not the product name.
# Product critiques can quote the member's own missing terms verbatim.
_PRODUCT = re.compile(r"\bprogramme(s?)\b(?!\s+(?:doesn['’]t|does not|lacks?)\b)", re.I)
_RULES = (
    (re.compile(r"(?i)\[(?:[ESX]\d+|method|framework[^\]\n]*|personali[sz]ed outreach framework)\]"), ""),
    (re.compile(r"(?i)\(the (?:course['’]s|approach) figure,? in US dollars\)|\bthe approach figure\b"), "an illustrative example"),
    (re.compile(r"(?im)\b(?:internal note(?: \(not in the message\))?:|retention measured at peak sustained|permission-based transition used verbatim|kept all other exact phrasing)[^\n]*"), ""),
    (re.compile(r"(?i),?\s*\b(?:per rules|as instructed by rules)\b"), ""),
    (re.compile(r"(?i)\[(?:cut:|rewrite\b|claim removed)[^\]\n]*\]"), ""),
    (re.compile(r"(?i)\[(?:SCORE|PROPOSED SLOTS|LEAD|TARGET|SOURCE|[EX]\d+)\]"), ""),
    (re.compile(r"(?i)\b(?:per the SOP|the SOP rule)\b"), "the guidelines"),
    (re.compile(r"(?i)(?:\b(?:re)?build it step by step on the programme|follow the structure, order and frameworks|cite every line you take from them|(?:MODE: .*?)?COURSE EVIDENCE)[^.\n]*\.?"), ""),
    (re.compile(r"(?i)\(add (?:a )?booking link\)"), ""),
    (re.compile(r"\bGoHighLevel\b", re.I), "their CRM"),
    (re.compile(r"\bHighLevel\b", re.I), "their CRM"),
    (re.compile(r"\bGHL\b"), "their CRM"),
    # A name with its joining word goes whole, so nothing is left hanging ("as taught by Haynes, start small") (v6 P2-4)
    (re.compile(r"\s*,?\s*\b(?:as\s+)?(?:taught|said|explained|shown|recommended|advised|used|written|made|covered|described)\s+by\s+(?:Jeremy\s+)?Haynes\b", re.I), ""),
    (re.compile(r"\b(?:according\s+to|as\s+per|per)\s+(?:Jeremy\s+)?Haynes\s*,?\s*(\w)", re.I), lambda m: m[1].upper()),
    (re.compile(r"\b(?:Jeremy\s+)?Haynes\s+(?:says|recommends|teaches|suggests|advises)\s+(?:that\s+|to\s+)?(\w)", re.I), lambda m: m[1].upper()),
    (re.compile(r"\b(?:the\s+)?(?:Jeremy\s+)?Haynes['\u2019]s?\s+", re.I), "the "),
    (re.compile(r"\b(?:the\s+|a\s+)?(?:Jeremy\s+)?Haynes\s+(?=(?:method|approach|framework|process|system|way|playbook|style)\b)", re.I), "the "),
    (re.compile(r"\s+(?:with|from|by|like|via|and)\s+(?:Jeremy\s+)?Haynes\b", re.I), ""),
    (re.compile(r"(^|[.!?\n]\s*)?\b(?:Jeremy\s+)?Haynes(?=\s+(?:is|was|has|had|does|did|will|can|would|tested|found|built|uses?|used|makes?|made|runs?|ran|likes?|wants?|thinks?|believes?|calls?|starts?|started|helped|helps|works?|worked|sells?|sold|charges?|charged|gets?|got|keeps?|kept)\b)", re.I), lambda m: "the team" if m[1] is None else m[1] + "The team"),
    (re.compile(r"\b(?:Jeremy\s+)?Haynes\b", re.I), ""),
    # Model names stay here. provider_scrub already removes them, and it keeps a name that is the subject of a sourced news answer
    # ("OpenAI announced a partnership with AWS"). A second pass here deleted that name.
    (re.compile(r"\bsops?\s+band\b", re.I), "Benchmark band"),
    # "your SOP" is their own document, so it becomes "your process"; "the SOP" never reads "the the method" (v6 P1-14)
    (re.compile(r"(?:\b(\w[\w'\u2019-]*)([ \t]+))?(?:[Tt]he[ \t]+)?(?<![\w/-])SOP(s?)\b(?!\s*=)"), lambda m: _sop(m)),
    # A course citation ("lesson 4", "module 2", "course lesson"), not the ordinary words in "the lesson I learned".
    (re.compile(r"\s*\([^()\n]{1,60}\s+(?:lesson|module)(?:\s+#?\d+)?\)", re.I), ""),
    (re.compile(r"\b(?:course\s+)?(?:modules?|lessons?)\s+#?\d+\b", re.I), "the material"),
    (re.compile(r"\b(?:course|programme)\s+(?:modules?|lessons?)\b", re.I), "the material"),
    (re.compile(r"\s*\((?:as\s+)?cited[^)\n]{0,60}\)|\s*,?\s*\bas\s+cited\s+(?:above|below|in\s+[^.,;\n]{1,60})", re.I), ""),
    (re.compile(r"\b(?:the\s+)?cited\s+(sources?|figures?|numbers?|stud(?:y|ies)|research|pages?|material)\b", re.I), r"the \1"),
    (re.compile(r"\b(is|are|was|were|been)\s+cited\b", re.I), r"\1 used"),
    (re.compile(r"\bcitations\b", re.I), "sources"), (re.compile(r"\bcitation\b", re.I), "source"),
    (re.compile(r"\bcited\b", re.I), ""),
    (re.compile(r"\bthe course['’]s own\b", re.I), "the"),   # A5: "the course's own figures" became "the approach own figures"
    (re.compile(r"\b(?:programme library|programme['’]s method|the course['’]s)\b", re.I), "the approach"),
    (_PRODUCT, r"offer\1"),
    (re.compile(r"(?i)\b(?:perfect )?cold video pitch(?: process)?\b"), "personal video introduction"),
)

def for_member(user=None):
    """True for every normal member, including the owner of a buyer workspace (their /api/me role is owner).
    Only platform staff on the platform workspace skip the filter."""
    try:
        from . import tenancy
        if tenancy.is_client(): return True
        t = tenancy.current()
    except Exception:
        return True
    platform = t is None or (isinstance(t, dict) and t.get("kind") == "owner")
    if platform and isinstance(user, dict) and user.get("role") in ("owner", "coach"): return False
    return True

_CHAT_VENDOR = re.compile(
    r"\b(?:higgsfield|kling|claude|(?:chat\s?)?gpt|grok|anthropic|openai|xai|ffmpeg)(?:[- ]?\d+(?:\.\d+)*)?\b", re.I)


def subjects(text):
    return {m[0].casefold() for m in _CHAT_VENDOR.finditer(text or "")}


def assistant_text(text, *, public_subjects=(), identity=False):
    """Tighter rules for generated replies, including grounded rewrites."""
    if not isinstance(text, str): return text
    # Keep the exact, fixed first-person disclosure on the legacy wire (also
    # returned by hello). Member chat renders its neutral version before display
    # and copying. Nothing following the disclosure gets this exception.
    from .voice_style import PROGRAMME_DISCLOSURE
    prefix = PROGRAMME_DISCLOSURE.split(". ", 1)[0] + "."
    if identity and text.startswith(prefix):
        return prefix + assistant_text(text[len(prefix):], public_subjects=public_subjects)
    text = scrub(text)
    if not public_subjects: return _CHAT_VENDOR.sub("the assistant", text)
    # Inside sourced news only, keep a company the user asked about. Never
    # change its verified address or allow the product to attribute itself.
    from . import whitelabel
    def replace(m):
        return m[0] if m[0].casefold() in public_subjects else "the assistant"
    return _CHAT_VENDOR.sub(replace, whitelabel.text(text))


_CLOCK = r"\d{1,2}:\d{2}(?::\d{2})?"
_TIMESTAMP = re.compile(rf"\[\s*{_CLOCK}(?:\s*[-–—]\s*{_CLOCK})?\s*\]")
_EXCERPT = re.compile(r'(?m)^[ \t]*(?:[-*][ \t]*["“]?[ \t]*(?:\.{3}|…)|(?:[-*][ \t]*)?["“]?(?:(?:\.{3}|…)[ \t]*)?\d+[.)][ \t]*\[\d+:\d\d)[^\n]*')


_DRAFT_LABELS = (
    (re.compile(r"\bfrom the built-in (?:template|example), not AI(?: *\([^)\n]*\))?", re.I),
     "as a standard draft (no credits used)"),
    (re.compile(r"\bThis is the built-in (?:template|example), not an AI draft\b", re.I),
     "Standard draft (no credits used)"),
)


def _example(m):
    word = m[0]
    if m[1]:
        return "An example" if word[0].isupper() else "an example"
    return ("Example" if word[0].isupper() else "example") + ("s" if word.lower().endswith("s") else "")


_LINK = re.compile(r"\[[^\]\n]*\]\((?!your (?:website|site)\)|website\))[^)\n]+\)|https?://[^\s)]+|(?<!\w)/(?:s|api)/(?!mbang/)[^\s)]+", re.I)


def _preserve_links(fn):
    from functools import wraps
    @wraps(fn)
    def protect(value, *args, **kwargs):
        if not isinstance(value, str) or not (_LINK.search(value) or kwargs.get("public_subjects")):
            return fn(value, *args, **kwargs)
        links = []
        prefix = "\ue010"
        while prefix in value:
            prefix += "\ue010"
        def hide(m):
            # Embedded private routes are still removed by the display pass.
            if fn.__name__ == "presentation" and m[0] != value and re.match(r"/(?:api/(?!assistant/)|s/[\w-]+/(?:app|admin|edit|api)\b)", m[0]):
                return m[0]
            links.append(m[0])
            return f"{prefix}{len(links)}\ue011"
        if fn.__name__ == "presentation":
            # Legacy API document targets intentionally resolve to the UI.
            value = re.sub(r"(?<=\]\()/api/mbang/deliverables/(\d+)(?=\))", r"#/deliverables?id=\1", value)
        value = _LINK.sub(hide, value)
        subjects = kwargs.get("public_subjects")
        if subjects:
            value = _CHAT_VENDOR.sub(lambda m: hide(m) if m[0].casefold() in subjects else m[0], value)
        result = fn(value, *args, **kwargs)
        for i, link in enumerate(links, 1):
            result = result.replace(f"{prefix}{i}\ue011", link)
        return result
    return protect


@_preserve_links
def public_prose(text, *, before_guards=False):
    # Remove the entire extract before stripping the evidence of its origin.
    from .guardrails import free_work_terms, progress_phrase
    from .signoff import clean_slots
    from . import provider_scrub
    from . import source_net
    # A provider-only bibliography entry cannot be recognised after its name is replaced.
    from . import export_clean, slide_copy
    text = _SCHEMA.sub("", slide_copy.PROMPT_NOTE.sub("", export_clean.without_evidence(text)))
    s = _TIMESTAMP.sub("", _EXCERPT.sub("", free_work_terms(source_net.without_source_rows(text))))
    # Legacy prose can embed a report label or client key outside an Ops card.
    # Only process display text here. Link targets and typed client_id fields stay intact.
    s = re.sub(r"(?i)\bcl_[a-z0-9_-]+\b", "Client", s)
    s = re.sub(r"(?i)\b[a-z\d]{10}:\d+[-–—]\d+(?:, \d+[-–—]\d+)?\b", "", s)
    if re.search(r"(?i)\b(?:(?:numerator|denominator) (?:has|is)|(?:today|day|week_to_date|month_to_date|rolling_90d)\.)", s):
        from .reporting import member_words
        s = member_words(s)
    s = re.sub(r"(?i)\buse (?=(?:at \d{1,2}:\d\d(?::\d\d)?|lines? \d+[-–—]\d+) to\b)", "use this approach ", s)
    def citation(m):
        # A scheduled 24-hour clock time belongs to the user, not a transcript.
        if re.match(r"(?i)at \d{1,2}:\d\d(?!:)", m[0]) and re.search(
                r"(?i)\b(?:(?:\w+)?days?|tonight|tomorrow|today|daily|weekly|starts?|meet|call|scheduled|remind me|see you)\s+$",
                m.string[:m.start()]):
            return m[0]
        return ""
    s = re.sub(r"(?i)(?:\bat\s+\d{1,2}:\d\d:\d\d\b|\bat\s+\d{1,2}:\d\d\b(?!:|\s*[ap]\.?m)|\(\s*" + _CLOCK + r"\s*[-–—]\s*" + _CLOCK + r"\s*\)|\blines?\s+\d+\s*[-–—]\s*\d+\b)[ \t]*(?:[—–-][ \t]*)?", citation, s)
    if "no sources" in s.lower():
        from .export_clean import _UNCITED
        s = _UNCITED.sub("", s)
    s = re.sub(r"(?i)\b(?:AI writer is paused|no sources cited)\b[.!]?[ \t]*(?:[—–-][ \t]*)?", "", s)
    s = re.sub(r"(?i)\b(use|using|follow|apply|alongside|with) (?:Jeremy )?Haynes\b(?!['’])(?: method)?", r"\1 the recommended approach", s)
    s = re.sub(r"(?i)\bas covered in (?:module|lesson)\b[^,\n]*,\s*(\w)", lambda m: m[1].upper(), s)
    # Defer single-word substitutions until citation and provider clauses
    # have been removed as units. Preserve references to a member's own product.
    if not before_guards:
        s = _LESSON_TITLE.sub("training", s)
        s = re.sub(r"(?i)\b(?:module|lesson)\s+#?\d+\b(?:\s+(?:module|lesson)\s+#?\d+)*(?!\s+of (?:your|their|my|our)\b)", "the material", s)
    # The connector status must identify the service whose sign-in is pending or whose sample contact was skipped.
    s = re.sub(r"(?i)\b(?:go\s*high\s*level|highlevel|ghl)\b(?! (?:sign-in|example contact)\b)", "CRM", s)
    # Remove keys before the vendor substitution obscures their identifying prefix.
    s = re.sub(r"(?i)\bxai-[a-z0-9_-]{8,}", "[REDACTED]", s)
    s = re.sub(r"(?i)\b(?:the )?Cuban Link(?: method)?\b", "the warm-introduction approach", s)
    public_names = subjects(provider_scrub.SOURCED.get())
    def vendor(m):
        if m[0].casefold() in public_names: return m[0]
        return "the media studio" if m[0].lower() in ("higgsfield", "kling", "ffmpeg") else "the assistant"
    if not before_guards:
        s = _CHAT_VENDOR.sub(vendor, s)
    s = re.sub(r"(?i)\b(the material|the)(?: +\1\b)+", r"\1", s)
    s = re.sub(r"(?i)\b(?:built-in )?template copy\b", "starter copy", s)
    if not before_guards and ("[proof:" in s.casefold() or "_" in s):
        from .slide_copy import clean
        s = clean(s)
    s = re.sub(r"(?i)\bCRM(?:\s*(?:\(\s*CRM\s*\)|/\s*CRM\b))+", "CRM", s)
    if "[" in s or "_(add " in s or "{{" in s or "<" in s or " X" in s or s.startswith("X "):
        s = progress_phrase(clean_slots(s, editable=True))
        s = re.sub(r"(?i)\[proof placeholder\](?!\()", "", s)
    for pattern, replacement in _DRAFT_LABELS:
        s = pattern.sub(replacement, s)
    s = re.sub(r"(?i)\b(the assistant|the AI) AI\b", r"\1", s)
    s = re.sub(r"(?i)(?<![a-z0-9])built[- ]in (?:templates?|versions?)\s*(?:\(no AI(?: used)?, no credits\)|[·,-]\s*no credits used)", "Draft · no credits used", s)
    s = re.sub(r"(?i)\bbuilt[- ]in (?:templates?|versions?)\b", "standard draft", s)
    s = re.sub(r"(?i)\buse verified details[.!]?", "", s)
    s = re.sub(r"(?im)^[ \t]*(?:library support|based on):[^\n]*(?:\blines? \d+|\d+:\d\d|lesson|module)[^\n]*", "", s)
    s = re.sub(r"(?i)\bsuch as:\s*(?=why this first\?)", "with a clear next step. ", s)
    s = re.sub(r"(?im)^([ \t]*(?:[-*] )?[^*\n]{1,55}:)\*\*(?=\s)", r"\1", s)
    s = re.sub(r"(?i)\b(?:get|gain|achieve)\s+\[a result you can prove\](?:\s+and\s+\[a result you can prove\])*(?:\s+(?:within|in) (?:just )?\d+ \w+)?", "Find a practical next step towards your goal", s)
    s = re.sub(r"(?i)\[a result you can prove\]", "progress you can track", s)
    s = re.sub(r"(?im)^[^\n]*(?:\bpayments? of\s*[.!]?$|[£$€]\s*x+(?:/mo(?:nth)?)?\b)[^\n]*", "", s)
    s = re.sub(r"(?im)^([ \t]*\d+[.)]\s+)(?:step\s+)?\d+[.):]\s+(?=[A-Za-z])", r"\1", s)
    return re.sub(r"(?i)\[Open the preview\]\((?:your website|your site|website)\)", "", s)


def strip_story_slots(s):
    return re.sub(r"(?i)\[your (?:story here|client['’]s real story)\b[^\]\n]*\](?!\()", "", s)


def ready_copy(s):
    """Drop empty insertion slots in finished prose, preserving link text and URLs."""
    from .signoff import clean_slots
    s = clean_slots(s) if "[" in s or "_(add" in s or "{{" in s else s
    s = re.sub(r"(?i)\b(?:target )?(?:cpl|real (?:figure|result|deadline)|price) goes here\.?", "", s)
    s = re.sub(r"(?i)_?\(add (?:your |the |a )?real [^)\n]{1,90}\)_?", "", s)
    s = re.sub(r"(?im)^(?:hi|hey|hello)\s+\[(?:first )?name\](?!\()\s*[,!.]?\s*", "", s)
    s = re.sub(r"(?i)\[your offer\](?!\()", "your offer", s)
    s = re.sub(r"(?im)^.*\[(?:insert\b|placeholder:)[^]\n]*\](?!\().*$", "", s)
    s = re.sub(r"(?i)\[(?:first name|name|your name|your name / company|proof placeholder)\](?!\()", "", s)
    return public_prose(s)


# Preserve ordinary English ("in due course", "course of action") and
# technical paths while neutralising references to the training product.
_COURSE_REF = re.compile(
    r"(?<!/)(?<!\bdue )(?<!\bof )(?<!\bon )(?<!\boff )(?<!\bgolf )(?<!\bmain )(?<!\bcrash )"
    r"\bcourse\b(?!/|\s+(?:of|correction)\b)", re.I)


def _training_term(match):
    # Evidence checks and editable critiques must retain the member's own
    # product terms. Neutralise these too when rendering a public or downloaded copy.
    before = match.string[max(0, match.start() - 100):match.start()]
    if re.search(r"(?i)(?:\bcredits?\s+(?:for|from)\s+(?:the|this|a)|[£€$]\d[\d,.]*"
                 r"|\b(?:our|my|your|their|client['’]s)(?:\s+[\w-]+){0,3})\s+$", before):
        return match[0]
    return "training"


def published_text(text):
    """Apply final display terminology without renaming link destinations."""
    return _PUBLISHED_TERM.sub(lambda m: m[0] if m["url"] else "training", text)


_PUBLISHED_TERM = re.compile(rf"(?P<url>{_URL.pattern})|(?:{_COURSE_REF.pattern})", re.I)


_LESSON_TITLE = re.compile(r"(?im)\b(?:course\s+)?(?:lesson|module)(?:\s+#?\d+)?\s*[:–—]\s*[^|\n.!?]{1,120}")


@_preserve_links
def _legacy_labels(s):
    s = public_prose(s)
    # Saved subtitles can be inside italic Markdown, where the closing
    # underscore counts as a word character to a regex.
    s = re.sub(r"(?im)^_?[^_\n]{0,110}· built by MBang AI(?: on the (?:offer|programme)['’]s method)?[._ ]*$", "", s)
    s = re.sub(r"(?i)house rule \(ours, not from his sops?\)", "Built-in quality check", s)
    s = re.sub(r"(?i)\btemplate (?:draft|copy)\b", "first draft", s)
    s = re.sub(r"(?i)\b(?:(a)[ \t]+template|templates?)\b", _example, s)
    s = re.sub(r"(?i)\s*on the (?:offer|programme)['’]s method(?![a-z0-9])", "", s)
    return re.sub(r"(?i)\b(?:go\s*high\s*level|highlevel|ghl)\b", "CRM", s)


def scrub(text, *, own_product=False):
    """Remove the member-facing banned words. URLs and [n] source markers are left as they are."""
    if not isinstance(text, str) or not text: return text
    from .slide_copy import PROMPT_NOTE
    from .export_clean import without_evidence
    text = PROMPT_NOTE.sub("", without_evidence(text))
    kept = []
    def _k(m):
        kept.append(m.group(0)); return f"\x00u{len(kept) - 1}\x00"
    s = _LESSON_TITLE.sub("training", _legacy_labels(no_source_line(_URL.sub(_k, _SCHEMA.sub("", text)))))   # v6 P1-13: every path that scrubs also drops "_From your programme: <lesson>, 03:10_"
    from . import source_net
    s = source_net.no_credit(s, course=False)   # "As Jeremy Haynes says, call fast" -> "Call fast": the whole credit, before a name is taken out of it
    if not own_product and _PRODUCT.search(s):
        # Resolve source attribution while the original nouns are still intact.
        from . import brand_copy
        s = brand_copy.repair(s)
    if "[" in s:
        from . import claim_clean
        # A standalone marker can separate two intact clauses. Inside a
        # sentence, also remove any words that only introduced the claim.
        s = re.sub(r"(?im)(^|[.!?,;])[ \t]*\[(?:cut:|rewrite\b|claim removed)[^\]\n]*\](?=[ \t]*;)", r"\1", s)
        s = claim_clean.strip(s)
    for rx, rep in _RULES:
        if own_product and rx is _PRODUCT: continue
        s = rx.sub(rep, s)
    if not own_product: s = _COURSE_REF.sub(_training_term, s)
    s = re.sub(r"(?<=[.!?])(?=(?:Follow[- ]up|Email|Message|Step|Day)\s+\d+\b)", " ", s)
    s = re.sub(r"(?<!\S)([A-Z][a-z]+\.)(?:[ \t]+\1)+(?=\s|$)", r"\1", s)
    s = re.sub(r"(?<=\S)[ \t]{2,}", " ", s)   # an indent at the start of a line (a nested list, a template) stays
    s = re.sub(r"([.!?])(?:[ \t]*;)+[ \t]*", r"\1 ", s)
    s = re.sub(r"(?:,[ \t]*;|;[ \t]*[,;])(?:[ \t]*[,;])*", ";", s)
    s = re.sub(r"(?m)^[ \t]*;[ \t]*", "", s)
    s = re.sub(r" +([.,;:!?])(?!\w)", r"\1", s)
    s = re.sub(r"\(\s*\)", "", s)
    if s != text: s = re.sub(r"(?m)(^[ \t>*#-]*|(?<=[.!?] ))[,;:][ \t]*(\w)", lambda m: m[1] + m[2].upper(), s)   # "By Haynes, start small" never opens on its comma
    return re.sub(r"\x00u(\d+)\x00", lambda m: kept[int(m.group(1))], s) if kept else s

def scrub_if_member(text, user=None):
    return scrub(text) if for_member(user) else text

# Display policy also applies in the main workspace. Keep staff records, tool identifiers,
# user input and legal disclosures intact. Only use this on presentation fields.
_SCHEMA = re.compile(
    r'(?im)^[ \t>*_#-]*(?:approved terms|proposal)?[ \t]*(?:\(?price_status\s*:|'
    r'outcomes\.[\w.]+\s*:|(?:one[ _]cta|no[ _]inflated[ _]stack|transparent[ _]price)\s*:\s*(?:fix|ok)\b)[^\n]*|'
    r'\(?\bprice_status\s*:\s*[\w-]+\)?|\boutcomes\.[\w.]+\s*:|\bone[ _]cta\s*:\s*(?:fix|ok)\b|'
    r'\{(?=[^{}]*"(?:price_status|display|approved|proposed|outcomes|offer_stack|one_cta|price)"\s*:)\s*"[^"\n]+"\s*:(?:[^{}]|\{[^{}]*\})*\}')


_INTERNAL = re.compile(
    r"(?im)^[ \t>*_#-]*(?:S\d+(?:[–-]S?\d+)?\s*·|Lessons:|No sources cited|Archetype:\s*unknown|"
    r"price_status\s*:|hook:\s*(?:ok|fix)\s*/|Activation: commit |(?:\{.*?\"(?:price_status|price)\"\s*:))[^\n]*|"
    r"\[(?:worked out from your facts|illustrative figure[^\]\n]*|your method in 3 lines|"
    r"to set|slot:[^\]\n]*|your (?:story here|client['’]s real story)[^\]\n]*|proof:[^\]\n]*)\]|\{\{?(?:first[_ ]name|name|date|booking_link)\}?\}|"
    r"\(?\bmastering_vsls:[\d/]+\)?|/api/mbang/deliverables/\d+|(?<!\w)ad-\d{12,}\b")
# "Day 1: [first name], saw your post." reads better without the name; "Hi [First Name]," keeps it for the member to fill (v6 P1-14)
_GREET_HOLE = re.compile(r"(?im)((?:^|:)[ \t>*_#-]*)\[(?:first name|top objection)\],?\s+(\w)")
_DISPLAY = (*_DRAFT_LABELS,
    (re.compile(r"(?is)\s*(?:Earlier in this chat the owner said|Apply this ONLY to the|Apply this to the ad the member was just shown|\(Write this for my high-ticket business, exactly as asked).*"), ""),
    (re.compile(r"(?i)\b(?:the\s+|your\s+)?(?:programme['’]s method|programme['’]s frameworks)\b"), "the approach"),
    (re.compile(r"(?i)\b(?:programme library|course materials)\b"), "notes"), (re.compile(r"\bLessons\b"), "Takeaways"), (re.compile(r"(?i)\blessons\b"), "takeaways"),
    (re.compile(r"(?i)(?<!/api/growth/followup/)\bfu_[a-z0-9_-]+\b|\s*\(platform\)|\{(?:who_short|offer_short|book_url)\}"), ""),
    (re.compile(r"(?i)\blocation id\b"), "workspace"),
    (re.compile(r"(?<![\w(])/api/[^\s)]+|(?<![\w(])/s/[\w-]+/(?:app|admin|edit|api)\b[^\s)]*"), ""),   # the public page link /s/<name> stays
    (re.compile(r"\b(?:built by MBang AI on the programme['’]s method|built on the programme['’]s method|course playbook|programme['’]s frameworks|Answers cite them\.|cite)\b",re.I),""),
    (re.compile(r"\b(?:your )?(?:GoHighLevel|HighLevel|GHL)\b",re.I),"CRM"),
    (re.compile(r"\b(?:Whop|Commas)\b"),"the payment service"),
    (re.compile(r"\b(?:ElevenLabs|ffmpeg|Kling|Higgsfield)\b",re.I),"the media studio"),
    (re.compile(r"(?<![A-Za-z0-9])Built-in (?:version|template|example)\s*(?:\(no AI(?: used)?, no credits\)|[·,-]\s*no credits used)",re.I),"Draft · no credits used"),
    (re.compile(r"\s*\b(?:built )?from a (?:fixed|ready-made) (?:template|example)\s*[,(]?\s*no AI writing\)?",re.I),""),
    (re.compile(r"\s*\(no AI writing\)|,?\s*\bno AI writing\b",re.I),""),
    (re.compile(r"\b(?:the )?Cuban Link(?: Method)?(?: SOP)?(?:\s*\((?:the method|Kajabi Resources)\))?",re.I),"the warm-introduction approach"),
    (re.compile(r"\bthe people you serve\b",re.I),"your customers"),
    (re.compile(r"(?im)^[ \t]*(?:our team|your business)[ \t]*$"),""),
    (re.compile(r"\bYour business\b(?=\s*[-·|])"),""),
    (re.compile(r"(?i)\b(?:lessons|training used):[^\n]*"),""),
    (re.compile(r"\bS\d+(?:[–-]S?\d+)?\s*·\s*[^|\n]+?(?:\s*·\s*(?:lines?\s+[\d–-]+|reference\s+\d+)|(?=\n|$))",re.I),""),
    (re.compile(r"\bActivation:\s*commit\s+\S+,\s*this deploy[^\n]+",re.I),""),
    (re.compile(r"\b(?:a|the) (?:programme|course)['’]s (?:method|frameworks?)\b",re.I),"the approach"),
)

_SOURCES_SEC = re.compile(r"(?ims)^(#{1,6}[ \t]*Sources[ \t]*\n)(.*?)(?=^#{1,6}[ \t]|^---[ \t]*$|\Z)")
def no_method_sources(s):
    """A document's "## Sources" block names the training it drew on. A member keeps only real web links from it; with none left the
    heading goes too."""
    if not isinstance(s, str) or "ources" not in s: return s
    def rep(m):
        kept = [ln for ln in m[2].splitlines() if _URL.search(ln)]
        return (m[1] + "\n" + "\n".join(kept) + "\n\n") if kept else ""
    return _SOURCES_SEC.sub(rep, s)

_SOURCE_LINE = re.compile(r"[ \t]*(?:_(?:(?:From|Related)[^_\n]*(?:programme|program|lessons?|playbook)[^_\n]*|From the model:[^_\n]*|General best practice\.?)_[ \t]*)+", re.I)
def _source_gap(m):
    """What a removed source line leaves: one space between two words, nothing at either end of a line or before punctuation.
    "Draft ready _From your programme: Module 3, 03:10_ done" used to become "Draft readydone"."""
    before, after = m.string[:m.start()][-1:], m.string[m.end():][:1]
    if before in ("", "\n", "(", "[") or after in ("", "\n") or after in ".,;:!?)]": return ""
    if before in ".!?…" and not after.isspace(): return " \x02"   # "always._From ..._For this week": two sentences, one space between them
    return " " if m[0][-1] in " \t" or (m[0][0] in " \t" and after.isalnum()) else ""
def no_source_line(s):
    """v6 P1-13: "_From your programme: Programme, Challenge Funnel, 12:04_" is never shown, to a member or to the owner."""
    if not isinstance(s, str) or not re.search(r"_(?:From|Related|General best practice)", s, re.I): return s
    s = re.sub(r"\x02(\W*)(\w)", lambda m: m[1] + m[2].upper(), _SOURCE_LINE.sub(_source_gap, s))
    return re.sub(r"\n{3,}", "\n\n", s).rstrip()

_HOLE = re.compile(r"(?m)(^[ \t>*_#-]*|[:;])[ \t]*,[ \t]*(\w)")
def close_holes(s):
    """A fill-in taken out of "Day 4: [first name], one more thing" leaves "Day 4:, one more thing". The orphaned comma goes and the
    next word starts the line."""
    return _HOLE.sub(lambda m: (m[1] + " " if m[1].strip() else m[1]) + m[2].upper(), s)

@_preserve_links
def presentation(value, *, public_subjects=(), revision_history=False, reply=False):
    """reply=True: `value` is a chat answer, so "according to the course" is our credit and not the member's own copy."""
    if not value or not isinstance(value,str): return value
    # This fixed progress label is about a member upload, not a source
    # attribution ("from the video" in generated prose is still filtered).
    if value=="Pulling the audio from the video": return value
    from . import attribution, claim_clean, clean_text
    from .guardrails import outcome_copy
    from .export_clean import without_evidence
    value = outcome_copy(strip_story_slots(without_evidence(value)))
    if not revision_history:
        from .signoff import clean_slots
        value = clean_slots(value, editable=True)
    value = _legacy_labels(clean_text.finish(value))   # v5 P0-7/P0-8: markers, fixed footers and holes first, as whole sentences, before any word is swapped
    from . import source_net
    value = source_net.clean(no_source_line(value), course=reply, public_subjects=public_subjects)
    value = claim_clean.strip(value)   # v6 P0-4: nor a raw "[claim removed: ...]" token or the hole it would leave
    value = re.sub(r"(?ms)^## Positioning check \(structured\).*?(?=^## Sources\b|^---$|\Z)", "",value)
    value = no_method_sources(no_source_line(value))
    value = re.sub(r"(?im)^_[^\n]*built by MBang AI on the programme['’]s method[._ \t]*$", "", value)
    if revision_history:
        # Prior queue versions are an audit record, never the editable preview.
        # Preserve personalised fields there, while still removing private prose.
        def history_token(match):
            token = match[0]
            return token if re.fullmatch(r"\{\{?(?:first[_ ]name|name|date|booking_link)\}?\}", token, re.I) else ""
        s = _INTERNAL.sub(history_token, value)
    else:
        value = _GREET_HOLE.sub(lambda m: m[1] + m[2].upper(), value)
        s = _INTERNAL.sub("", _SCHEMA.sub("", value))
    if s != value: s = close_holes(s)
    from .voice_style import MEMBER_IDENTITY, PROGRAMME_DISCLOSURE
    s = s.replace(PROGRAMME_DISCLOSURE.split(". ", 1)[0] + ".", MEMBER_IDENTITY.split(". ", 1)[0] + ".")   # B9: saved chats and the greeting hold the old line; it is shown whole, never as "built on the guidance"
    for pattern,replacement in _DISPLAY:
        if "course materials" in pattern.pattern:
            s = pattern.sub(lambda m, replacement=replacement: m[0] if re.search(r"\b(?:our|my|your|their|client['’]s)\s+$", m.string[:m.start()], re.I) else replacement, s)
        else:
            s = pattern.sub(replacement,s)
    s = clean_text.our_team(s)
    return assistant_text(attribution.no_lessons_text(s), public_subjects=public_subjects)


_DISPLAY_FIELDS = frozenset("earlier_sequence why purpose guidance rules timing sop_timing recommended_timing reading setter_script pre_call_brief followups rewrite issues criteria issue after before top_fixes diagnosis bottleneck launch_plan hook headline primary_text run_of_show notes script video_script line filename draft drafts reason recommendations feedback text message status_text label title summary hint fallback_label subtitle error detail note reason description markdown body preview feedback member_text member_message display_name title_text answer reply what needs instructions content tooltip explanation subject gist caption request instruction stage feature source confirmation delivery fix live_note".split())

def displayed(value,key="", *, historical=False):
    """Redact generated prose only. Never translate the keys used for connectors and callbacks."""
    if not key and isinstance(value, str):
        from .signoff import clean_slots
        if _LINK.fullmatch(value):
            return value
        return clean_slots(presentation(value), editable=bool(re.search(r"(?im)^\**subject\s*:", value)))
    if isinstance(value, list):
        return [displayed(x,key,historical=historical) for x in value if not (isinstance(x,dict) and x.get("kind")=="sources")]
    if isinstance(value,dict):
        if value.get("role")=="user" and "text" in value: return value
        if isinstance(value.get("video_script"),dict) and value["video_script"].get("beats"):
            from .creative_brief import checked_script
            value = {**value, "video_script": checked_script(value["video_script"])}
        out = {k:displayed(v,k,historical=historical) for k,v in value.items() if k not in ("target_internal","method_cites","related_lessons","sources_note")}
        # Leads integrations consume the original fallback status. The UI uses
        # member_message, while draft bodies and reasons still get cleaned.
        if value.get("template") is True and "drafts" in value and "member_message" in value:
            from .api_member_areas import TEMPLATE_NOTE
            if str(value.get("message", "")).startswith(TEMPLATE_NOTE):
                out["message"] = TEMPLATE_NOTE + presentation(value["message"][len(TEMPLATE_NOTE):])
        if key == "versions" and {"instruction", "at", "by", "body"} <= value.keys():
            out["body"] = presentation(value["body"], revision_history=True)
        if isinstance(value.get("estimate"),dict) and isinstance(value.get("plan"),dict) and "shots" in value["plan"] and "jobs" in value:
            # Keep the complete quote, never the renderer or local binary inventory.
            out["estimate"].pop("provider", None)
            out.pop("capabilities", None)
        # Verified public web evidence must round-trip through the API with its
        # actual links intact. The UI uses assistantProse for captions and copy.
        meta = value.get("meta") or {}
        if value.get("role") == "assistant" and isinstance(meta, dict) and isinstance(value.get("text"),str):
            labels = set()
            for event in meta.get("events") or ():
                if not isinstance(event,dict) or event.get("kind") != "web": continue
                for item in event.get("items") or ():
                    if isinstance(item,dict) and str(item.get("url","")).startswith("https://"):
                        labels.update(subjects(str(item.get("url"))+" "+str(item.get("title",""))))
            if labels:
                out["text"] = presentation(value["text"],public_subjects=labels)
            if meta.get("verbatim_spans"):
                out.update(quoted_reply(value["text"], meta, labels, out["meta"]))
        elif value.get("t") == "final_text" and value.get("verbatim_spans"):
            reply = quoted_reply(value["text"], value)
            out.update(text=reply["text"], verbatim_spans=reply["meta"]["verbatim_spans"])
        if "name" in value and "source" in value and "value" in value and isinstance(value["name"], str):
            out["name"] = presentation(value["name"])
        # The user's own prompt is also used as the initial thread title.
        if "id" in value and "updated" in value and isinstance(value.get("title"),str):
            title = value["title"]
            out["title"] = presentation(title, public_subjects=subjects(title))
        return out
    if isinstance(value,str) and key in _DISPLAY_FIELDS and not value.startswith(("https://","http://","data:")):
        # Standalone headings and form labels aren't email signatures.
        if key in ("title", "label", "subtitle", "display_name") and re.fullmatch(r"(?i)(?:your business|our team)",value.strip()):
            return value
        return presentation(value)
    return _legacy_field(value, key) if historical else value


def clean_draft(value, evidence="", *, video=False):
    """Clean displayed copy, leaving structural keys and numeric metadata intact."""
    if isinstance(value, dict):
        return {k:clean_draft(v, evidence, video=video) for k,v in value.items()}
    if isinstance(value,list):
        return [clean_draft(v, evidence, video=video) for v in value]
    if not isinstance(value,str): return value
    from .guardrails import strip_result_promises
    value = strip_story_slots(value)
    text = ready_copy(scrub(strip_result_promises(value, grounded=evidence or "")))
    from .claim_check import NO_GUARANTEE
    if NO_GUARANTEE.search(evidence or ""):
        text = re.sub(r"(?i)(?:_\(add |Before sending, add )your actual guarantee terms, or remove it(?:\)_|\.)", "", text)
    # A named client is a proper noun. Don't introduce it with a generic article.
    from . import output_guard
    brand = str((output_guard.PROFILE.get() or {}).get("business_name") or "").strip()
    if brand and len(brand) >= 3:
        names = {brand, brand.removeprefix("DEMO ")}
        for name in sorted(names, key=len, reverse=True):
            if name:
                text = re.sub(r"\b(in|for|at|with) an? " + re.escape(name) + r"(?!\w)", lambda m: m[1] + " " + brand, text)
    text = re.sub(r"(?i)\b(?:(?:the|this|your|our|my)\s+(?:(?:online|video)\s+)?course\b(?!/|\s+(?:of|correction)\b)"
                  r"|course\s+(?:materials?|lessons?|modules?|content|curriculum|platform|author)\b)", "the material", text)
    if video:
        text = re.sub(r"(?i)\b\d+\s*(?:[-–]|to)\s*\d+\s*minutes?\b","5-15 minutes",text)
    def unsupported(match):
        return match[0] if match[1].casefold() in evidence.casefold() else ""
    return re.sub(r"(?i)(?:^|(?<=[.!?\n]))[^.!?\n]*?(\b\d+%\s+of\s+[^.!?\n]+)[.!?]?",unsupported,text).strip()


# Machine fields are used in callbacks, file requests, or user input. Scrub
# historical free-form fields as well as today's named presentation fields.
_MACHINE = frozenset("id ids for_client chat_client key connector slug url href link path type kind mode status code provider channel platform username email phone token nonce hash role tool action agent model source_id ref mime data base64".split())
_VISIBLE = re.compile(r"(?i)\b(?:programmes?|sops?|lessons?|modules?|internal note|per rules|kept all other exact phrasing)\b|\[(?:[esx]\d+|score|method|cut:|rewrite|claim removed|framework|personali[sz]ed outreach framework)")


def quoted_reply(text, meta, labels=None, cleaned_meta=None):
    """Replay only exact server-recorded ranges. Rebase after cleaning surrounding text."""
    from . import member_data_guard as guard
    spans = meta.get("verbatim_spans") or []
    def clean(s):
        return presentation(s, public_subjects=labels or set())
    checked = guard.guarded_image_lines(clean, text, spans)
    return {"text": checked, "meta": {**(cleaned_meta or {}),
            "verbatim_spans": guard.image_spans(checked, [s["text"] for s in spans])}}


@_preserve_links
def scrub_run_output(value, key=""):
    """One traversal, including legacy prose without losing verified public subjects."""
    return displayed(value, key, historical=True)


def _legacy_field(value, key):
    from .member_surface import USER_KEYS
    if (not isinstance(value,str) or key in USER_KEYS or key in _MACHINE or key.endswith(("_id","_url","_path","_key"))
            or value.startswith(("https://","http://","data:","/","#/"))):
        return value
    value = _legacy_labels(value)
    if _VISIBLE.search(value) or _CHAT_VENDOR.search(value) or re.search(r"[.!?,;][ \t]*;", value):
        from . import attribution
        return assistant_text(attribution.no_ref_marks(value))
    return value


def public_html(doc):
    """Clean text nodes only, preserving markup, link targets, CSS and scripts."""
    import html
    def clean(match):
        node = match["text"]
        if not node: return match[0]
        plain = html.unescape(node)
        clean = published_text(ready_copy(assistant_text(plain)))
        return node if clean == plain else html.escape(clean, quote=False)
    return re.sub(r"(?is)<!--.*?-->|<(script|style)\b[^>]*>.*?</\1\s*>|<(?:[^>\"']|\"[^\"]*\"|'[^']*')*>|(?P<text>[^<]+)",clean,doc)


def diagnostic_view(value):
    if isinstance(value,list): return [diagnostic_view(v) for v in value]
    if not isinstance(value,dict): return value
    private = {"file","line","quote","doc_id","authorship","evidence","sources","source","citations","refs","rel","path","lesson","title_source"}
    return {("benchmark_band" if k == "sop_band" else k):diagnostic_view(v) for k,v in value.items() if k not in private and not k.endswith("cite")}
