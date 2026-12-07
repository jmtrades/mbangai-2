"""t980u hunt: three coach-side fixes that share one place.

1. A short follow-up ("which one should I do first?", "and the second one?") is answered from the message before it. The coach used to get
   the bare words and answered a generic bottleneck question instead of the comparison it had just made.
2. A vague "help me get clients" gets a balanced plan across outreach, content and ads, fitted to the channels on the member's profile,
   not a single-channel (Meta ads) answer.
3. A rate the member never gave ("assuming a 25% close rate") is never stated as if it were theirs: it becomes a clearly labelled example."""
import re

FOLLOWUP = re.compile(
    r"^\W*(?:ok(?:ay)?\W+|so\W+|and\W+|but\W+)?(?:which|what)(?:\s+(?:one|of (?:those|these|them|the two)))\s*(?:(?:should|do|would|shall|to|is|first|then|i|we|you|u|better|best|would you)\b\s*){0,6}(?:first|start|pick|choose|do|go|better|best|begin)?\W*$"
    r"|^\W*(?:ok(?:ay)?\W+|so\W+|and\W+)?(?:what about|and|how about|why|how)\s+(?:the\s+)?(?:first|second|third|last|other|1st|2nd|3rd)\s+(?:one|option|idea|approach)\W*$"
    r"|^\W*(?:which|what)\s+(?:should|do|would)\s+(?:i|we)\s+(?:do|start|begin|pick|choose|go)(?:\s+with)?(?:\s+first)?\W*$"
    r"|^\W*(?:and\s+)?(?:why|how come)\W*$|^\W*(?:the\s+)?(?:first|second|third|last|other)\s+one\W*$|^\W*(?:ok(?:ay)?\W+)?(?:which|what) is better\W*$", re.I)


def resolve(q, last_reply):
    """The question with the message it answers attached, or q unchanged."""
    q = (q or "").strip(); last = re.sub(r"\s+", " ", str(last_reply or "")).strip()
    if not q or not last or len(q.split()) > 9 or not FOLLOWUP.match(q): return q
    return (f"{q}\n\n(This is a follow-up to your last message, which said: \u201c{last[:900]}\u201d. Answer it from that message: use the options you just "
            "compared, pick one, and say why in one or two sentences. Do not start a new topic.)")


VAGUE = re.compile(r"^\W*(?:ok(?:ay)?\W+|so\W+|hey\W+|yo\W+|pls\W+|please\W+)*(?:i\s+(?:need|want)\s+(?:to\s+)?|help\s+me\s+|can\s+you\s+help\s+me\s+|how\s+(?:do|can)\s+i\s+|"
                   r"(?:i'?m|im)\s+(?:trying|looking)\s+to\s+)?(?:get|find|win|land|attract|book|sign|bring in|add)\s+(?:me\s+|us\s+)?(?:some\s+|more\s+|new\s+|a few\s+|my first\s+)?"
                   r"(?:clients?|customers?|leads?|sales|members?|students?|patients?|buyers?|business)(?:\s+(?:fast|quickly|asap|now|this (?:week|month)|please|pls|lol))?\W*$"
                   r"|^\W*(?:ok(?:ay)?\W+|so\W+|hey\W+|yo\W+)*(?:i\s+)?(?:need|want)\s+(?:more|some|new|a few)\s+(?:clients?|customers?|leads?|sales|members?|students?|patients?|buyers?)(?:\s+(?:fast|quickly|asap|now|please|pls))?\W*$"
                   r"|^\W*(?:help\s+me\s+)?grow\s+my\s+(?:business|client list|sales)\W*$", re.I)


def channel_block(prof):
    """The member's own channels, for the balanced-plan instruction. Says plainly when none are on file."""
    prof = prof or {}
    ch = str(prof.get("channels") or "").strip()
    spend = prof.get("ad_spend"); fun = str(prof.get("funnel") or "").strip(); team = str(prof.get("team") or "").strip()
    have = []
    if ch: have.append(f"channels they use: {ch[:200]}")
    if spend: have.append(f"ad spend on file: {spend}")
    if fun: have.append(f"funnel: {fun[:100]}")
    if team: have.append(f"team: {team[:100]}")
    return "; ".join(have) or "no channels on file"


