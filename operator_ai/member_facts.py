"""Audit of 596beae5, items 10 and 11: what a reply, a deliverable or a queued draft may say about the member, their material and
the people in their leads list comes from stored facts only.

Stored facts are: the workspace profile (member_context.profile), what the member typed or uploaded in this chat and their saved
memory (story_guard.MEMBER_TEXT), and, for a lead, that lead's own record. This module adds no second story guard: first-person
experience claims go through business_fit.first_person (extended for "we've solved it for hundreds of patients") and invented
stories stay with story_guard. It adds the three checks nothing covered:

  item 10  a claim that the text "pulls directly from your blog" / uses "the tips you shared" when no blog, link, file or pasted text
           was ever given; a message to a lead that refers to "the details I sent over" when nothing has been sent to them; a named
           offer ("our back pain relief programme") the profile does not have.
  item 11  a stored lead's name used as the business ("... for Jane Smith Physiotherapy") or as the sender ("Kind regards, Jane Smith,
           Physiotherapist"). The business and the sign-off come from the workspace profile, else a [placeholder]; and a reply to a
           plan-only ask never says an account must be connected first.

guard_reply(text, turn)                       chat replies (Turn.finish)
guard_deliverable(title, md, owner, request)  saved deliverables (mbang.save)
guard_draft(agent, kind, to, subject, body, meta)  queued drafts (db.enqueue)
people_line(request, user)                    one prompt line for the writer: who is a lead, who is the business

Nothing here calls a model."""
import re

from . import db

SLOT_NAME = "[your name]"
SLOT_BUSINESS = "[your business name]"
SLOT_MATERIAL = "[paste your {what} here: this was written without it]"
_SENT = re.compile(r"(?<=[.!?])\s+")

# ------------------------------------------------------------------ what is on file
def profile(user=None):
    try:
        from . import member_context as _mc
        u = user if isinstance(user, str) else (user or {}).get("username")
        if not u:
            r = db.q("SELECT username FROM users WHERE role='owner' ORDER BY id LIMIT 1", one=True)
            u = r["username"] if r else None
        return dict(_mc.profile(u) or {}) if u else {}
    except Exception: return {}


def business_name(user=None):
    """The workspace's own business name (profile, then the Get started answers), or ''. Never taken from a request or a lead."""
    from . import member_context
    if cid := member_context.FOR_CLIENT.get():
        try: return member_context._client(user, cid)["name"] or "Your business"
        except (LookupError, PermissionError): return "Your business"
    n = str(profile(user).get("business_name") or "").strip()
    if not n and (not user or member_context.business_owner(user)):
        try:
            from . import settings
            n = str((settings.get("business", {}) or {}).get("name") or "").strip()
        except Exception: n = ""
    return "" if re.search(r"\bm\s*-?\s*bang\b", n, re.I) else n[:80]


def member_text():
    try:
        from . import story_guard as _sg
        return _sg.MEMBER_TEXT.get() or ""
    except Exception: return ""


def said(user=None, extra=""):
    p = profile(user)
    return "\n".join([member_text(), str(extra or "")] + [str(v) for v in p.values() if isinstance(v, (str, int, float)) and str(v).strip()])


# ------------------------------------------------------------------ item 10a: first-person experience claims (existing guard, every surface)
COPY_SKILLS = {"vsl", "webinar", "ads", "copy", "funnel", "landing", "email", "content", "copywriter", "outreach"}

def first_person(text, user=None, extra="", audience=False):
    """business_fit's nets, on every surface: experience claims the member never gave ('most people I speak to', 'we've solved it for
    hundreds'). audience=True (a piece of copy): for a business that serves the public, copy addressed to 'business owners' is reworded
    too, unless the member said the offer is for them."""
    try:
        from . import business_fit as _bf
        mine = said(user, extra)
        out, _n = _bf.first_person(text, mine)
        if audience:
            p = profile(user)
            ident = " ; ".join(str(p.get(k)) for k in ("business_name", "niche", "offer", "avatar") if p.get(k))
            if ident: out, _a = _bf.audience_words(out, ident, mine)
        return out
    except Exception: return text


