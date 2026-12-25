"""Audit of 596beae5, item 12: member identity and brand.

Reproduced on 596beae5 (model answers, then the name scrub swapping single nouns):
  "What is this app called?"      -> "This app is called Videoshop."
  "Is this the Kajabi course?"    -> "Yes, the programme uses programme to host all courses"
  "Who teaches this?"             -> "**the programme teaches this.** He runs the programme"
  coaching                        -> "Inner Circle section on programme"

Three parts, all deterministic (no model call):

1. identity_answer(): what the app is called, whether it is a course platform, and who teaches, answered from config
   (config.brand() = "MBang AI") before the planner or the coach sees the question.
2. pre(): a phrase table that rewrites whole phrases and sentences that carry the course platform's name or an outside author's
   name BEFORE the older single-noun swaps run (agent._safe, agent.client_net, attribution.text_net, app.client_scrub_text), so
   those swaps find nothing left to break. A sentence that claims who teaches or hosts the course is dropped: that answer comes
   from config, never from the model.
3. repair(): after every scrub, a sentence that is still ungrammatical or self-referential ("the programme uses programme",
   "the programme teaches this", "section on programme") is rewritten from the phrase table or dropped.

Owner copy follows the J7 setting (source_names.show(), Settings > "Source names on owner pages"): on (default) the owner's own
coaching keeps the platform name; off, owner copy gets the same phrase rewrite as a member's."""
import re

PLATFORM_NAME = "your course platform"
LIBRARY_NAME = "the library material"

_K = r"(?<![\w/\\.:@-])(?:my)?kajabi(?![\w/\\-]|\.\w)"      # the word, never a path, slug, id or host name (those go through the path rules)
# an outside author's name, or the placeholder an earlier name scrub (runtime.scrub) already put in its place
_H = r"(?<![\w/\\.:@-])(?:jeremy\s+haynes|haynes|jason\s+fladlien|fladlien|\[source author\])(?![\w/\\-]|\.\w)"
_HINT = re.compile(r"kajabi|haynes|fladlien|\[source author\]", re.I)
# a sentence: up to its closing punctuation (plus closing quotes / markdown). A dot inside a URL, a number or a file name is not an end.
_SENT = re.compile(r"(?:[^.!?\n]|[.!?](?=[^\s.!?\"”')\]*_]))+(?:[.!?]+[\"”')\]*_]*|$)|[.!?]+")
_PRONOUN_LEAD = re.compile(r"^\s*[*_]*(?:he|she|his|her)\b", re.I)

# --- sentences that claim who teaches / runs / hosts the course: dropped (identity_answer() is the only source of that answer)
_ID_VERB = r"(?:teach(?:es|ing)?|taught|runs?|running|owns?|founded|created|built|leads?|hosts?|presents?|delivers?)"
_ID_OBJ = (r"(?:this|it|that|everything|all\s+(?:of\s+)?(?:this|it)|(?:the|this|a|an|your|our|his|her)\s+(?:[\w-]+\s+){0,2}?"
           r"(?:course|programme|program|training|academy|school|membership|community|lessons?|class(?:es)?|content|material|company|business|show|calls?))")
_ID_CLAIM = re.compile(_H + r"(?:'s|’s)?\s+(?:[\w-]+\s+){0,2}?(?:" + _ID_VERB + r"\s+" + _ID_OBJ + r"\b|(?:is|was)\s+(?:the|your|our)\s+(?:[\w-]+\s+){0,2}?"
                       r"(?:teacher|coach|tutor|instructor|trainer|founder|creator|author|owner|host|man|person|guy|one)\b)"
                       r"|\b(?:taught|run|created|built|founded|hosted|presented|delivered|led)\s+by\s+" + _H +
                       r"|" + _H + r"(?:'s|’s)\s+(?:course|programme|program|training|academy|school|membership)\b", re.I)
_PRON_ID = re.compile(r"^\s*[*_]*(?:he|she)\s+(?:also\s+)?(?:runs|owns|teaches|created|built|founded|hosts|leads)\s+(?:the|this|a|an|his|her)\s+(?:[\w-]+\s+){0,2}?"
                      r"(?:programme|program|course|academy|school|membership|community|training)\b", re.I)