def balanced(q, prof):
    """q for a vague 'get clients' ask, with the instruction for a three-channel plan, or q unchanged."""
    if not VAGUE.match((q or "").strip()): return q
    spend = (prof or {}).get("ad_spend")
    ads = ("They already spend on ads, so ads get a real slot." if spend and str(spend).strip() not in ("0", "") else
           "No ad spend is on file, so ads come last and only once an offer is converting by hand; outreach and content come first.")
    return (f"{q}\n\n(They gave no channel. Give a balanced plan across all three ways to get clients: 1) direct outreach, 2) content, 3) paid ads. "
            f"What's on their profile: {channel_block(prof)}. {ads} Give one concrete first move for each channel with a rough weekly time or budget split, "
            "built on their own offer and buyer. Never give a single-channel answer, and don't mention a platform they don't use. Use only numbers they gave; "
            "if you need one you don't have, ask for it in one short question at the end.)")


_ASSUME = re.compile(r"\b(?P<lead>[Aa]ssuming|[Aa]ssume|[Ii]f we assume|[Ss]ay)\s+(?:(?:a|an|about|roughly|around|that you have|you have|you(?:'ve| have) got)\s+)*"
                     r"(?P<n>\d{1,3}(?:\.\d+)?)\s*%\s*(?P<k>(?:close|show|show-up|no-show|conversion|booking|opt-?in|reply|response|win|sales?)(?:\s+rate)?)", re.I)


_AT_RATE = re.compile(r"\b(?P<lead>[Aa]t)\s+(?:(?:a|an|about|roughly|around)\s+)?(?P<n>\d{1,3}(?:\.\d+)?)\s*%\s*(?P<k>close|show|show-up|conversion|booking|opt-?in|reply|response)(?P<r>\s+rate)?\b")


def label_assumptions(ans, own_text=""):
    """'Assuming a 25% close rate' with no such rate in the member's own words becomes 'if your close rate were 25% (an example only: replace it with
    your real one)'. A rate they did give is left alone."""
    if not ans or "%" not in ans: return ans
    own = set(re.findall(r"\d{1,3}(?:\.\d+)?", str(own_text or "")))
    def fix(m):
        if m.group("n") in own: return m.group(0)
        k = m.group("k"); k = k if re.search(r"rate$", k, re.I) else k + " rate"
        out = f"if your {k.lower()} were {m.group('n')}% (an example only: replace it with your real one)"
        return out[:1].upper() + out[1:] if m.group(0)[:1].isupper() else out
    def fix_at(m):   # "at 25% close you need 28 booked calls"
        if m.group("n") in own: return m.group(0)
        return f"at an example {m.group('n')}% {m.group('k').lower()} rate (replace it with your real one)"
    return _AT_RATE.sub(fix_at, _ASSUME.sub(fix, ans))


def balanced_reply(prof, sym="$"):
    """The free, no-model chat reply to a vague "help me get clients" (CORRECTIONS C-03: free, one closing question, no job, no deliverable):
    a balanced plan across outreach, content and ads, fitted to the channels on the member's profile."""
    prof = prof or {}
    offer = str(prof.get("offer") or "your offer").strip(); avatar = str(prof.get("avatar") or "the people you serve").strip()
    ch = str(prof.get("channels") or "").strip(); spend = prof.get("ad_spend")
    try: spend_n = float(str(spend).replace(",", "").replace("$", "").replace("\u00a3", "").replace("\u20ac", "")) if spend not in (None, "") else 0.0
    except ValueError: spend_n = 0.0
    where = f"on {ch[:80]}" if ch else "wherever your buyers already spend time"
    lines = [f"Here's a balanced way to get clients for your {offer}, aimed at {avatar}. It uses all three routes, in the order that pays back fastest:", ""]
    lines.append(f"1. **Outreach (start today).** Message people who are, or who know, {avatar}: past clients, warm contacts and anyone who engages with you {where}. "
                 "Short, personal, one question. Aim for a handful of real conversations a day and book calls from the replies.")
    lines.append(f"2. **Content (runs in the background).** Post a few times a week {where}: one story or lesson per post, each ending with a clear next step to message or book. "
                 "It warms people up so outreach gets easier.")
    if spend_n > 0:
        lines.append(f"3. **Ads (you already spend {sym}{spend_n:,.0f} a month).** Keep one angle running at a time and judge it on cost per booked call, not clicks.")
    else:
        lines.append("3. **Ads (last, not first).** You don't have an ad budget on file, so wait until outreach has booked a few calls and you know what makes people say yes. "
                     "Then test one small budget on one angle.")
    lines.append("")
    lines.append("I haven't assumed any rates or numbers. Tell me which to build first: DM openers, a content plan, or an ad? Or give me how many calls you book a week now "
                 "and I'll tune the split.")
    return "\n".join(lines)
