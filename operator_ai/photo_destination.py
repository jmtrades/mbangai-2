"""Resolve the same single slide for a chat edit and its confirmation."""
import re

_ORDINAL = {"first": 1, "second": 2, "third": 3, "fourth": 4, "fifth": 5, "cover": 1, "title": 1}
_WORD = "|".join(_ORDINAL)
_SLIDE = re.compile(
    rf"\b(?:slide\s*(?:number\s*)?#?\s*(\d{{1,3}})|({_WORD})\s+slide)\b", re.I
)

# Consume only phrases which describe the edit or that same slide. An unknown
# noun, number or connector on either side leaves the destination ambiguous.
_PHOTO = r"(?:photo|image|picture|headshot|pic)s?"
_EDIT = (
    r"(?:(?:i(?:['’]ve| have)?|we(?:['’]ve| have)?|(?:can|could|would) you(?: please)?) )?"
    r"(?:add(?:ed)?|put|place[ds]?|insert(?:ed)?|includ(?:e|ed)|use|swap(?:ped)?|"
    r"change[ds]?|replace[ds]?|upload(?:ed)?|attach(?:ed)?|remove[ds]?|delete[ds]?|"
    r"set|move[ds]?|appl(?:y|ied)|save[ds]?|embedded|updated)"
)
# A quantity must bind to the thing being counted. Bare "one" is never consumed.
_DETAIL = (
    r"(?:a |an |the |one )?(?:(?:short|small|simple|single|thin) )?"
    r"(?:caption|line(?: of text)?|arrow|square|border|word|photo|picture|headshot|"
    r"image|logo|change|label|subtitle|frame|icon|overlay|text box|text)"
    r"(?: (?:below|above|beside) it)?"
)
_PLACEMENT = (
    r"(?:in|on|at) (?:the )?(?:(?:top|bottom)(?: (?:left|right))?|left|right|cent(?:re|er)|middle)(?: corner)?"
    r"|(?:alongside|beside|above|below|next to) (?:the )?(?:headline|heading|text|caption)"
)
_MODIFIER = (
    rf"(?:and |then |with |& )?(?:(?:add |keep |include )?{_DETAIL}"
    rf"|(?:crop|resize)(?: it)?(?: to {_DETAIL})?|make it (?:bigger|smaller|larger|square)|{_PLACEMENT})"
)
_CONTEXT = re.compile(
    rf"(?:{_MODIFIER}|{_EDIT}|{_PHOTO}|it|this|that|attached|uploaded|my|our|your|the|a|an|"
    r"just|only|please|thanks|thank you|today|when you can|if possible|of me|"
    r"(?:of|for|in|on) (?:my |our |the |this )?(?:webinar(?: deck)?|slide deck|deck|presentation|powerpoint|pptx)|"
    r"(?:is )?now (?:has|contains|shows|displays|includes|features))\b", re.I
)
_SEPARATOR = re.compile(r"[\s,.!?:;]+")
_TO_SLIDE = re.compile(r"\b(?:to|onto|on|in|into|from|of|for|at|off|is on|is now on) (?:just |only )?(?:the )?$", re.I)


def _clear(text):
    """Read complete phrases, never skipping over an unrecognised token."""
    pos = 0
    while pos < len(text):
        match = _SEPARATOR.match(text, pos) or _CONTEXT.match(text, pos)
        if not match:
            return False
        pos = match.end()
    return True


def single_slide(text):
    """Return a positive slide number, or None for an ambiguous or missing destination."""
    text = " ".join(text.split())
    target = _SLIDE.search(text)
    if not target:
        return None
    # Only the preposition introducing this slide and its own deck total
    # are structural. A trailing "to" or a number elsewhere might be a range.
    before = _TO_SLIDE.sub("", text[:target.start()])
    after = re.sub(r"^ of \d{1,3}\b", "", text[target.end():], flags=re.I)
    if not (_clear(before) and _clear(after)):
        return None
    number, ordinal = target.groups()
    return (int(number) or None) if number else _ORDINAL[ordinal.lower()]
