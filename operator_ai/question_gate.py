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
        r"which\b|when\s+(?:should|do|is)\b|explain\b|tell\s+me\s+(?:how|why|what|about)\b")
_FRONT = re.compile(r"^\W*(?:" + _ASK + r")", re.I)
_BACK = re.compile(r"[,;.]\s*(?:and\s+|so\s+|but\s+)?(?:" + _ASK + r")[^.!\n]{0,90}[?.!]*\s*(?:\((?:be\s+specific)\))?\s*$", re.I)
_WANTS_WORK = re.compile(r"\b(?:(?:can|could|would|will)\s+(?:you|u)\b|(?:write|make|build|create|draft|generate|give|send|design|find|get)\s+(?:me|us)\b|for\s+me\b|"
                         r"(?<!to\s)(?<!\bi\s)(?<!we\s)(?:build|write|make|create|draft|do|fix|rewrite|review|score|rate|audit|roast|check)\s+(?:it|this|that|these|them|one|my|mine|the)\b|just\s+(?:build|write|make|do|draft)\b|"
                         r"do\s+it\b|go\s+ahead\b)", re.I)
_APP = re.compile(r"\b(?:connect\w*|disconnect\w*|cancel\w*|subscription|credits?|top[\s-]?up|password|log\s*in|sign\s*in|2fa|account|refund\w*|invoice|billing|plan\s+(?:am|do)\s+i|"
                  r"autopilot|upload\w*|export\w*|download\w*|delete\w*|settings|this\s+app|the\s+app|mbang|dashboard|integrat\w+|api\s+key|invite|team\s+member|workspace|"
                  r"queue|approv\w+|deliverables?|my\s+(?:files|drafts|leads\s+page|pipeline|crm|memory|playbooks?|schedule|goals?)|you\s+(?:made|built|wrote|did|know|remember|saved))\b|"
                  r"\bwhat(?:'?s|\s+is|\s+was)\s+my\s+(?:business|niche|offer|name|goal|price)\b|\b(?:again|remind\s+me)\s*\??\s*$", re.I)
_OWN_DATA = re.compile(r"\b(?:attended|registered|signed\s+up|showed\s+up\s+(?:last|yesterday|today)|came\s+(?:last|yesterday)|booked\s+(?:this|last)\s+(?:week|month)|"
                       r"(?:this|last)\s+(?:week|month)'?s?\s+(?:numbers|leads|sales|calls))\b", re.I)
_PASTED = re.compile(r"https?://|www\.|\n.*\n|\"[^\"]{80,}\"", re.I | re.S)


def coach_question(text):
    t = strip_fill(text or "").strip()
    if not t or len(t) > 400 or "[Attached " in t or _PASTED.search(t): return False
    if _WANTS_WORK.search(t) or _APP.search(t) or _OWN_DATA.search(t): return False
    return bool(_FRONT.search(t) or _BACK.search(t))


BUILD_TOOLS = frozenset({"build", "prospect_find", "find_leads", "simplify", "followup_system", "growth_task", "strategist", "run_playbook", "site_build", "launch"})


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
