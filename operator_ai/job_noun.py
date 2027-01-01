"""Audit 596beae5 item 9: the wrong job was produced. Route on the JOB NOUN the member typed, before any topic word can claim it.

  "Help me hire a part-time receptionist" -> "Write the job ad."   was "Role: Marketing Funnel & Copywriter... We help business owners"
      -> job_ad: a job ad for THAT role (taken from this message, else from this chat) at the member's own business (workspace profile).
  "Write a 3-email nurture sequence"                               was followup_system: "6 steps... built and switched on"
      -> write_sequence: the emails, drafted and saved. A writing request never builds, connects or switches on an automation.
  "Add Jane Smith to my CRM nurture workflow"                      was followup_system as well
      -> crm_enrol: that stored lead, on a HighLevel approval card (or an honest "connect your CRM"); no new system, nobody messaged.

route(text, tid, user) is called early in agent.plan(); claims(text) lets growth_systems.wants() stand down for the same messages.
Rules only: no model call decides the route. Nothing here sends, posts or switches anything on."""
import re

_Q = re.compile(r"^\s*(?:what(?:'s| is| are| should)|how (?:do|does|should|can|would|long|many|much)|why|should|is it|is there|do i need|does|explain|tell me about|which|when)\b", re.I)
_WRITE = r"(?:build|write|draft|compose|give me|put together|prepare|knock up|type up|make|create|produce|i need|i want|can i (?:have|get))"
_NOT_WRITING = re.compile(r"\b(?:review|critique|score|rate|check|improve|feedback on|post|publish|share|rewrite|edit|shorten|change)\b", re.I)   # those act on an ad that exists

# ---------------------------------------------------------------------------------------------------------------- job ad
JOB_AD = re.compile(r"\b(?:job\s+(?:ad(?:vert(?:isement)?)?s?|post(?:ing)?s?|descriptions?|listings?|spec(?:ification)?s?)|role\s+description|hiring\s+(?:ad|post)|\bjd\b)", re.I)
_HIRE = re.compile(r"\b(?:hire|hiring|recruit(?:ing)?|take on|bring on|looking for|need)\b", re.I)
_EMPLOY = re.compile(r"\b(part[- ]time|full[- ]time|freelance|temporary|temp|contract|casual|weekend|evening|saturday)\b", re.I)
_ROLE_JUNK = re.compile(r"^(?:new|another|second|good|great|reliable|experienced|junior|senior|local|remote|in-house|my|our|the|first)\s+", re.I)
_NOT_ROLE = re.compile(r"^(?:job|ad|advert|post|posting|description|listing|it|this|that|them|someone|somebody|help|people|staff|person|me|us|one|role|position)$", re.I)

# (role words, duties, what we're looking for, screening questions). Front-of-house roles first: the audit's receptionist.
FRONT_DESK = (r"receptionist|front[- ]of[- ]house|front[- ]desk|practice (?:administrator|manager|assistant|coordinator)|clinic (?:administrator|assistant|coordinator|manager)|"
              r"office (?:administrator|manager|assistant)|administrator|secretary|patient coordinator|client coordinator|bookings? (?:coordinator|administrator|assistant)",
              ["Welcome everyone who comes in or calls, and make them feel looked after", "Answer the phone, email and messages, and book, move and confirm appointments in the diary",
               "Take payments and keep records accurate and confidential", "Send reminders and follow up missed or cancelled appointments", "Keep the front desk and waiting area tidy and ready"],
              ["Warm, calm and clear with people, in person and on the phone", "Organised and accurate with a diary or booking system", "Comfortable with email and everyday computer work",
               "Reliable on the days and hours agreed", "Discreet with personal information"],
              ["Tell us about a time you looked after a customer or patient who was worried or upset. What did you do?", "Which diary or booking systems have you used, and how did you avoid double bookings?",
               "Two phones are ringing and someone is waiting at the desk. What do you do first, and why?", "Which days and hours can you reliably work?",
               "How do you keep personal information private at a busy front desk?"])


def _clean_role(r):
    r = re.sub(r"\s+", " ", str(r or "")).strip(" .,:;!?'\"-")
    emp = None
    for _ in range(4):
        m = _EMPLOY.match(r)
        if m: emp = emp or m.group(1).lower().replace(" ", "-"); r = r[m.end():].strip(" ,-"); continue
        n = _ROLE_JUNK.sub("", r)
        if n == r: break
        r = n
    for _ in range(3): r = re.sub(r"[\s,]+(?:please|pls|plz|asap|now|today|this week|this month|thanks|thank you|thx|cheers|mate|bro|for me)$", "", r, flags=re.I).strip(" ,.!?")   # live 300: the ad was for a "setter pls"
    if not r or len(r) < 2 or _NOT_ROLE.match(r) or JOB_AD.search(r) or len(r.split()) > 5: return "", emp
    return r, emp


