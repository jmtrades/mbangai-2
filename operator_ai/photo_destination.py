"""Extract slide destinations independently of request or confirmation wording."""
import re

_ORDINAL = {"first": 1, "second": 2, "third": 3, "fourth": 4, "fifth": 5, "cover": 1, "title": 1}
_WORD = "|".join(_ORDINAL)
_SLIDE = re.compile(
    rf"\b(?:slide\s*(?:number\s*)?#?\s*(\d{{1,3}})|({_WORD})\s+slide)\b"
    r"(?: of \d{1,3}\b)?", re.I,
)

# A bare position can be a second destination without repeating 'slide'.
# Ignore a count only when it belongs to something on the slide.
_COUNT = (
    r"\d+(?:st|nd|rd|th)?|one|two|three|four|five|six|seven|eight|nine|ten|eleven|twelve|"
    r"thirteen|fourteen|fifteen|sixteen|seventeen|eighteen|nineteen|twenty|thirty|forty|"
    r"fifty|sixty|seventy|eighty|ninety|hundred|first|second|third|fourth|fifth|sixth|"
    r"seventh|eighth|ninth|tenth|eleventh|twelfth|\w+teenth|\w+tieth"
)
_ELEMENT = (
    r"(?:caption|word|line|arrow|square|border|photo|image|picture|headshot|logo|change|"
    r"label|subtitle|frame|icon|overlay|heading|headline|bullet|paragraph|sentence|"
    r"column|row|pixel|inch|minute|second|day|week|month|year)s?|text(?: boxes)?|px|pt"
)
_ELEMENT_DESCRIPTION = re.compile(
    rf"\b(?:{_COUNT}|previous|last|next|final|another|other|both|all|each|every|several|multiple)"
    rf"\s+(?:(?:short|small|simple|single|thin|new|current|bold|extra|attached) )*(?:{_ELEMENT})\b"
    r"|\b(?:under|above|below|beside|beneath|alongside|next to) (?:the )?title\b", re.I,
)
# Roman numerals are separate tokens, never the suffix of a contraction.
_POSITION = re.compile(
    rf"\b(?:{_COUNT})\b|(?<!['’])\b(?:[ivx]{{2,}}|(?-i:[VXLCMD]))\b"
    r"|\b(?:and|or|plus) i(?=\s*[.,!?]?$)", re.I,
)
_NUMBER_LABEL = re.compile(rf"(?:#|\bnumber|\bno\.)\s*(?:{_COUNT}|[ivxlcdm]+)\b", re.I)
_OTHER_TARGET = re.compile(
    r"\b(?:slides?(?! deck\b)|pages?|funnels?|hero|banners?|covers?|thumbnails?|emails?|"
    r"intro|opening|closing|ending|title|agenda|appendix|offer|pricing|order[ -](?:form|bump)|"
    r"replay|checkout|upsell|downsell|confirmation|thank[- ]you|registration|opt[- ]?in)\b", re.I,
)
_RELATIVE = re.compile(
    r"\b(?:everywhere|globally|universally|throughout|(?:site|deck)[ ‐‑-]?wide|"
    r"all|both|each|every|others?|remaining|multiple|several|rest|remainder|"
    r"another|successor|predecessor|twin|adjacent|neighbou?r(?:s|ing)?|next(?! to\b)|"
    r"previous|following|last|final|onwards?|upwards?|beyond|and up|"
    r"(?:and|or|plus) (?:everything |a (?:couple|few) )?(?:after|before|more)|"
    r"(?:and|or|plus) (?:a )?(?:couple|few)|thru|through|until|followed by)\b", re.I,
)


# Once a destination is named, another coordinated noun phrase is a second
# target unless it describes content, presentation or timing on this slide.
_JOIN = re.compile(
    r"[,;&+]|\b(?:and|or|plus|also|then|as well as|along with|together with|the same for|followed by|including)\b", re.I,
)
_KEEP_REST = re.compile(r"\b(?:do not|don['’]t) (?:change|alter|touch|edit) (?:anything else|the rest)\b", re.I)
_OLD_PHOTO = re.compile(r"\b(?:removed?|deleted?) the old (?:one|photo|image|picture)\b", re.I)
# Consume local units only. Leave any further connector or location visible.
_LOCAL = re.compile(
    r"\b(?:through (?:the |my )?editor|for (?:my |the |our )offer|"
    r"(?:before|after|for) (?:your |our |my |the )?(?:next|following) (?:call|meeting|webinar|session)|"
    r"(?:with|add|added|keep|kept|make|made|resize|resized|enlarge|enlarged) (?:a |the |my |your )?title|"
    r"\d+(?:\.\d+)?%|\d+\s*:\s*\d+)(?!\w)", re.I,
)
_EDIT = re.compile(
    rf"(?:(?:please|just) )?(?:(?:add|added|include|included|keep|kept|make|made|resize|resized|"
    rf"move|moved|crop|cropped|centred?|center|centered|align|aligned|enlarge|enlarged|"
    rf"position|positioned) (?:it|this|that|(?:the |my |your |a |an )?(?:{_ELEMENT})|detail)\b"
    rf"|(?:with )?(?:a |an |the |ready )?(?:{_ELEMENT}|detail)\b"
    r"|(?:under|above|beneath|below|beside|next to|in|on|at) (?:the )?(?:top|bottom|left|right|centre|center|middle|headline|it)\b"
    r"|(?:please|thanks|as requested|as asked|as promised|when you can|if possible|for me|now|today)[.!? ]*$)", re.I,
)


