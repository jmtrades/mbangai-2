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
HEDGE = re.compile(r"\b(?:not|n't|never|will|won't|once|when|if|after|soon|being|queued|rendering|still(?!\s+(?:meta\s+)?ads?\b)|until|can|could|would|should|want)\b|\?", re.I)
SENT = re.compile(r"[^.!?\n]+[.!?]*[ \t]*|\n")


def produced(events):
    """Kinds of asset this turn really produced, from its events."""
    have = set()
    for e in events or []:
        if not isinstance(e, dict): continue
        if e.get("t") == "card" and e.get("kind") == "creative":
            k = ((e.get("job") or {}).get("kind") or "").lower()
            job = e["job"] or {}
            if k in ("image", "video", "carousel") and (set(job) == {"kind"} or
                    (job.get("status") == "done" and (job.get("url") or job.get("file")))):
                have.add(k)
        elif e.get("t") == "card" and e.get("kind") == "creative_set": have |= {"image", "carousel"}   # upgrade round C: real pictures were drawn (never a video)
        elif e.get("t") == "card" and e.get("kind") in ("site", "sites", "funnel", "page", "vsl_funnel", "webinar_run"): have.add("page")
        elif e.get("t") == "card" and "video" in str(e.get("kind") or ""): have.add("video")
        elif e.get("t") == "deliverable":
            kind = str(e.get("kind") or e.get("type") or "").lower()
            have.add("page" if re.search(r"page|funnel|site|vsl|webinar", kind) else "doc")
    return have


def scrub(text, events):
    """Drop sentences that claim a missing asset is ready; add one line naming what wasn't made. Returns text unchanged otherwise."""
    if not text or not CLAIM.search(text): return text
    have, missing, out = produced(events), [], []
    jobs = {e["job"]["id"]:e["job"] for e in events or [] if isinstance(e,dict)
            and e.get("kind")=="creative" and (e.get("job") or {}).get("id")}
    changed = False
    for s in SENT.findall(text):
        if s == "\n" or not CLAIM.search(s) or HEDGE.search(s): out.append(s); continue
        miss = [label for k, (rx, label) in ASSETS.items() if rx.search(s) and k not in have]
        media = re.search(r"\b(?:(\d+|one|two|three|four|five|six)\s+)?(?:(static|still|image|video|motion)\s+)?(?:meta\s+)?(?:ad\s+)?(?:creatives?|ads?|images?|videos?)\b",s,re.I)
        if media and (jobs or media[1]) and not re.search(r"\b(?:script|copy|brief|outline)s?\b",s,re.I):
            number, kind = media.groups()
            kind = "video" if re.search(r"video|motion",media[0],re.I) else "image" if kind or "image" in media[0].lower() else None
            matching = [j for j in jobs.values() if not kind or j.get("kind")==kind]
            count = int(number) if number and number.isdigit() and len(number)<5 else ("zero one two three four five six".split().index(number.lower()) if number and not number.isdigit() else len(matching))
            if not matching or len(matching)!=count or any(j.get("status")!="done" or not (j.get("url") or j.get("file")) for j in matching):
                changed = True
                out.append("I can’t confirm all the requested files are ready. " + ("Check the render cards for progress. " if jobs else ""))
                continue
        if not miss: out.append(s); continue
        missing += [m for m in miss if m not in missing]
    if not missing: return "".join(out).rstrip() if changed else text
    t = re.sub(r"[ \t]+\n", "\n", "".join(out)).strip()
    t = re.sub(r"\n{3,}", "\n\n", t)
    names = " or ".join(missing)
    return (t + "\n\n" if t else "") + f"No {names} was made in this reply. Say \"make the {missing[0]}\" and I'll build it."