def role_in(text):
    """(role, employment) a message names: 'hire a part-time receptionist' -> ('receptionist', 'part-time'). ('', None) when it names none."""
    t = str(text or "")
    try:
        from . import agent_web
        raw = agent_web._role_from(t)
    except Exception: raw = ""
    m = re.search(r"\b(?:job\s+(?:ad(?:vert(?:isement)?)?|post(?:ing)?|description|listing|spec)|jd)\s+for\s+(?:an?\s+|my\s+|our\s+|the\s+)?([a-z][a-z /&-]{1,50}?)(?=\s+(?:for|to|who|in|at|on|from|and|role|position)\b|\s*[,.!?;:]|\s*$)", t, re.I) \
        or re.search(r"\b(?:an?|my|our)\s+((?:part[- ]time |full[- ]time )?[a-z][a-z /&-]{1,40}?)\s+(?:job\s+(?:ad(?:vert)?|post(?:ing)?|description|listing|spec)|role|position|vacancy)\b", t, re.I)
    for cand in ((m.group(1) if m else ""), raw):
        role, emp = _clean_role(cand)
        if role:
            e2 = _EMPLOY.search(t)
            return role, emp or (e2.group(1).lower().replace(" ", "-") if e2 else None)
    return "", None


def role_in_thread(tid, text):
    """The role for 'Write the job ad.': named in this message, else the latest one named in this chat's own messages."""
    role, emp = role_in(text)
    if role or not tid: return role, emp
    try:
        from . import agent
        for h in reversed(agent._hist(tid, 14)):
            if h.get("role") != "user": continue
            t = (h.get("text") or "")[:600]
            if not (_HIRE.search(t) or JOB_AD.search(t)): continue
            role, emp2 = role_in(t)
            if role: return role, emp or emp2
    except Exception: pass
    return "", emp


def _profile(user):
    try:
        from .roles import core
        return core.profile((user or {}).get("username")) or {}
    except Exception: return {}


def _biz(p):
    name = str(p.get("business_name") or p.get("business") or "").strip()
    if not name:
        try:
            from .roles import core
            name = core._biz_name()
        except Exception: name = ""
    return name[:80]


def job_ad_md(role, employment, profile):
    """The job ad, screening questions and a short trial task for one role at the member's business. Facts come from the profile only;
    anything it doesn't hold is a [slot] for the member, never a guess."""
    from . import hiring
    title = role.strip().title() if not role.isupper() else role
    biz = _biz(profile)
    serves = str(profile.get("niche") or profile.get("avatar") or "").strip()[:100]
    offer = str(profile.get("offer") or "").strip()[:100]
    if re.search(FRONT_DESK[0], role, re.I): duties, wants, qs = FRONT_DESK[1], FRONT_DESK[2], FRONT_DESK[3]
    else:
        fam = hiring.family(role)
        if fam != "generic":
            _, _, duties, wants, _ = hiring.FAMILIES[fam]
            qs = [f"Tell us about the most relevant {title.lower()} work you've done. What was your part in it?", "Show us one or two examples of your work and say what you'd do differently now.",
                  "Which tools do you use day to day for this kind of work?", "Which days and hours can you reliably work?", "What would you want to know from us before you started?"]
        else:
            duties = ["[main duty 1]", "[main duty 2]", "[main duty 3]"]; wants = ["Relevant experience as " + ("an " if title[:1].lower() in "aeiou" else "a ") + title.lower(), "Clear communication", "Reliable and organised"]
            qs = [f"Tell us about your most relevant experience as {'an' if title[:1].lower() in 'aeiou' else 'a'} {title.lower()}.", "Describe a problem you solved at work recently and how.",
                  "Which tools or systems have you used for this kind of work?", "Which days and hours can you reliably work?", "What would you want to know from us before you started?"]
    emp = (employment or "").strip()
    about = (f"{biz} " + (f"looks after {serves}" + (f" ({offer})." if offer else ".") if serves else (f"offers {offer}." if offer else "[one line about what you do and who for].")) if biz
             else "[Your business name and one line about what you do and who for].")
    lines = [f"# Job ad: {title}" + (f" at {biz}" if biz else ""), "",
             "## Job ad", f"**Role:** {title}" + (f" ({emp})" if emp else ""), f"**Where:** {biz + ', ' if biz else ''}[address or area]",
             f"**Hours:** {'[days and hours]' + (', ' + emp if emp else '')}", "**Pay:** [to set]", "",
             f"**About us:** {about}", "",
             f"We're looking for {'an' if title[:1].lower() in 'aeiou' else 'a'} {emp + ' ' if emp else ''}{title.lower()} to join {biz or 'us'}.", "",
             "**What you'll do**", *[f"- {d}" for d in duties], "", "**What we're looking for**", *[f"- {w}" for w in wants], "",
             "**How to apply:** send a short note about your relevant experience and when you could start to [your email or how to apply].", "",
             "We welcome applicants of every background and assess job-related skills only.", "",
             "## Screening questions", *[f"{i + 1}. {q}" for i, q in enumerate(qs)], "",
             "## Short trial task (paid)", ("Cover a one-hour busy period at the desk alongside one of the team: greet, answer the phone and book two appointments."
                                            if re.search(FRONT_DESK[0], role, re.I) else f"A one-hour sample of the real work for this {title.lower()} role, paid at your trial rate."), "",
             "Slots in [brackets] are yours to fill in: pay, hours and where to apply. Nothing has been posted anywhere."]
    return title, "\n".join(lines)


