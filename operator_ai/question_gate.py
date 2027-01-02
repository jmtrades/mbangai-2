"""QA batch 1 (8 Dec): a plain business question is answered, never turned into a build.

Two helpers, both rules only (no model):

- strip_fill(text): the routing text without the greeting in front ("hey,", "morning,", "ok so", "quick one,", "question:") and the sign-off
  behind ("cheers", "thanks", "- help"). The member's own words are kept on the turn; only the router reads the trimmed text. A greeting on
  its own ("hey") or a correction ("no, not that one") is left exactly as typed.
- coach_question(text): True for a how/what/why/should question about running the business that asks for advice, not for a piece of work,
  and is not about the app, the account or the member's own stored data. Such a question goes to the coach even when a build shortcut or
  the planner would have started a build, an intake card, a lead search or a follow-up system for it."""
import re

_LEAD = re.compile(r"^\W*(?:(?:hi+|hey+|hello+|hiya|yo|sup|morning|evening|afternoon|good\s+(?:morning|afternoon|evening)|alright|ok(?:ay)?\s+so|ok(?:ay)?|so|right|"
                   r"(?:please|pls|plz)(?=[\s,:;.!-]+(?:why|how|what|which|when|should|explain|tell me|can you explain|could you explain)\b)|quick\s+one|quick\s+q(?:uestion)?|question|urgent)\b(?:\s+(?:there|mate|team|guys))?[\s,:;.!\-]*)+", re.I)
_TAIL = re.compile(r"[\s,.\-]*(?:\b(?:cheers|thanks(?:\s+(?:a\s+lot|so\s+much))?|thank\s+you|thx|ty)\b|-\s*help)[\s.!]*$", re.I)


def strip_fill(text):
    t = text or ""
    if not t.strip() or "[Attached " in t: return t
    head, sep, rest = t.partition("\n")
    h = _TAIL.sub("", _LEAD.sub("", head, count=1)) if not rest.strip() else _LEAD.sub("", head, count=1)
    h = re.sub(r"\?{2,}\s*$", "?", h).strip()
    if len(h.split()) < 3: return t   # "hey", "hi there", "ok thanks": not a lead-in to anything
    return h + sep + rest


_ASK = (r"how\s+(?:do|should|can|would|could|did)\s+(?:i|we|you)\b|how\s+to\b|how\s+(?:many|much|often|long|soon|big|small)\b|"
        r"what(?:'?s|\s+is|\s+are|\s+was)\b|what\s+(?:do|should|would|can|did|am)\s+(?:i|we)\b|what\s+(?:tools?|emails?|happened|makes?|kind|sort|type)\b|"
        r"why\b|should\s+(?:i|we)\b|do\s+(?:i|we)\s+(?:need|have\s+to|really)\b|is\s+(?:it|that|this)\b|are\s+(?:they|those|these)\b|where\s+(?:is|are|do|does|should)\b|"
        r"which\b|when\s+(?:should|do|is)\b|explain\b|tell\s+me\s+(?:how|why|what|about)\b|"
        # 14 Dec real-user round: one in ten advice questions was built instead of answered ("what should my follow up cadence be" switched a
        # follow-up system on, "is a client portal worth it?" built a site, "any tips on my content calendar" built a calendar). The shapes below
        # are questions about a thing, not orders for it.
        r"what\s+(?:should|would|could|can|do|does|did|will|might)\s+(?:my|our|the|a|an|this|that|these|those)\b|"
        r"what\s+(?:should|would|could|do)\s+you(?:r)?\b(?!\s+(?:make|made|build|built|do|did|know|remember|have|see|need|want)\b)|"
        r"how\s+(?:does|do|did|would|should|can|could)\s+(?:a|an|the|my|our|this|that)\b|"
        r"is\s+(?:a|an|my|our|the)\b(?=[^?\n]{0,80}\b(?:worth|better|good|enough|too|right|ok|okay|necessary|needed|important|best)\b)|"
        r"(?:do|does|did|would|could|can|will)\s+(?:a|an|the)\b(?=[^?\n]{0,80}\b(?:help|work|matter|make\s+sense|fit|convert|pay\s+off)\b)|"
        r"who\s+(?:should|is|are|do|does|would)\b|when\s+(?:would|can|could)\b|am\s+i\b|"
        r"any\s+(?:tips|advice|thoughts|ideas|pointers|suggestions)\b|(?:tips|advice|thoughts)\s+(?:on|for|about)\b|help\s+me\s+understand\b|clarify\b")
