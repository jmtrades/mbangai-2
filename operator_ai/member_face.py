"""Member-facing wording. Owner-workspace pages may name a provider, a lesson or a source. A member never sees those words.
Web references ([1], https links) stay. The word is removed or replaced; the sentence around it stays."""
import re

_URL = re.compile(r"https?://\S+|www\.\S+")
# Order matters: longer names first. "cited" is dropped. A CRM the research found is "their CRM", not the product name.
_RULES = (
    (re.compile(r"\bGoHighLevel\b", re.I), "their CRM"),
    (re.compile(r"\bHighLevel\b", re.I), "their CRM"),
    (re.compile(r"\bGHL\b"), "their CRM"),
    (re.compile(r"\b(?:Jeremy\s+)?Haynes\b", re.I), ""),
    # Model names stay here. provider_scrub already removes them, and it keeps a name that is the subject of a sourced news answer
    # ("OpenAI announced a partnership with AWS"). A second pass here deleted that name.
    (re.compile(r"\bSOPs?\b"), "the method"),
    # A course citation ("lesson 4", "module 2", "course lesson"), not the ordinary words in "the lesson I learned".
    (re.compile(r"\b(?:course\s+)?(?:modules?|lessons?)\s+#?\d+\b", re.I), "the material"),
    (re.compile(r"\b(?:course|programme)\s+(?:modules?|lessons?)\b", re.I), "the material"),
    (re.compile(r"\b(?:cited|citations?)\b", re.I), ""),
    (re.compile(r"\b(?:programme library|programme['’]s method|the course['’]s)\b", re.I), "the approach"),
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
    r"\b(?:higgsfield|kling|claude|(?:chat)?gpt|grok|anthropic|openai|xai)(?:[- ]?\d+(?:\.\d+)*)?\b", re.I)


def assistant_text(text):
    """Tighter rules for generated replies, including grounded rewrites."""
    return _CHAT_VENDOR.sub("the assistant", scrub(text))


def scrub(text):
    """Remove the member-facing banned words. URLs and [n] source markers are left as they are."""
    if not isinstance(text, str) or not text: return text
    kept = []
    def _k(m):
        kept.append(m.group(0)); return f"\x00u{len(kept) - 1}\x00"
    s = _URL.sub(_k, text)
    for rx, rep in _RULES: s = rx.sub(rep, s)
    s = re.sub(r"[ \t]{2,}", " ", s)
    s = re.sub(r" +([.,;:!?])", r"\1", s)
    s = re.sub(r"\(\s*\)", "", s)
    return re.sub(r"\x00u(\d+)\x00", lambda m: kept[int(m.group(1))], s) if kept else s

def scrub_if_member(text, user=None):
    return scrub(text) if for_member(user) else text