def t_job_ad(turn, sid, c, user):
    from .roles import core
    role = str(c.get("role") or "").strip(); emp = c.get("employment")
    if not role: role, emp = role_in_thread(getattr(turn, "tid", None), getattr(turn, "raw_text", None) or turn.user_text)
    if not role:
        turn.step(sid, label="Which role?", status="blocked")
        turn.question("Which role is the job ad for? Tell me the job title (for example receptionist, practice manager, assistant) and I'll write it for your business.",
                      ["Receptionist", "Administrator", "Assistant", "Something else"])
        return {"tool": "job_ad", "needs": "role", "final": True}
    p = _profile(user)
    turn.step(sid, label=f"Writing the job ad for {role}", status="running", detail="from your business profile; nothing is posted")
    title, md = job_ad_md(role, emp, p)
    did = core.save(user, "job_ad", f"Job ad: {title}", turn.user_text, md, meta={"ai": False, "role": role})
    core.emit_deliverable(turn, did, user)
    turn.step(sid, label=f"Job ad for {title} written and saved", status="done", detail="Not posted anywhere")
    biz = _biz(p)
    turn.say(f"Here's the job ad for your {(emp + ' ') if emp else ''}{title.lower()}" + (f" at {biz}" if biz else "") + ", with screening questions. It's saved as a draft and hasn't been posted anywhere.\n\n"
             + core.inline(core.scrub(md), did, f"{title.lower()} job ad")
             + "\n\nFill in the [bracketed] slots (pay, hours, how to apply), or tell me them and I'll put them in. When applications come in, paste them here and I'll score them against the same criteria.")
    return {"tool": "job_ad", "role": title, "ids": [did], "final": True}


# ---------------------------------------------------------------------------------------------------------------- written sequence
_NUM = {"two": 2, "three": 3, "four": 4, "five": 5, "six": 6, "seven": 7}
_SEQ = re.compile(r"\b(?:build|write|draft|compose|give me|put together|prepare|type up|word)\b[^.?!\n]{0,60}?\b(?:(?:\d{1,2}|two|three|four|five|six|seven)[\s-]*(?:part[\s-]+|step[\s-]+)?(?:e-?mails?|messages?)\b|"
                  r"(?:e-?mail|nurture|welcome|follow[\s-]?up|drip|onboarding|re-?activation|win-?back|re-?engagement)\s+(?:e-?mail\s+)?(?:sequence|series|campaign|e-?mails))", re.I)
_SEQ_N = re.compile(r"\b(?:build|make|create|do|need|want)\b[^.?!\n]{0,30}?\b(?:\d{1,2}|two|three|four|five|six|seven)[\s-]*(?:part[\s-]+|step[\s-]+)?e-?mails?\b[^.?!\n]{0,30}\b(?:sequence|series)\b", re.I)
# words that make it a request to BUILD / RUN something, not to write: those stay with the system builders and their approval cards
_SYSTEMY = re.compile(r"\b(?:systems?|automations?|automate[ds]?|automatic(?:ally)?|workflows?|set (?:it |this |that )?up|setup|switch(?:ed)? (?:it )?on|turn(?:ed)? (?:it )?on|go(?:es)? live|"
                      r"triggers?|crm|ghl|gohighlevel|highlevel|webhook|zapier|queue (?:it|them|this)|send (?:it|them|this)|start (?:it|them|this|sending)|schedule (?:it|them|this))\b", re.I)
_ADDR = re.compile(r"[^@\s,;<>()]+@[^@\s,;<>()]+\.[a-z]{2,}", re.I)


_PIECE = r"(?:vsl|video\s+sales\s+letter|dms?|dm\s+scripts?|scripts?|ads?|ad\s+copy|landing\s+page|sales\s+page|hooks?|captions?|posts?|proposal|sms|texts?)"
_JOIN = r"(?:and|plus|&|\+|as\s+well\s+as|along\s+with)"
_MULTI = re.compile(r"(?:\band|\bplus|&|\+|\bas\s+well\s+as|\balong\s+with)\s+(?:(?:a|an|the|my|some|\d{1,2})\s+)?(?:[\w-]+\s+){0,2}?" + _PIECE + r"\b|\b" + _PIECE + r"\s+" + _JOIN + r"(?=\s)", re.I)
_SUBJECTS = re.compile(r"\bsubject\s+lines?\b", re.I)


def multi_piece(text):
    """Live 300 (b03ed11a): "make an email sequence and a dm script" wrote the emails and silently dropped the DM script; "write a vsl script
    and the follow up emails" wrote only the emails. An ask that joins the emails to another piece is not the single-sequence job."""
    return bool(_MULTI.search(str(text or "")))


