"""t936u: "which connectors do I have?" / "what's connected?" is answered from this workspace's own Connections list (the cards the
Connections page shows, with their badges), never a coaching answer about networking contacts. Free, no AI, read-only."""
import re

ASK = re.compile(r"\b(?:connectors?|integrations?|my connections|connections (?:page|list|tab|in settings)|connected (?:apps?|accounts?|tools?|services?)|"
                 r"what(?:'s| is| are)? (?:currently |already )?connected|"
                 r"^\W*(?:is|are|have i got)\s+(?:my\s+|the\s+|our\s+)?[\w.&-]+(?:\s+[\w.&-]+){0,2}\s+(?:connected|linked|hooked\s+up|integrated)(?:\s+(?:yet|now|right\s+now|properly|ok(?:ay)?))?\W*$|"   # live 300: "is my stripe connected" got tracking advice
                 r"which (?:of (?:my|our) )?(?:apps?|tools?|accounts?|services?|platforms?)\b[^?.!]{0,40}\b(?:connect|integrat|link))", re.I)
NOT_THIS = re.compile(r"\b(?:prospects?|leads?|referrals?|introductions?|intros?|warm|network(?:ing)?|linkedin connections|connect with (?:people|prospects|clients))\b", re.I)
SHOW = re.compile(r"\b(?:which|what|show|list|do i have|have i|can i|are|is|available|connected|see)\b", re.I)


def asks(text):
    t = str(text or "").strip()
    return bool(t) and len(t) < 300 and bool(ASK.search(t)) and bool(SHOW.search(t)) and not NOT_THIS.search(t)


def _short(label):
    """'Meta Ads (run ads: launch, monitor, pause, scale)' -> 'Meta Ads'; 'Microsoft 365 (Outlook mail)' keeps its short qualifier."""
    s = str(label or "").strip()
    if _scrubbed(s): return "Funnel builder"   # t936u: the member-facing brand filter turned "ClickFunnels" into "the programme" in this list
    m = re.match(r"^(.*?)\s*\((.*)\)\s*$", s)
    return (m.group(1) if len(m.group(2)) > 20 else f"{m.group(1)} ({m.group(2)})") if m else s


def _scrubbed(name):
    try:
        from .runtime import BRAND_SCRUB, SOURCE_SCRUB
        return bool(BRAND_SCRUB.search(name) or SOURCE_SCRUB.search(name))
    except Exception: return False


def _page_cards():
    """The same list GET /api/owner/connections returns (status(for_member=None)), so this answer can't drift from the page."""
    from . import connections
    return connections.status(for_member=None)


def _badge(c):
    b = c.get("badge")
    if isinstance(b, dict):
        return str(b.get("state") or ""), str(b.get("text") or "")
    t = str(b or "")
    if t.startswith("Connected"): return "connected", t
    if t.startswith("Saved"): return "untested", t
    if t.startswith("Error"): return "error", t[7:].strip()
    return "", t


def _ready(c):
    if "ready" in c: return bool(c.get("ready"))
    return _badge(c)[0] in ("connected", "untested", "error")


def _soon(c):
    """Mirror Connections.unavailable, including channels pending registration."""
    if _ready(c):
        return False
    k = c.get("connect") or {}
    if k.get("available") is False and k.get("status_text") == "Coming soon":
        return True
    if k.get("kind", "key") == "key":
        return k.get("available") is False
    return not (k.get("available") or c.get("private") or k.get("alt_key"))


def _name(c):
    return _short(c.get("title") or c.get("label"))


def answer(cards=None):
    if cards is None:
        cards = _page_cards()
    cards = [c for c in cards if not c.get("platform")]
    on, saved, err, can, soon = [], [], [], [], []
    for c in cards:
        st, txt = _badge(c)
        if _ready(c):
            if st == "connected": on.append(c)
            elif st in ("error", "reconnect"): err.append((c, txt))
            else: saved.append(c)
            continue
        (soon if _soon(c) else can).append(c)
    lines = []
    if on: lines.append("Connected right now: " + ", ".join(_name(c) for c in on) + ".")
    else: lines.append("None of your accounts are connected yet.")
    if saved: lines.append("Saved but not tested yet: " + ", ".join(_name(c) for c in saved) + ".")
    if err: lines.append("Needs attention: " + "; ".join(f"{_name(c)} ({t})" for c, t in err) + ".")
    if can:
        groups = {}
        for c in can:
            groups.setdefault(c.get("group") or "Other", [])
            n = _name(c)
            if n not in groups[c.get("group") or "Other"]: groups[c.get("group") or "Other"].append(n)
        lines.append("\nYou can connect these accounts now.")
        for g, names in groups.items(): lines.append(f"- {g}: {', '.join(names)}")
    if soon:
        lines.append("\nThese aren't ready to connect yet. Coming soon")
        buckets, order = {}, []
        for c in soon:
            r = str((c.get("connect") or {}).get("reason") or "We're finishing setup with this provider.")
            if r not in buckets:
                buckets[r] = []; order.append(r)
            n = _name(c)
            if n not in buckets[r]: buckets[r].append(n)
        for r in order:
            lines.append(f"- {', '.join(buckets[r])}: {r}")
    lines.append("\nConnect or disconnect them in Connections. Each test is a single read, and nothing is sent, posted or bought "
                 "without your approval.")
    return "\n".join(lines)


_ONE = re.compile(r"^\W*(?:is|are|have i got)\s+(?:my\s+|the\s+|our\s+)?([\w.&-]+(?:\s+[\w.&-]+){0,2}?)\s+(?:account\s+)?(?:connected|linked|hooked\s+up|integrated)\b", re.I)


def one(text, cards=None):
    """Live 300: "is my stripe connected" is answered for Stripe first, read from the same Connections list. '' when no card has that name."""
    m = _ONE.match(str(text or "").strip())
    if not m: return ""
    want = re.sub(r"[^a-z0-9]", "", m.group(1).lower())
    if want in ("ghl", "highlevel", "gohighlevel", "leadconnector"): want = "crm"
    if len(want) < 3: return ""
    if cards is None: cards = _page_cards()
    for c in [c for c in cards if not c.get("platform")]:
        n = _name(c); key = re.sub(r"[^a-z0-9]", "", n.lower())
        if want in key or (len(key) >= 4 and key in want):
            st, txt = _badge(c)
            if _ready(c):
                if st == "connected": return f"{n}: yes, it's connected."
                if st in ("error", "reconnect"): return f"{n}: needs attention ({txt})."
                return f"{n}: saved but not tested yet."
            return f"{n}: no, it's not connected yet." + (" Coming soon. It isn't ready to connect yet." if _soon(c) else " You can connect it in Connections.")
    return f"I can't see {m.group(1).strip().title()} in your Connections list, so it isn't connected."


def route(text):
    if not asks(text): return None
    try:
        cards = _page_cards()
        first = one(text, cards)
        return {"action": "reply", "reply": (first + "\n\n" if first else "") + answer(cards)}
    except Exception: return None
