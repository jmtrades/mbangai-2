"""A6.3: "you told me", "we discussed" and "your spot is confirmed" are facts about this member's past. They stay only when this member's own
chat, saved memory, profile or client notes hold them. A teaching example ("we discussed your Spanish coaching offer") is about someone else.

Rules only, no model. The records are read only when a reply makes such a claim."""
import json
import re
import time

from .web_match import words

_WHO = r"(?:you(?:['’]ve| have| had)?\s+(?:already\s+|also\s+|just\s+)?(?:said|told\s+me|mentioned|shared|explained|described)|we(?:['’]ve| have| had)?\s+(?:already\s+|also\s+)?(?:discussed|talked\s+(?:about|through)|spoke\s+about|agreed|went\s+over|covered))"
_WHEN = r"(?:(?:in|on|from|during|at)\s+(?:our|your)\s+(?:last|previous|earlier|first|recent)\s+(?:chat|call|conversation|session|meeting)|last\s+time(?:\s+we\s+(?:spoke|talked|chatted|met))?|when\s+we\s+(?:last\s+)?(?:spoke|talked|met|chatted))"
_TALK = r"(?:chat|call|conversation|session|meeting)"
# "in the last call", "on the previous call", "last time": a shared past only when "we" did something in it. "On the last call, ask for the sale" is advice.
_ANY_WHEN = rf"(?:(?:in|on|from|during|at|over)\s+(?:our|your|the|that)?\s*(?:very\s+)?(?:last|previous|earlier|prior|recent|most\s+recent)\s+(?:[\w-]+\s+)?{_TALK}|(?:the\s+)?last\s+(?:time|{_TALK})|{_WHEN})"
_WE_DID = r"\bwe(?:['’](?:ve|d)|\s+(?:have|had|also|both|already|just|then|all))*\s+(?:(?!need|feed|speed|proceed|exceed|succeed)\w+ed|went|spoke|set|said|made|chose|built|ran|got|left|put|found|did|were|dug|drew)\b"
OURS = re.compile(rf"\b(?:our|the)\s+(?:last|previous|most\s+recent)\s+{_TALK}\s+(?:was\s+(?:about|on|spent)|covered|focused|centred|centered|went|looked|dealt|ended)\b", re.I)
WHEN_WE = re.compile(rf"(?=.*{_WE_DID})(?=.*\b{_ANY_WHEN}\b)", re.I | re.S)
_CALL = re.compile(r"\b(?:calls?|sessions?|meetings?)\b", re.I)
# the question itself: "what did we discuss in our last call?" is about the past and proves nothing about it
ASKS = re.compile(rf"\b(?:what|which|where|remind|recap|summar\w+|remember|recall|tell\s+me)\b[^.!?\n]{{0,60}}\b(?:we|you\s+and\s+i|us)\b[^.!?\n]{{0,60}}|\b(?:recap|summar\w+|notes?|what\s+happened|what\s+was\s+said|remind\s+me)\b[^.!?\n]{{0,40}}\b(?:our|the|my)\s+(?:last|previous|earlier|most\s+recent)\s+{_TALK}\b", re.I)
_EARLIER = re.compile(rf"\b(?:last|previous|earlier|prior|most\s+recent)\s+(?:[\w-]+\s+)?(?:{_TALK}|time|week|month)\b|\bon\s+(?:our|the)\s+call\b|\byesterday\b", re.I)
NO_RECORD = "I don't have a record of an earlier call with you. If you paste notes from it, I'll pick up from there."
_SAYS_NONE = re.compile(r"\b(?:don['’]t|do not|no|haven['’]t|can['’]t|cannot|without)\b[^.!?\n]{0,40}\b(?:records?|notes?|recordings?|transcripts?|access|see|find|earlier\s+call|previous\s+call)\b", re.I)
_MONEY = re.compile(r"[£$€]\s?\d[\d,]*(?:\.\d+)?\s?(?:k|m|bn)?\b|\b\d[\d,]*(?:\.\d+)?\s?(?:k|m|bn|%)", re.I)
LEAD = re.compile(rf"^(\W*)(?:(?:as|like)\s+{_WHO}(?:\s+(?:earlier|before|previously|last\s+time|{_ANY_WHEN}))?|{_WHEN})\s*,\s*", re.I)
SAID = re.compile(rf"\b{_WHO}\s+(?:that\s+)?(?P<what>[^.?!\n]+)", re.I)
_NOT_PAST = re.compile(r"\blast\s+time\s+(?:you|they|someone|anyone)\s+(?!\w+ed\b|ran\b|spoke\b|did\b|had\b|were\b|went\b|said\b|told\b|sent\b|made\b|sold\b|got\b|spent\b)\w+", re.I)   # "the last time you raise the price": advice
PAST = re.compile(rf"\b{_WHEN}\b", re.I)
STATUS = re.compile(r"\byour\s+(?P<what>spot|seat|place|slot|booking|call|session|application|interview)\s+(?:is|isn['’]?t|is\s+not|has(?:n['’]?t)?(?:\s+not)?(?:\s+been)?|was)\s+(?:(?:not|now|still|already|yet|been|all)\s+){0,3}(?:confirmed|reserved|booked|held|secured|approved|cancelled)\b", re.I)
THEIRS = re.compile(r"\b[Yy]our\s+(?P<what>(?:[\w&-]+\s+){1,5}?)(?:offers?|programmes?|programs?|courses?|packages?|memberships?|services)\b")
EVENT = re.compile(r"\b(?:your|the)\s+(?:last|previous|most\s+recent|recent|first)\s+(?P<what>webinar|launch|campaign|workshop|challenge|live\s+event|masterclass)\b", re.I)   # B9: "your last webinar did well"
_ABOUT_THEM = re.compile(r"(?:your\s+(?:[\w&'’-]+\s+){1,4}?(?:is|isn['’]?t|was|wasn['’]?t|are|were|had|has|have|got|made|did|sold|closed|hit|brought|costs?|earned|runs?|ran)|you(?:['’]ve|['’]re|\s+(?:had|have|are|were|got|made|sold|closed|hit|ran|run|charge|charged|sell|earned|earn|did)))\b(?!\s+to\b)", re.I)
_LOOSE = re.compile(r"\b(?:if|once|when|whether|unless|until|in case)\s+(?:you|we)\b|\b(?:tell|ask|remind|say\s+to|email|text|send)\s+(?:them|him|her|the)\b", re.I)