_PIECE_LIST = [("email sequence", "copy", r"e-?mail\s+(?:sequence|series|campaign|flow)|(?:(?:follow[- ]?up|nurture|welcome|launch|sales)\s+)?e-?mails?"),
               ("DM script", "outreach", r"dm\s+scripts?|dms?|direct\s+messages?"),
               ("VSL script", "vsl", r"vsl(?:\s+script)?|video\s+sales\s+letter"),
               ("landing page copy", "copy", r"landing\s+page(?:\s+copy)?|sales\s+page(?:\s+copy)?|opt-?in\s+page"),
               ("ad copy", "ads", r"ad\s+copy|(?:facebook\s+|instagram\s+|meta\s+)?ads?"),
               ("sales call script", "sales_call", r"(?:sales|call|closing|discovery)(?:\s+call)?\s+scripts?"),
               ("text message", "copy", r"sms(?:\s+messages?)?|text\s+messages?|texts?"),
               ("social captions", "content", r"captions?|(?:social\s+|instagram\s+)?posts?"),
               ("hooks", "ads", r"hooks?"), ("proposal", "copy", r"proposals?")]
_PIECE_RX = [(label, skill, re.compile(r"\b(?:" + rx + r")\b", re.I)) for label, skill, rx in _PIECE_LIST]
_PIECE_GAP = re.compile(r"^\s*(?:scripts?\s+|copy\s+|sequence\s+)?(?:,\s*(?:and\s+|plus\s+)?|and\s+|plus\s+|&\s*|\+\s*|as\s+well\s+as\s+|along\s+with\s+|then\s+)(?:also\s+)?(?:(?:a|an|the|my|some|\d{1,2})\s+)?(?:[\w-]+\s+){0,2}$", re.I)
_PIECE_VERB = re.compile(r"\b(?:write|draft|make|create|build|do|give\s+me|need|want|put\s+together|knock\s+up|whip\s+up)\b[^.?!\n]{0,40}$", re.I)
_PIECE_ASKING = re.compile(r"^\W*(?:how|what|why|when|which|should|is|are|does|do\s+i|can\s+i)\b", re.I)


_SHORT_COPY = re.compile(
    r"\b(?:(\d{1,2}|one|two|three|four|five|six|seven|eight|nine|ten|a|an)\s+)?"
    r"((?:(?:vsl|video sales letter|short|cold|outreach|ad|dm|direct message|email|sales|video|instagram)\s+){0,4}"
    r"(?:hooks?|openers?|headlines?|captions?|subject lines?))\b", re.I)


def counted_pieces(text):
    """Keep a quantity attached to its own noun, not to the whole request."""
    text = str(text or "").strip()
    counted = re.finditer(
        r"\b(\d{1,2}|two|three|four|five|six|seven|eight|nine|ten)\s+"
        r"(?:(?:word[- ]for[- ]word|common|short|specific|different|likely|top|main|new|meta|facebook|ad)\s+)*"
        r"(objections?(?:\s+(?:responses?|handlers?|replies))?|follow[- ]up emails?|primary texts?)\b", text, re.I)
    counts = []
    if not _PIECE_ASKING.match(text):
        for match in counted:
            n = int(match[1]) if match[1].isdigit() else _WORD_N.get(match[1].lower(), 0)
            if 1 <= n <= 20:
                noun = match[2].lower()
                label = ("Follow-up email" if noun.startswith("follow") else
                         "Primary text" if noun.startswith("primary") else "Objection response")
                counts.append((label, n))
    if counts:
        if any(k == "Objection response" for k, _ in counts) and re.search(r"(?i)\b(?:opener|opening|call script|cold[- ]call)\b", text):
            counts.insert(0, ("Opener", 1))
        return counts
    matches = list(_SHORT_COPY.finditer(text))
    if len(matches) < 2 or _PIECE_ASKING.match(text): return []
    if text[:matches[0].start()].strip() and not _PIECE_VERB.search(text[:matches[0].start()]): return []
    if not all(_PIECE_GAP.fullmatch(text[a.end():b.start()]) for a,b in zip(matches, matches[1:])): return []
    counts = []
    for m in matches:
        word = (m[1] or "a").lower()
        count = int(word) if word.isdigit() else _WORD_N.get(word, 1)
        if not 1 <= count <= 20: return []
        label = re.sub(r"(?i)s$", "", m[2])
        counts.append((label, count))
    return counts if any(n > 1 for _,n in counts) else []


def pieces(text):
    """Live 300 completeness check: the separate pieces one write request names, in order, as [(label, skill)]. "make an email sequence
    and a dm script" -> [email sequence, DM script]; "write a vsl script and the follow up emails" -> [VSL script, email sequence].
    Only a list that starts at the thing being written counts ("write an email about my vsl and ads" is one email)."""
    t = re.sub(r"\s+", " ", str(text or "")).strip()
    if counts := counted_pieces(t):
        return [(f"{n} {label}" + ("s" if n > 1 else ""), "outreach" if "dm" in label.lower() else "copy") for label,n in counts]
    if not t or len(t) > 300 or "\n" in str(text or "").strip() or _PIECE_ASKING.match(t) or not multi_piece(t): return []
    found = []
    for label, skill, rx in _PIECE_RX:
        for m in rx.finditer(t):
            if not any(m.start() < e and s < m.end() for s, e, _, _ in found): found.append((m.start(), m.end(), label, skill)); break
    found.sort()
    if len(found) < 2 or not _PIECE_VERB.search(t[:found[0][0]]): return []
    chain = [found[0]]
    for f in found[1:]:
        if not _PIECE_GAP.match(t[chain[-1][1]:f[0]]): break
        if f[2] != chain[-1][2]: chain.append(f)
    return [(c[2], c[3]) for c in chain] if len(chain) >= 2 else []


