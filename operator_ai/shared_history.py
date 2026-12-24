"""A6.3: "you told me", "we discussed" and "your spot is confirmed" are facts about this member's past. They stay only when this member's own
chat, saved memory, profile or client notes hold them. A teaching example ("we discussed your Spanish coaching offer") is about someone else.

Rules only, no model. The records are read only when a reply makes such a claim."""
import re

from .web_match import words

_WHO = r"(?:you(?:['’]ve| have| had)?\s+(?:already\s+|also\s+|just\s+)?(?:said|told\s+me|mentioned|shared|explained|described)|we(?:['’]ve| have| had)?\s+(?:already\s+|also\s+)?(?:discussed|talked\s+(?:about|through)|spoke\s+about|agreed|went\s+over|covered))"
_WHEN = r"(?:(?:in|on|from|during|at)\s+(?:our|your)\s+(?:last|previous|earlier|first|recent)\s+(?:chat|call|conversation|session|meeting)|last\s+time(?:\s+we\s+(?:spoke|talked|chatted|met))?|when\s+we\s+(?:last\s+)?(?:spoke|talked|met|chatted))"
LEAD = re.compile(rf"^(\W*)(?:(?:as|like)\s+{_WHO}(?:\s+(?:earlier|before|previously|last\s+time|{_WHEN}))?|{_WHEN})\s*,\s*", re.I)
SAID = re.compile(rf"\b{_WHO}\s+(?:that\s+)?(?P<what>[^.?!\n]+)", re.I)
PAST = re.compile(rf"\b{_WHEN}\b", re.I)
STATUS = re.compile(r"\byour\s+(?P<what>spot|seat|place|slot|booking|call|session|application|interview)\s+(?:is|isn['’]?t|is\s+not|has(?:n['’]?t)?(?:\s+not)?(?:\s+been)?|was)\s+(?:(?:not|now|still|already|yet|been|all)\s+){0,3}(?:confirmed|reserved|booked|held|secured|approved|cancelled)\b", re.I)
THEIRS = re.compile(r"\b[Yy]our\s+(?P<what>(?:[\w&-]+\s+){1,5}?)(?:offers?|programmes?|programs?|courses?|packages?|memberships?|services)\b")
EVENT = re.compile(r"\b(?:your|the)\s+(?:last|previous|most\s+recent|recent|first)\s+(?P<what>webinar|launch|campaign|workshop|challenge|live\s+event|masterclass)\b", re.I)   # B9: "your last webinar did well"
_ABOUT_THEM = re.compile(r"(?:your\s+(?:[\w&'’-]+\s+){1,4}?(?:is|isn['’]?t|was|wasn['’]?t|are|were|had|has|have|got|made|did|sold|closed|hit|brought|costs?|earned|runs?|ran)|you(?:['’]ve|['’]re|\s+(?:had|have|are|were|got|made|sold|closed|hit|ran|run|charge|charged|sell|earned|earn|did)))\b(?!\s+to\b)", re.I)
_LOOSE = re.compile(r"\b(?:if|once|when|whether|unless|until|in case)\s+(?:you|we)\b|\b(?:tell|ask|remind|say\s+to|email|text|send)\s+(?:them|him|her|the)\b", re.I)


def records(user, tid, client_id=None):
    """(what this member said or saved, that plus our own replies in this chat and saved chat recaps). Same workspace database, username,
    thread and client. Our own replies back "we discussed", never "you told me": one invention must not prove the next."""
    from . import db, member_context, member_memory
    said, ours = [], []
    for r in db.q("SELECT role, text FROM messages WHERE thread_id=? AND COALESCE(text,'')<>''", (tid,)) if tid else []: (said if r["role"] == "user" else ours).append(r["text"])
    if user:
        for r in [] if client_id else member_memory.list_(user, limit=400): (said if r["kind"] in member_memory.MEMBER_SAID else ours).append(r["text"] or "")
        said.append(str(member_context._client(user, client_id) if client_id else member_context.profile(user)))
    return "\n".join(said), "\n".join(said + ours)


def _held(what, text):
    """Enough of the telling words are on record. None when there are no telling words to look for."""
    need = words(what)
    if not need: return None
    return len(need & words(text)) * 3 >= len(need)


def fix(sentence, texts, first=False):
    """The sentence, the sentence without its invented lead-in, or '' when the claim itself is invented. `first`: this chat is the only one there is."""
    s = sentence; said, text = texts
    if s.rstrip().endswith("?") or _LOOSE.search(s): return s
    m = STATUS.search(s)
    if m and not re.search(rf"\b{m['what']}s?\b[^.?!\n]{{0,60}}\b(?:confirm|reserv|booked|held|secur|approv|cancel)|\b(?:confirm|reserv|booked|secur|approv|cancel)\w*\b[^.?!\n]{{0,60}}\b{m['what']}s?\b", text, re.I): return ""
    m = THEIRS.search(s)
    if m:
        from .agent_deep_research import _NOT_PERSON, _term
        named = [w for w in re.findall(r"[A-Z][\w&-]+", m["what"]) if not _NOT_PERSON.match(w) and not _term(w)]
        if named and not any(re.search(rf"(?<!\w){re.escape(w)}", text, re.I) for w in named): return ""
    m = EVENT.search(s)
    if m and not re.search(r"\b(?:if|any|ever|unless|send|invite|email)\b", s, re.I) and not re.search(rf"\b{m['what'].split()[-1]}", said, re.I):
        lead = re.match(rf"\W*(?:after|since|based\s+on|following|from|given)\b[^,\n]*{re.escape(m[0])}[^,\n]*,\s*", s, re.I)
        return s[lead.end():][:1].upper() + s[lead.end():][1:] if lead else ""
    lead = LEAD.match(s)
    if lead:
        rest = s[lead.end():]
        if first and PAST.search(lead[0]) and re.match(r"(?:we|you)\b(?!\s+(?:can|should|could|need|want|will|have to)\b)", rest, re.I): return ""   # "in our last call, we set the plan": there was no last call
        if (first and PAST.search(lead[0])) or not _held(rest, said if re.search(r"\byou\b|\byou['’]", lead[0], re.I) else text):
            if _ABOUT_THEM.match(rest) and not _held(rest, said): return ""   # "As you told me, your webinar had 90 people": without the lead-in it is still a made-up fact
            s = lead[1] + rest[:1].upper() + rest[1:]
        return s
    m = SAID.search(s)
    if m and _held(m["what"], said if m[0].lower().startswith("you") else text) is False: return ""
    if first and PAST.search(s): return ""
    return s