# ------------------------------------------------------------------ item 10b: material the member never provided
_MAT = r"(?:blog(?:\s+post)?|article|newsletter|podcast(?:\s+episode)?|episode|video|transcript|recording|case study|e-?book|guide|pdf|document|notes|slides|deck)"
MATERIAL_CLAIM = re.compile(
    r"\b(?:pulls?|pulled|pulling|drawn|draws?|drawing|taken|lifted|adapted|repurposed|based|built|comes?|straight|directly|quot\w+|uses?|using|reworks?|reworked|turns?|turned)\b[^.!?\n]{0,50}?"
    r"\b(?:from|on|out of|into)?\s*your\s+(?:own\s+|latest\s+|recent\s+|original\s+|existing\s+)?(?P<w1>" + _MAT + r")\b"
    r"|\b(?:in|from|of)\s+your\s+(?:own\s+|latest\s+|recent\s+|original\s+)?(?P<w2>" + _MAT + r")\b"
    r"|\b(?:the\s+)?(?:\w+\s+){0,3}(?:tips?|points?|stor(?:y|ies)|examples?|quotes?|lines?|ideas?|sections?|content|material|text|copy)\s+(?:that\s+)?you\s+(?:shared|sent|pasted|uploaded|gave me|provided|wrote)\b"
    r"|\byou\s+(?:shared|sent|pasted|uploaded|provided)\s+(?:in it|earlier|above|with me)\b"
    r"|\bas\s+your\s+(?P<w3>" + _MAT + r")\s+(?:says|said|explains?|mentions?|puts it)\b"
    # round on 53d72055, C-5: the member's own caption, in their voice ("Turned my blog post on desk posture into this simple carousel"),
    # and a step that takes things "from the blog post" ("images from the blog post"): the same claim that the source was used.
    r"|\b(?:turn(?:ed|ing)?|repurpos(?:ed|ing)|adapt(?:ed|ing)|rework(?:ed|ing)|made|built|pull(?:ed|ing)?|taken|lifted)\b[^.!?\n]{0,40}?\b(?:from\s+|out of\s+)?(?:my|our)\s+"
    r"(?:own\s+|latest\s+|recent\s+|original\s+|existing\s+)?(?P<w4>" + _MAT + r")\b"
    r"|\b(?:images?|photos?|pictures?|screenshots?|quotes?|tips?|points?|lines?|stats?|figures?|examples?|headings?|diagrams?|graphics?)\s+(?:taken\s+|lifted\s+|pulled\s+)?"
    r"(?:from|in|out of)\s+(?:the|my|our|your)\s+(?:own\s+|latest\s+|recent\s+|original\s+)?(?P<w5>" + _MAT + r")\b", re.I)
ASK_VERB = re.compile(r"\b(?:paste|send|share|upload|drop|attach|give me|add|need|once you|if you|when you|don't have|do not have|haven't (?:got|seen)|without)\b", re.I)


def provided(texts):
    """True when the member really handed over material in this chat: a link, an attached file or a pasted passage (60+ words)."""
    for t in texts or []:
        t = str(t or "")
        if re.search(r"https?://|\bwww\.\w|\[Attached ", t) or len(t.split()) >= 60: return True
    return False


def thread_texts(tid):
    if not tid: return []
    try:
        rows = db.q("SELECT text, meta FROM messages WHERE thread_id=? AND role='user' ORDER BY id DESC LIMIT 60", (tid,))
    except Exception: return []
    out = []
    for r in rows:
        t = r["text"] or ""
        if re.search(r'"(?:attachments|att|files)"\s*:\s*\[\s*[{\d"]', r["meta"] or ""): t += " [Attached file]"
        out.append(t)
    return out


