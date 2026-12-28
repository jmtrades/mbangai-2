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


def asks_past(text):
    """"What did we discuss in our last call?": they want what was said before, so only a record can answer."""
    return next((m[0] for part in re.split(r"(?<=[.!?\n])\s*", text or "") for m in [ASKS.search(part)] if m and _EARLIER.search(part)), "")


def call_recall_only(ask):
    """Only a private call can ground a direct question about that call.
    Mixed requests still go through the per-claim check at completion.
    """
    text = (ask or "").strip().rstrip("?.!")
    return bool(asks_past(text) and _CALL.search(text)
                and re.match(r"(?i)^(?:remind|recap|summari[sz]e|(?:what|which)\b(?:\s+[\w-]+){0,4}"
                             r"\s+(?:did|was|were|had)\b)", text)
                and not re.search(r"(?i)[?!;\n]|\.\s|\b(?:and|also|then)\b", text))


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
    return bool(WHEN_WE.search(s) or OURS.search(s) or re.search(
        r"\b(?:as|like|structure|deal|plan|offer|framework|strategy|system|terms|arrangement|model|copy|campaign)\s+"
        r"we\s+(?:agreed|discussed|modelled|modeled|built|designed|decided|planned)\b", s, re.I))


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


# "the structure we modelled", "as we agreed", "what we planned": earlier work together, said without a time. Item 5 (live t=90)
_VERBED = (r"(?:discussed|talked\s+(?:about|through)|went\s+(?:over|through)|agreed(?:\s+on)?|settled\s+on|decided(?:\s+on)?|chose|modell?ed|mapped(?:\s+out)?|built(?:\s+out)?|set\s+up|planned(?:\s+out)?|worked\s+out|"
           r"designed|priced(?:\s+up)?|outlined|sketched(?:\s+out)?|drafted|laid\s+out|came\s+up\s+with|put\s+together|created|calculated|ran)")
_WE_HAVE = r"we(?:['\u2019](?:ve|d)|\s+(?:have|had|already|also|both|just|then|all))*\s+"
_SINCE = r"(?:\s+(?:together|earlier|before|previously|already|for\s+you))?"
_THING = (r"(?:plans?|structures?|offers?|prices?|pricing|funnels?|models?|numbers|figures|packages?|retainers?|deals?|strateg(?:y|ies)|frameworks?|systems?|roadmaps?|tiers?|targets?|goals?|splits?|scripts?|pages?|campaigns?|"
          r"sequences?|calendars?|approach|options?|steps|ads?|webinars?|emails?|hooks?|setup)")
OUR_WORK = re.compile(rf"(?P<art>\b(?:the|your|our|that|this|those|these)\s+)(?P<np>(?:(?!\b(?:is|are|was|were|and|or|but|we|you)\b)[^\s,;:.!?]*[^\s;:!?,.](?:\.\d[^\s,;:!?]*)?\s+){{0,7}}?{_THING})(?P<rel>\s+(?:that\s+|which\s+)?{_WE_HAVE}{_VERBED}{_SINCE})\b", re.I)
AS_WE = re.compile(rf"(?P<pre>[\s,(\u2013\u2014-]*)\b(?:just\s+|exactly\s+)?(?:as|like)\s+{_WE_HAVE}{_VERBED}{_SINCE}\b(?P<post>\s*[,)]?\s*)", re.I)
WHAT_WE = re.compile(rf"\bwhat\s+{_WE_HAVE}{_VERBED}{_SINCE}\b", re.I)
_AGREED = r"(?:discussed|talked\s+(?:about|through)|agreed(?:\s+on)?|settled\s+on|modell?ed|mapped\s+out|planned(?:\s+out)?|worked\s+out)"
WE_AGREED = re.compile(rf"^(?P<lead>\W*(?:(?:so|and|also|well|now)\s*,?\s+)?){_WE_HAVE}{_AGREED}{_SINCE}\s+(?P<np>(?P<art>an?|the|your|our|this|that)\s+(?:[^.!?\n]|\.(?=\d))*?\b{_THING}\b(?:[^.!?\n]|\.(?=\d))*)", re.I)
_SHARED = re.compile(rf"\b(?:we|you\s+and\s+i|you)\b[^.!?\n]{{0,30}}\b{_VERBED}\b", re.I)


def made(user, client_id=None):
    """What was really built here for this member, by title: "the landing page we built" is true then."""
    from . import db
    if not user: return ""
    try: return "\n".join(f"{r['skill']} {r['title']}" for r in db.q("SELECT skill, title FROM deliverables WHERE owner=? ORDER BY id DESC LIMIT 60", (user,)))
    except Exception: return ""