_WORD_N = {"one": 1, "two": 2, "three": 3, "four": 4, "five": 5, "six": 6, "seven": 7, "eight": 8, "nine": 9, "ten": 10}
_EXACT = re.compile(r"\b(\d{1,2}|one|two|three|four|five|six|seven|eight|nine|ten)\s+(?:[\w-]+\s+){0,2}?(subject\s+lines?|headlines?|hooks?|captions?|taglines?|bullets?|angles?|titles?|"
                    r"names?|ctas?|openers?|one[- ]liners?)\b", re.I)


def exact_hint(text):
    """Live 300: "write 3 email subject lines" got a 3-email sequence. The build is told exactly what was asked for, and how many."""
    m = _EXACT.search(str(text or ""))
    if not m: return ""
    n = int(m.group(1)) if m.group(1).isdigit() else _WORD_N.get(m.group(1).lower(), 0)
    thing = re.sub(r"\s+", " ", m.group(2).lower())
    if not 1 <= n <= 30: return ""
    return (f"(Deliver exactly {n} {thing}: a numbered list of {n}, one per line, and nothing else. Not full emails, not a sequence, "
            f"no extra sections. Count them before you finish: there must be {n}.)")


# live 300: "write a cold dm script for law firm owners" / "5 instagram captions for my barbershop" were answered with a lecture that the
# member's saved profile is a different business. The piece is written for the audience the ask names.
_AUD_KIND = (r"(?:owners?|founders?|clinics?|studios?|firms?|agenc(?:y|ies)|coaches|brands?|shops?|barbershops?|salons?|gyms?|dentists?|practices?|stores?|"
             r"restaurants?|caf[eé]s?|compan(?:y|ies)|business(?:es)?|realtors?|estate\s+agents?|plumbers?|roofers?|contractors?|lawyers?|chiropractors?|"
             r"physios?|therapists?|trainers?|consultants?|photographers?|creators?)")
_AUDIENCE = re.compile(r"\bfor\s+((?:(?:my|our|a|an|the)\s+)?(?:[a-z][\w&'-]*\s+){0,3}" + _AUD_KIND + r")\b", re.I)


def audience_hint(text):
    m = _AUDIENCE.search(str(text or ""))
    if not m: return ""
    aud = re.sub(r"\s+", " ", m.group(1)).strip()
    if re.match(r"^(?:my|our|the)\s+(?:business|company|brand|clients?|agency|coaches)$", aud, re.I): return ""   # their own saved business: nothing to add
    return (f"(Write this for {aud}, exactly as asked. If that is different from the saved business profile, still write it for {aud} "
            "and do not comment on the difference.)")


def is_written_sequence(text):
    t = str(text or "")
    if _SUBJECTS.search(t) or multi_piece(t): return False   # live 300: "write 3 email subject lines" wrote a whole 3-email sequence
    if re.search(r"\bbuild\b", t, re.I) and not re.search(r"\b(?:e-?mails?|messages?|copy|drafts?)\b", t, re.I):
        return False  # a follow-up system without a requested writing channel
    return bool(len(t) < 400 and (_SEQ.search(t) or _SEQ_N.search(t)) and not _SYSTEMY.search(t) and not _ADDR.search(t) and not _Q.search(t))


def t_write_sequence(turn, sid, c, user):
    """The emails, written and saved as one draft (the email area's own draft writer). Says plainly that nothing was switched on."""
    from . import agent
    seq = agent.TOOLS.get("email_sequence")
    if not seq:
        from . import agent_exec
        seq = agent_exec.TOOLS["email_sequence"]
    r = seq(turn, sid, c, user) or {}
    if r.get("ids"):
        turn.say("Nothing was switched on: this is writing only, so no automation, follow-up system or CRM workflow was created or changed, and no drafts were queued for your leads. "
                 "If you want these to go out on their own schedule, say \"build me a follow-up system\" and I'll set that up for your approval.")
    return {**r, "tool": "write_sequence", "final": True}


# ---------------------------------------------------------------------------------------------------------------- CRM workflow
_CRMW = r"(?:crm|ghl|gohighlevel|go ?high ?level|highlevel|high level)"
_ENROL = re.compile(r"^\s*(?:please\s+|can you\s+|could you\s+)?(?:add|enrol|enroll|put|move|start|drop|pop)\s+(?P<who>.{2,60}?)\s+(?:to|in|into|on|onto|through)\s+(?:my|the|our)\s+"
                    r"(?P<what>[\w' -]{0,50}?)\s*(?:workflow|automation|sequence|campaign|nurture|drip)\b(?P<tail>[^.?!\n]{0,40})", re.I)
