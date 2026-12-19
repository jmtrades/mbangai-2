"""F-145 (15 Nov 2026): a reply may only say an asset is ready / built / sent when that kind of asset was actually produced in the same
turn. The model once wrote 'The static image ad and carousel are ready too' when only video jobs existed. finish() runs scrub() over the
final text with the turn's events: a sentence that claims a missing asset is dropped and one honest line says what wasn't made.
Zero AI; conservative (only present/perfect 'ready/done/built/sent' claims about named asset kinds; future or negative sentences pass)."""
import re

ASSETS = {
    "carousel": (re.compile(r"\bcarousels?\b", re.I), "carousel"),
    "image": (re.compile(r"\b(?:static|image|still|photo|display|banner)(?:\s+image)?\s+ads?\b|\bad\s+images?\b|\bstatic(?:\s+one)?\b", re.I), "image ad"),
    "video": (re.compile(r"\bvideo(?:\s+ads?)?s?\b|\bmotion\s+ads?\b|\breels?\b", re.I), "video ad"),
    "page": (re.compile(r"\b(?:landing|sales|registration|opt-?in|thank-?you|order)\s+pages?\b|\bfunnels?\b|\bwebsites?\b", re.I), "page"),
}
CLAIM = re.compile(r"\b(?:is|are|'s|'re)\s+(?:all\s+|both\s+|now\s+)?(?:ready|done|built|finished|live|sent|rendered|attached)\b|\b(?:ready|done)\s+too\b"
                   r"|\b(?:I'?ve|I have|we'?ve|we have)\s+(?:also\s+|already\s+)?(?:made|built|created|designed|rendered|sent|attached|finished)\b", re.I)
HEDGE = re.compile(r"\b(?:not|n't|never|will|won't|once|when|if|after|soon|being|queued|rendering|still|until|can|could|would|should|want)\b|\?", re.I)
SENT = re.compile(r"[^.!?\n]+[.!?]*[ \t]*|\n")


def produced(events):
    """Kinds of asset this turn really produced, from its events."""
    have = set()
    for e in events or []:
        if not isinstance(e, dict): continue
        if e.get("t") == "card" and e.get("kind") == "creative":
            k = ((e.get("job") or {}).get("kind") or "").lower()
            if k in ("image", "video", "carousel"): have.add(k)
            else: have |= {"image", "video", "carousel"}   # unknown job shape: never strip a claim we can't check
        elif e.get("t") == "card" and e.get("kind") == "creative_set": have |= {"image", "carousel"}   # upgrade round C: real pictures were drawn (never a video)
        elif e.get("t") == "card" and e.get("kind") == "vsl_funnel":
            # A matching watch page proves a preview, not a rendered video or publication.
            funnel = e.get("funnel")
            slug = funnel.get("slug") if isinstance(funnel, dict) else None
            if (isinstance(slug, str) and re.fullmatch(r"[A-Za-z0-9_-]+", slug)
                    and funnel.get("preview") == f"/s/{slug}/watch"):
                have.add("page")
        elif e.get("t") == "card" and e.get("kind") in ("site", "sites", "funnel", "page"): have.add("page")
        elif e.get("t") == "card" and "video" in str(e.get("kind") or ""): have.add("video")
        elif e.get("t") == "deliverable":
            kind = str(e.get("kind") or e.get("type") or "").lower()
            have.add("page" if re.search(r"page|funnel|site|vsl|webinar", kind) else "doc")
    return have


def scrub(text, events):
    """Drop sentences that claim a missing asset is ready; add one line naming what wasn't made. Returns text unchanged otherwise."""
    if not text or not CLAIM.search(text): return text
    have, missing, out = produced(events), [], []
    for s in SENT.findall(text):
        if s == "\n" or not CLAIM.search(s) or HEDGE.search(s): out.append(s); continue
        miss = [label for k, (rx, label) in ASSETS.items() if rx.search(s) and k not in have]
        if not miss: out.append(s); continue
        missing += [m for m in miss if m not in missing]
    if not missing: return text
    t = re.sub(r"[ \t]+\n", "\n", "".join(out)).strip()
    t = re.sub(r"\n{3,}", "\n\n", t)
    names = " or ".join(missing)
    return (t + "\n\n" if t else "") + f"No {names} was made in this reply. Say \"make the {missing[0]}\" and I'll build it."