def unprovided_material(text, has_material, mode="reply"):
    """A sentence claiming the text comes from the member's blog / file / shared tips when none was given. mode 'reply': the sentence goes
    and one honest ask is added; 'deliverable': a marked slot; 'draft': the sentence goes. Asking for the material is never a claim."""
    if not text or has_material or not MATERIAL_CLAIM.search(text): return text
    what, out, hit = None, [], False
    for para in text.split("\n"):
        keep = []
        for s in _SENT.split(para):
            m = MATERIAL_CLAIM.search(s)
            am = ASK_VERB.search(s[:m.start()]) if m else None
            if am and am.group(0).lower() == "add" and (m.groupdict().get("w4") or m.groupdict().get("w5")): am = None   # "Add images from the blog post" is a step that uses it, not an ask for it
            if not m or am or s.rstrip().endswith("?"): keep.append(s); continue
            hit = True
            w = next((g for g in (m.groupdict().get(k) for k in ("w1", "w2", "w3", "w4", "w5")) if g), None)
            what = what or (w.lower() if w else None)
            if mode == "deliverable": keep.append(SLOT_MATERIAL.format(what=w.lower() if w else "source material"))
        out.append(" ".join(keep))
    if not hit: return text
    t = re.sub(r"\n{3,}", "\n\n", "\n".join(out)).strip()
    if mode == "reply":
        w = what or "source material"
        t = (t + "\n\n" if t else "") + (f"I don't have your {w} on file: nothing in this chat has it, so this was written from your business details only. "
                                          f"Paste the {w} here (or give me its link) and I'll rework it from your own words.")
    return t


# ------------------------------------------------------------------ item 10c: messages to a lead (prior contact, invented offer names)
PRIOR_CLAIM = re.compile(
    r"\b(?:details|information|info|email|e-mail|message|note|brochure|guide|link|quote|proposal|pricing|prices|pack|plan|video|voicemail)\s+(?:that\s+|which\s+)?(?:i|we)(?:'ve|\s+have)?\s+"
    r"(?:sent|emailed|shared|forwarded|posted|dropped|messaged|left)\b"
    r"|\b(?:i|we)(?:'ve|\s+have)?\s+(?:sent|emailed|forwarded|shared)\s+(?:you\s+)?(?:over\s+)?(?:the|some|a|an|my|our)\s+(?:details|information|info|email|brochure|guide|link|quote|proposal|pricing|prices|pack)\b"
    r"|\bas\s+(?:i\s+|we\s+)?(?:mentioned|promised|discussed)\b|\b(?:my|our)\s+(?:last|previous|earlier|first)\s+(?:email|e-mail|message|note|call|chat)\b"
    r"|\bwhen\s+we\s+(?:last\s+)?(?:spoke|chatted|talked|met)\b|\b(?:great|good|lovely|nice)\s+(?:speaking|chatting|talking|meeting)\b|\bfollowing\s+(?:on\s+from\s+)?our\s+(?:call|chat|conversation)\b", re.I)
OFFER_NAME = re.compile(r"\b(?:our|my|the)\s+(?P<name>(?:[A-Za-z0-9][\w'’-]*\s+){1,4}?(?P<noun>programmes?|programs?|packages?|courses?|memberships?|bootcamps?|challenges?|masterclass(?:es)?))\b", re.I)
_STOP = {"the", "a", "an", "and", "of", "for", "to", "new", "full", "our", "my", "your", "own", "free", "online", "week", "weeks", "day", "days", "month", "months"}


def _lead_for(meta, recipient):
    try:
        lid = (meta or {}).get("lead_id")
        if lid: return db.q("SELECT * FROM leads WHERE id=?", (int(lid),), one=True)
        r = str(recipient or "").strip()
        if "@" in r: return db.q("SELECT * FROM leads WHERE lower(email)=lower(?) ORDER BY id DESC LIMIT 1", (r,), one=True)
    except Exception: pass
    return None


def offer_known(name, noun, facts):
    """A named offer is the member's own when their facts carry that kind of offer and most of the name's words."""
    f = " " + re.sub(r"[^a-z0-9]+", " ", str(facts or "").lower()) + " "
    stem = re.sub(r"(?:mes?|s|es)$", "", noun.lower())[:6]
    words = [w for w in re.findall(r"[a-z0-9]+", name.lower()) if w not in _STOP and not w.startswith(stem)]
    if stem not in f: return False
    return not words or sum(1 for w in words if f" {w}" in f) * 2 >= len(words)