# "can you explain what a content calendar is": asking for an explanation is a question, even though it opens with "can you"
_EXPLAIN = re.compile(r"^\W*(?:can|could|would|will)\s+(?:you|u)\s+(?:please\s+|pls\s+)?(explain|clarify|tell\s+me\s+(?:how|why|what|about|if|whether)|help\s+me\s+understand)\b", re.I)
_Q_TYPOS = ((re.compile(r"^(\W*)(?:wat|wut|wht)\b", re.I), r"\1what"), (re.compile(r"^(\W*)(?:hw|hwo)\b", re.I), r"\1how"), (re.compile(r"\b(?:shud|shld|shoud)\b", re.I), "should"))
# "what would you change about a typical content calendar?": asking for an opinion is a question, although it holds "would you"
_OPINION = re.compile(r"^\W*what\s+(?:would|should|do)\s+you\s+(?:change|recommend|suggest|advise|think|improve|prioriti[sz]e|start\s+with|focus\s+on)\b", re.I)
_OPINION_NOT = re.compile(r"\bfor\s+me\b|\bdo\s+it\b|\bgo\s+ahead\b|\b(?:build|write|make|create|draft)\s+(?:it|this|that|one|me)\b", re.I)
_FRONT = re.compile(r"^\W*(?:" + _ASK + r")", re.I)
_BACK = re.compile(r"[,;.]\s*(?:and\s+|so\s+|but\s+)?(?:" + _ASK + r")[^.!\n]{0,90}[?.!]*\s*(?:\((?:be\s+specific)\))?\s*$", re.I)
_WANTS_WORK = re.compile(r"\b(?:(?:can|could|would|will)\s+(?:you|u)\b|(?:write|make|build|create|draft|generate|give|send|design|find|get)\s+(?:me|us)\b|for\s+me\b|"
                         r"(?<!to\s)(?<!\bi\s)(?<!we\s)(?:build|write|make|create|draft|do|fix|rewrite|review|score|rate|audit|roast|check)\s+(?:it|this|that|these|them|one|my|mine|the)\b|just\s+(?:build|write|make|do|draft)\b|"
                         r"do\s+it\b|go\s+ahead\b)", re.I)
_APP = re.compile(r"\b(?:connect\w*|disconnect\w*|cancel\w*|subscription|credits?|top[\s-]?up|password|log\s*in|sign\s*in|2fa|account|refund\w*|invoice|billing|plan\s+(?:am|do)\s+i|"
                  r"autopilot|upload\w*|export\w*|download\w*|delete\w*|settings|this\s+app|the\s+app|mbang|(?:my|the|this|your|our)\s+dashboard|dashboard\s+(?:page|tab|screen|view)|integrat\w+|api\s+key|invite|team\s+member|workspace|"
                  r"queue|approv\w+|deliverables?|my\s+(?:files|drafts|leads\s+page|pipeline|crm|memory|playbooks?|schedule|goals?)|you\s+(?:made|built|wrote|did|know|remember|saved))\b|"
                  r"\bwhat(?:'?s|\s+is|\s+was)\s+my\s+(?:business|niche|offer|name|goal|price)\b|\b(?:again|remind\s+me)\s*\??\s*$", re.I)
_OWN_DATA = re.compile(r"\b(?:attended|registered|signed\s+up|showed\s+up\s+(?:last|yesterday|today)|came\s+(?:last|yesterday)|booked\s+(?:this|last)\s+(?:week|month)|"
                       r"(?:this|last)\s+(?:week|month)'?s?\s+(?:numbers|leads|sales|calls))\b", re.I)
_PASTED = re.compile(r"https?://|www\.|\n.*\n|\"[^\"]{80,}\"", re.I | re.S)


