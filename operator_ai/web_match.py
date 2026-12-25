"""A6.2: is this web page about the person or business the member means? A name on its own proves nothing: "Maya, a fashion-brand coach" was
swapped for a painter with the same name, and a webinar got the synopsis of a film.

A page counts only when the name is on it AND something else the member said is on it too: their website or handle, or what the person does.
With nothing else to go on the answer is "unsure", and an unsure page is never a source for anyone's offer, price, identity or results.
Rules only, no model."""
import re

_STOP = set("a an the and or of for to in on at by with from who whom that which is are was were be been has have had do does did helps help helping their his her its our my your "
            "client clients prospect customer lead person business company brand coach coaches coaching consultant agency owner founder expert specialist called named get gets getting first "
            "new based runs run running sells sell selling offers offer teaches teach works work working people them they she he it this what want wants need needs please write make create "
            "email emails sequence ads ad copy webinar vsl funnel page landing post posts script scripts hook hooks caption captions headline headlines about more than into out up".split())
_NAME = r"[A-Z][\w'’.-]*(?:\s+(?:&\s+)?[A-Z][\w'’.-]*){0,3}"
_APPOSITION = re.compile(rf"({_NAME})\s*(?:,\s*(?=(?:an?|the|who|which|my|our|he|she|they)\b)|\(|\s-\s|\bis\s+(?=(?:an?|the|my|our)\b)|\bwho\b|\bruns?\b|\bhelps?\b|\bcoaches\b|\bteaches\b|\bsells?\b)\s*([^.?!\n)]{{3,160}})")
_POSS = re.compile(rf"({_NAME})['’]s\s+(?:\w+\s+){{0,2}}(?:webinar|offer|vsl|funnel|ads?|course|programme|program|book|launch|page|website|brand|business|event|workshop|masterclass)\b")
_FOR = re.compile(rf"\b(?:for|about)\s+(?:my\s+|our\s+)?(?:new\s+)?(?:client\s+|prospect\s+)?({_NAME})")
_SUBJECT = re.compile(rf"(?:^|[.!?\n]\s*)({_NAME})\s+(?:is|runs|helps|coaches|teaches|sells)\b")
_COPY = re.compile(r"\b(?:write|draft|create|make|build|give\s+me|generate|need|want|do|redo|rewrite|prepare|put\s+together)\b[^.?!\n]{0,60}\b(?:e-?mails?|sequence|ads?|copy|vsl|script|page|funnel|post|posts|caption|"
                   r"captions|headlines?|hooks?|dms?|messages?|bio|deck|slides|webinar|offer|sms|newsletter|carousel|proposal)\b", re.I)
_SEARCH = re.compile(r"\b(?:research|look(?:ing)?\s+(?:up|into)|google|search|find\s+out|check\s+(?:out|their|his|her|online)|dig\s+into|deep[\s-]?dive|investigate|who\s+is|online|on\s+the\s+web|from\s+(?:their|his|her)\s+(?:site|website|page|instagram)|"
                     r"competitors?|trends?|latest|news|sources?|statistics|stats)\b|https?://|\bwww\.|@\w{3,}|\b[\w-]+\.(?:com|co|io|net|org|ai|uk|me|shop|store|agency|coach|studio|example)\b", re.I)


def _stem(w):
    w = re.sub(r"['’]s$", "", w.lower())
    for end in ("ings", "ing", "ers", "er", "ies", "es", "ed", "s"):
        if w.endswith(end) and len(w) - len(end) >= 4: return w[:-len(end)]
    return w


def words(text): return {_stem(w) for w in re.findall(r"[A-Za-z][A-Za-z'’]{3,}", re.sub(r"[-/]", " ", str(text or ""))) if w.lower() not in _STOP}


def _clean(name):
    from .agent_deep_research import _NOT_PERSON
    ws = [w for w in re.sub(r"['’]s$", "", name or "").split()]
    while ws and (_NOT_PERSON.match(ws[0].strip(".,")) or ws[0].lower() in _STOP): ws = ws[1:]
    return " ".join(ws).strip(" .,'’")


def wanted(text, about="", domain=""):
    """{'name', 'about': {stems}, 'domain'} for the person or business the member names, else None."""
    from .deep_research import DOMAIN_RX, named_business, quoted_name
    t = re.sub(r"\[Attached[^\]]*\][\s\S]*", "", str(text or ""))
    names = [quoted_name(t)] + [_clean(m[1]) for rx in (_POSS, _SUBJECT, _FOR, _APPOSITION) for m in rx.finditer(t)] + [named_business(t)]
    name = next((n for n in names if n and len(n) >= 3), "")
    if not name: return None
    said = words(about)
    for m in _APPOSITION.finditer(t):
        if _clean(m[1]) == name: said |= words(m[2])
    d = DOMAIN_RX.search(t)
    return {"name": name, "about": said - words(name), "domain": (domain or (d.group(1).lower().removeprefix("www.") if d else ""))}


