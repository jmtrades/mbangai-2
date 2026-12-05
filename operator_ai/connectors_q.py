"""t936u: "which connectors do I have?" / "what's connected?" is answered from this workspace's own Connections list (the cards the
Settings > Connections page shows, with their badges), never a coaching answer about networking contacts. Free, no AI, read-only."""
import re

ASK = re.compile(r"\b(?:connectors?|integrations?|my connections|connections (?:page|list|tab|in settings)|connected (?:apps?|accounts?|tools?|services?)|"
                 r"what(?:'s| is| are)? (?:currently |already )?connected|which (?:apps?|tools?|accounts?|services?|platforms?)\b[^?.!]{0,40}\b(?:connect|integrat|link))", re.I)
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


def answer(cards=None):
    if cards is None:
        from . import connections
        cards = connections.status()
    cards = [c for c in cards if not c.get("platform")]
    on = [c for c in cards if str(c.get("badge") or "").startswith("Connected")]
    saved = [c for c in cards if str(c.get("badge") or "").startswith("Saved")]
    err = [c for c in cards if str(c.get("badge") or "").startswith("Error")]
    lines = []
    if on: lines.append("Connected right now: " + ", ".join(_short(c.get("title") or c.get("label")) for c in on) + ".")
    else: lines.append("None of your accounts are connected yet.")
    if saved: lines.append("Saved but not tested yet: " + ", ".join(_short(c.get("title") or c.get("label")) for c in saved) + ".")
    if err: lines.append("Needs attention: " + "; ".join(f"{_short(c.get('title') or c.get('label'))} ({str(c.get('badge'))[7:].strip()})" for c in err) + ".")
    groups = {}
    for c in cards:
        if c in on: continue
        groups.setdefault(c.get("group") or "Other", [])
        n = _short(c.get("title") or c.get("label"))
        if n not in groups[c.get("group") or "Other"]: groups[c.get("group") or "Other"].append(n)
    if groups:
        lines.append("\nYou can connect:")
        for g, names in groups.items(): lines.append(f"- {g}: {', '.join(names)}")
    lines.append("\nConnect or disconnect them in Settings > Connections. Each test is a single read, and nothing is sent, posted or bought "
                 "without your approval.")
    return "\n".join(lines)


def route(text):
    if not asks(text): return None
    try: return {"action": "reply", "reply": answer()}
    except Exception: return None