_GROUP = re.compile(r"^(?:all|every|each|my|the|our|new|these|those|them|everyone|everybody|leads?|contacts?|people|clients?|patients?|customers?|subscribers?)\b", re.I)


def crm_ask(text):
    """{'who', 'workflow'} when a message asks to put ONE named person into a CRM workflow; None otherwise (groups stay with the system builder)."""
    t = str(text or "")
    if len(t) > 300 or _Q.search(t): return None
    m = _ENROL.match(t)
    if not m: return None
    who = re.sub(r"\s+", " ", m.group("who")).strip(" ,'\"")
    if _GROUP.match(who) or _ADDR.search(who) or not re.match(r"^[A-Z][\w'.-]+(?:\s+[A-Z][\w'.-]+){0,3}$", who): return None
    whole = m.group(0)
    if not (re.search(r"\b" + _CRMW + r"\b", t, re.I) or re.search(r"\bworkflow\b", whole, re.I)): return None
    wf = re.sub(r"\b" + _CRMW + r"\b", " ", m.group("what") or "", flags=re.I)
    tail = re.search(r"\b(nurture|drip)\b", whole[m.start("what"):], re.I)
    wf = re.sub(r"\s+", " ", wf).strip(" -'") or (tail.group(1).lower() if tail else "")
    if tail and tail.group(1).lower() not in wf.lower(): wf = (wf + " " + tail.group(1).lower()).strip()
    return {"who": who, "workflow": wf[:40] or "nurture"}


def t_crm_enrol(turn, sid, c, user):
    """One stored lead -> the HighLevel workflow, as an approval card. Not connected: say so with the Connect card. Never a new system."""
    from . import db, exec_hub as hub, agent_exec as X
    who = str(c.get("who") or "").strip(); wf = str(c.get("workflow") or "nurture").strip()
    if not X._owner_or_coach(turn, sid, user, "Changing the CRM"): return {"tool": "crm_enrol", "final": True}
    lead = None
    try: lead = db.q("SELECT id, name, email FROM leads WHERE lower(name)=lower(?) ORDER BY id DESC LIMIT 1", (who,), one=True)
    except Exception: lead = None
    if not lead:
        turn.step(sid, label="Nothing was changed", status="done", detail=f"no lead called {who}")
        turn.say(f"Nothing was changed: I can't find a lead called {who} in your workspace, so there's nobody to add to the {wf} workflow. Check the spelling, or add them as a lead first.")
        return {"tool": "crm_enrol", "status": "none", "final": True}
    hub.load_areas()
    if hub.mode("ghl_full") == "setup":
        turn.step(sid, label="Your CRM isn't connected", status="blocked", detail="nothing was changed")
        X.connect_card(turn, "ghl_full", user, "Paste your Private Integration token and Location ID here. They're stored encrypted, never shown in chat.")
        turn.say(f"Nothing was changed: your CRM isn't connected yet, so I can't add {lead['name']} to the {wf} workflow. Connect it with the box above (not in the chat) "
                 f"and ask me again: adding {lead['name']} to the workflow will then wait on a card for your approval. No follow-up system was built and nobody was messaged.")
        return {"tool": "crm_enrol", "status": "needs_connection", "final": True}
    if not (lead.get("email") or "").strip():
        turn.step(sid, label="Needs an email address", status="blocked")
        turn.say(f"Nothing was changed: {lead['name']} has no email on their lead record, and the CRM needs one to find or create the contact. Add it on the Leads screen and ask me again.")
        return {"tool": "crm_enrol", "status": "needs_email", "final": True}
    turn.step(sid, label=f"Finding {lead['name']} in the CRM", status="running")
    a = hub.propose("ghl_full", "upsert_contact", {"email": lead["email"], "name": lead["name"], "firstName": (lead["name"] or "").split(" ")[0], "source": "MBang AI"}, user, turn.tid)
    cid = ((a.get("result") or {}).get("contact_id")) if a.get("status") == "done" else None
    if not cid and a.get("status") == "awaiting":   # S9: on the live account adding a contact is an internal CRM change that waits for one tap
        X.action_card(turn, a, user)
        turn.step(sid, label=f"Adding {lead['name']} to the CRM is waiting for your approval", status="done")
        turn.say(f"Adding {lead['name']} ({lead['email']}) to your CRM is waiting for your approval. Approve that card, then ask me again to add them to the **{wf}** workflow. "
                 "Nobody was enrolled or messaged.")
        return {"tool": "crm_enrol", "status": "awaiting", "final": True}
    if not cid:
        X.action_card(turn, a, user)
        turn.step(sid, label="The CRM didn't accept the contact", status="failed")
        turn.say(((a.get("error") or {}).get("message") or "The CRM didn't accept the contact.") + f" {lead['name']} was not added to any workflow.")
        return {"tool": "crm_enrol", "status": "failed", "final": True}
    turn.say(f"{lead['name']} ({lead['email']}) is in your CRM as a contact. Adding them to the **{wf}** workflow would let its automations message them, so that part waits for your approval:")
    b = X.propose_and_report(turn, sid, user, "ghl_full", "enroll", {"contact_ids": [cid], "workflow_name": wf}, "CRM workflow",
                             lambda x: f"{lead['name']} was added to the {wf} workflow under your standing permission. {X.mode_line('ghl_full')}")
    return {"tool": "crm_enrol", "status": b.get("status"), "lead": lead["id"], "final": True}