def _on_record(np, texts):
    text = "\n".join(t for t in texts[1:] if t); built = texts[3] if len(texts) > 3 else ""
    if not _figures(np) <= _figures(text): return False
    thing = (re.findall(_THING, np, re.I) or [""])[-1]
    telling = re.sub(rf"\b{_THING}\b", " ", np, flags=re.I)
    if re.search(rf"\b{re.escape(thing.rstrip('s'))}", built, re.I) and thing: return True
    if _held(telling, text): return True
    return not words(telling) and bool(thing) and any(_SHARED.search(s) and re.search(rf"\b{re.escape(thing.rstrip('s'))}", s, re.I) for s in re.split(r"(?<=[.!?\n])\s*", text))


def _suggest(np):
    np = np.strip()
    return ("an " if re.match(r"[aeiou]", np, re.I) else "a ") + np


def our_work(s, texts):
    """"... at the £1.5k + 10% structure we modelled" keeps the plan and loses the claim that it was worked out together before, unless this
    member's own records hold it. Advice about what to do next ("let's build the funnel", "we can model this") has no past verb and stays."""
    if not re.search(r"\bwe\b", s, re.I) or s.rstrip().endswith("?") or _LOOSE.search(s): return s
    def rel(m):
        if _on_record(m["np"], texts): return m[0]
        if _figures(m["np"]) and not re.search(rf"\b(?:{_THING})s\b$", m["np"], re.I) and not re.search(r"(?:numbers|figures|pricing)$", m["np"], re.I):
            a = _suggest(m["np"]); return a[0].upper() + a[1:] if m["art"][:1].isupper() else a
        return m["art"] + m["np"]
    out = OUR_WORK.sub(rel, s)
    text = "\n".join(t for t in texts[1:] if t)
    def held(m):   # the rest of the sentence is what was agreed: it has to be on record, and as something shared
        rest = out[:m.start()] + " " + out[m.end():]
        return _figures(rest) <= _figures(text) and bool(_held(rest, text)) and bool(_SHARED.search(text))
    def as_we(m):
        if held(m): return m[0]
        return "" if not m["post"].strip() and not re.search(r"\w", out[m.end():]) else " " if re.search(r"\w", out[:m.start()]) else m["pre"]
    new = AS_WE.sub(as_we, out)
    if new != out: new = re.sub(r"\s+([.,!?])", r"\1", new); new = re.sub(r"^(\W*)([a-z])", lambda m: m[1] + m[2].upper(), new) if out[:1].isupper() or re.match(r"\W*(?:As|Like)\b", out) else new
    out = WHAT_WE.sub(lambda m: m[0] if held(m) else ("This plan" if m[0][0] == "W" else "this plan"), new)
    m = WE_AGREED.match(out)
    if m and not _on_record(m["np"], texts):
        if not m["art"].lower().startswith("a"): return ""
        out = m["lead"] + "One option is " + out[m.start("np"):]
    return out


def _held(what, text):
    """Enough of the telling words are on record. None when there are no telling words to look for."""
    need = words(what)
    if not need: return None
    return len(need & words(text)) * 3 >= len(need)


def fix(sentence, texts, first=False):
    """The sentence, the sentence without its invented lead-in, or '' when the claim itself is invented. `first`: this chat is the only one there is."""
    s = sentence; said, text = texts[:2]
    if s.rstrip().endswith("?") or _LOOSE.search(s): return s
    # Undated relative clauses can be removed without losing the rest of the
    # proposal. A specific past conversation still needs a matching record.
    if not (WHEN_WE.search(s) or OURS.search(s) or LEAD.match(s)):
        s = our_work(s, texts)
    if not s.strip(): return ""
    # Preserve independent advice after a removable attribution. Check the remaining
    # assertion separately so a second unsupported history claim cannot slip through.
    prefix = LEAD.match(s)
    assertion = s[prefix.end():] if prefix else s
    if past_claim(assertion) and not _backed(assertion, texts, first): return ""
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


def matching_call_notes(user, question, client_id=None):
    """A recent unrelated call is not evidence for the referenced list or outreach."""
    count = re.search(r"(?i)\b(\d[\d,]*)\s+(?:cold )?(?:leads?|prospects?|contacts?)\b", question)
    yesterday = re.search(r"(?i)\byesterday\b", question)
    if yesterday:
        from datetime import date, timedelta
        wanted = date.today() - timedelta(days=1)
    for stamp, transcript in calls(user, client_id):
        if yesterday and date.fromtimestamp(stamp) != wanted:
            continue
        if count and count[1].replace(",", "") not in re.findall(r"\b\d+\b", transcript.replace(",", "")):
            continue
        if re.search(r"(?i)\b(?:leads?|prospects?|contacts?|outreach|emails?)\b", transcript):
            return True
    return False