# v7 item 5: "the structure we modelled", "as we agreed", "what we planned": shared work with no time word. "Let's build the funnel" and "we can model
# this together" are about what comes next, so only a finished verb counts.
_DID = (r"(?:modell?ed|built|mapped(?:\s+out)?|set\s+(?:up|out)|planned(?:\s+out)?|worked\s+(?:out|through)|designed|agreed(?:\s+(?:on|to))?|discussed|sketched(?:\s+out)?|drafted|laid\s+out|outlined|"
        r"put\s+together|settled\s+on|decided(?:\s+on)?|calculated|came\s+up\s+with|landed\s+on|locked\s+in|costed|scoped(?:\s+out)?|priced(?:\s+(?:up|out))?|talked\s+(?:about|through)|went\s+(?:over|through)|covered)")
_WE = r"we(?:['\u2019](?:ve|d)|\s+(?:have|had))?\s+(?:(?:already|both|just|also|then|all|previously|originally|first|initially)\s+)*"
_AFTER = r"(?:\s+(?:together|earlier|before|previously|above|already|last\s+(?:time|week|month)|for\s+you|with\s+you))*"
_THING = (r"(?:plans?|structures?|offers?|pric(?:e|es|ing)|funnels?|models?|numbers?|figures?|maths?|sums?|deals?|packages?|tiers?|terms|strateg(?:y|ies)|roadmaps?|budgets?|targets?|splits?|retainers?|"
          r"schedules?|calendars?|systems?|process(?:es)?|sequences?|campaigns?|scripts?|steps|goals?|projections?|forecasts?|breakdowns?|rev(?:enue)?[- ]shares?|setups?|approach(?:es)?|options?|angles?)")
WORK = re.compile(rf"\b(?P<det>the|our|your|that|this|those|these)\s+(?P<np>(?:[^\s.,;:!?]+(?:[.,]\d+[^\s.,;:!?]*)?\s+){{0,7}}?(?P<thing>{_THING}))\s+(?:(?:that|which)\s+)?{_WE}{_DID}{_AFTER}(?![\w-])", re.I)
WORK_AS = re.compile(rf"(?:,\s*)?\b(?:just\s+)?(?:as|like|the\s+way)\s+{_WE}{_DID}{_AFTER}(?![\w-])(?:\s*,)?", re.I)
WORK_WHAT = re.compile(rf"\bwhat\s+{_WE}{_DID}{_AFTER}(?![\w-])(?P<be>\s+(?:is|was|were)\b)?", re.I)
# "First we set up the funnel" is a step to take; "we've set up the funnel" says it was done
WORK_MAIN = re.compile(rf"\b(?<!once )(?<!if )(?<!when )(?<!until )(?<!after )(?<!before )(?!we\s+(?:set|put)\b){_WE}{_DID}\s+(?:a|an|the|your|our|this|that|these|those)\s+(?:[^\s.,;:!?]+(?:[.,]\d+[^\s.,;:!?]*)?\s+){{0,6}}?(?P<thing>{_THING})\b", re.I)
WORKED = (WORK, WORK_AS, WORK_WHAT, WORK_MAIN)
_JOINT = re.compile(rf"\b(?:{_DID}|modell?ing|agree|plan|plans|decided?|chose|picked)\b", re.I)
_STEMS = lambda w: re.escape(re.sub(r"(?:ies|es|s|ing|e|y)$", "", w.lower()))


