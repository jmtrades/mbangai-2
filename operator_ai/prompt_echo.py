"""A translator or writer sometimes repeats its own instruction ("Keep business terms such as offer, funnel, webinar") in the reply, in any
language. echoes() finds such a sentence and strip() takes it out. A sentence the member wrote, or asked about, is theirs and stays."""
import re

# The one job a sentence like this has is to tell a model how to translate or format: no reply to a member needs it.
_FIXED = re.compile(r"\breturn only the (?:english question|translated (?:markdown|text|answer))\b|\b\[?S#\]? citation markers?\b|\bkeep (?:the )?(?:citation markers?|markdown)\b|"
                    r"\b(?:do not|don['’]t) (?:translate the markers|add facts|invent names of people)\b|\btranslate (?:this|the) \w+(?: \w+)? (?:question|answer)? ?(?:below )?into\b[^.\n]{0,40}\b(?:for a search engine|markdown)\b|"
                    r"\bplain english for a search engine\b|\bkeep only these programme terms\b|\breturn json\b|\byour last draft (?:broke|hedged)\b", re.I)
_KEEP = (r"(?:keep(?:ing)?|preserve|retain|leave|behåll(?:a|er)?|bevara|behold(?:e|er)?|bevar(?:e)?|säilyt(?:ä|tää|täkää)|pidä|behalt(?:e|en)?|beibehalten|beizubehalten|gard(?:e|er|ez)|conserv(?:e|er|ez|a|ar)|"
         r"mant(?:én|ener|enga|enha|er|ieni|enere)|behoud(?:en)?|houd|сохран(?:и|ите|ять|ить)|оставь(?:те)?|保留|保持|残し|維持|유지|احتفظ|रखें)")
_TERMS = r"(?:[\wäöåæøéüß]*(?:begrepp|begrep(?:er|ene)?|begreb(?:er|erne)?|uttryck(?:en)?|uttrykk(?:ene)?|udtryk(?:kene)?|termer(?:na|ne)?|termit|termejä|termejä|käsitteet|käsitteitä|begriffe)|(?:business|programme|marketing) terms|terms|termes|términos|termos|termini|termen|термин\w*|术语|用語|용어|مصطلحات|शब्द)"
_NEAR = re.compile(rf"(?<!\w){_KEEP}[^.!?\n]{{0,30}}?{_TERMS}", re.I)
_BUSINESS = re.compile(r"\b(?:business|affärs|forretnings|liiketoimin|liike-elämän|geschäfts|métier|commerciaux|negocios?|comercia(?:l|is|les)|negócios?|commerciali|zakelijke|bedrijfs|programme)\w*", re.I)
_LISTED = re.compile(r"\b(?:show rate|close rate|setters?|closers?|webinars?|funnels?|offers?|icp|vsl|dms?|follow-?up)\b", re.I)
_SENT = re.compile(r"(?<=[.!?。！？])\s+|(?<=[。！？])|(?<=\n)")


def is_echo(sentence):
    s = sentence or ""
    if _FIXED.search(s): return True
    m = _NEAR.search(s)
    return bool(m) and (bool(_BUSINESS.search(m[0])) or len({x.lower() for x in _LISTED.findall(s)}) >= 3)


PREFIX = re.compile(r"^\s*(?:Översättning|Translation|Übersetzung|Traducción|Traduction|Tradução|Traduzione|Vertaling)\s*:\s*", re.I)
EXAMPLES = re.compile(r"\b(?:ICP|show rate|setter|closer|webinar|VSL|funnel|follow-up)\b", re.I)


def translation_echo(text, source, *, check_count=True):
    added = set(EXAMPLES.findall(text.casefold())) - set(EXAMPLES.findall(source.casefold()))
    def count(s):
        return len(re.findall(r"(?m)^\s*(?:\d+[.)]|[-•])\s+", s))
    return len(added) >= 2 or (check_count and abs(count(text) - count(source)) > 1) or len(text) > max(160, 4 * len(source))


def echoes(text, said=""):
    """The sentences of `text` that repeat an instruction and that the member did not write."""
    if said and PREFIX.match(text or "") and translation_echo(text, said): return [text]
    own = re.sub(r"\s+", " ", said or "").lower()
    return [s for s in _SENT.split(text or "") if s.strip() and is_echo(s) and re.sub(r"\s+", " ", s).strip().lower() not in own]


def strip(text, said=""):
    """`text` without them. The member's own message ("translate this, keep the business terms") is never the thing removed."""
    if not text or is_echo(said) or not echoes(text, said): return text
    rows = []
    for line in text.split("\n"):
        parts = [s for s in _SENT.split(line) if s.strip()]
        keep = [s for s in parts if not is_echo(s)]
        if parts and not keep: continue
        rows.append(line if len(keep) == len(parts) else " ".join(x.strip() for x in keep))
    return re.sub(r"\n{3,}", "\n\n", "\n".join(rows)).strip()