def lead_message(text, lead, user=None, contacted=None, mode="draft"):
    """A message to a lead who has never been sent anything: sentences that lean on earlier contact go; a named offer the profile does
    not have goes too ('draft') or becomes [your offer] ('reply')."""
    if not text: return text
    if contacted is None:
        try:
            from . import lead_lookup as _ll
            contacted = bool(lead and _ll.last_outbound(lead))
        except Exception: contacted = False
    p = profile(user)
    facts = said(user, (lead or {}).get("message") or "") if p.get("offer") else None
    if (contacted or not PRIOR_CLAIM.search(text)) and not (facts is not None and OFFER_NAME.search(text)): return text
    out = []
    for para in text.split("\n"):
        keep = []
        for s in _SENT.split(para):
            if not contacted and PRIOR_CLAIM.search(s): continue
            if facts is not None:
                bad = [m for m in OFFER_NAME.finditer(s) if not offer_known(m.group("name"), m.group("noun"), facts)]
                if bad and mode == "draft": continue
                for m in reversed(bad): s = s[:m.start()] + "[your offer]" + s[m.end():]
            keep.append(s)
        if keep or not para.strip(): out.append(" ".join(keep))
    return re.sub(r"\n{3,}", "\n\n", "\n".join(out)).strip()


# ------------------------------------------------------------------ item 11: a lead's name is never the business or the sender
_BIZW = (r"(?:physiotherapy|physio|ffisiotherapi|clinic|clinig|practice|therapy|therapies|osteopathy|chiropractic|dental|studio|coaching|consulting|consultancy|agency|ltd\.?|limited|llc|"
         r"inc\.?|(?:&|and)\s+co\.?|group|services|solutions|fitness|gym|salon|academy|associates|partners|wellness|health(?:care)?|rehab(?:ilitation)?|sports\s+therapy)")
_JOB = (r"(?:(?:senior\s+|lead\s+|chartered\s+|registered\s+|clinical\s+)?(?:physiotherapist|ffisiotherapydd|therapist|therapydd|osteopath|chiropractor|dentist|coach|consultant|founder|owner|"
        r"director|practitioner|specialist|trainer|nutritionist|tutor|manager|md|ceo))")
_ROLE = r"(?:" + _BIZW + r"|" + _JOB + r")"
CLOSING = re.compile(r"^\s*(?:(?:kind|best|warm|warmest|many)\s+)?(?:regards|wishes|thanks)\s*[,!.]?\s*$|^\s*(?:thanks(?:\s+again)?|thank you|cheers|speak soon|talk soon|yours(?:\s+(?:sincerely|faithfully|truly))?|"
                     r"sincerely|all the best|best|take care|diolch(?:\s+yn\s+fawr)?|cofion(?:\s+(?:cynnes|gorau))?|yn\s+gywir|hwyl(?:\s+am\s+y\s+tro)?|pob\s+hwyl|dymuniadau\s+gorau)\s*[,!.]?\s*$", re.I)


class _LeadNames(list):
    """Only this lookup owns these records. No process cache or stale name collisions."""
    def __init__(self):
        super().__init__()
        self.records = {}

def lead_names(text):
    """Full names of stored leads that appear in `text` (this workspace only). Each lead's own record is kept beside it, so a company
    name that really is on their record ('Sam Lee Consulting') is never taken for a mistake."""
    try:
        from . import lead_lookup as _ll
        out = _LeadNames()
        for l in _ll.named(text, 12):
            n = re.sub(r"^DEMO\s+", "", str(l.get("name") or "")).strip()
            out.records[n.lower()] = f"{l.get('message') or ''} {l.get('answers') or ''} {l.get('source') or ''}".lower()
            out.append(n)
        return out
    except Exception: return []