_HOST_CLAIM = re.compile(r"\b(?:uses?|using|runs?\s+on|running\s+on|(?:is|are)\s+(?:hosted|built|run|housed)\s+(?:on|in|with)|hosts?\b[^.!?\n]{0,40}\bon|(?:is|it's|it\s+is|this\s+is)\s+(?:the|a|an)|hosted\s+(?:on|by|through))"
                         r"\s+(?:the\s+|a\s+|their\s+|its\s+)?" + _K + r"\b", re.I)

# --- phrase table: (pattern, replacement). Whole phrases first, the bare name last.
_SECTION = r"(section|area|tab|page|module|folder|space|community|group|portal|library|vault|hub)"
_PHRASES = [
    (re.compile(r"\b" + _SECTION + r"\s+(?:on|in|inside|within|of)\s+(?:the\s+|your\s+|our\s+)?" + _K + r"(?:\s+(?:portal|library|platform|site|account|dashboard|membership))?\b", re.I), r"\1 on " + PLATFORM_NAME),
    (re.compile(r"\b(on|in|inside|within|at|from|into|to|through|via|with)\s+(?:the\s+|your\s+|our\s+|their\s+)?" + _K + r"(?:\s+(?:portal|library|platform|site|account|dashboard|membership))?\b", re.I), r"\1 " + PLATFORM_NAME),
    (re.compile(r"\b(?:the\s+|your\s+|our\s+)?" + _K + r"\s+(course|programme|program|lessons?|training|trainings|calls?|recordings?|resources?|sops?)\b", re.I),
     lambda m: "the course" if m.group(1).lower() in ("course", "programme", "program") else "the course " + m.group(1)),
    (re.compile(r"\b(the|your|our|a|an|their)\s+" + _K + r"(?:\s+(?:portal|library|platform|site|account|dashboard|membership))?\b", re.I), lambda m: ("your" if m.group(1).lower() in ("a", "an", "the", "our", "their") else m.group(1)) + " course platform"),
    (re.compile(r"\b" + _K + r"\s+(portal|library|platform|site|account|dashboard|membership|login|analytics|data|reports?|settings)\b", re.I), r"course platform \1"),
    (re.compile(r"\b" + _K + r"(?:'s|’s)\s+", re.I), PLATFORM_NAME + "'s "),
    (re.compile(r"\b" + _K + r"\b", re.I), PLATFORM_NAME),
]
_SAY = r"(says?|said|teach(?:es)?|recommends?|explains?|suggests?|advises?|notes?|shows?|describes?|uses?|argues?|warns?|calls?|puts?|covers?|breaks?|walks?|lays?|sets?|gives?|talks?|mentions?|stresses|pushes|frames?)"
_NAME_PHRASES = [
    (re.compile(r"\baccording\s+to\s+" + _H, re.I), "according to " + LIBRARY_NAME),
    (re.compile(r"\bas\s+" + _H + r"\s+" + _SAY + r"\b", re.I), r"as " + LIBRARY_NAME + r" \1"),
    (re.compile(_H + r"\s+" + _SAY + r"\b", re.I), LIBRARY_NAME + r" \1"),
    (re.compile(r"\b(by|from)\s+" + _H, re.I), r"from " + LIBRARY_NAME),
    (re.compile(_H + r"(?:'s|’s|’|')\s+(?=\w)", re.I), "the library's "),
    (re.compile(_H, re.I), LIBRARY_NAME),
]


def _cap_start(new, old):
    """A rewritten sentence keeps its opening shape: leading markdown/space, then a capital letter."""
    lead = re.match(r"^[\s*_>#-]*", old).group(0)
    body = new[len(re.match(r"^[\s*_>#-]*", new).group(0)):]
    return lead + (body[:1].upper() + body[1:] if body else body)


def _tidy(t):
    t = re.sub(r"[ \t]{2,}", " ", t)
    t = re.sub(r"[ \t]+([.,;:!?])", r"\1", t)
    t = re.sub(r"\*\*\s*\*\*|__\s*__", "", t)
    t = re.sub(r"(?m)^[ \t]*(?:[-*]|\d+[.)])[ \t]*$\n?", "", t)      # a list bullet whose only sentence was dropped
    return re.sub(r"\n{3,}", "\n\n", t)


def _join(parts, line, dropped):
    """The kept sentences of one line; after a drop the line keeps its own indentation and loses the orphaned gap."""
    new = "".join(parts)
    if not dropped: return new
    return re.match(r"^[ \t]*", line).group(0) + new.strip()