def _work_held(thing, s, texts):
    """This member's own words, a saved call or something made for them hold the thing "we" are said to have worked out, and every figure in it."""
    said, text, *more = texts
    made = more[1] if len(more) > 1 else ""
    if not _figures(s) <= _figures("\n".join((text, made))): return False
    if not thing: return any(_JOINT.search(p) and _held(s, p) for p in re.split(r"(?<=[.!?\n])\s*", text) if p.strip())
    rx = re.compile(rf"\b{_STEMS(thing)}\w*", re.I)
    return bool(rx.search(made) or (more and rx.search(more[0]))) or any(rx.search(p) and _JOINT.search(p) for p in re.split(r"(?<=[.!?\n])\s*", said))


def _plural(thing): return bool(re.search(r"(?:[^s]s|ing|maths?)$", thing, re.I)) and not re.search(r"process$", thing, re.I)


def worked(s, texts):
    """The sentence without a "we built / modelled / agreed it" that no record holds: the plan stays, as a suggestion. "" when the claim is all there is."""
    if not any(rx.search(s) for rx in WORKED): return s
    m = WORK_MAIN.search(s)
    if m and not WORK.search(s) and not _work_held(m["thing"], s, texts): return ""   # "We agreed a £10k price.": nothing else in it
    label = False
    for _ in range(4):
        m = WORK.search(s)
        if not m or _work_held(m["thing"], m[0], texts): break
        np, start = m["np"], not re.search(r"\w", s[:m.start()])
        if _plural(m["thing"]): new = f"example {np}"
        elif start: new = f"one possible {np}"
        else:
            new = ("an " if re.match(r"[aeio]|u(?!ni|s)|8|11|18", np, re.I) else "a ") + np; label = True
        s = s[:m.start()] + (new[0].upper() + new[1:] if start else new) + s[m.end():]
    m = WORK_WHAT.search(s)
    if m and not _work_held("", s, texts):
        if not m["be"]: return ""
        s = s[:m.start()] + ("One option is" if not re.search(r"\w", s[:m.start()]) else "one option is") + s[m.end():]
    m = WORK_AS.search(s)
    if m and not _work_held("", s, texts):
        before, after = s[:m.start()], s[m.end():]
        if re.search(r"\w", before): s = before.rstrip() + ("" if re.match(r"\s*[.!?,;:]|\s*$", after) else " ") + after.lstrip(" ")
        else: s = before + after.lstrip()[:1].upper() + after.lstrip()[1:]
        if _figures(s) - _figures(texts[1]): return ""   # the figure came with the made-up agreement
    if label and not re.search(r"\bexample|\?[\s\"'\u201d*_)]*$", s, re.I): s = re.sub(r"([.!:]?[\s\"'\u201d*_)]*)$", r", for example\1", s, count=1)
    return s if re.search(r"\w", s) else ""


def made_for(user, tid):
    """Titles of what was really built for this member: those are things "we" made."""
    from . import db, member_memory
    out = [r["text"] or "" for r in member_memory.list_(user, ["deliverable"], 60)] if user else []
    for r in db.q("SELECT meta FROM messages WHERE thread_id=? AND role='assistant' AND meta LIKE '%deliverable%' ORDER BY id DESC LIMIT 20", (tid,)) if tid else []:
        out += re.findall(r'"title": "([^"]{2,120})"', r["meta"] or "")
    return "\n".join(out)


def asks_past(text):
    """"What did we discuss in our last call?": they want what was said before, so only a record can answer."""
    return next((m[0] for part in re.split(r"(?<=[.!?\n])\s*", text or "") for m in [ASKS.search(part)] if m and _EARLIER.search(part)), "")


