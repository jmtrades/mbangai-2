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
                   r"quick\s+one|quick\s+q(?:uestion)?|question|urgent)\b(?:\s+(?:there|mate|team|guys))?[\s,:;.!\-]*)+", re.I)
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


def to_coach(p, text, quick=False):
    """A planner result that would start a build for a plain question becomes the coach's answer. Anything else is returned unchanged."""
    try:
        calls = (p or {}).get("calls") or []
        if (p or {}).get("action") != "tools" or not calls or not coach_question(text): return p
        if not any(c.get("tool") in BUILD_TOOLS for c in calls): return p
        if any(c.get("tool") == "build" and c.get("skill") == "optimise" for c in calls) and re.search(r"\d", text or ""): return p   # a diagnosis from their numbers is the optimise job
        return {"action": "tools", "say": "", "calls": [{"tool": "quick_answer"} if quick else {"tool": "coach", "question": text}]}
    except Exception:
        return p
