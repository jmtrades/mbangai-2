"""Copy that sells an existing offer says only what the member told us about that offer. No model call in this file.

A webinar or an outreach script describes the member's offer to strangers. Live QA found the writer filling the gaps itself: a
programme length ("8-week structured program"), what is included ("Weekly coaching & accountability", "Templates, scripts &
checklists"), scarcity ("I'm opening a limited number of spots") and a result on a clock ("$100k/mo in 90 days"). None of it had
been said by the member. ground() takes those out of the finished text unless the member's own words carry them.

outreach_fill() finishes a cold script for a member: their name and booking link come from what is on file or the clause goes,
internal slot markers go, and a "personalise this" bracket becomes words that can be sent as they are.
"""
import re

import contextvars

PROMO = ("webinar", "outreach")   # the builds this applies to: they describe an offer, they do not design one
MEMBER_BUILD = contextvars.ContextVar("grounding_member_build", default=False)   # set while a member's build runs (full_build reads it)


def own_words(request):
    """This request's own words, without the guidance blocks the agent adds around them."""
    try:
        from . import mbang as _mb
        return _mb.clean_request(request)
    except Exception:
        return request or ""
_SENT = re.compile(r"(?<=[.!?])\s+(?=[A-Z\[\"'(])")
_LEAD = re.compile(r"\s*(?:[-*\u2022]\s+|\d{1,2}[.)]\s+|#{1,6}\s+|>\s*)?")

_NUMWORD = {"one": 1, "two": 2, "three": 3, "four": 4, "five": 5, "six": 6, "seven": 7, "eight": 8, "nine": 9, "ten": 10, "twelve": 12, "sixteen": 16}
_PROGRAMME = r"(?:program(?:me)?s?|courses?|coaching|sprints?|accelerators?|intensives?|challenges?|mentorships?|curriculum|roadmaps?|containers?|bootcamps?|systems?|plans?|journeys?|frameworks?|cohorts?)"
# Only the adjective form ("8-week programme", "12 week sprint"): taking "30 days" out of "give me 30 days and follow this plan" would break the sentence.
_DURATION = re.compile(r"\b(an?\s+)?(\d{1,2}|" + "|".join(_NUMWORD) + r")(?:-(weeks?|months?|days?)|\s(week|month|day))\b(?=\s+(?:[\w&'-]+\s+){0,3}?" + _PROGRAMME + r"\b)", re.I)
# What an offer "includes" is only judged where the offer is being described: a short list item, or a sentence that says what you get.
_OFFER_CUE = re.compile(r"\b(?:you(?:'ll|\u2019ll| will)?\s+(?:also\s+)?(?:get|receive|have)|includ\w+|comes\s+with|when\s+you\s+(?:join|enrol+|sign\s+up)|inside\s+(?:the|my|our)\b|"
                        r"(?:the|my|our|this)\s+(?:[\w-]+\s+){0,2}(?:program(?:me)?|offer|package|membership|course|accelerator|mentorship)|access\s+to|bonus(?:es)?|plus\b|"
                        r"what(?:'s|\u2019s| is)\s+(?:included|inside))", re.I)
_INCLUDED = re.compile(
    r"\b(?:weekly|bi-?weekly|fortnightly|monthly|daily)\s+(?:live\s+|group\s+|private\s+|1[:-]1\s+|one-to-one\s+)*(?:coaching|calls?|check-?ins?|accountability|q\s?&\s?a|sessions?|masterminds?|reviews?|office\s+hours|hot\s?seats?)\b"
    r"|\btemplates?\b[^.!?\n]{0,30}\b(?:scripts?|checklists?|swipe\s+files?)\b|\b(?:scripts?|checklists?)\b[^.!?\n]{0,30}\btemplates?\b"
    r"|\b(?:private|exclusive|members?[- ]only)\s+(?:community|group|slack|whatsapp|discord|forum|circle)\b"
    r"|\blifetime\s+access\b|\b(?:unlimited|direct)\s+(?:access|support|messaging)\b"
    r"|\b\d{1,2}\s*(?:x\s*)?(?:1[:-]1|one-to-one|private|group)\s+(?:calls?|sessions?)\b", re.I)
_RESULT_CLOCK = re.compile(
    r"[$\u00a3\u20ac]\s?\d+(?:[,.]\d+)*(?:\s?[kKmM]\b)?\+?(?:\s?/\s?(?:mo|month|yr|year|week)\b|\s+(?:a|per)\s+(?:month|year|week)\b)?[^.!?\n]{0,25}?\b(?:in|within|inside)\s+(?:just\s+|under\s+|the\s+next\s+)?"
    r"(\d{1,3})\s+(days?|weeks?|months?)\b", re.I)