# ---------------------------------------------------------------------------------------------------------------- written SMS sequence
# live-fixes-2 (#9): "Write a 5-message SMS sequence for no-shows" matched the written-EMAIL sequence ("5-message") and came back as
# emails. Texts are their own job: short messages (<= 160 characters each, the opt-out line on the first), written and saved as a draft.
_SMS = re.compile(r"\b(?:sms(?:es)?|text\s+messages?|texts|text\s+(?:sequence|series|follow[\s-]?ups?|reminders?|campaign)|whatsapp\s+(?:messages?|sequence|series))\b", re.I)
_SMS_SEQ = re.compile(r"\b(?:sequence|series|campaign|follow[\s-]?ups?|reminders?|drip|cadence|flow)\b|\b(?:\d{1,2}|two|three|four|five|six|seven)[\s-]*(?:part[\s-]+|step[\s-]+)?(?:sms(?:es)?|texts?|messages?)\b", re.I)

def cross_channel(text):
    channels = (r"sms|texts?", r"e-?mails?", r"whats\s?app", r"dms?|direct messages?")
    return (bool(re.search(r"\b(?:sequence|touch|follow[- ]?ups?|cadence|series|drip|no.show|sms|whatsapp)\b", text, re.I))
            and bool(re.search(r"\b" + _WRITE + r"\b", text, re.I))
            and sum(bool(re.search(r"\b(?:" + c + r")\b", text, re.I)) for c in channels) > 1
            and not _Q.search(text) and not _ADDR.search(text))


def is_sms_sequence(text):
    if cross_channel(text or ""): return False
    t = str(text or "")
    if len(t) >= 400 or not _SMS.search(t) or not _SMS_SEQ.search(t) or _ADDR.search(t) or _Q.search(t): return False
    if _SYSTEMY.search(t) and not re.search(r"\b(?:write|draft|compose|give me|put together|prepare|type up|word)\b", t, re.I): return False
    return bool(re.search(r"\b" + _WRITE + r"\b", t, re.I))

def _sms_n(t):
    m = re.search(r"\b(\d{1,2}|two|three|four|five|six|seven)[\s-]*(?:part[\s-]+|step[\s-]+)?(?:sms(?:es)?|texts?|messages?|text\s+messages?)\b", t, re.I)
    if not m: return 5
    v = m.group(1).lower()
    return max(2, min(int(v) if v.isdigit() else _NUM.get(v, 5), 10))

SMS_PURPOSE = [   # (match, label, the messages in order); {b} = business name, {{first_name}} = the CRM merge field
    (r"no[\s-]?shows?|missed (?:call|appointment|session)|didn't show|did not show", "No-show recovery", [
        "Hi {{first_name}}, it's {b}. We missed you today. No problem, things come up. Want me to send a couple of new times?",
        "Hi {{first_name}}, just checking you saw my last text. Reply with a day that suits and I'll hold a slot for you.",
        "Would another day suit you better? Reply with a time and I'll check availability.",
        "Should I keep looking for a time, or would you prefer to leave it here?",
        "Last one from me, {{first_name}}. If now isn't right, no worries. Reply BOOK any time and I'll sort a new slot."]),
    (r"remind|reminder|before (?:the|their|your) (?:call|appointment|session)|appointment|booking confirm", "Appointment reminders", [
        "Hi {{first_name}}, you're booked in with {b}. Reply C to confirm or R to rearrange.",
        "Hi {{first_name}}, a reminder: we're on tomorrow. Anything you'd like to cover? Reply here.",
        "Hi {{first_name}}, see you in 2 hours. Running late or need to move it? Just reply.",
        "Hi {{first_name}}, starting in 15 minutes. The link/address is in your confirmation.",
        "Thanks for your time today, {{first_name}}. Reply here with any questions."]),
    (r"re-?activat|win[\s-]?back|old leads?|cold leads?|past clients?|dormant|re-?engag", "Lead reactivation", [
        "Hi {{first_name}}, it's {b}. You asked about working with us a while back. Is that still something you want help with?",
        "{{first_name}}, quick one: what's the main thing stopping you right now? Reply with one word and I'll send something useful.",
        "Hi {{first_name}}, would it help to see what’s involved before you decide?",
        "{{first_name}}, happy to answer any questions by text. What would you like to know?",
        "Last check-in from me, {{first_name}}. Reply YES if you'd like a quick call, or STOP and I won't text again."]),
    (r"welcome|onboard|new (?:client|member|customer)s?", "Welcome / onboarding", [
        "Welcome to {b}, {{first_name}}! What would you like to work on first? Reply here if anything's unclear.",
        "Hi {{first_name}}, did the welcome pack land OK? Reply YES and I'll send your next step.",
        "{{first_name}}, a quick tip for week one: book your first session in the next 48 hours so we can start strong.",
        "Hi {{first_name}}, how's it going so far? Reply 1-10 and tell me one thing to improve.",
        "{{first_name}}, you're one week in. Reply with your biggest win so far, we'd love to hear it."]),
]
SMS_DEFAULT = ("Enquiry follow-up", [
    "Hi {{first_name}}, it's {b}. Thanks for getting in touch. What's the main thing you'd like help with?",
    "Hi {{first_name}}, just following up. Would a quick 15-minute call this week help? Reply with a day.",
    "{{first_name}}, here's what most people ask us first: how fast they'll see a change. Happy to explain on a call. Reply CALL.",
    "Hi {{first_name}}, would this week work for you? Reply with a day and I’ll check times.",
    "Last nudge from me, {{first_name}}. If now isn't right, no problem. Reply any time and we'll pick it up."])