# 15 Dec round: "what is a pipeline" opened the member's pipeline, "what makes a good cold DM?" opened the social inbox and "can you
# explain what a dashboard is" built one. A question about a thing in general (what one is, what makes a good one, what theirs should
# say, which kind is best) is answered; it never opens a screen of the member's own data and never starts a build.
_GENERAL = re.compile(
    r"^\W*(?:(?:can|could|would|will)\s+(?:you|u)\s+(?:please\s+|pls\s+)?)?(?:(?:explain|clarify|tell\s+me|help\s+me\s+understand)\s+)?(?:"
    r"what(?:'?s|\s+is|\s+are|\s+was)\s+an?\s|what\s+(?:does|do)\s+(?:(?:an?|the)\s+)?[\w&'/-]+(?:\s+[\w&'/-]+){0,3}\s+(?:mean|stand\s+for)\b|"
    r"what(?:'?s|\s+is)\s+meant\s+by\b|what\s+makes\s+(?:for\s+)?an?\s|"
    r"what\s+(?:should|would|could)\s+(?:my|our|an?|the)\s+(?:[\w'-]+\s+){1,4}(?:be|say|include|look\s+like|contain|cover)\b|"
    r"(?:is|are)\s+an?\s|how\s+(?:does|do|would|should|can|could)\s+an?\s|which\s+[\w'-]+(?:\s+[\w'-]+){0,2}\s+(?:is|are|works?)\s+(?:the\s+)?best\b|"
    r"how\s+(?:long|short|often|many)\s+should\b|what(?:'?s|\s+is)\s+the\s+difference\s+between\b)", re.I)


def general_question(text):
    """True for a question about a thing in general ("what is a pipeline", "what makes a good cold DM?", "what should my cold DM be"),
    never for one about the member's own stored data ("what's in my pipeline", "any new DMs?")."""
    t = strip_fill(text or "").strip()
    if not t or len(t) > 300 or "[Attached " in t or _PASTED.search(t): return False
    for rx, rp in _Q_TYPOS: t = rx.sub(rp, t)
    return bool(_GENERAL.search(t))


def coach_question(text):
    t = strip_fill(text or "").strip()
    if not t or len(t) > 400 or "[Attached " in t or _PASTED.search(t): return False
    for rx, rp in _Q_TYPOS: t = rx.sub(rp, t)   # "wat shud my client portal be", "hw do i fix my follow-up sequence"
    t = _EXPLAIN.sub(lambda m: m.group(1), t, count=1)
    if _OPINION.search(t) and not _OPINION_NOT.search(t): return not (_APP.search(t) or _OWN_DATA.search(t))
    if _WANTS_WORK.search(t) or _APP.search(t) or _OWN_DATA.search(t): return False
    return bool(_FRONT.search(t) or _BACK.search(t))


BUILD_TOOLS = frozenset({"build", "prospect_find", "find_leads", "simplify", "followup_system", "growth_task", "strategist", "run_playbook", "site_build", "launch",
                         "ideation",   # 15 Dec sweep: "what are some hook ideas for my reel?" saved a ranked-ideas report; a question gets the answer
                         # 14 Dec real-user round: "what is a weekly report" set a recurring report up, "how often should I do a loom video" made
                         # a video, "what would you change about a typical content calendar?" filed a calendar. A question about a thing gets the answer.
                         "schedule", "creative", "ops_content_calendar", "ops_creative_brief", "ops_referrals", "ops_lead_magnets"})


_COUNT = r"(?:impressions?|clicks?|leads?|book(?:ed|ings?)|show(?:ed|s|-ups?)|attended|clos(?:ed|es)|sales|conversions?|purchases?)"
_RATE = r"(?:ctr|cpl|cpa|cpc|roas|(?:show|close|booking|conversion|click.through) rates?)"
_FIGURES = re.compile(
    rf"\b\d[\d,.]*\s+{_COUNT}\b|\b{_COUNT}\s*(?:(?:was|were|is|of|calls|up)\s*)?[:=]?\s*\d"
    rf"|\b{_RATE}\s*(?:is|of|was|at|[:=])?\s*[£€$]?\d|\d(?:%|x)?\s+{_RATE}\b"
    r"|\b(?:spent|spend)\s*(?:is|of|was|[:=])?\s*(?:[£€$]|[A-Z]{3}\s*)?\d|\d[km]?\s+(?:ad )?spend\b", re.I)


def measured(text):
    return bool(_FIGURES.search(text or ""))