def fits(source, want):
    """'yes' (it is them), 'no' (a different one, or the name isn't there), 'unsure' (the name alone)."""
    url = str((source or {}).get("url") or "").lower()
    text = " ".join(str((source or {}).get(k) or "") for k in ("title", "snippet", "text", "description", "excerpt"))
    dom = want.get("domain") or ""
    if dom and re.search(rf"(?:^|[/.@]){re.escape(dom)}(?:[/?#:]|$)", url): return "yes"
    name = re.sub(r"[^a-z0-9]+", " ", want["name"].lower()).strip()
    if name not in re.sub(r"[^a-z0-9]+", " ", text.lower()) and name.replace(" ", "") not in re.sub(r"[^a-z0-9]", "", url): return "no"
    if dom and dom in text.lower(): return "yes"
    if not want["about"]: return "unsure"
    return "yes" if want["about"] & words(text + " " + re.sub(r"[-_/.]", " ", url)) else "no"


def cited(sources, answer):
    """The live web gives a title and a link per source. What it says about each is in the answer, next to its number."""
    out = []
    parts = re.split(r"(?<=[.!?])\s+(?!\[)|\n+", str(answer or ""))
    for s in sources or []:
        n = re.escape(str(s.get("n") or "")); url = str(s.get("url") or "")
        near = [p for p in parts if (n and re.search(rf"\[\[?{n}\]", p)) or (url and url in p)]
        out.append({**s, "text": " ".join(near) or str(s.get("text") or "")})
    return out


def about_client(user, text):
    """What the member saved about the client they name here: {'about', 'domain', 'name'} or {}."""
    try:
        from . import client_memory as CM
        m = CM.match_in_text(user, text)
        c = CM.get(user, m["id"]) if m else None
    except Exception: return {}
    return {"name": c["name"], **saved(c)} if c else {}


def saved(c):
    """The member's own words about a client, never what an earlier web search saved."""
    p = c.get("profile") or {}
    own = [str(v.get("user") or "") for v in p.values() if isinstance(v, dict)] + [str(n.get("text") or "") for n in p.get("notes") or [] if isinstance(n, dict)]
    site = re.sub(r"^https?://(?:www\.)?", "", str(c.get("website") or "")).split("/")[0].lower()
    return {"about": " ".join(own), "domain": "" if (p.get("research") or {}).get("found_site") else site}


def right_one(user, text, sources):
    """'' when these pages can be used for this question, else the name that couldn't be confirmed."""
    c = about_client(user, text)
    want = wanted(text, c.get("about", ""), c.get("domain", ""))
    if c and not want: want = {"name": c["name"], "about": words(c["about"]) - words(c["name"]), "domain": c["domain"]}
    if not want or not (want["about"] or want["domain"]): return ""
    got = [fits(s, want) for s in sources]
    return "" if got.count("yes") and got.count("yes") * 2 >= len(got) else want["name"]


def split(sources, want):
    """(the pages that are about them, verdict): 'yes', 'no' (someone else, or nothing) or 'unsure'."""
    got = [(s, fits(s, want)) for s in sources or [] if isinstance(s, dict)]
    good = [s for s, v in got if v == "yes"]
    if good: return good, "yes"
    return [], "unsure" if any(v == "unsure" for _, v in got) else "no"


def copy_from_their_words(text):
    """A piece of copy for a named person or business, with no request to look anything up. What the member said is the brief."""
    t = str(text or "")
    return bool(_COPY.search(t) and not _SEARCH.search(t) and wanted(t))


def without_search(calls, text, rules):
    """The planned calls without a web search the member didn't ask for. `rules()` gives the build when the search was all there was."""
    if not any(c.get("tool") in ("research", "research_run", "deep_research") for c in calls) or not copy_from_their_words(text): return calls
    kept = [c for c in calls if c.get("tool") not in ("research", "research_run", "deep_research", "browse")]
    if kept: return kept
    again = [c for c in ((rules() or {}).get("calls") or []) if c.get("tool") not in ("research", "research_run", "deep_research", "browse")]
    return again or calls


def ask(name): return f"I found pages with the name {name}, but I couldn't confirm they're about the one you mean, so I haven't used them. Send me their website or a profile link and I'll read that."


NOTE = "[From public web pages. Not confirmed as this member's or their client's own details: never use it as their offer, price, identity or results.]\n"


def label(row):
    """An earlier answer made from web pages carries that label into the prompt, so a later build can't read it as the member's facts."""
    if row.get("role") != "assistant": return row
    ev = (row.get("meta") or {}).get("events") or []
    if not any(isinstance(e, dict) and e.get("t") == "card" and e.get("kind") in ("web", "research_run", "page") for e in ev): return row
    return {**row, "text": NOTE + (row.get("text") or "")}