def edit_wording(text):
    """A request to leave everything else alone doesn't negate the edit."""
    return _KEEP_REST.sub("", text)


def removal(text, *, confirmation=False):
    """Replacing an old photo is an addition, not a second removal claim."""
    if re.search(r"\b(?:add|added|replace|replaced|insert|inserted|put|place|placed|swap|swapped)\b", text, re.I):
        text = _OLD_PHOTO.sub("", text)
    verb = r"\b(?:removed|deleted)\b" if confirmation else r"\b(?:remove|delete)\b"
    return bool(re.search(verb, text, re.I))


# Requests and confirmations can both start with an introductory clause.
_PLACEMENT = re.compile(
    r"\b(?:add(?:ed)?|put|place[ds]?|insert(?:ed)?|include[ds]?|use[ds]?|swap(?:ped)?|"
    r"change[ds]?|replace[ds]?|upload(?:ed)?|attach(?:ed)?|remove[ds]?|delete[ds]?|"
    r"set|move[ds]?|apply|applied|saved|embedded|updated)\b", re.I,
)

# In "In the editor, on slide 2, I added the photo", the comma before
# the verb introduces the main clause. A homepage or a deck-wide scope
# in the same position still denotes a destination.
_FRAME = re.compile(
    r"^(?:in|on|within|inside|from) (?:the |this |my |our |your )?"
    r"(?:(?:deck |slide |webinar )?(?:editor|preview)|uploads|workspace|(?:webinar |slide )?deck|webinar|presentation)\s*,\s*", re.I,
)
_FRONTED_ACTION = re.compile(
    r"^\s*,?\s*(?:(?:can|could) you |(?:I|we)(?: have|['’]ve)? |"
    r"(?:the|your) (?:photo|image|picture) (?:was|has been) )?"
    rf"(?:(?:please|just) )?{_PLACEMENT.pattern}", re.I,
)


def _earlier_destination(prefix):
    # The first action governs its placement complements. Keep everything
    # after it, including any destination before a second action.
    action = _PLACEMENT.search(prefix)
    parts = _JOIN.split(prefix[action.end():] if action else prefix)
    for part in parts[:-1]:
        if not part.strip():
            continue
        target = re.match(r".*\b(?:on|to|onto|into|from|across|throughout|over|in)\s+(.+)$", part.strip(), re.I)
        if target and not _EDIT.match(target[1]):
            return True
    return False


def _extra_destination(tail, *, main_edit=False):
    for index, part in enumerate(_JOIN.split(tail)):
        # The first clause after a fronted slide is the requested edit.
        # Its placement complements still need the same checks as later edits.
        if index == 0 and not main_edit:
            continue
        part = part.strip(" .!?()")
        if not part or part.startswith("\x00"):
            continue
        if index and not _EDIT.match(part):
            return True
        # An editing verb may itself introduce another placement.
        if re.search(r"\b(?:on|onto|into|to|from(?! (?:my|your|the) uploads\b)|across|throughout|over) "
                     r"(?!(?:(?:the|my|our|your) )?"
                     r"(?:top|bottom|left|right|centre|center|middle|headline|title|text|photo|image|detail|it)\b)", part, re.I):
            return True
    return False


def slide_references(text):
    """Return explicit slide slots, or no slots when the target list isn't fully resolved."""
    text = " ".join(edit_wording(text).split()).replace("\x00", " ")
    matches = list(_SLIDE.finditer(text))
    if not matches:
        return ()
    rest = _SLIDE.sub("\x00", text)
    if _NUMBER_LABEL.search(rest):
        return ()
    rest = _ELEMENT_DESCRIPTION.sub("detail", rest)
    rest = _LOCAL.sub("detail", rest)
    rest = _OLD_PHOTO.sub("detail", rest)
    prefix, tail = rest.split("\x00", 1)
    action = None if _PLACEMENT.search(prefix) else _FRONTED_ACTION.match(tail)
    if action:
        prefix = _FRAME.sub("", prefix)
        rest = prefix + " " + tail
        tail = tail[action.end():]
    if _earlier_destination(prefix) or _extra_destination(tail, main_edit=bool(action)):
        return ()
    rest = rest.replace("\x00", " ")
    if _OTHER_TARGET.search(rest) or _POSITION.search(rest) or _RELATIVE.search(rest):
        return ()
    return tuple(int(m[1]) if m[1] else _ORDINAL[m[2].lower()] for m in matches)


def single_slide(text):
    """An edit may affect exactly one positive slide position."""
    slots = slide_references(text)
    return slots[0] if len(slots) == 1 and slots[0] else None