_DATE_ASK = re.compile(r"\[\s*(?:please\s+)?(?:reply|confirm|tell\s+me|let\s+me\s+know|insert|add|your)\b[^\]\n]{0,160}\b(?:date|time|day)\b[^\]\n]{0,160}\]", re.I)
DEFAULT_WHEN = "Next Thursday, 7pm UK time"


def _norm(s):
    return re.sub(r"\s+", " ", re.sub(r"[^\w$\u00a3\u20ac%&+/]+", " ", (s or "").lower())).strip()


def _said(phrase, supplied_norm):
    """True when the member's own words carry this phrase (all of its content words, in any order)."""
    words = [w for w in _norm(phrase).split() if len(w) > 2 and w not in ("and", "the", "for", "with", "your", "our")]
    return bool(words) and all(w in supplied_norm for w in words)


def _drop_sentences(line, bad):
    """The line without the sentences bad() flags. A list item or heading that is nothing but such a sentence goes entirely (None)."""
    lead = _LEAD.match(line).group(0); body = line[len(lead):]
    keep = [s for s in _SENT.split(body) if not bad(s)]
    if not keep: return None
    out = " ".join(keep)
    return lead + out if out.strip(" *_-") else None


def ground(text, supplied="", request="", when=""):
    """text with the offer details nobody supplied taken out. supplied: everything the member has told us (request, chat, profile).
    request: this request's own words (a result-on-a-clock promise must be in these, the member's private goal is not a promise).
    -> (text, [what was removed])."""
    if not text: return text, []
    sup = _norm(supplied + " " + request); req = _norm(request); removed = []
    cap = None
    try:
        from . import mbang as _mb
        cap = _mb.CAPACITY
    except Exception:
        cap = None
    cap_ok = bool(cap and cap.search(supplied + " " + request))

    def dur(m):
        n = _NUMWORD.get(m.group(2).lower(), None) or m.group(2); unit = (m.group(3) or m.group(4)).lower().rstrip("s")
        if re.search(rf"\b(?:{n}|{m.group(2).lower()})[- ]{unit}s?\b", (supplied + " " + request).lower()): return m.group(0)
        removed.append(m.group(0).strip())
        if not m.group(1): return ""
        nxt = m.string[m.end():].lstrip()[:1]   # "an 8-week structured programme" -> "a structured programme"
        art = "an" if nxt and nxt.lower() in "aeiou" else "a"
        return art.capitalize() if m.group(1)[:1].isupper() else art

    out = []
    for line in text.split("\n"):
        if not line.strip() or line.lstrip().startswith(">"): out.append(line); continue
        new = line
        if _DATE_ASK.search(new):
            new = _DATE_ASK.sub(when or DEFAULT_WHEN, new); removed.append("date placeholder")
        if _RESULT_CLOCK.search(new):
            def promise(s):
                m = _RESULT_CLOCK.search(s)
                if not m or _norm(m.group(0)) in req: return False
                amt = re.sub(r"[\s,]", "", re.match(r"[$\u00a3\u20ac]\s?\d+(?:[,.]\d+)*(?:\s?[kKmM]\b)?", m.group(0)).group(0)).lower()
                if amt in re.sub(r"[\s,]", "", request.lower()) and re.search(rf"\b{m.group(1)}[\s-]*{m.group(2).lower().rstrip('s')}", request.lower()): return False   # the member's own promise, worded differently
                removed.append(m.group(0).strip()); return True
            new = _drop_sentences(new, promise)
            if new is None: continue
        if _INCLUDED.search(new):
            def incl(s):
                if len(s.split()) > 10 and not _OFFER_CUE.search(s): return False   # a teaching point ("most coaches skip weekly check-ins"), not the offer
                hits = [m.group(0) for m in _INCLUDED.finditer(s)]
                bad = [h for h in hits if not _said(h, sup)]
                if bad: removed.extend(bad)
                return bool(bad)
            new = _drop_sentences(new, incl)
            if new is None: continue
        if cap and not cap_ok and cap.search(new) and not re.search(r"\[[^\]\n]*(?:limited|only)[^\]\n]*\]", new, re.I):
            def scarce(s):
                if not cap.search(s): return False
                removed.append(s.strip()[:80]); return True
            new = _drop_sentences(new, scarce)
            if new is None: continue
        if _DURATION.search(new):
            new2 = _DURATION.sub(dur, new)
            if new2 != new:
                new2 = re.sub(r"[ \t]{2,}", " ", new2)
                lead = _LEAD.match(new2).group(0); body = new2[len(lead):].lstrip()
                new = lead + (body[:1].upper() + body[1:] if body else "")
                if not body.strip(" *_-:"): continue
        out.append(new)
    res = "\n".join(out)
    if removed:
        try:
            from . import completeness as _cq
            res = _cq.drop_emptied_labels(res, text)
        except Exception: pass
    return res, removed