def lead_as_business(text, user=None, names=None, slot=True):
    """'<Lead name> Physiotherapy' / 'Jane Smith Physiotherapist' / a sign-off in a lead's name -> the workspace's own business name, else
    a marked slot (slot=False: the line is dropped, for a message that goes to a person). The lead's name as the PERSON written to
    ('Hi Jane', 'Follow-up to Jane Smith') is left alone."""
    if not text: return text
    names = lead_names(text) if names is None else names
    if not names: return text
    biz = business_name(user)
    try: own = (biz + " " + str((user or {}).get("name") or "") if isinstance(user, dict) else biz).lower()
    except Exception: own = biz.lower()
    records = getattr(names, "records", {})
    names = [n for n in names if n and n.lower() not in own]
    if not names: return text
    t = text
    for n in names:
        nm = re.escape(n).replace(r"\ ", r"\s+")
        # the lead's name as a business, on one line: "<Name> Physiotherapy", "<Name> Clinic Ltd" (the business word capitalised, no comma)
        rx = re.compile(r"(?P<pre>\b(?:for|from|at|by|with|of|to)\s+)?(?<![\w-])" + nm + r"(?:'s|’s)?[ \t]+(?P<role>" + _BIZW + r")(?![\w-])(?:[ \t]+" + _BIZW + r"(?![\w-]))*", re.I)
        def _biz(m, n=n):
            if not m.group("role")[:1].isupper() or re.sub(r"\s+", " ", m.group(0)[len(m.group("pre") or ""):]).lower() in records.get(n.lower(), ""): return m.group(0)
            if biz: return (m.group("pre") or "") + biz
            return ((m.group("pre") or "") + SLOT_BUSINESS) if slot else ""
        t = rx.sub(_biz, t)
        # a sign-off in the lead's name: a closing line, then their name (and a job title line)
        lines = t.split("\n"); out = []; i = 0
        name_line = re.compile(r"^\s*(?:[-–—*_>\s]*)" + nm + r"\s*[,.]?\s*(?:" + _ROLE + r")?\s*[*_]*\s*$", re.I)
        role_line = re.compile(r"^\s*[*_]*\s*" + _ROLE + r"(?:\s+" + _ROLE + r")*\s*[*_]*\s*$", re.I)
        while i < len(lines):
            ln = lines[i]
            prev = re.sub(r"^\s*>\s*", "", next((x for x in reversed(out) if x.strip()), ""))
            last = not any(x.strip() for x in lines[i + 1:] if not role_line.match(x))
            greeted = bool(re.search(r"(?im)^\s*(?:>\s*)?(?:hi|hello|hey|dear|annwyl|helo|shwmae|bore da)\b", t))
            if name_line.match(ln) and (CLOSING.match(prev) or (last and greeted and not re.match(r"\s*(?:[-*•]|\d+[.)])\s", ln))):
                rep = biz or (SLOT_NAME if slot else "")
                if rep: out.append(rep)
                i += 1
                while i < len(lines) and (role_line.match(lines[i]) or (not lines[i].strip() and i + 1 < len(lines) and role_line.match(lines[i + 1]))): i += 1
                continue
            out.append(ln); i += 1
        t = "\n".join(out)
    return t


def people_line(request, user=None):
    """For the writer's brief: a stored lead named in the request is a person the business serves, never the business or the sender."""
    names = lead_names(request)
    if not names: return ""
    biz = business_name(user)
    return ("PEOPLE: " + " and ".join(names) + (" is" if len(names) == 1 else " are") + " in this business's leads list: a person the business serves, NOT the business, "
            "its owner or the sender. Never put their name in the title as a business ('" + names[0] + " Physiotherapy') and never sign anything in their name. "
            + (f"The business is {biz}; sign off as {biz}. " if biz else f"The business name is not on file: write {SLOT_BUSINESS} and sign off {SLOT_NAME}. "))