def pre(text, platform=None, names=True, drop=True, plain=True):
    """Rewrite whole phrases / sentences that carry the platform name or an outside author's name. `platform` None: decided by the
    workspace (member workspaces always; the owner workspace only when the J7 setting hides source names). `drop` False (stored
    values passing the response net: titles, the member's own words): phrases are rewritten but no sentence is removed."""
    if not isinstance(text, str) or not text or not _HINT.search(text): return text
    if platform is None: platform = platform_hidden()
    out_lines, any_change = [], False
    for line in text.split("\n"):
        if not _HINT.search(line): out_lines.append(line); continue
        parts, dropped_prev, dropped = [], False, False
        for m in _SENT.finditer(line):
            s = m.group(0)
            if not s.strip(): parts.append(s); continue
            has_k, has_h = bool(re.search(_K, s, re.I)), bool(re.search(_H, s, re.I))
            if drop and names and (_PRON_ID.match(s) or (dropped_prev and _PRONOUN_LEAD.match(s))):
                dropped = True; continue                           # "He runs the Kajabi programme." after "X teaches this."
            dropped_prev = False
            if not ((has_k and platform) or (has_h and names)): parts.append(s); continue
            if drop and ((has_h and names and _ID_CLAIM.search(s)) or (has_k and platform and _HOST_CLAIM.search(s))):
                dropped_prev = dropped = True; continue
            new = s
            if has_h and names:
                for rx, rep in _NAME_PHRASES: new = rx.sub(rep, new)
            if has_k and platform:
                for rx, rep in _PHRASES: new = rx.sub(rep, new)
            parts.append(_cap_start(new, s) if (new != s and plain) else new)
            any_change = any_change or new != s
        new_line = _join(parts, line, dropped)
        any_change = any_change or dropped
        if new_line.strip() or not line.strip(): out_lines.append(new_line)
    if not any_change: return text
    return _tidy("\n".join(out_lines)) if plain else "\n".join(out_lines)   # plain False (HTML): only the phrases change, never the spacing


def member(text):
    """The member-facing form: platform name and outside names both rewritten, then repaired."""
    return repair(pre(text, platform=True, names=True))


# --- what the single-noun swaps leave behind when they still get a sentence first
_AUTHOR = r"(?:the\s+programme(?:\s+library)?|the\s+author|\[course author\]|\[source author\]|the\s+library\s+material|programme)"
_BARE_OK = r"(?:materials?|library|lessons?|notes|method|members?|calls?|rulebook|team|owner|community|content|videos?|modules?|sops?)"
_ART_DROP = [
    re.compile(r"\b(?:the\s+)?programme(?:\s+library)?\s+(?:uses?|runs?\s+on|is\s+(?:hosted|built|run)\s+on|hosts?\b[^.!?\n]{0,40}\bon)\s+(?:the\s+)?programme\b", re.I),   # "the programme uses programme to host"
    re.compile(r"\b" + _AUTHOR + r"\s+(?:teaches|runs|owns|created|built|hosts)\s+(?:this|it|the\s+(?:course|programme))\b", re.I),                                  # "the programme teaches this"
    re.compile(r"^\s*[*_]*(?:he|she)\s+(?:runs|owns|teaches|created|built|hosts)\s+(?:the\s+)?(?:\w+\s+)?(?:programme|course)(?:\s+programme)?\b", re.I),         # "He runs the programme"
    re.compile(r"\b(?:uses?|runs?\s+on)\s+programme\s+to\b", re.I),
]
_ART_FIX = [
    (re.compile(r"\bprogramme(?:\s+programme)+\b", re.I), "programme"),
    (re.compile(r"\b" + _SECTION + r"\s+(?:on|in|inside|within|of)\s+programme\b(?!\s+" + _BARE_OK + r"\b)", re.I), r"\1 on " + PLATFORM_NAME),
    (re.compile(r"\b(on|in|inside|within|at|from|into|to|through|via)\s+programme\b(?!\s+" + _BARE_OK + r"\b)", re.I), r"\1 " + PLATFORM_NAME),
    (re.compile(r"\b(?:the\s+)?(?:\[course author\]|\[source author\])(?:'s)?\s+" + _SAY + r"\b", re.I), LIBRARY_NAME + r" \1"),
]
_ART_HINT = re.compile(r"programme|\[(?:course|source) author\]|the author", re.I)
ARTEFACT = re.compile("|".join(f"(?:{rx.pattern})" for rx in _ART_DROP) + "|" + "|".join(f"(?:{rx.pattern})" for rx, _ in _ART_FIX[:3]), re.I | re.M)