def to_coach(p, text, quick=False):
    """A planner result that would start a build for a plain question becomes the coach's answer. Anything else is returned unchanged."""
    try:
        calls = (p or {}).get("calls") or []
        if (p or {}).get("action") != "tools" or not calls: return p
        if any(c.get("tool") == "build" and c.get("skill") == "optimise" for c in calls):
            if measured(text): return p
            # A request to revise a specific written asset is still a build, not
            # an invitation to diagnose a funnel or launch new media.
            revision = re.match(r"(?i)^\s*(?:please\s+)?(?:fix|rewrite|revise|improve)\s+(?:my|our|this|the)\b", text)
            if revision:
                from . import mbang
                skills, _ = mbang.route_rules(text[revision.end():])
                written = next((s for s in skills if s in {"vsl", "copy", "webinar", "offer", "sales_call", "outreach"}), None)
                if written:
                    return {"action": "tools", "say": "", "calls": [{"tool": "build", "skill": written, "request": text}]}
            return {"action": "tools", "say": "", "calls": [{"tool": "coach", "question": text}]}
        if not coach_question(text): return p
        if not any(c.get("tool") in BUILD_TOOLS for c in calls): return p
        return {"action": "tools", "say": "", "calls": [{"tool": "quick_answer"} if quick else {"tool": "coach", "question": text}]}
    except Exception:
        return p


# A refusal belongs to the conversation, never to an outstanding intake field.
# Strip only an explicit correction, preserving any new question or new request.
_RESET = re.compile(
    r"^\W*(?:(?:no|please|actually|sorry|hey|bro)\b[\s,!.]*)*"
    r"(?:(?:(?:stop|quit|don['’]?t|do not|never)\s+(?:keep\s+)?(?:do|writ\w*|giv\w*|mak\w*|send\w*|generat\w*|draft\w*|show\w*)"
    r"|(?:i['’]?m|i am) not asking for|i never asked (?:you )?for"
    r"|i\s+(?:did(?:n['’]?t| not)\s+ask\s+(?:you\s+)?for|don['’]?t\s+(?:want|need)|do not\s+(?:want|need))"
    r"|no(?:\s+more)?|stop|skip|quit|avoid|(?:why\s+(?:do|are)\s+)?you(?:['’]re| are)?\s+keep\s+(?:giving|writing|sending))"
    r"\s+(?:(?:me|us|any|more|a|the|another|that|these|sales|call|dm|video|ad|vsl|same)\s+){0,7}scripts?\b)"
    r"|^\W*(?:(?:no|please|actually)\b[\s,!.]*)*(?:stop repeating (?:yourself|that)|"
    r"(?:just )?answer my question|(?:that['’]?s )?not what i asked|you (?:sent|gave) me this before|stop going (?:round )?in circles|"
    r"(?:you(?:['’]re| are)|we(?:['’]re| are)) going (?:round )?in circles|"
    r"you(?:['’]re| are) repeating yourself|(?:that['’]s |this is |you(?:['’]re| are) using )?(?:the )?(?:wrong|different) (?:client|offer|conversation|business))\b",
    re.I,
)


def correction(text):
    t = (text or "").strip()
    m = _RESET.match(t)
    if not m:
        # A correction can follow a paragraph of figures. Keep those facts, and
        # don't treat a quoted line in a script or transcript as an instruction.
        for boundary in re.finditer(r"(?:^|(?<=[.!?])\s+|\n[ \t]*)(?:I (?:need|want) you to )?(?=[a-z])", t, re.I):
            start = boundary.end()
            if not start: continue
            inline = _RESET.match(t[start:start + 256])
            if not inline or "script" not in inline[0].lower(): continue
            prefix = t[:boundary.start()].strip()
            if prefix.count('"') % 2 or prefix.count("“") > prefix.count("”"): continue
            after = t[start + inline.end():]
            if after and not re.match(r"^[.!?,;:\s-]", after): continue
            suffix = re.sub(r"^[\s,;:.!?-]*(?:(?:just|instead|please|and|but|now)\b[\s,;:.!?-]*)*", "", after, flags=re.I)
            return "script", " ".join(part for part in (prefix, suffix) if part)
        veto = re.search(r"[,\s]+(?:not|without)\s+(?:(?:a|any|another|more|sales|call|ad|dm|video)\s+){0,4}scripts?[!.?]*$", t, re.I)
        if veto and t[:veto.start()].strip(): return "script", t[:veto.start()].strip()
        return None
    rest = re.sub(r"^[\s,;:.!?-]*(?:(?:just|instead|please|and|but|now)\b[\s,;:.!?-]*)*", "", t[m.end():], flags=re.I)
    kind = "client" if re.search(r"\b(?:wrong|different) ", m[0], re.I) else "script" if "script" in m[0].lower() else "repeat"
    return kind, rest