# ------------------------------------------------------------------ item 11: planning needs no connection
PLAN_ASK = re.compile(r"\b(?:plan|draft|outline|map out|sketch|write|brainstorm|ideas? for|come up with)\b[^.?!\n]{0,60}\b(?:posts?|content|captions?|calendar|reels?|carousels?)\b", re.I)
PUBLISH_ASK = re.compile(r"\b(?:schedule|queue|publish|line up|auto-?post|post (?:it|them|these|this|on|to)|go live|send)\b", re.I)
CONNECT_FIRST = re.compile(r"\b(?:connect|link|hook up|authori[sz]e|sign in to|log in to)\b[^.!?\n]{0,80}\b(?:accounts?|instagram|facebook|linkedin|tiktok|meta|pages?|profiles?|connections?|socials?|channels?)\b", re.I)


def plan_only(text):
    """True when the ask is to plan or draft posts, with no word about scheduling, queueing or publishing them."""
    t = text or ""
    return bool(PLAN_ASK.search(t)) and not PUBLISH_ASK.search(t)


def t_plan_only(turn, sid, c, user):
    """The plan itself, as a draft document. Nothing is scheduled and no account is needed."""
    from . import agent
    return agent.TOOLS["build"](turn, sid, {"tool": "build", "skill": "content", "request": turn.user_text}, user)


def no_connect_first(text, ask, made):
    """A reply to a plan-only ask never says an account must be connected first: those sentences go."""
    if not text or not plan_only(ask) or not CONNECT_FIRST.search(text): return text
    out = []
    for para in text.split("\n"):
        keep = [s for s in _SENT.split(para) if not CONNECT_FIRST.search(s)]
        if keep or not para.strip(): out.append(" ".join(keep))
    t = re.sub(r"\n{3,}", "\n\n", "\n".join(out)).strip()
    tail = ("Planning needs no connected account. " + ("Your plan is drafted below; " if made else "Tell me the topics or the offer to cover and I'll draft it; ")
            + "an account is only needed later, if you want the posts scheduled for you.")
    return (t + "\n\n" if t else "") + tail


_GREET = re.compile(r"^\s*(?:>\s*)?(?:hi|hello|hey|dear|annwyl|helo|shwmae|bore da)\s+\w", re.I)

def _in_message(text, fn):
    """Apply `fn` to each message block inside a reply: from a greeting line ('Hi Jane,') to its sign-off (the line after a closing such
    as 'Kind regards,'), or 14 lines at most. Everything outside a block is returned untouched."""
    lines = text.split("\n"); out = []; i = 0
    while i < len(lines):
        if not _GREET.match(lines[i]): out.append(lines[i]); i += 1; continue
        j = i + 1
        while j < len(lines) and j - i < 14 and not CLOSING.match(re.sub(r"^\s*>\s*", "", lines[j])) and not _GREET.match(lines[j]): j += 1
        if j < len(lines) and not _GREET.match(lines[j]) and CLOSING.match(re.sub(r"^\s*>\s*", "", lines[j])): j = min(len(lines), j + 2)
        block = "\n".join(lines[i:j]); new = fn(block)
        out.append(new if new.strip() else block); i = j
    return "\n".join(out)


# ------------------------------------------------------------------ the three surfaces
def guard_reply(text, turn):
    if not text or not isinstance(text, str): return text
    user = getattr(turn, "user", None); ask = getattr(turn, "user_text", "") or ""
    t = text
    try: t = first_person(t, user, ask)
    except Exception: pass
    try: t = unprovided_material(t, provided(thread_texts(getattr(turn, "tid", None)) + [ask]), "reply")
    except Exception: pass
    try:
        from . import lead_lookup as _ll
        t = _ll.scrub_intent(t, ask)
        leads = _ll.named(f"{t}\n{ask}", 4)
        if leads: t = _in_message(t, lambda block: lead_message(block, leads[0], user, mode="reply"))   # only the message written to that lead, never the agent's own lines
    except Exception: pass
    try: t = lead_as_business(t, user, names=lead_names(f"{t}\n{ask}"))
    except Exception: pass
    try:
        made = any(e.get("t") == "deliverable" for e in (getattr(turn, "events", None) or []))
        t = no_connect_first(t, ask, made)
    except Exception: pass
    return t