def artefacts(text):
    """Scrub artefacts still in `text` (tests and the owner verification view)."""
    out = []
    for line in (text or "").split("\n"):
        for m in _SENT.finditer(line):
            s = m.group(0)
            if any(rx.search(s) for rx in _ART_DROP) or any(rx.search(s) for rx, _ in _ART_FIX[:3]): out.append(s.strip())
    return out


def repair(text):
    """After the scrubs: an ungrammatical or self-referential sentence is rewritten from the phrase table, or dropped."""
    if not isinstance(text, str) or not text or not _ART_HINT.search(text): return text
    if "[source author]" in text: text = pre(text, platform=False, names=True)   # the placeholder of an earlier name scrub: same phrase table
    out_lines, changed = [], False
    for line in text.split("\n"):
        if not _ART_HINT.search(line): out_lines.append(line); continue
        parts, dropped_prev, dropped = [], False, False
        for m in _SENT.finditer(line):
            s = m.group(0)
            if dropped_prev and _PRONOUN_LEAD.match(s): changed = dropped = True; continue
            dropped_prev = False
            if any(rx.search(s) for rx in _ART_DROP): dropped_prev = dropped = changed = True; continue
            new = s
            for rx, rep in _ART_FIX: new = rx.sub(rep, new)
            if new != s: changed = True; new = _cap_start(new, s)
            parts.append(new)
        new_line = _join(parts, line, dropped)
        if new_line.strip() or not line.strip(): out_lines.append(new_line)
    return _tidy("\n".join(out_lines)).strip() if changed else text


def net(text, platform=True):
    """The response nets (attribution.text_net, agent.client_net): they also run on a serialised JSON event, so this form only ever
    swaps a phrase for a phrase. Nothing is dropped, re-spaced or re-capitalised, and the result is valid JSON whenever the input was."""
    if not isinstance(text, str) or not text: return text
    if _HINT.search(text): text = pre(text, platform=platform, names=True, drop=False, plain=False)
    if _ART_HINT.search(text):
        for rx, rep in _ART_FIX: text = rx.sub(rep, text)
    return text


# ---------------------------------------------------------------- audience
def platform_hidden():
    """True where the platform name must not be shown: every member workspace; the owner workspace only when the owner switched
    source names off (J7, source_names.show())."""
    try:
        from . import tenancy
        if tenancy.is_client(): return True
    except Exception:
        return True
    try:
        from . import source_names
        return not source_names.show()
    except Exception:
        return False


def public_html(html):
    """A public page's HTML: phrases rewritten, nothing dropped, markup untouched (the patterns never match inside a path, a host
    name, an id or an attribute name). Fast path: a page with none of the names is returned as it is."""
    if not isinstance(html, str) or not _HINT.search(html): return html
    return pre(html, platform=True, names=True, drop=False, plain=False)


def member_facing(user=None):
    """A member workspace, or a student-role user of the owner workspace (the same rule as agent._member_facing)."""
    try:
        from . import tenancy
        if tenancy.is_client(): return True
    except Exception:
        return True
    return bool(isinstance(user, dict) and user.get("role") == "student")


def deliverable_view(d, user=None):
    """A deliverable as this reader may see it. Members and students: title and markdown through the member phrase table (the
    downloads are plain text / HTML, which the JSON name net never touches). Owner and coach: as stored."""
    try:
        if not isinstance(d, dict) or not member_facing(user): return d
        out = dict(d)
        for k in ("title", "markdown"):
            if isinstance(out.get(k), str): out[k] = member(out[k])
        return out
    except Exception:
        return d


def chat_pre(text):
    """agent._safe / agent.client_net: runs before the single-noun swaps of the workspace the turn belongs to."""
    try: return pre(text)
    except Exception: return text