def interrupts_intake(text):
    """Short question fragments needn't be punctuated. Preserve descriptive replies."""
    t = strip_fill(text).strip()
    return bool(correction(t) or coach_question(t) or t.endswith("?") or re.match(
        r"^(?:please\s+)?(?:what|why|who|where|which|when|how|should (?:i|we)|can (?:you|we|i)|could (?:you|we|i)|"
        r"(?:am|are|is|does|did|do|would|will) (?:you|this|that|it|we|i|they|my|our|the)|"
        r"tell me|explain|never mind|nevermind|cancel|stop|new topic|different question|forget (?:it|that)|"
        r"let['’]?s start over|i(?:['’]?ve| have) already told you|"
        r"i (?:already told you|asked (?:you |about )|meant)|i['’]?m asking|that['’]?s not what i asked)\b", t, re.I))


# Match the visible line start even inside a quote, heading or list.
# Keep this view local to the check. The member's formatting stays intact.
_PREFIX = re.compile(r"^(?:[ \t]*(?:>|[-+•]|\d{1,4}[.)])){1,6}[ \t]*", re.M)
_SCRIPT_HEADING = re.compile(
    r"^[ \t]*(?:here(?:['’]s| is) (?:your |a |the )?)?"
    r"(?:(?:sales|video|call|cold|outreach|ad|vsl|dm|phone|discovery|follow.up)[ \t]+){0,3}"
    r"script(?:[ \t]*:|[ \t]+for\b|[ \t]*$)", re.I | re.M)
_ROLE = r"(?:rep|caller|prospect|salesperson|setter|closer)"
# A role followed by an operational task can be a checklist rather than dialogue.
_TEAM_TASK = re.compile(
    r"^[ \t]*(?:rep|caller|setter|closer|salesperson)[ \t]*:[ \t]*"
    r"(?:check|review|compare|track|measure|monitor|audit|log|calculate|record)\b[^?\n]*$", re.I | re.M)
_SPEAKER = re.compile(r"^[ \t]*(?:" + _ROLE + r"|you|lead)[ \t]*:", re.I | re.M)
_FIRST_LINE = re.compile(
    r"^[ \t]*(?:" + _ROLE + r"[ \t]*:|(?:you|lead)[ \t]*:[ \t]*(?:[\"“‘']|(?:hi|hey|hello)\b))",
    re.I | re.M)


def unsolicited_script(text, answer, *, refused=False):
    """Recognize stale dialogue before routing and before a streamed line is shown."""
    if not answer or re.search(r"\b(?:example|wording|say|phrasing|sound like|how to write|script|dialogue|template)\b", text, re.I):
        return False
    visible = _PREFIX.sub("", re.sub(r"[*#_~\x60]", "", answer.replace("\r\n", "\n")))
    visible = _TEAM_TASK.sub("", visible)
    # After an explicit refusal a stream must not wait for three speakers.
    # A standalone label like "Lead: check attribution" is not dialogue.
    return bool(_SCRIPT_HEADING.search(visible) or (refused and _FIRST_LINE.search(visible))
                or len(_SPEAKER.findall(visible)) >= 3)


def bad_advice(text, answer, previous, corrected=False):
    if not (corrected or coach_question(text)): return False
    if unsolicited_script(text, answer) or (corrected and unsolicited_script("", answer)): return True
    if not previous or re.search(r"\b(?:repeat|remind|again|same answer)\b", text, re.I) and not corrected:
        return False
    # The same answer with a different greeting or one extra sentence is still a loop.
    # Compare short contiguous phrases, not just shared business vocabulary. A changed
    # number can be a legitimate recalculation. Keep it even when the prose is similar.
    def words(s):
        return re.findall(r"\w+", (s or "").lower()[:20000])
    def phrases(tokens):
        return set(zip(tokens, tokens[1:], tokens[2:], tokens[3:]))
    current = words(answer)
    if len(" ".join(current)) <= 100: return False
    for old in previous[-2:]:
        prior = words(old)
        if current == prior: return True
        if min(len(current), len(prior)) < 28: continue
        if re.findall(r"\d+", old or "") != re.findall(r"\d+", answer or ""): continue
        a, b = phrases(current), phrases(prior)
        if len(a) >= 20 and len(a & b) >= 0.90 * max(len(a), len(b)):
            return True
    return False