# ------------------------------------------------------------------ C-5: the course's spoken interjections are not the member's copy
COACH_VOICE = re.compile(r"(?:(?<=^)|(?<=\n)|(?<=[.!?:]\s)|(?<=[*_>#\-]\s))(?:Listen(?:\s+up)?|Let(?:'|’)?s\s+go|Here(?:'|’)?s\s+the\s+deal|Real\s+talk)\s*[.!]+(?:[ \t]+|(?=\n)|$)", re.M)
def coach_voice(md, said_text=""):
    """Takes the coach's own interjections ("Listen.", "Let's go.") out of a piece written for the member's audience. A member who
    writes that way themselves (it is in their request or profile) keeps it."""
    if not md or not COACH_VOICE.search(md): return md
    keep = {m.group(0).strip().lower().rstrip(".!") for m in COACH_VOICE.finditer(said_text or "")}
    out = COACH_VOICE.sub(lambda m: m.group(0) if m.group(0).strip().lower().rstrip(".!") in keep else "", md)
    return re.sub(r"\n{3,}", "\n\n", re.sub(r"[ \t]+\n", "\n", out))


_BARE_END = re.compile(r"(?:^|(?<=[.!?:\n]))[ \t\n]*[*_]{0,2}(?:Listen(?:\s+up)?|Look|Here(?:'|\u2019)?s\s+the\s+(?:deal|thing)|Real\s+talk)[*_]{0,2}\s*[.!,:\u2026]*[*_]{0,2}\s*$")
def no_bare_interjection(text):
    """v5 P0-2: a reply never is, or ends on, a bare "Listen." with nothing after it."""
    t = text or ""
    return _BARE_END.sub("", t).rstrip() if _BARE_END.search(t) else t


def guard_deliverable(title, md, owner=None, request="", skill=""):
    t, m = title, md
    try: m = coach_voice(m, f"{request}\n{member_text()}")
    except Exception: pass
    try:
        names = lead_names(f"{title}\n{md}\n{request}")
        if names: t = lead_as_business(title, owner, names=names); m = lead_as_business(md, owner, names=names)
    except Exception: pass
    try: m = first_person(m, owner, request, audience=str(skill or "") in COPY_SKILLS)
    except Exception: pass
    try: m = unprovided_material(m, provided([request] + member_text().split("\n")), "deliverable")
    except Exception: pass
    return t, m


def guard_draft(agent, kind, recipient, subject, body, meta):
    """-> (subject, body). A queued draft that goes to a person: no earlier contact that never happened, no offer the profile does not
    have, no lead's name as the business or the sender, no claim about material the member never gave."""
    meta = meta or {}
    try:
        lead = _lead_for(meta, recipient)
        to_person = bool(lead or meta.get("prospect_facing") or meta.get("opener") or meta.get("lead_id"))
        if not to_person: return subject, body
        names = lead_names(f"{subject}\n{body}")
        if lead and lead.get("name") and " " in str(lead["name"]).strip(): names = list(dict.fromkeys(names + [re.sub(r"^DEMO\s+", "", str(lead["name"])).strip()]))
        s, b = subject, body
        if names: s = lead_as_business(s, None, names=names, slot=False); b = lead_as_business(b, None, names=names, slot=False)
        if lead:   # a stored lead: their record says whether anything was ever sent to them
            talked = (bool(meta.get("thread_id") or meta.get("in_reply_to") or meta.get("chat_id") or meta.get("channel_message"))
                      or str(lead.get("status") or "").lower() in ("contacted", "replied", "engaged", "booked", "called", "messaged", "won", "client", "member", "time arranged"))
            b = lead_message(b, lead, None, contacted=True if talked else None, mode="draft")
        b = unprovided_material(b, False, "draft") if MATERIAL_CLAIM.search(b or "") and not provided(member_text().split("\n")) else b
        return s, b
    except Exception:
        return subject, body