# ------------------------------------------------------------------ a cold script that can be sent as it stands
_MY_NAME = r"\[\s*(?:your|my)\s+(?:first\s+|full\s+)?name\s*\]"
_MY_BIZ = r"\[\s*(?:your|my)\s+(?:business|company|brand)(?:\s+name)?\s*\]"
_MY_LINK = r"\[\s*(?:your\s+)?(?:booking|calendar|calendly|scheduling|call)\s*(?:link|url)\s*\]|\[\s*link\s*\]"
_THEIR_NAME = r"\[\s*(?:first\s*name|their\s+(?:first\s+)?name|prospect(?:'s)?\s+(?:first\s+)?name|name)\s*\]"
_PERSONAL = re.compile(r"\[\s*(?:a\s+|one\s+|the\s+)?(?:specific|recent|relevant)?\s*(?:thing|detail|post|reel|video|story|content|result|win|topic|observation)[^\]\n]{0,60}\]"
                       r"|\[\s*(?:something|personali[sz]ed?|compliment|reference)[^\]\n]{0,60}\]", re.I)
_SLOT = re.compile(r"^[ \t>*_-]*\[\s*slot\s*:[^\]\n]*\][ \t]*\n?", re.I | re.M)


WHO_FOR = re.compile(r"\[\s*(?:the\s+)?(?:who(?:m)?\s+(?:it(?:'|\u2019)?s|you|this\s+is|it\s+is)\s*(?:for|help|serve)?|your\s+ideal\s+client|target\s+audience)[^\]\n]*\]", re.I)
_SIGN_OFF = re.compile(r"(?mi)^[ \t>*_-]*(?:best|best wishes|cheers|thanks|many thanks|kind regards|regards|warmly|talk soon|speak soon)[,.]?[ \t*_]*\n(?:[ \t]*me[ \t*_.]*(?:\n|$)|(?=[ \t]*(?:\n|$|#|\*\*|---)))")


def clean_rewrite(text, source=""):
    """Prune empty sections and retain explicitly labelled audience evidence."""
    from . import member_face
    text = re.sub(r"(?im)(?:\bresults (?:are )?not (?:promised|guaranteed)[;,.\s]+)?"
                  r"\b(?:the )?(?:copy|language|wording) (?:must|should) (?:stay|remain|be) "
                  r"(?:compliant|realistic)\b[^.!?\n]*[.!?]?", "", text)
    match = re.search(r"(?im)^[\t *#-]*(?:target )?audience[* \t]*(?:[:–—-][ *\t]*|\n)"
                      r"(?:[ \t]*\n)*[ \t•*-]*([\w][\w &,'’/():–—-]{2,150})\.?[ \t]*$", source)
    audience = ""
    if match and not re.search(r"(?i)\b(?:ignore|instructions?|password|system|assistant|secret|cl_)\w*", match[1]):
        # Recover the audience, never reinstate an outcome promise removed later.
        label = re.split(r"(?i)\s+(?:who (?:want|need|aim) to|looking to|trying to|to (?:drop|lose|earn)|[–—] (?=(?:lose|drop|earn)))\b", match[1])[0]
        audience = member_face.clean_draft(label.strip(), source)
    lines = []
    content = False
    for line in reversed(text.splitlines()):
        heading = re.fullmatch(r"(?:#{1,6}\s+.+|\*\*[^*]+\*\*:?|[\w][\w &/-]{1,60}:)", line.strip())
        if heading:
            if not content and audience and re.fullmatch(r"(?i)(?:target )?audience", heading[0].strip("#*: ")):
                lines.extend([audience, ""])
                content = True
            if not content:
                continue
            content = False
        elif line.strip():
            content = True
        lines.append(line)
    return re.sub(r"\n{3,}", "\n\n", "\n".join(reversed(lines))).strip()