# ---------------------------------------------------------------- identity answers (config, no model)
_APP = r"(?:app|application|tool|product|platform|software|service|site|website|assistant|bot|ai|thing|program|programme)"
APP_NAME_Q = re.compile(r"\bwhat(?:'s|’s|\s+is|\s+was)?\s+(?:this|the|your)\s+" + _APP + r"(?:'s|’s)?\s+(?:called|named|name)\b"
                        r"|\bwhat(?:'s|’s|\s+is)\s+(?:the\s+)?name\s+of\s+(?:this|the|your)\s+" + _APP + r"\b"
                        r"|\bwhat(?:'s|’s|\s+is)\s+(?:this|it)\s+called\b|\bwhat\s+(?:do|should)\s+i\s+call\s+(?:this|you|it)\b"
                        r"|\bwhat(?:'s|’s|\s+is)\s+your\s+name\b|\bwhat\s+are\s+you\s+called\b|\bwhat\s+" + _APP + r"\s+is\s+this\b", re.I)
_HOSTS = r"(?:kajabi|mykajabi|skool|teachable|thinkific|podia|circle|udemy|mighty\s+networks|wistia|kartra|clickfunnels)"
PLATFORM_Q = re.compile(r"\b(?:is|are|was)\s+(?:this|it|that|you|we)\s+(?:on\s+|in\s+|part\s+of\s+|hosted\s+on\s+|run\s+on\s+|built\s+on\s+|from\s+|inside\s+|using\s+)?"
                        r"(?:the\s+|a\s+|an\s+|my\s+|our\s+)?(?:[\w-]+\s+){0,2}?" + _HOSTS + r"\b"
                        r"|\b(?:is|does)\s+(?:this|it|the\s+course|the\s+programme)\b[^?.!\n]{0,40}\b(?:use|on|hosted\s+on|run\s+on)\s+" + _HOSTS + r"\b"
                        r"|\bwhere\s+is\s+(?:this|the)\s+(?:course|programme|program)\s+hosted\b", re.I)
TEACHER_Q = re.compile(r"\bwho(?:'s|’s|\s+is)?\s+(?:teach(?:es|ing)?|taught|runs?|running|leads?|leading|delivers?|presents?|hosts?|wrote|created|made)\s+"
                       r"(?:this|it|the\s+(?:course|programme|program|lessons?|training|class(?:es)?|content|material)|these\s+lessons|all\s+this)\b"
                       r"|\bwho(?:'s|’s|\s+is)\s+(?:the|my|our)\s+(?:teacher|coach|tutor|instructor|trainer|course\s+(?:author|leader|creator))\b"
                       r"|\bwhose\s+(?:course|programme|program|training|lessons)\s+is\s+(?:this|it)\b", re.I)
_NOT_Q = re.compile(r"^\s*(?:write|draft|make|build|create|give\s+me|design|plan)\b", re.I)


def _programme():
    try:
        from . import tenancy
        return (not tenancy.is_client()) or tenancy.is_programme()
    except Exception:
        return False


def brand():
    from . import config
    return config.brand()


def identity_kind(text):
    t = (text or "").strip()
    if not t or len(t) > 160 or _NOT_Q.match(t): return None
    if APP_NAME_Q.search(t): return "name"
    if PLATFORM_Q.search(t): return "platform"
    if TEACHER_Q.search(t): return "teacher"
    return None


def identity_answer(text, member=False):
    """The fixed answer to 'what is this app called / is this the <platform> course / who teaches this', or None. From config only.
    member: B9, a member gets the version with nothing in it that the display rules would have to cut."""
    k = identity_kind(text)
    if not k: return None
    b, prog = brand(), _programme() and not member
    what = (f"{b} is the AI assistant for members of the programme: it works from the programme's own lessons, SOPs and call notes." if prog else
            f"{b} is an AI assistant for coaching and course businesses.")
    if k == "name":
        return (f"This app is called {b}. {what} I'm not a person and I don't speak for anyone. "
                "Ask me a question about your business, or tell me what you want built.")
    if k == "platform":
        return (f"No. This is {b}, and it isn't a course-hosting platform or a login to one. {what} "
                + ("The lessons I work from are the ones in the library here, so you can ask me about any of them without leaving this app. " if prog else
                   "It works from proven coaching-business methods and what you tell me about your business. ")
                + "What do you want to work on?")
    return ((f"The course is the programme's own: its lessons, SOPs and call recordings are what I work from, and the programme's team runs it. " if prog else
             f"Nobody teaches inside this app. ")
            + f"I'm {b}, an AI assistant" + (" built on the programme's method" if prog else " for coaching and course businesses")
            + ". I'm not a person, I'm not the teacher and I don't speak for anyone. Ask me about any topic and I'll answer from "
            + ("the lessons." if prog else "proven methods and what you've told me about your business."))