def calls(user, client_id=None):
    """[(when, what was said)] for this member's saved calls with us, newest first. Both sides: a transcript is a record of the call."""
    from . import db
    out = []
    if not user or client_id: return out
    def lines(raw):
        try: rows = json.loads(raw or "[]")
        except (TypeError, ValueError): return str(raw or "")
        return "\n".join(str(r.get("text") or "") for r in rows if isinstance(r, dict)) if isinstance(rows, list) else ""
    have = {r["name"] for r in db.q("SELECT name FROM sqlite_master WHERE type='table' AND name IN ('voice_sessions','voice_calls','member_calls')")}
    for t in have & {"voice_sessions", "voice_calls"}:
        out += [(r["started"] or 0, lines(r["transcript"])) for r in db.q(f"SELECT started, transcript FROM {t} WHERE username=? ORDER BY started DESC LIMIT 20", (user,))]
    if "member_calls" in have and any(c["name"] == "thread_id" for c in db.q("PRAGMA table_info(member_calls)")):
        for r in db.q("SELECT created, thread_id FROM member_calls WHERE username=? AND thread_id IS NOT NULL ORDER BY created DESC LIMIT 20", (user,)):
            out.append((r["created"] or 0, "\n".join(m["text"] or "" for m in db.q("SELECT text FROM messages WHERE thread_id=? ORDER BY id", (r["thread_id"],)))))
    return sorted((c for c in out if c[1].strip()), key=lambda c: -c[0])


def records(user, tid, client_id=None):
    """(what this member said or saved, that plus their saved calls, the calls alone). Same workspace database, username, thread and client.
    Our own replies are in none of them: something we made up once must not prove itself the next time."""
    from . import db, member_context, member_memory
    said = []
    for r in db.q("SELECT text FROM messages WHERE thread_id=? AND role='user' AND COALESCE(text,'')<>''", (tid,)) if tid else []:
        said.append("\n".join(p for p in re.split(r"(?<=[.!?\n])\s*", r["text"]) if not asks_past(p)))
    if user:
        for r in [] if client_id else member_memory.list_(user, limit=400):
            if r["kind"] in member_memory.MEMBER_SAID: said.append(r["text"] or "")
        said.append(str(member_context._client(user, client_id) if client_id else member_context.profile(user)))
    spoken = [t for _, t in calls(user, client_id)]
    return "\n".join(said), "\n".join(said + spoken), "\n".join(spoken)


def _figures(text):
    return {re.sub(r"[\s,£$€]", "", m[0]).lower() for m in _MONEY.finditer(text or "")}


def past_claim(s):
    """Says what "we" did in an earlier call or chat."""
    return bool(WHEN_WE.search(s) or OURS.search(s))


def _backed(s, texts, first):
    """An earlier call is backed by a saved call; an earlier chat by what the member said or saved. Every figure in the claim has to be there too."""
    said, text, *spoken = texts
    call = bool(_CALL.search(s))
    if first and not (spoken and spoken[0]): return False
    if spoken and call: text = spoken[0]
    if not text.strip(): return False
    held = _held(re.sub(rf"\b{_ANY_WHEN}\b", " ", s, flags=re.I), text)
    return held is not False and _figures(s) <= _figures(text)


def recall(text, ask, spoken):
    """What they asked for about an earlier call, from the record: the reply when it already covers it, else the last saved call in their own
    words, else that there is no record. Never a guess. `spoken`: calls()."""
    q = asks_past(ask)
    if not q or not (_CALL.search(q) or _CALL.search(ask[ask.find(q):ask.find(q) + len(q) + 60])): return text
    if any(past_claim(s) for s in re.split(r"(?<=[.!?\n])\s*", text)): return text   # it passed the check above, so the record holds it
    if not spoken: return text if _SAYS_NONE.search(text) else (text.rstrip() + "\n\n" + NO_RECORD).strip()
    when, said = spoken[0]
    points = [re.sub(r"\s+", " ", x).strip()[:220] for x in said.split("\n") if len(x.split()) > 3][:4]
    if not points: return text
    day = time.strftime("%d %b", time.localtime(when)).lstrip("0") if when else ""
    return (text.rstrip() + f"\n\nFrom your last saved call{' on ' + day if day else ''}:\n" + "\n".join("- " + p for p in points)).strip()


def _held(what, text):
    """Enough of the telling words are on record. None when there are no telling words to look for."""
    need = words(what)
    if not need: return None
    return len(need & words(text)) * 3 >= len(need)


def fix(sentence, texts, first=False):
    """The sentence, the sentence without its invented lead-in, or '' when the claim itself is invented. `first`: this chat is the only one there is."""
    s = sentence; said, text = texts[:2]
    if s.rstrip().endswith("?") or _LOOSE.search(s): return worked(s, texts) if WORK.search(s) else s
    if past_claim(s) and not _backed(s, texts, first): return ""
    s = worked(s, texts)
    if not s: return ""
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
            if _figures(rest) - _figures(said): return ""   # "As we discussed, your £37k target...": the figure came with the invention
            s = lead[1] + rest[:1].upper() + rest[1:]
        return s
    m = SAID.search(s)
    if m and _held(m["what"], said if m[0].lower().startswith("you") else text) is False: return ""
    if first and PAST.search(_NOT_PAST.sub(" ", s)) and not (len(texts) > 2 and texts[2]): return ""
    return s
