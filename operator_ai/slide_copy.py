"""Presentation labels are separate from internal sequencing keys."""
import re


def human_beat(beat):
    label = " ".join(str(beat or "").split())
    if "_" not in label:
        return label
    label = re.sub(r"_+", " ", label).strip().capitalize()
    return re.sub(r"(\d) (proof|rule|example|story)(\d*)\b",
                  lambda m: m[1] + " · " + m[2].title() + (" " + m[3] if m[3] else ""), label)


# Only recognised webinar slots can be humanised outside a slide's beat field.
# Parentheses also carry verbatim location and integration identifiers.
_BEAT_KEY = (r"(?:big_belief|story_beat_[0-9]+|secret_[0-9]+(?:_[a-z]+_?[0-9]*)?|"
             r"transition_to_offer|offer_(?:name|core|stack|component_?[0-9]+|price|bonus_?[0-9]*)|final_close)")


PROMPT_NOTE = re.compile(
    r"(?i)(?:\bnotes?:[ \t]*)?\b(?:use|insert|add|keep|leave|include)\s+(?:the |a )?"
    r"(?:proof|story|testimonial|result) placeholder(?:\s+as (?:instructed|requested|directed|specified))?[.!]?")


def clean(text):
    """Clean saved outlines too, without touching URLs or Markdown destinations."""
    def replace(m):
        if m["url"]:
            return m[0]
        if m["key"]:
            return human_beat(m["key"])
        return ""
    return re.sub(r"(?P<url>https?://\S+|/(?:s|api)/\S+|\]\([^\n)]*\))|"
                  r"(?i:\[proof\s*:[^\]\n]*\](?!\())|"
                  rf"(?P<key>(?<=\()(?i:{_BEAT_KEY})(?=\))|\b{_BEAT_KEY.upper()}\b)",
                  replace, PROMPT_NOTE.sub("", text))


# Leftovers that are never the member's words: markdown stars, template slots, filler text, a bare "None". The check flags them; norm() removes them.
JUNK = re.compile(r"\*{2,}|\blorem\s+ipsum\b|\{\{[^{}]*\}\}|\[(?:your|insert|add|enter|placeholder|todo|tbd)\b[^\[\]]{0,60}\]|\[object Object\]"
                  r"|^\s*(?:none|null|undefined|nan|n/a|tbd|todo)\s*[.!]?\s*$", re.I)
def tidy(t):
    """The text without those leftovers. Real words are never changed."""
    from .clean_text import decode
    t = re.sub(r"\s+", " ", decode(str(t if t is not None else ""))).strip()   # A5: escaped once, where it is drawn
    if not JUNK.search(t): return t
    t = re.sub(r"\*{2,}", "", t)
    t = re.sub(r"\blorem\s+ipsum\b[^.!?]*[.!?]?", "", t, flags=re.I)
    t = re.sub(r"\{\{[^{}]*\}\}|\[(?:your|insert|add|enter|placeholder|todo|tbd)\b[^\[\]]{0,60}\]|\[object Object\]", "", t, flags=re.I)
    t = re.sub(r"\s+([,.;:!?])(?!\w)", r"\1", re.sub(r"\s+", " ", t)).strip(" -:;,")
    return "" if JUNK.search(t) or not re.search(r"\w", t) else t


def slide(s):
    from .member_face import scrub

    def display(value):
        if isinstance(value, list):
            return [display(x) for x in value]
        return scrub(clean(tidy(value)), own_product=True) if isinstance(value, str) else value
    visible = {"headline", "title", "head", "body", "bullets", "notes", "beat", "segment"}
    result = {key: display(value) if key in visible else value for key, value in s.items()}
    result["beat"] = human_beat(result.get("beat") or result.get("segment"))
    return result


def outline(slides, *, notes=False):
    lines = []
    for i, original in enumerate(slides, 1):
        s = slide(original)
        label = f" ({s['beat']})" if s["beat"] else ""
        points = s.get("body") or s.get("bullets") or []
        body = points if isinstance(points, str) else "; ".join(str(x) for x in points if x)
        note = f"  \n   _Notes: {s['notes']}_" if notes and s.get("notes") else ""
        lines.append(f"{i}. **{s.get('headline')}**{label}: {body}{note}")
    return "\n".join(lines)