def sms_sequence(text, biz=""):
    t = str(text or ""); n = _sms_n(t)
    label, msgs = next(((l, m) for rx, l, m in SMS_PURPOSE if re.search(rx, t, re.I)), SMS_DEFAULT)
    b = (biz or "us").strip()[:40]
    days = [0, 1, 3, 5, 7, 10, 14, 21, 28, 35]
    out = []
    for i in range(n):
        body = msgs[i % len(msgs)].replace("{b}", b)
        if i >= len(msgs): body = f"Hi {{{{first_name}}}}, just checking in again from {b}. Reply here whenever suits."
        # These are copyable drafts. Count the actual visible text, with
        # opt-out space reserved, instead of counting CRM template tokens.
        body = body.replace("Hi {{first_name}}", "Hi there").replace(", {{first_name}}", "")
        body = re.sub(r"^\{\{first_name\}\}, (\w)", lambda m: m[1].upper(), body)
        suffix = " Reply STOP to opt out." if i == 0 else ""
        if len(body) + len(suffix) > 160:
            body = "Hi, could you reply with a time that works for you?"
        out.append({"n": i + 1, "day": days[i], "text": body + suffix})
    return label, out

def t_write_sms(turn, sid, c, user):
    from .roles import core
    p = _profile(user); biz = _biz(p)
    turn.step(sid, label="Writing the text messages", status="running", detail="short texts, saved as a draft; nothing is sent")
    label, msgs = sms_sequence(turn.user_text, biz)
    md = "\n".join([f"# SMS sequence: {label}" + (f" ({biz})" if biz else ""), "",
                    "Each draft is 160 characters or fewer.", ""]
                   + [f"**Text {m['n']} (day {m['day']}, {len(m['text'])} chars):** {m['text']}" for m in msgs]
                   + ["", "Only text people who agreed to receive texts. The first text carries the opt-out line; STOP replies are honoured. Nothing has been sent."])
    did = core.save(user, "sms_sequence", f"SMS sequence: {label}", turn.user_text, md, meta={"ai": False, "channel": "sms", "count": len(msgs)})
    core.emit_deliverable(turn, did, user)
    turn.step(sid, label=f"{len(msgs)} text messages written and saved", status="done", detail="Not sent")
    turn.say(f"Here's your {len(msgs)}-text {label.lower()} SMS sequence. It’s saved as a draft and nothing was sent.\n\n"
             + core.inline(core.scrub(md), did, "SMS sequence")
             + "\n\nNothing was switched on. If you want these to go out on a schedule, connect texting under Connections and say \"build me a follow-up system\".")
    return {"tool": "write_sms", "ids": [did], "count": len(msgs), "final": True}


# ---------------------------------------------------------------------------------------------------------------- routing
TOOLS = {"job_ad": t_job_ad, "write_sequence": t_write_sequence, "crm_enrol": t_crm_enrol, "write_sms": t_write_sms}
LABELS = {"job_ad": "Job ad", "write_sequence": "Write the emails", "crm_enrol": "CRM workflow", "write_sms": "Write the texts"}


def is_job_ad(text):
    t = str(text or "")
    if len(t) > 400 or not JOB_AD.search(t) or _Q.search(t) or _NOT_WRITING.search(t): return False
    return bool(re.search(r"\b" + _WRITE + r"\b", t, re.I) or len(t.split()) <= 6)


def claims(text):
    """True when one of the job-noun routes owns this message (growth_systems.wants and other topic routers stand down)."""
    return bool(is_sms_sequence(text) or is_written_sequence(text) or crm_ask(text))


def route(text, tid, user):
    """(plan, how) for agent.plan(), or None."""
    t = str(text or "").strip()
    if not t or "[Attached " in t: return None
    go = lambda call: ({"action": "tools", "say": "", "calls": [call]}, "job_noun")
    ca = crm_ask(t)
    if ca: return go({"tool": "crm_enrol", **ca})
    if is_sms_sequence(t): return go({"tool": "write_sms"})   # live-fixes-2 (#9): texts, not emails
    if is_written_sequence(t): return go({"tool": "write_sequence"})
    if is_job_ad(t):
        role, emp = role_in_thread(tid, t)
        return go({"tool": "job_ad", "role": role, "employment": emp})
    return None
