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
    r"\b(?:all|both|each|every|others?|remaining|multiple|several|rest|remainder|"
    r"another|successor|predecessor|twin|adjacent|neighbou?r(?:s|ing)?|next(?! to\b)|"
    r"previous|following|last|final|onwards?|upwards?|beyond|and up|"
    r"(?:and|or|plus) (?:everything |a (?:couple|few) )?(?:after|before|more)|"
    r"(?:and|or|plus) (?:a )?(?:couple|few)|thru|through|until|followed by)\b", re.I,
)


def slide_references(text):
    """Return explicit slide slots, or no slots when the target list isn't fully resolved."""
    text = " ".join(text.split())
    matches = list(_SLIDE.finditer(text))
    if not matches:
        return ()
    rest = _SLIDE.sub(" ", text)
    # Check for explicit references before masking quantities such as "two
    # captions". Attachments and their descriptive prose are not destinations.
    if _NUMBER_LABEL.search(rest):
        return ()
    rest = _ELEMENT_DESCRIPTION.sub(" ", rest)
    if _OTHER_TARGET.search(rest) or _POSITION.search(rest) or _RELATIVE.search(rest):
        return ()
    return tuple(int(m[1]) if m[1] else _ORDINAL[m[2].lower()] for m in matches)


def single_slide(text):
    """An edit may affect exactly one positive slide position."""
    slots = slide_references(text)
    return slots[0] if len(slots) == 1 and slots[0] else None