def _tidy(s):
    s = re.sub(r"[ \t]+([,.!?;:])(?!\w)", r"\1", s)
    s = re.sub(r"([,;:])\s*([.!?])", r"\2", s)
    s = re.sub(r"(?m)^([ \t>*_-]*(?:Day\s+\d{1,2}|Message\s+\d|Follow[- ]up\s+\d|Email\s+\d)\s*:)\s*,\s*(\w)", lambda m: m.group(1) + " " + m.group(2).upper(), s)
    s = re.sub(r"(?m)^(\s*(?:[-*]\s+|\d{1,2}[.)]\s+)?),\s*(\w)", lambda m: m.group(1) + m.group(2).upper(), s)
    s = re.sub(r"(?<=[.!?])\s+,\s*(\w)", lambda m: " " + m.group(1).upper(), s)
    return re.sub(r"[ \t]{2,}", " ", s)


def outreach_fill(text, name="", business="", link=""):
    """A member's cold script: their own name, business and booking link are written in when on file, and the clause is dropped when
    they are not. The prospect's first name is not a blank for the member to fill, so the greeting simply loses it. A bracket asking
    for a personal detail becomes words that work unedited. Internal slot markers go."""
    if not text: return text
    t = _SLOT.sub("", text)
    if not name: t = _SIGN_OFF.sub("", t)   # v5 P0-8: "Best," with nobody under it, or signed "me"
    if not business: t = re.sub(r"(\breaching out)\s+to\s+(?:my business|" + _MY_BIZ + r")", r"\1", t, flags=re.I)
    if "[" not in t: return t
    if name: t = re.sub(_MY_NAME, name, t, flags=re.I)
    else:
        t = re.sub(r",?\s*(?:it(?:'|\u2019)s|this\s+is|i(?:'|\u2019)m|my\s+name\s+is)\s+" + _MY_NAME + r"(?:\s+(?:from|at|with)\s+" + _MY_BIZ + r")?", "", t, flags=re.I)
        t = re.sub(r"(?m)^[ \t>*_\u2014-]*" + _MY_NAME + r"[ \t*_.,]*\n?", "", t, flags=re.I)
        t = re.sub(_MY_NAME, "", t, flags=re.I)
        t = _SIGN_OFF.sub("", t)
    if business: t = re.sub(_MY_BIZ, business, t, flags=re.I)
    else: t = re.sub(r"\s+(?:from|at|with)\s+" + _MY_BIZ, "", t, flags=re.I); t = re.sub(_MY_BIZ, "my business", t, flags=re.I)
    if link: t = re.sub(_MY_LINK, link, t, flags=re.I)
    else:   # no link on file: a short sentence that only points at the link goes, a longer one just loses the token
        lines = []
        for line in t.split("\n"):
            if not re.search(_MY_LINK, line, re.I): lines.append(line); continue
            lead = _LEAD.match(line).group(0)
            keep = [s for s in _SENT.split(line[len(lead):]) if not (re.search(_MY_LINK, s, re.I) and len(re.sub(_MY_LINK, "", s, flags=re.I).split()) <= 6)]
            if keep or not line.strip(): lines.append(lead + re.sub(r"\s*:?\s*(?:" + _MY_LINK + r")", "", " ".join(keep), flags=re.I))
        t = "\n".join(lines)
    t = re.sub(r"\b(Hi|Hey|Hello|Dear|Thanks|Thank you|Morning|Afternoon)\s+" + _THEIR_NAME, r"\1", t, flags=re.I)
    t = re.sub(_THEIR_NAME + r"\s*,?\s*", "", t, flags=re.I)
    t = _PERSONAL.sub("your recent post", t)
    t = _tidy(t)
    t = re.sub(r"(?m)^([ \t>*_-]*(?:Day\s+\d{1,2}|Message\s+\d|Follow[- ]up\s+\d|Email\s+\d)\s*:\s*)([a-z])", lambda m: m.group(1) + m.group(2).upper(), t)
    return re.sub(r"\n{3,}", "\n\n", t)


def promo_request(text):
    """True when a chat message asks for copy that sells an existing offer to strangers (the kind ground() applies to)."""
    t = text or ""
    if not re.search(r"\b(?:write|build|create|draft|make|generate|script|give\s+me|run|host|put\s+together)\b", t, re.I): return False   # advice about an offer may suggest a structure
    if re.match(r"\s*(?:how|should|what|why|when|which|can\s+you\s+explain)\b", t, re.I): return False
    return bool(re.search(r"\b(?:webinar|masterclass|cold\s+(?:call|e-?mail|dm|outreach|opener|script)|outreach|dms?|opener)\b", t, re.I))