def recovery(text):
    if re.search(r"\b(?:show[ -]?up|attendance|no[ -]?shows?|show rate|showing up|calls? (?:are )?missed|miss(?:ing|ed) calls?)\b", text, re.I):
        return ("Compare booked calls with attended calls for the same week. Split them by how long people waited "
                "between booking and the call. If people who wait longer miss more calls, test offering an earlier slot first.")
    if re.search(r"\b(?:price|pricing|charge)\b", text, re.I):
        return ("Start with what it costs to deliver one sale, including your time. Divide that cost by one minus "
                "your target gross margin to get a price floor. What does one sale cost you to fulfil?")
    return "I couldn’t ground a new answer in this chat. Which decision do you want help with?"


def protect_answer(plan, text, previous, corrected=False):
    """A new advice question cannot be turned back into an edit by a stale plan."""
    if not (corrected or coach_question(text)): return plan
    calls = plan.get("calls") or []
    fresh = corrected or bool(previous and unsolicited_script("", previous[-1]))
    deliberate = re.search(r"^(?:(?:can|could|would) you |please )?(?:write|build|create|draft|make|generate|edit|rewrite)\b", text, re.I)
    if deliberate and not any(c.get("tool") in ("ad_script", "video_script") or c.get("skill") == "sales_call" for c in calls):
        return plan
    if (plan.get("action") == "reply" and bad_advice(text, str(plan.get("reply") or ""), previous, corrected)
            or any(c.get("tool") == "edit" for c in calls)
            or fresh and any(c.get("tool") in BUILD_TOOLS | {"quick_answer"} for c in calls)
            or any(c.get("tool") in {"ad_script", "video_script"} for c in calls) and
            not re.search(r"\b(?:film|record|shoot|shot list|script)\b", text, re.I)):
        return {"action": "tools", "calls": [{"tool": "coach", "question": text}]}
    if len(calls) == 1 and calls[0].get("tool") == "coach":
        calls[0]["question"] = text
    return plan

def staffing_decision(text):
    """A request for the closer capacity calculator, without a hiring action."""
    return bool(re.fullmatch(
        r"(?i)\s*should (?:I|we) (?:hire|add) (?:another|a new|more|a second|a third) closers?\s*[?.!]?", text or ""))


def explanation(text):
    """Requests to learn how something works don't authorise connector work."""
    t = (text or "").strip()
    if re.search(r"(?i)\b(?:search (?:the )?web|look up|latest|current (?:uk )?pric\w*|live docs|today['’]s|research online)\b",t):
        return False
    return bool(re.match(r"(?i)^(?:please )?(?:tell me how|walk me through(?! (?:my|our|the|an?) (?:offer|webinar|ads? campaign|ad launch)(?: step[- ]by[- ]step)?\s*[.?!]?$)|(?:what['’]s the )?best way to|explain how|how should I|what should I include|what (?:hooks?|angles?|ads?|creatives?) (?:are (?:working|performing)|work|perform))\b",t)
                or (re.match(r"(?i)^(?:what (?:is|are|should)|explain|how (?:do|does)|why|when should|should I)\b",t)
                    and re.search(r"(?i)\b(?:structure|awareness stage|working best|good (?:way|strategy)|payment links? work|ad library)\b",t))
                or re.search(r"(?i)\bmy goal is\b.+\b(?:what should|how (?:do|should)|advice|tips)\b",t))


def conceptual(text):
    t = (text or "").strip()
    return explanation(t) or bool(
        re.match(r"(?i)^(?:what (?:is|are|should)|explain|how (?:do|does|should)|why|when should|should I)\b",t)
        and not re.search(r"(?i)\b(?:search|look up|latest|current|live|pricing|today|write|create|draft|generate|audit|review|my (?:budget|price|revenue))\b", t))
