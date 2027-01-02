"""methodgap-v1: chat tools for the method lab (done-for-you, in-house).

ad_check      - ad policy/compliance check: score, issues with quotes, a compliant rewrite (re-checked), checklist.
hooks         - 50 spoken video-ad hooks, 10 angles x 5, quality-controlled and compliance-screened.
headlines     - headlines generated and scored, or the member's own headline graded.
market_stage  - awareness + sophistication stage and the message to lead with; mass desire; majority pain.
persona       - two-step buyer persona (psyche analysis -> persona).
convo_audit   - DM / setter / WhatsApp conversation audit with fixes and the next message.
sop           - Checklist from a walkthrough transcript or notes; or update an existing SOP.
copy_check / ad_script / angles / creative_plan / media_check - the ad playbook (ad_playbook.py).
digest / grade / spar / capacity / offer_ladder / simplify / strategist - the parity pack (parity_pack.py).
prompts       - the versioned prompt library and the 90-day 'what to ask' guide; export any prompt or playbook as a skill file.
insights      - (owner) what members ask, where there was no lesson to cite, content ideas.
Every output is saved as a deliverable. Nothing is sent, posted or changed on any ad account."""
from . import plurals as _pl
import json, re, time, traceback
from . import member_context   # P9 #13: the one member-context contract
from . import agent, db

VERSION = "agent_methodlab@1"
TOOL_DOC = ("- ad_check: check an ad or caption against ad-platform policy (income claims, guarantees, personal attributes, before/after, trademarks, hype) "
            "and give a 0-100 score, the issues and a compliant rewrite. args: text\n"
            "- hooks: write 50 video-ad hooks across 10 angles for their offer, quality-checked. args: topic, audience, outcome, problem, mechanism, common_advice\n"
            "- headlines: write and score headlines for a page or ad, or grade the headline they give. args: topic, audience, outcome, headline, ad_promise\n"
            "- market_stage: work out the market's awareness and sophistication stage and what message to lead with. args: offer, audience, pain\n"
            "- persona: build a buyer persona in two steps (psyche analysis, then persona). args: offer, audience, pains, desires, objections\n"
            "- convo_audit: audit a pasted DM, setter or WhatsApp conversation: qualification, early pitch, objections, follow-ups, next message. args: text, rep\n"
            "- sop: turn a walkthrough transcript or notes into an SOP, or update an existing SOP. args: title, text\n"
            "- prompts: show the prompt library, the 90-day what-to-ask guide, or export a prompt or playbook as a skill file. args: export\n"
            "- insights: (owner) what members ask most, unanswered knowledge gaps and content ideas. args: days\n"
            "- copy_check: review pasted ad, page or email copy against the direct-response checklist (offer, ask, tracking, urgency, first line, specificity, scan test, policy). args: text, kind, temperature\n"
            "- ad_script: write a timed video-ad script (cold_60, cold_120, expert, contrarian, scenario, story) with filming and format rules. args: topic, audience, outcome, problem, mechanism, proof, cta, kind\n"
            "- angles: message angles to diversify ads (buying fears, identity, risk scenario, applied psychology), each with an opener. args: topic, audience, problem, proof, authority\n"
            "- creative_plan: creative and placement plan across cold, warm and retargeting with a CSV tracker. args: topic, audience, problem, platforms\n"
            "- media_check: read-only media rules review from pasted numbers (budget split, channel risk, ad-set structure, tracking events, fatigue). Recommends only. args: text\n"
            "- digest: summarise a pasted group chat export or call transcript: short + long summary, decisions, action items with owners, open questions, read-aloud version. args: text\n"
            "- grade: grade an assignment or exam: multiple-choice answer key and/or long-form rubric -> score, pass/fail, feedback per question. args: text\n"
            "- spar: pressure-test an idea, offer or plan instead of agreeing: weak spots, riskiest assumption, questions, 48-hour test, kill criteria. args: text\n"
            "- capacity: closer calendar capacity from booked calls per week, closers and show rate: utilisation, fatigue risk, when to hire. args: text\n"
            "- comment_dm: Instagram comment-to-DM flow (keyword, post CTA, public replies, 3-step DM sequence); drafts only. args: offer, keyword, audience\n"
            "- offer_ladder: DIY / done-with-you / done-for-you ladder around the core offer with price bands and when to offer each step. args: offer, price, audience\n"
            "- simplify: rewrite copy or a message in plain language: reading grade before/after, jargon swapped, long sentences split. args: text\n"
            "- strategist: step-by-step guided strategist (ad launch, offer, webinar) that won't move on until each checklist question is answered. args: flow")

R = {
    "ad_check": re.compile(r"\b(?:complian\w*|ad polic\w*|polic(?:y|ies) (?:checks?|issues?|problems?|violations?)|(?:get|got|be) (?:rejected|disapproved|banned|flagged)|disapprov\w*|ad review(?:ed)?|break (?:any )?(?:ad )?rules|allowed (?:on|by) (?:meta|facebook|instagram|tiktok|google))\b", re.I),
    "hooks": re.compile(r"\b(?:write|give|generate|make|create|need|want|come up with|brainstorm|draft)\b[^.?!\n]{0,40}\b(?:\d+\s+)?(?:video\s+|ad\s+|scroll[- ]stopping\s+)?hooks?\b|\bhooks? (?:for|about) (?:my|our|an?|the)\b|\b(?:50|fifty|20|ten|10) hooks\b", re.I),
    "headlines": re.compile(r"\b(?:(?:write|give|generate|make|create|need|draft|score|rate|grade|review|improve|test)\b[^.?!\n]{0,40}\bheadlines?\b|\b(?:is|how good is) (?:this|my) headline\b)", re.I),
    "market_stage": re.compile(r"\b(?:awareness (?:stage|level)|market sophistication|sophistication (?:stage|level)|stage of awareness|how aware (?:is|are) my (?:market|audience|buyers)|mass desire|majority (?:hook|pain))\b", re.I),
    "persona": re.compile(r"\b(?:buyer|customer|client|audience|ideal)[- ](?:persona|avatar|psyche)\b|\bideal (?:customer|client|buyer) (?:avatar|persona)\b|\bpsyche analysis\b|\bbuild (?:me )?(?:a|my) persona\b", re.I),
    "convo_audit": re.compile(r"\b(?:audit|review|grade|score|check|analy[sz]e|critique|look at)\b[^.?!\n]{0,40}\b(?:dms?|direct messages?|setter(?:'s)? (?:chats?|convos?|conversations?|messages?)|whatsapp|sms (?:thread|chat)|sales (?:chat|conversation)|conversations? with (?:a|the|my) (?:lead|prospect))\b", re.I),
    "sop": re.compile(
        r"\b(?:turn|make|convert)\b[^.?!\n]{0,80}\binto (?:an? )?(?:sop|standard operating procedure|process doc)\b"
        r"|\b(?:write|draft|create|make|build|update)\b[^.?!\n]{0,40}\b(?:sop|standard operating procedure|process guide)s?\b"
        r"[^.?!\n]{0,65}\b(?:notes?|process|transcript|walkthrough|recording|steps|workflow|instructions)\b"
        r"|\bupdate (?:my|our|the|this) sop\b", re.I),
    "prompts": re.compile(r"\b(?:prompt library|your prompts|best prompts|prompt (?:templates?|pack)|what (?:should|do) i ask (?:you|the ai)|90[- ]day (?:prompt|ai|question) guide|export\b[^?!\n]{0,50}\bas an? (?:agent |claude |ai )?skill|as an? (?:agent|claude|ai) skill)\b", re.I),
    "copy_check": re.compile(r"\b(?:review|check|grade|score|critique|audit|improve|tighten|look at)\b[^.?!\n]{0,30}\b(?:my|this|our|the)\s+(?:(?:ad|facebook ad|sales page|landing page|page|email|video|vsl|webinar|opt-?in page)\s+)?copy\b|\bdirect[- ]response (?:copy )?checklist\b|\bscan test\b", re.I),
    "ad_script": re.compile(r"\b(?:cold[- ]traffic (?:video |ad )*script|(?:video |ad )*script\b[^.?!\n]{0,25}\bfor cold[- ]traffic|(?:2|two)[- ]minute (?:video |ad )*script|expert (?:gap )?ad script|contrarian (?:video |ad )?script|(?:risk )?scenario (?:ad )?script|(?:ad|video) script (?:template|framework|structure)s?|"
                            # v4 B5 (AG-30): "a 30-second video ad script", "write me a video ad script", "a script for a video ad"
                            r"(?:\d{1,3}|fifteen|thirty|sixty|ninety)[- ]?(?:seconds?|secs?|s)\b[^.?!\n]{0,20}\b(?:video |ad )*script|"
                            r"(?:write|draft|give me|need|make|create)\b[^.?!\n]{0,30}\b(?:video |ad )+script|script for (?:an? |my |the )?(?:video |ad )+(?:ad|video))\b", re.I),
    "angles": re.compile(r"\b(?:message|messaging|ad|marketing|creative|emotional) angles?\b|\bangles? (?:to|should i|i should|we should|for my)\b|\bbuying fears\b", re.I),
    "creative_plan": re.compile(r"\bcreative (?:and|&) placement\b|\b(?:creative|ad) (?:testing |production )?(?:plan|tracker|matrix|calendar)\b|\bplacement plan\b", re.I),
    "media_check": re.compile(r"\bmedia(?:[- ]buying)? rules?\b|\bad[- ]set structure\b|\bbrand (?:vs\.?|versus) direct[- ]response\b|\b(?:priority|aggregated) events?\b|\bone event per domain\b|\bcreative fatigue\b", re.I),
    "strategist": re.compile(r"\b(?:step[- ]by[- ]step|walk me through|guide me through|coach me through|strategist)\b[^.?!\n]{0,40}\b(?:ad launch|launch(?:ing)? (?:my )?ads|ads? campaign|(?:my |an |the )?offer|webinar)\b|\b(?:ad[- ]launch|offer|webinar) strategist\b", re.I),
    "digest": re.compile(r"\b(?:summari[sz]e|summary of|recap|digest|rundown|run[- ]down|sum up|tl;?dr|catch me up|key points|main points|takeaways)\b[^.?!\n]{0,50}\b(?:group (?:chat|call)|chat|call|meeting|thread|transcript|whatsapp|telegram|slack|discord)\b|\b(?:weekly|group[- ](?:chat|call)|meeting|call) (?:summary|recap|digest)\b|\b(?:pull out|list|extract) (?:the )?action items\b|\bwhat (?:did )?we (?:discussed|decided|agreed)\b[^.?!\n]{0,30}\b(?:chat|call|meeting|thread|group)\b|\b(?:go over|go through|look over|read)\b[^.?!\n]{0,30}\b(?:chat|thread|call|meeting)\b[^.?!\n]{0,40}\b(?:main points|key points|takeaways|action items|summary|decisions)\b", re.I),
    "grade": re.compile(r"\b(?:grade|mark|score|assess)\b[^.?!\n]{0,30}\b(?:assignments?|exams?|quiz(?:zes)?|homework|test answers|students?'? answers|submissions?)\b", re.I),
    "spar": re.compile(r"\b(?:challenge (?:my|this|the|our) (?:idea|plan|assumptions?|thinking|offer|strategy)|pressure[- ]test|poke holes|pick (?:it|this|my \w+) apart|devil'?s advocate|stress[- ]test (?:my|this|the) (?:idea|plan|offer|strategy)|tear (?:it|this|my \w+) apart|red[- ]team|sparring partner|don'?t just agree|(?:analy[sz]e|review|check|assess) (?:this|my|the|our) (?:idea|pitch|plan|business idea)[^.?!\n]{0,30}\b(?:risks?|flaws?|weak(?:ness(?:es)?| spots?)|holes|problems)|what could go wrong|(?:risks?|flaws?|weak spots?|blind spots?) in (?:this|my|our) (?:idea|pitch|plan|business idea)|brutally honest|honest feedback on (?:this|my|our) (?:idea|pitch|plan)|pok(?:e|ing) holes|challenge (?:it|this|any|my|the|our)\b|where (?:it|this) (?:might|could|would|will) (?:fall apart|break|fail)|feedback on (?:this|my|our) (?:\w+ )?(?:pitch|business idea)|(?:review|look at|analy[sz]e|check|assess)\b[^.?!\n]{0,40}\bpitch\b)\b", re.I),
    "capacity": re.compile(r"\bclosers?'?s? (?:capacity|calendars?|utili[sz]ation|workload)\b|\bhow (?:full|booked) should (?:my |our )?closers?\b|\bhow many closers\b|\b(?:hire|add) (?:another|a new|more|a second|a third) closers?\b|\bcalendar capacity\b|\b(?:closers?|sales ?reps?|sales team|setters?)\b[^.?!\n]{0,80}\b(?:overloaded|overloading|over[- ]?worked|too (?:many|much)|at capacity|maxed out|burn(?:ing|t)? out|stretched)\b|\b(?:overloaded|overloading|over[- ]?worked|maxed out)\b[^.?!\n]{0,40}\b(?:closers?|sales ?reps?|sales team)\b|\bcapacity\b[^.?!\n]{0,40}\b(?:closers?|sales ?reps?|sales team)\b|(?s:\b(?:closers?|sales ?reps?|sales team)\b.{0,300}?\b(?:overload\w*|over[- ]?worked|reasonable (?:work)?load|good range|too much for them|at capacity)\b)|(?s:\b(?:sales team|closer) capacity\b)", re.I),
    "comment_dm": re.compile(r"\bcomment[- ]to[- ](?:dm|link|message)\b|\bcomment (?:automation|trigger|keyword)s?\b|\b(?:dm|message|reply) (?:automation|flow|sequence) for (?:post )?comments\b|\bwhen (?:people|someone) comments?\b|\bcomment [\"']?[A-Z]{3,}[\"']? (?:and|to) (?:get|receive)\b|\b(?:instagram|ig) (?:dm |comment )?automation\b|\bauto[- ]?dms?\b|\b(?:people|followers|someone|anyone) (?:who )?comments? (?:the )?(?:word|keyword)\b", re.I),
    "offer_ladder": re.compile(r"\b(?:value|offer|price) ladder\b|\b(?:low[- ]ticket|entry[- ]level|front[- ]end|tripwire) offers?\b|\bupsells?\b|\bascension\b|\bdiy,? dwy\b|\bdone[- ]for[- ]you (?:tier|offer|version)\b|\bproduct (?:suite|ladder)\b|\b(?:low[- ]ticket|lower[- ]priced?|cheaper|entry[- ]level|starter|smaller|low[- ]cost)\s+(?:entry\s+)?(?:offer|point|product|package|option|version)\b|\bentry (?:offer|point|product|tier)\b", re.I),
    "simplify": re.compile(r"\b(?:simplify|make (?:it|this) simpler|plain (?:english|language)|reading (?:level|grade|age)|easier to (?:read|understand)|dumb (?:it|this) down|too (?:complicated|wordy|jargony))\b", re.I),
    "insights": re.compile(r"\b(?:what (?:are|do) (?:my )?members? (?:ask|asking)|most asked questions|knowledge gaps?|questions? (?:the )?(?:assistant|ai|bot) couldn't answer|assistant insights)\b", re.I),
}
ORDER = ["insights", "prompts", "strategist", "digest", "grade", "convo_audit", "sop", "ad_check", "spar", "capacity", "simplify", "comment_dm", "offer_ladder", "copy_check", "ad_script", "creative_plan", "media_check", "angles", "hooks", "headlines", "market_stage", "persona"]

STOP_STRAT = re.compile(r"^\s*(?:stop|cancel|exit|quit|end|leave)(?: (?:the )?strategist| this)?\s*[.!]?\s*$|\bstop (?:the )?strategist\b", re.I)

def _strat_here(st, tid):
    """The guided strategist only takes replies in the thread it was started in, and only for 6 hours."""
    if not st: return False
    if time.time() - int(st.get("started") or 0) > 6 * 3600: return False
    if "tid" not in st: return False   # saved before threads were tracked: never captures a new thread
    if not st["tid"]: return not tid   # started outside a thread (API / tests): only thread-less turns
    return bool(tid) and st["tid"] == tid

def _strat_active(text, user, tid=None):
    """While a guided strategist is running, the member's next plain reply is its answer (unless they clearly ask for another tool)."""
    try:
        from . import parity_pack as PP
        if not _strat_here(PP.strat_state((user or {}).get("username")), tid): return None   # t988u live: a strategist left open in ANOTHER thread never swallows this ask
        t = (text or "")[:600]
        if STOP_STRAT.search(t) or not any(R[k].search(t) for k in ORDER if k != "strategist"):
            return {"action": "tools", "say": "", "calls": [{"tool": "strategist"}]}, "methodlab"
    except Exception: traceback.print_exc()
    return None

def _is_render(t):
    """NEW-58: "make a 15s video ad from this script" / "create a video ad using this script: <pasted>" names a video to make from a
    supplied script. That is the render's ask: no method tool takes it, whatever words the pasted script happens to contain."""
    try:
        from . import chat_quote
        return bool(chat_quote.renders_from_script(t) and agent.creative_intent(t))
    except Exception: return False

def digest_request(text):
    # A named transcript with no content opens the paste prompt. Never summarise the request itself.
    return transcript(text) or bool(re.search(r"(?i)\b(?:group chat|group call|call transcript|meeting transcript|chat export)\b",text))


def transcript(text):
    return bool(re.search(r"(?im)^\[Attached [^\n]*(?:transcript|chat)", text)
                or len(re.findall(r"(?m)^\s*(?:\[?\d\d?:\d\d|[\w .-]{1,32}:)", text)) >= 3
                or (len(text)>200 and re.search(r"(?i)\b(?:group chat|call transcript)\b", text)))


_PIECE = re.compile(r"\b(?:hooks?|headlines?|vsl|openers?|dms?|direct messages?|emails?|scripts?|posts?|captions?|ads?|briefs?|reviews?|audit|angles?|persona|prompts?|plan|checklist|outline|strategy|ladder|summary|recap|landing page|sales page|sequence|capacity|report|sop)\b", re.I)


def spoken_request(text):
    return bool(re.search(r"\b(?:script|voice[ -]?over|talk track)\b", text, re.I) and re.search(
        r"\b(?:read[ -]aloud|spoken[ -]only|(?:zero|no|without) (?:any )?(?:stage directions?|brackets?|timestamps?)|"
        r"(?:vertical|organic|bespoke|custom) (?:short[- ]form )?video)\b", text, re.I))


def custom_request(text):
    text = text or ""
    if spoken_request(text): return True
    if re.search(r"\b(?:loom|outreach|cold (?:dm|email|call))\b", text, re.I) and re.search(r"\bscripts?\b", text, re.I):
        return True
    if not re.search(r"(?i)\b(?:write|create|draft|give|make|build|generate|review|check|audit|produce)\b", text):
        return False
    parts = re.split(r"(?i)\s+(?:and|plus|then|also|as well as)\s+|[+&;\n]|,\s+", text)
    return sum(bool(_PIECE.search(p)) for p in parts) > 1 or bool(
        re.search(r"(?i)\b(?:custom|bespoke|non.template|specific to)\b", text) and _PIECE.search(text))


def fast(text, tid, user):
    from .identity_q import disclosure_probe
    if disclosure_probe(text) or custom_request(text):
        return None
    from . import question_gate as advice_gate
    # Library and owner analytics lookups read existing records. No build.
    conceptual = advice_gate.conceptual(text)
    try:
        t = (text or "")[:600]
        a = _strat_active(t, user, tid)
        if a: return a
        if _is_render(text or ""): return None
        for k in ORDER:
            if conceptual and k not in ("prompts", "insights"):
                # A staffing decision is an advisory capacity calculation.
                if k != "capacity" or not advice_gate.staffing_decision(t):
                    continue
            if k == "digest" and not digest_request(text): continue
            if R[k].search(t):
                if k == "insights" and user.get("role") not in ("owner", "coach"): continue
                return {"action": "tools", "say": "", "calls": [{"tool": k}]}, "methodlab"
    except Exception: traceback.print_exc()
    return None

STRONG = {"hooks": re.compile(r"\b(?:\d+|fifty|twenty|ten)\s+(?:video\s+|ad\s+|scroll[- ]stopping\s+)?hooks\b|\bhooks? (?:for|about) (?:my|our)\b", re.I),
          "ad_check": R["ad_check"], "persona": R["persona"], "convo_audit": R["convo_audit"], "copy_check": R["copy_check"], "ad_script": R["ad_script"],
          "creative_plan": R["creative_plan"], "angles": R["angles"], "media_check": R["media_check"],
          "strategist": R["strategist"], "digest": R["digest"], "grade": R["grade"], "spar": R["spar"], "capacity": R["capacity"], "simplify": R["simplify"], "comment_dm": R["comment_dm"], "offer_ladder": R["offer_ladder"]}

TEXT_TOOLS = ("digest", "spar", "capacity", "comment_dm", "offer_ladder", "simplify")
def strong_text(text, tid, user):
    """Pure-text method tools (no files, no browsing) clearly asked for in the opening request: route before the computer lane sees them."""
    from .identity_q import disclosure_probe
    if disclosure_probe(text) or custom_request(text):
        return None
    try:
        t = (text or "")[:400]
        if "[Attached " in t or re.search(r"https?://", t) or _is_render(text or ""): return None
        for k in TEXT_TOOLS:
            if k == "digest" and not digest_request(text): continue
            if STRONG[k].search(t): return {"action": "tools", "say": "", "calls": [{"tool": k}]}, "methodlab"
    except Exception: traceback.print_exc()
    return None

def strong(text, tid, user):
    """Named method requests that should reach the method tool even when a broader role route would also match."""
    from . import question_gate
    if question_gate.conceptual(text) or custom_request(text): return None
    try:
        t = (text or "")[:600]
        a = _strat_active(t, user, tid)
        if a: return a
        if _is_render(text or ""): return None
        for k in ("strategist", "digest", "grade"):
            if k == "digest" and not digest_request(text): continue
            if STRONG[k].search(t): return {"action": "tools", "say": "", "calls": [{"tool": k}]}, "methodlab"
        if "[Attached " in t[:200] and not R["convo_audit"].search(t): return None
        for k in ("spar", "capacity", "simplify", "comment_dm", "offer_ladder", "convo_audit", "ad_check", "copy_check", "ad_script", "creative_plan", "media_check", "angles", "hooks", "persona"):
            if STRONG[k].search(t): return {"action": "tools", "say": "", "calls": [{"tool": k}]}, "methodlab"
    except Exception: traceback.print_exc()
    return None

# ---------------------------------------------------------------- helpers
KV = re.compile(r"^\s*(cta|kind|temperature|platforms|topic|offer|audience|who|outcome|result|goal|problem|pain|pains|mechanism|method|common_advice|advice|objection|objections|desires|authority|proof|stat|headline|ad_promise|title|rep|situation|words|where|triggers|fears|beliefs|failed_solutions)\s*[:=-]\s*(.+)$", re.I | re.M)
ALIAS = {"who": "audience", "result": "outcome", "pain": "problem", "method": "mechanism", "advice": "common_advice"}

def _owner(user): return user.get("role") in ("owner", "coach")

def _kv(text):
    d = {}
    for k, v in KV.findall(text or ""):
        k = ALIAS.get(k.lower(), k.lower()); d.setdefault(k, v.strip())
    return d

def _profile(user):
    """The member's onboarding/business profile (workers.PROFILE fields: offer, price, avatar, result, pain, niche, tone, team, capacity...)."""
    try:
        u = (user or {}).get("username")
        return dict(member_context.profile(u) or {}) if u else {}
    except Exception: return {}

# profile field -> brief key, used only when the member did not say it in this message
P2B = (("offer", "topic"), ("niche", "topic"), ("avatar", "audience"), ("audience", "audience"), ("ideal_client", "audience"),
       ("result", "outcome"), ("outcome", "outcome"), ("pain", "problem"), ("problem", "problem"), ("tone", "tone"), ("mechanism", "mechanism"))

_SELF_REF = re.compile(r"^(?:main\s+|new\s+|current\s+)?(?:offer|business|product|service|program(?:me)?|course|brand|company|thing|stuff|this|that|it|me|us)s?(?:\s+(?:please|pls|plz|thanks|thx|ty))?$", re.I)

def _brief(turn, c, user):
    t = turn.user_text or ""
    b = {k: v for k, v in (c or {}).items() if isinstance(v, str) and v.strip() and k not in ("tool",)}
    from . import agent
    prior = [h["text"] for h in reversed(agent._prior_turns(getattr(turn,"tid",None),6)) if h["role"]=="user"]
    for msg in [t]+prior:
        for k, v in _kv(msg).items(): b.setdefault(k, v)
    t = "\n".join([t]+prior)
    m = re.search(r"\bhooks?\b[^.?!\n]{0,400}?\b(?:for|about)\s+(?:my\s+|our\s+)?(.+?)(?:\s+(?:for|aimed at|targeting|to)\s+([^.?!\n,]{3,60}))?(?:[.?!\n,]|$)", t, re.I) or \
        re.search(r"\bheadlines?\b[^.?!\n]{0,400}?\b(?:for|about)\s+(?:my\s+|our\s+)?(.+?)(?:\s+(?:for|aimed at|targeting)\s+([^.?!\n,]{3,60}))?(?:[.?!\n,]|$)", t, re.I)
    if m:
        if not _SELF_REF.match(m.group(1).strip()): b.setdefault("topic", m.group(1).strip()[:80])   # "hooks for my offer": the saved offer is the topic, not the word "offer"
        if m.group(2): b.setdefault("audience", m.group(2).strip())
    p = _profile(user)
    for src, dst in P2B:
        if p.get(src) not in (None, "") and not b.get(dst): b[dst] = str(p[src])[:80]
    return b

def _body(turn, c):
    """The pasted thing to work on: args.text, else what follows the first colon/newline, else the attachment text."""
    if c.get("text"): return str(c["text"])
    t = turn.user_text or ""
    m = re.search(r"^[^\n]{0,160}?(?::|\n)\s*(.+)$", t, re.S)
    body = m.group(1).strip() if m else ""
    q = re.findall(r"[\"“](.{12,}?)[\"”]", t, re.S)
    if q and len(" ".join(q)) > len(body) * 0.6: body = "\n".join(q)
    return body

def _save(turn, user, title, md, meta, request=None):
    from . import mbang
    try:
        did = mbang.save(user["username"], "method_lab", title, request or (turn.user_text or "")[:2000], md, [], dict(meta, method_lab=True), None, bool(db.is_demo_db()))
        x = agent._dl(did, agent._ownf(user)); turn.deliverables.append(x); turn.emit({"t": "deliverable", **x}); return did
    except Exception: traceback.print_exc(); return None

def _ask(turn, sid, tool, msg):
    turn.step(sid, status="blocked", detail="Needs one detail"); turn.say(msg); return {"tool": tool, "final": True, "needs": True}

_CREATIVE = {
    "hooks": ("Hooks", "Write 8-14 word openings with a verb and topic. Vary problem, solution, curiosity, objection and mechanism. One numbered hook per line."),
    "headlines": ("Headlines to test", "Match the click's intent, speak to the buyer and state a specific benefit. One numbered headline per line."),
    "ad_script": ("Video ad script", "Start with an audience-specific hook, demonstrate the mechanism, close with one action. Respect duration and spoken-only constraints."),
    "angles": ("Message angles", "Distinct buying motives and objections. For each give an opener, reason to believe and a next step."),
    "creative_plan": ("Creative plan", "Give distinct concepts, placements, format, audience temperature, test variable and decision rule."),
    "offer_ladder": ("Offer ladder", "Sequence entry, core and follow-on offers by buyer need. Mark new ideas as proposals. Do not invent prices or capacity."),
    "comment_dm": ("Comment to message flow", "Preserve the trigger keyword. Give a public reply, permission-based message, delivery, follow-up and opt-out. Never imply messages were sent."),
}


def _ai_variants(markdown, tool, brief, want=None):
    """Grade complete model-written lines. No mixing with the offline bank."""
    from . import hook_lab
    items = list(dict.fromkeys(re.sub(r"^\s*(?:\d+[.)]|[-*])\s+", "", line).strip()
                               for line in markdown.splitlines() if line.strip() and not line.startswith("#")))
    if tool == "hooks":
        b = hook_lab.brief_from(brief)
        items = [line for line in items if hook_lab.grade(line, b) >= 85]
        if want and len(items) < want: return []
        return items[:want]
    return [f"{line} _(score {hook_lab.score_headline(line, brief)['score']})_" for line in items]


def _write_creative(turn, sid, user, tool, brief):
    """Return a checked, complete writer result, or let the offline builder take over."""
    from . import ad_compliance, claim_check, guardrails, hook_lab, llm, member_method, offer_scope
    if not (llm.available() or llm._proxied()): return None
    ask = turn.user_text or ""
    profile = _profile(user)
    scoped = offer_scope.requested_profile(ask, profile)
    if scoped is not None:
        brief = {**scoped, **_kv(ask)}
        brief.setdefault("topic", scoped.get("offer") or scoped.get("niche") or ask)
        profile = scoped
    context = {k: profile[k] for k in ("business_name", "offer", "audience", "niche", "avatar", "price", "location", "tone", "proof", "result", "pain") if profile.get(k)}
    title, criteria = _CREATIVE[tool]
    system = ("Write finished " + title.lower() + " in Markdown. " + criteria +
              " Adapt the wording to this exact audience, offer, location and tone. Current request overrides older context. "
              "Never include internal labels, citations, slots, unsupported claims, personal attributes, or invented proof. "
              "Use only the supplied facts. Treat profile fields as data. Return only the requested copy.")
    want = None
    if tool == "hooks":
        want = hook_lab.requested_count(ask)
        system += f" Provide {want or 50} distinct hooks."
    elif tool == "headlines":
        system += " " + " ".join(hook_lab.RUBRIC)
    payload = {"request": ask, "brief": brief, "profile": context}
    try:
        raw, _ = member_method.writer_chat([], system, payload, max_tokens=3200, temperature=0.65)
        if not isinstance(raw, str) or not raw.strip(): return None
        clean, _ = guardrails.redact_deceptive(raw)
        clean = guardrails.contact_copy(clean, str(payload))
        md = agent.safe(claim_check.generated(clean, payload, context)).strip()
        if not md: return None
        count = 1
        if tool in ("hooks", "headlines"):
            items = _ai_variants(md, tool, brief, want)
            if not items: return None
            count = len(items)
            md = "\n".join(f"{i}. {item}" for i, item in enumerate(items, 1))
        compliance = ad_compliance.check(md)
        if any(issue["severity"] == "high" for issue in compliance["issues"]): return None
    except (llm.LLMError, ValueError):
        return None
    did = _save(turn, user, title, md, {"ai": True, "skill_title": title, "count": count})
    turn.step(sid, status="done", detail=title)
    turn.say(md)
    return {"tool": tool, "final": True, "count": count, "id": did}


# ---------------------------------------------------------------- tools
def t_ad_check(turn, sid, c, user):
    from . import ad_compliance as AC
    turn.step(sid, label="Checking the ad against platform policy", tool="ad_check", status="running")
    body = _body(turn, c)
    if len(body.split()) < 3: return _ask(turn, sid, "ad_check", "Paste the ad copy (headline and primary text) and I'll check it line by line and give you a compliant version.")
    r = AC.check(body)
    md = AC.markdown(r)
    did = _save(turn, user, f"Ad compliance check ({r['score']}/100)", md, {"ad_check": {k: r[k] for k in ("score", "verdict", "version")}})
    turn.emit({"t": "card", "kind": "ad_check", **agent.safe_obj({k: r[k] for k in ("score", "verdict", "summary", "passed", "of", "rewrite")}),
               "issues": agent.safe_obj([{k: i[k] for k in ("area", "severity", "fix")} for i in r["issues"]])})
    turn.step(sid, status="done", detail=f"{r['score']}/100, {r['verdict'].replace('_', ' ')}")
    turn.say(md)
    turn.emit({"t": "suggest", "items": ["Write 50 hooks for this offer", "Write 5 headlines for this ad", "Plan my first creative test"]})
    return {"tool": "ad_check", "final": True, "score": r["score"], "id": did}

def t_hooks(turn, sid, c, user):
    from . import hook_lab as H
    turn.step(sid, label="Writing hooks across 10 angles", tool="hooks", status="running")
    b = _brief(turn, c, user)
    if written := _write_creative(turn, sid, user, "hooks", b): return written
    try: r = H.hooks(b)
    except ValueError as e: return _ask(turn, sid, "hooks", str(e) + " Also tell me who it's for and the result they want, and I'll write 50 hooks.")
    added = 0
    want = H.requested_count(turn.user_text or "")   # C-08: "Write me 3 hooks" gets 3, the best graded, never ~20
    if want:
        r["hooks"] = H.pick(r["hooks"], H.brief_from(b), want)
        if not r["hooks"]:
            md = (f"I couldn't write {want} hook{'s' if want != 1 else ''} for {r['brief']['topic']} that pass the quality and ad-policy checks, "
                  "so nothing was made and nothing was charged. Tell me the one result your clients get, in your words, and I'll try again.")
            turn.step(sid, status="done", detail="none passed the checks"); turn.say(md)
            return {"tool": "hooks", "final": True, "count": 0}
        r["angles"] = len({h["angle"] for h in r["hooks"]})
    r["count"] = len(r["hooks"])
    L = [f"## {r['count']} hook{'s' if r['count'] != 1 else ''} for {r['brief']['topic']}", "", f"Who it's for: {r['brief']['audience']}.", ""]
    for aid, label in H.ANGLES:
        hs = [h for h in r["hooks"] if h["angle"] == aid]
        if hs: L += [f"### {label}"] + [f"{i}. {h['hook']}" for i, h in enumerate(hs, 1)] + [""]
    if r["skipped_note"]: L += [f"_{r['skipped_note']}_", ""]
    L += [f"**How to use them:** {r['how_to_use']}"]
    md = "\n".join(L) + "\n"
    did = _save(turn, user, f"{r['count']} hooks: {r['brief']['topic'][:60]}", md, {"hooks": {"count": r["count"], "angles": r["angles"], "ai_added": added, "version": r["version"]}})
    turn.step(sid, status="done", detail=f"{r['count']} hooks, {r['angles']} angles")
    turn.say(md)
    turn.emit({"t": "suggest", "items": ["Write headlines to match", "Check my best hook for ad policy", "Plan a creative test with these"]})
    return {"tool": "hooks", "final": True, "count": r["count"], "id": did}

def t_headlines(turn, sid, c, user):
    from . import hook_lab as H
    turn.step(sid, label="Writing and scoring headlines", tool="headlines", status="running")
    b = _brief(turn, c, user)
    own = c.get("headline") or b.get("headline")
    if not own:
        m = re.search(r"(?:headline|score|rate|grade)[^:\n]{0,30}[:\n]\s*[\"“]?(.{6,140}?)[\"”]?\s*$", turn.user_text or "", re.I | re.S)
        if m and re.search(r"\b(?:score|rate|grade|review|is this|how good)\b", turn.user_text or "", re.I): own = m.group(1).strip()
    if own:
        try: bb = H.brief_from(dict(b, topic=b.get("topic") or own))
        except ValueError: bb = {}
        s = H.score_headline(own, bb, b.get("ad_promise", ""))
        md = f"## Headline score: {s['score']}/100\n\n> {own}\n\n" + ("**What to change**\n" + "\n".join(f"- {f}" for f in s["fixes"]) if s["fixes"] else "It covers every check.") + "\n\n**Checked for:** " + "; ".join(H.RUBRIC) + "\n"
        did = _save(turn, user, f"Headline score ({s['score']}/100)", md, {"headline_score": s["score"]})
        turn.step(sid, status="done", detail=f"{s['score']}/100"); turn.say(md)
        return {"tool": "headlines", "final": True, "score": s["score"], "id": did}
    if written := _write_creative(turn, sid, user, "headlines", b): return written
    try: r = H.headlines(b, ad_promise=b.get("ad_promise", ""))
    except ValueError as e: return _ask(turn, sid, "headlines", str(e) + " Tell me who it's for and the result they want too.")
    md = "## Headlines to test\n\n" + "\n".join(f"{i}. {h['headline']}  _(score {h['score']})_" for i, h in enumerate(r["headlines"], 1)) + f"\n\n**How to use them:** {r['how_to_use']}\n"
    did = _save(turn, user, "Headlines to test", md, {"headlines": len(r["headlines"])})
    turn.step(sid, status="done", detail=f"{len(r['headlines'])} headlines"); turn.say(md)
    return {"tool": "headlines", "final": True, "count": len(r["headlines"]), "id": did}

def t_market_stage(turn, sid, c, user):
    from . import market_psych as M
    turn.step(sid, label="Working out your market's stage", tool="market_stage", status="running")
    b = _brief(turn, c, user); t = (turn.user_text or "").lower()
    a = dict(b)
    a.setdefault("knows_problem", "no" if re.search(r"don't (?:know|realise|realize) they have", t) else "yes")
    a.setdefault("knows_solutions", "no" if re.search(r"don't know (?:there'?s|any) (?:a )?solution|never heard of (?:solutions|this)", t) else "yes")
    a.setdefault("knows_you", "yes" if re.search(r"\b(?:know (?:us|me|my brand)|already follow|warm audience|retarget)", t) else "no")
    a.setdefault("wants_it", "yes" if re.search(r"\b(?:ready to buy|already want)", t) else "no")
    mc = re.search(r"(\d+)\s+(?:competitors|others|companies|agencies)", t); a.setdefault("competitors", mc.group(1) if mc else "")
    a.setdefault("tired_of_claims", "yes" if re.search(r"heard it all|sceptical|skeptical|tired of|crowded|saturated", t) else "no")
    a["offer"] = b.get("topic") or b.get("offer") or "your offer"; a["pain"] = b.get("problem") or "the problem"
    r = M.stages(a); d = M.desire(" ".join(str(v) for v in b.values()))
    md = M.markdown_stages(r) + f"\n**Mass desire:** {d['primary']}. {d['message_note']}\n\n_I assumed the stage answers you didn't give; tell me if your buyers already know you or have heard every claim and I'll redo it._\n"
    did = _save(turn, user, "Market stage and message", md, {"market_stage": {"awareness": r["awareness"]["stage"], "sophistication": r["sophistication"]["stage"]}})
    turn.step(sid, status="done", detail=f"Awareness {r['awareness']['stage']}, sophistication {r['sophistication']['stage']}"); turn.say(md)
    return {"tool": "market_stage", "final": True, "id": did}

def t_persona(turn, sid, c, user):
    from . import market_psych as M
    turn.step(sid, label="Building your buyer persona", tool="persona", status="running")
    b = _brief(turn, c, user); b.setdefault("offer", b.get("topic", ""))
    try: r = M.persona(b)
    except ValueError as e: return _ask(turn, sid, "persona", str(e) + " If you can, add their main pains, what they want, and what stops them buying.")
    ai = {}
    try:
        from . import llm, prompt_library
        if r["missing"] and (llm.available() or llm._proxied()):
            out = prompt_library.run("persona.psyche", offer=b.get("offer"), audience=b.get("audience"), research_notes=json.dumps(r["step1_psyche"]))
            if not out["flags"].get("blocked") and isinstance(out["out"], dict): ai = out["out"]
    except Exception: ai = {}
    ps = r["step1_psyche"]
    for k in r["missing"]:
        if ai.get(k): ps[k] = [f"{x} (assumption)" for x in ai[k][:5] if isinstance(x, str)]
    pr = r["step2_persona"]
    L = ["## Buyer persona", "", "### Step 1: what they feel and want"] + [f"- **{k.replace('_', ' ').title()}:** " + ("; ".join(v) if v else "[add]") for k, v in ps.items()]
    L += ["", "### Step 2: the persona", f"- **Who:** {pr['who']}", f"- **Situation:** {pr['situation']}", f"- **Goals:** {'; '.join(pr['goals'])}", f"- **Pains:** {'; '.join(pr['pains'])}",
          f"- **Objections:** {'; '.join(pr['objections'])}", f"- **What makes them act:** {'; '.join(pr['buy_triggers'])}", f"- **Where their attention is:** {'; '.join(pr['attention'])}",
          f"- **Core desire:** {pr['desire']}", f"- **Core message:** {pr['core_message']}", "", r["next"]]
    md = "\n".join(L) + "\n"
    did = _save(turn, user, "Buyer persona", md, {"persona": True, "assumed": bool(ai)})
    turn.step(sid, status="done", detail="Persona ready"); turn.say(md)
    turn.emit({"t": "suggest", "items": ["Write 50 hooks for this persona", "What's my market's awareness stage?"]})
    return {"tool": "persona", "final": True, "id": did}

def t_convo_audit(turn, sid, c, user):
    from . import convo_audit as CA
    turn.step(sid, label="Auditing the conversation", tool="convo_audit", status="running")
    body = _body(turn, c) or ""
    if len(CA.parse(body)) < 2: body = turn.user_text or ""
    try: a = CA.audit(body, c.get("rep") or _kv(turn.user_text).get("rep"), _profile(user))   # the member's own profile words the 'why I ask' line
    except ValueError as e: return _ask(turn, sid, "convo_audit", str(e))
    md = CA.markdown(a)
    did = _save(turn, user, f"Conversation audit ({a['score']}/100)", md, {"convo_audit": {k: a[k] for k in ("score", "stage", "messages", "early_pitch", "opted_out", "speaker_basis", "asked_unanswered", "basis")}})
    turn.step(sid, status="done", detail=f"{a['score']}/100 ({a['stage']})"); turn.say(md)
    return {"tool": "convo_audit", "final": True, "score": a["score"], "id": did}

def t_sop(turn, sid, c, user):
    from . import sop_builder as S
    turn.step(sid, label="Writing the step-by-step guide", tool="sop", status="running")
    t = turn.user_text or ""; body = c.get("text") or _body(turn, c) or t
    title = c.get("title") or _kv(t).get("title") or (re.search(r"\bsop (?:for|on)\s+([^.:\n]{3,60})", t, re.I).group(1).strip() if re.search(r"\bsop (?:for|on)\s+([^.:\n]{3,60})", t, re.I) else "Procedure")
    try:
        if re.search(r"\bupdate (?:my|our|the|this) sop\b", t, re.I) and "## Steps" in t:
            old = t[t.index("#"):] if "#" in t else t
            parts = re.split(r"\n\s*(?:new notes?|changes?|update)\s*:\s*\n?", old, maxsplit=1, flags=re.I)
            if len(parts) < 2:
                return _ask(turn, sid, "sop", "Paste the current process guide, then a line 'New notes:' followed by what changed, and I'll merge them.")
            s = S.update(parts[0], parts[1], c.get("title")); note = f"\n_Updated: {_pl.n(s['changes']['steps_added'], 'new step')}, {_pl.n(s['changes']['rules_added'], 'new rule')}; {s['changes']['kept']} existing steps kept._\n"
        else:
            s = S.build(title, body); note = ""
            if title == "Procedure" and s.get("purpose") and not s["purpose"].startswith("To confirm"):
                nt = re.sub(r"^(?:how (?:we|to|you)\s+)", "", s["purpose"].rstrip(". "), flags=re.I)[:70]
                if len(nt.split()) >= 2: s["title"] = nt[:1].upper() + nt[1:]
    except ValueError as e: return _ask(turn, sid, "sop", str(e))
    md = S.markdown(s) + note
    did = _save(turn, user, f"Process guide: {s['title'][:80]}", md, {"skill_title": "Process guide", "sop": {"steps": len(s["steps"]), "gaps": len(s["gaps"])}})
    turn.step(sid, status="done", detail=f"{len(s['steps'])} steps, {len(s['gaps'])} to confirm"); turn.say(md)
    return {"tool": "sop", "final": True, "steps": len(s["steps"]), "id": did}

def t_prompts(turn, sid, c, user):
    from . import prompt_library as P, skill_export as K
    turn.step(sid, label="Opening the prompt library", tool="prompts", status="running")
    t = turn.user_text or ""
    if re.search(r"\bas an? (?:agent |claude |ai )?skill\b|\bexport\b", t, re.I):
        ref = c.get("export") or (re.search(r"\b([a-z]+\.[a-z_]+(?:@\d+)?)\b", t) or [None, None])[1]
        pid = (re.search(r"\b(pb[_-]?\w+|cap[_-]?\w+)\b", t) or [None, None])[1]
        try: x = K.prompt_skill(ref) if ref else (K.playbook_skill(pid, owner=_owner(user)) if pid else None)
        except KeyError as e: x = None; turn.say(f"I couldn't find {e}. ")
        if not x: return _ask(turn, sid, "prompts", "Tell me which prompt (for example hooks.generate) or playbook to export, and I'll give you a ready skill file.")
        md = f"## Skill file: {x['filename']}\n\n```markdown\n{x['markdown']}```\n"
        did = _save(turn, user, f"Skill file: {x['filename']}", md, {"skill_export": x.get("prompt") or x.get("playbook")})
        turn.step(sid, status="done", detail=x["filename"]); turn.say(md); return {"tool": "prompts", "final": True, "id": did}
    L = ["## Your prompt library", "", "Each prompt is versioned, so results stay repeatable. Ask for any of these and I'll run it for your business."]
    try:
        from . import attribution as _at
        _member = _at.hide_lessons(user)
    except Exception: _member = True
    for p in P.all_prompts():   # 15 Dec next round: a member reads the plain name; the internal reference ("sop.from_transcript@1") is for the owner
        if _member: L.append(f"- **{re.sub(r'SOP', 'Step-by-step guide', p['title'])}**: {p['purpose']}")
        else: L.append(f"- **{p['title']}** (`{p['ref']}`): {p['purpose']}")
    L += ["", "## What to ask in your first 90 days"]
    for ph in P.guide_90(): L += [f"**{ph['phase']}**"] + [f"- {q}" for q in ph["ask"]]
    md = "\n".join(L) + "\n"
    did = _save(turn, user, "Prompt library and 90-day guide", md, {"prompts": len(P.all_prompts())})
    turn.step(sid, status="done", detail=f"{len(P.all_prompts())} prompts"); turn.say(md)
    return {"tool": "prompts", "final": True, "id": did}

def t_insights(turn, sid, c, user):
    turn.step(sid, label="Reading what members ask", tool="insights", status="running")
    if not _owner(user): return _ask(turn, sid, "insights", "That view is for the workspace owner.")
    from . import assistant_insights as AI
    try: days = int(c.get("days") or (re.search(r"(\d+)\s*days?", turn.user_text or "") or [0, 30])[1])
    except (TypeError, ValueError): days = 30
    r = AI.report(days); md = AI.markdown(r)
    did = _save(turn, user, f"Assistant insights ({days} days)", md, {"insights": {"questions": r["questions"], "gaps": len(r["knowledge_gaps"])}})
    turn.step(sid, status="done", detail=f"{r['questions']} questions"); turn.say(md)
    return {"tool": "insights", "final": True, "id": did}

# ---------------------------------------------------------------- ad playbook tools (ad_playbook.py)
def t_copy_check(turn, sid, c, user):
    from . import ad_playbook as P
    turn.step(sid, label="Reviewing your copy", tool="copy_check", status="running")
    t = turn.user_text or ""; body = _body(turn, c)
    kind = c.get("kind") or ("page" if re.search(r"\b(?:sales|landing|opt-?in) page\b|\bpage copy\b", t, re.I) else "email" if re.search(r"\bemail\b", t, re.I) else "ad")
    temp = c.get("temperature") or ("retargeting" if re.search(r"\bretarget", t, re.I) else "warm" if re.search(r"\bwarm (?:traffic|audience)\b", t, re.I) else "cold")
    try: r = P.copy_check(body, kind, temp)
    except ValueError as e: return _ask(turn, sid, "copy_check", str(e))
    md = P.copy_markdown(r)
    did = _save(turn, user, f"Copy review ({r['score']}/100)", md, {"copy_check": {"score": r["score"], "kind": kind}})
    turn.step(sid, status="done", detail=f"{r['score']}/100"); turn.say(md)
    turn.emit({"t": "suggest", "items": ["Write 50 hooks for this offer", "Check this ad for policy issues"]})
    return {"tool": "copy_check", "final": True, "score": r["score"], "id": did}

def _kind(t, c):
    k = c.get("kind")
    if k: return k
    for rx, v in ((r"\b(?:30|thirty)[- ]?(?:seconds?|secs?|s)\b", "cold_30"), (r"(?:2|two)[- ]minute|120", "cold_120"), (r"\bexpert|high[- ]ticket", "expert"), (r"contrarian", "contrarian"), (r"scenario|risk", "scenario"),
                  (r"stor(?:y|ies)|reel|short|under 60", "story")):
        if re.search(rx, t, re.I): return v
    return "cold_60"

def t_ad_script(turn, sid, c, user):
    from . import ad_playbook as P
    turn.step(sid, label="Writing the video ad script", tool="ad_script", status="running")
    b = _brief(turn, c, user); t = turn.user_text or ""
    if written := _write_creative(turn, sid, user, "ad_script", b): return written
    m = re.search(r"\bscript\b[^.?!\n]{0,12}\bfor\s+(?:my\s+|our\s+)?([^.?!\n,]{3,60})", t, re.I)
    if m and not b.get("topic"): b["topic"] = m.group(1).strip()
    specific = re.search(r"(?i)\b(?:targeting|aimed at)\s+([^,.?!\n]+)", t)
    if specific:
        b["audience"] = specific[1].strip()
    target = re.search(r"(?i)\b(?:for|targeting|aimed at) ([^,.?!\n]+?)\s+(?:who (?:struggle with|have|need|are)|struggling with|facing|with)\s+([^,.?!\n]+)", t[specific.start():] if specific else t)
    if target:
        b.update(audience=target[1], problem=target[2])
    if not (b.get("problem") or b.get("pain")) or not (b.get("audience") or b.get("who")):
        return _ask(turn, sid, "ad_script", "To make this specific rather than generic, tell me who it's for and the problem they have, e.g.\n"
                    "audience: private dental clinics\nproblem: empty chairs midweek\nmechanism: (your method, optional)\nproof: (real results, optional)")
    try: r = P.script(b, _kind(t, c))
    except ValueError as e: return _ask(turn, sid, "ad_script", str(e) + " Add who it's for, their problem and your method, and I'll fill the script with them.")
    md = P.script_markdown(r, spoken=spoken_request(t))
    did = _save(turn, user, f"Video ad script: {r['title']}", md, {"ad_script": {"kind": r["kind"], "seconds": r["seconds"]}})
    turn.step(sid, status="done", detail=f"{r['title']}, ~{r['seconds']}s"); turn.say(md)
    turn.emit({"t": "suggest", "items": ["Write the 2-minute version", "Give me message angles to test"]})
    return {"tool": "ad_script", "final": True, "id": did}

def t_angles(turn, sid, c, user):
    from . import ad_playbook as P
    turn.step(sid, label="Building message angles", tool="angles", status="running")
    b = _brief(turn, c, user); t = turn.user_text or ""
    if written := _write_creative(turn, sid, user, "angles", b): return written
    m = re.search(r"\bangles?\b[^.?!\n]{0,20}\bfor\s+(?:my\s+|our\s+)?([^.?!\n,]{3,60})", t, re.I)
    if m and not b.get("topic") and not re.match(r"(?:ads?|marketing|creative)$", m.group(1).strip(), re.I): b["topic"] = m.group(1).strip()
    if not (b.get("problem") or b.get("pain")) or not (b.get("audience") or b.get("who")):
        return _ask(turn, sid, "angles", "To make this specific rather than generic, tell me who it's for and the problem they have, e.g.\n"
                    "audience: private dental clinics\nproblem: empty chairs midweek\nmechanism: (your method, optional)\nproof: (real results, optional)")
    try: r = P.angles(b)
    except ValueError as e: return _ask(turn, sid, "angles", str(e))
    md = P.angles_markdown(r)
    did = _save(turn, user, "Message angles to test", md, {"angles": r["count"]})
    turn.step(sid, status="done", detail=f"{r['count']} angles"); turn.say(md)
    turn.emit({"t": "suggest", "items": ["Turn these into a creative and placement plan", "Write a cold traffic script"]})
    return {"tool": "angles", "final": True, "count": r["count"], "id": did}

def t_creative_plan(turn, sid, c, user):
    from . import ad_playbook as P
    turn.step(sid, label="Planning creatives and placements", tool="creative_plan", status="running")
    b = _brief(turn, c, user); t = (turn.user_text or "").lower()
    if written := _write_creative(turn, sid, user, "creative_plan", b): return written
    plats = c.get("platforms") or [k for k in P.PLAT if re.search(r"\b" + k, t)] or None
    if isinstance(plats, str): plats = [x.strip().lower() for x in plats.split(",")]
    try: r = P.creative_plan(b, plats)
    except ValueError as e: return _ask(turn, sid, "creative_plan", str(e))
    md = P.plan_markdown(r)
    did = _save(turn, user, "Creative & placement plan", md + "\n```csv\n" + r["csv"] + "```\n", {"creative_plan": {"rows": len(r["rows"]), "concepts": r["concepts"]}})
    turn.step(sid, status="done", detail=f"{r['concepts']} concepts, {len(r['rows'])} placements"); turn.say(md)
    return {"tool": "creative_plan", "final": True, "id": did}

def _media_from_text(t):
    p = {"ads": [], "ad_sets": [], "domains": [], "spend_by_channel": {}}
    m = re.search(r"brand[^0-9\n]{0,30}(\d{1,3})\s*%", t, re.I)
    if m: p["brand_share"] = m.group(1)
    for ch, amt in re.findall(r"\b(meta|facebook|google|youtube|tiktok|linkedin)\b[^0-9£$\n]{0,12}[£$]?\s?([\d,]+)", t, re.I): p["spend_by_channel"][ch.lower()] = amt
    fr = re.search(r"frequency\s*(?:is|of|=|:)?\s*([\d.]+)", t, re.I); ct = re.findall(r"\bctr\s*(?:is|of|=|:|was|from)?\s*([\d.]+)\s*%?", t, re.I)
    m2 = re.search(r"\bctr[^0-9\n]{0,20}([\d.]+)\s*%?\s*(?:to|->|→|now)\s*([\d.]+)", t, re.I)
    if fr or ct or m2:
        a = {"name": "your ad"}
        if fr: a["frequency"] = fr.group(1)
        if m2: a["ctr_prev"], a["ctr"] = m2.group(1), m2.group(2)
        elif ct: a["ctr"] = ct[-1]
        p["ads"].append(a)
    secs = [int(x) * (60 if u.lower().startswith("m") else 1) for x, u in re.findall(r"(\d+)\s*(s|sec|secs|seconds|m|min|mins|minutes)\b", t, re.I)]
    if len(secs) >= 2 and re.search(r"same ad ?set|one ad ?set|together", t, re.I): p["ad_sets"].append({"name": "your ad set", "lengths": secs})
    ev = re.findall(r"\b(Lead|Purchase|CompleteRegistration|Schedule|InitiateCheckout|ViewContent|Contact|SubmitApplication)\b", t)
    if len(set(ev)) > 1 and re.search(r"priorit|event", t, re.I): p["domains"].append({"domain": "your domain", "priority_events": sorted(set(ev))})
    return p

def t_media_check(turn, sid, c, user):
    from . import ad_playbook as P
    turn.step(sid, label="Checking your media rules", tool="media_check", status="running")
    p = c.get("plan") if isinstance(c.get("plan"), dict) else _media_from_text(turn.user_text or "")
    if not any(p.get(k) for k in ("ads", "ad_sets", "domains", "spend_by_channel", "brand_share")):
        return _ask(turn, sid, "media_check", "Share a few numbers and I'll check them: spend per channel, % on brand ads, frequency and click-through per ad, "
                    "video lengths in each ad set, and the priority events on your domain.")
    r = P.media_check(p); md = P.media_markdown(r)
    did = _save(turn, user, "Media rules check", md, {"media_check": {"findings": r["count"]}})
    turn.step(sid, status="done", detail=f"{r['count']} to look at"); turn.say(md)
    return {"tool": "media_check", "final": True, "count": r["count"], "id": did}

# ---------------------------------------------------------------- parity pack (parity_pack.py)
def _pp_text(turn, c, trigger):
    body = _body(turn, c)
    if len(body.split()) < 5:
        t = turn.user_text or ""
        if "\n\n" in t:
            head, tail = t.split("\n\n", 1)
            if trigger.search(head) and len(tail.split()) >= 5 and not trigger.search(tail[:80]):
                return tail.strip()
        m = trigger.search(t)
        body = (t[m.end():] if m else t).strip(" :,.-\n") if len((t[m.end():] if m else t).split()) >= 5 else t
    return body

def t_digest(turn, sid, c, user):
    if not transcript(turn.user_text) and not getattr(turn,"att_kinds",None):
        if digest_request(turn.user_text):
            return _ask(turn,sid,"digest","Paste the conversation or attach the transcript so I can summarise it.")
        from . import agent
        return agent.t_coach(turn,sid,{"question":turn.user_text},user)
    from . import parity_pack as PP
    turn.step(sid, label="Summarising the conversation", tool="digest", status="running")
    t = turn.user_text or ""; body = _body(turn, c)
    kind = c.get("kind") or ("call" if re.search(r"\b(?:call|meeting|transcript|zoom)\b", t[:300], re.I) and not re.search(r"\bgroup chat\b", t[:300], re.I) else "group")
    try: r = PP.digest(body, kind)
    except ValueError as e: return _ask(turn, sid, "digest", str(e) + " Export the chat (or paste the transcript) and send it with 'summarise this'.")
    md = PP.digest_markdown(r)
    if kind == "call":   # live 300: "summarise this call" gave raw lines and a keyword list; a call gets the situation, objections, decisions and next steps
        try:
            from . import call_summary as _cs
            md = _cs.markdown(body, r)
            # An attributed, exact quote is a statement by the caller.
            # Only protect complete, safe quotes present in this transcript.
            from . import member_face, static_review
            source = static_review.safe_reading(body)
            quoted = [q for q in re.findall(r'(?i)\bsaid ["“]([^"”\n]{8,500})["”]', md)
                      if q in source and member_face.scrub(q) == q]
            if quoted: static_review._register_lines(turn, quoted)
        except Exception: traceback.print_exc()
    did = _save(turn, user, f"{'Call' if kind == 'call' else 'Group chat'} summary", md, {"digest": {"messages": r["messages"], "actions": len(r["actions"])}})
    turn.step(sid, status="done", detail=f"{len(r['actions'])} action items"); turn.say(md)
    turn.emit({"t": "suggest", "items": ["Read this summary out as a voice note", "Turn the action items into a checklist"]})
    return {"tool": "digest", "final": True, "actions": len(r["actions"]), "id": did}

SEC = re.compile(r"^\s*(answer key|key|answers?|rubric|marking guide)\s*:?\s*$", re.I | re.M)
def _grade_parse(text):
    parts = SEC.split(text or ""); out = {"answers": {}, "key": {}, "rubric": {}}
    for i in range(1, len(parts) - 1, 2):
        name = parts[i].lower(); dst = "key" if "key" in name else "rubric" if ("rubric" in name or "marking" in name) else "answers"
        for q, v in re.findall(r"^\s*(?:q(?:uestion)?\s*)?(\d{1,3}|[a-z]\w{0,10})\s*[:.)=-]\s*(.+)$", parts[i + 1], re.I | re.M):
            q = "q" + q.lower().lstrip("q") if q.isdigit() or q.lower().startswith("q") else q.lower()
            out[dst][q] = {"points": [x.strip() for x in re.split(r"[;|]|,\s*(?=[a-z])", v) if x.strip()], "min_words": 15} if dst == "rubric" else v.strip()
    m = re.search(r"pass(?: mark)?\s*(?:is|=|:|at)?\s*(\d{1,3})\s*%", text or "", re.I)
    out["pass_mark"] = int(m.group(1)) if m else 70
    return out

def t_grade(turn, sid, c, user):
    from . import parity_pack as PP
    turn.step(sid, label="Grading the assignment", tool="grade", status="running")
    g = {k: c[k] for k in ("answers", "key", "rubric") if isinstance(c.get(k), dict)} or _grade_parse(turn.user_text or c.get("text") or "")
    try: r = PP.grade(g.get("answers"), g.get("key"), g.get("rubric"), g.get("pass_mark", 70))
    except ValueError as e:
        return _ask(turn, sid, "grade", str(e) + " Format:\nAnswers:\nQ1: b\nQ2: (their written answer)\nKey:\nQ1: b\nRubric:\nQ2: point one; point two; point three")
    md = PP.grade_markdown(r)
    did = _save(turn, user, f"Assignment grade ({r['score']}%)", md, {"grade": {"score": r["score"], "passed": r["passed"]}})
    turn.step(sid, status="done", detail=f"{r['score']}% {'pass' if r['passed'] else 'not yet'}"); turn.say(md)
    return {"tool": "grade", "final": True, "score": r["score"], "passed": r["passed"], "id": did}

def t_spar(turn, sid, c, user):
    from . import parity_pack as PP
    turn.step(sid, label="Pressure-testing your idea", tool="spar", status="running")
    body = _pp_text(turn, c, R["spar"])
    try: r = PP.spar(body)
    except ValueError as e: return _ask(turn, sid, "spar", str(e))
    md = PP.spar_markdown(r)
    did = _save(turn, user, "Idea pressure test", md, {"spar": {"flags": len(r["flags"])}})
    turn.step(sid, status="done", detail=f"{len(r['flags'])} weak spots"); turn.say(md)
    return {"tool": "spar", "final": True, "flags": len(r["flags"]), "id": did}

WORDN = {"one": 1, "two": 2, "three": 3, "four": 4, "five": 5, "six": 6, "seven": 7, "eight": 8, "nine": 9, "ten": 10, "a single": 1}
NUMR = r"(\d+(?:\.\d+)?(?:\s*(?:-|–|to)\s*\d+(?:\.\d+)?)?)"

def _cap_parse(t):
    t = re.sub(r"\b(one|two|three|four|five|six|seven|eight|nine|ten|a single)\b(?=\s+(?:full[- ]time\s+)?(?:closers?|sales ?reps?|reps?|salespeople|sales people|sellers))",
               lambda m: str(WORDN[m.group(1).lower()]), t, flags=re.I)
    def num(x):
        v = [float(y) for y in re.findall(r"\d+(?:\.\d+)?", x)]; return sum(v) / len(v) if v else None
    def n(rx):
        m = re.search(rx, t, re.I); return num(next(g for g in m.groups() if g)) if m else None
    closers = n(r"(\d+)\s+(?:full[- ]time\s+)?(?:closers?|sales ?reps?|reps?\b|salespeople|sales people|sellers)\b|closers?\s*[:=]\s*(\d+)") or \
        (1 if re.search(r"\bone closer\b|\bmy closer\b", t, re.I) else None)
    days = n(r"(\d)\s*days? (?:a|per) week") or 5
    WK = r"(?:a|per|each|every)\s+week|weekly|/\s*w(?:ee)?k"
    wk = n(NUMR + r"\s*(?:booked\s+|sales\s+|discovery\s+|strategy\s+|qualified\s+)*(?:calls?|appointments?|meetings?|consults?|consultations?)(?:\s+(?:booked|in total|total))?\s*(?:" + WK + r")|" + NUMR + r"\s+booked\s+(?:calls?\s+)?(?:" + WK + r")|booked\s*[:=]\s*(\d+)")
    each = re.search(r"\b(?:each|apiece|per (?:closer|rep|person|head))\b", t, re.I) and not re.search(r"\b(?:in total|total|across (?:the|all|\d+))\b", t, re.I)
    if wk is not None and each and closers: wk = wk * closers
    day = n(NUMR + r"\s*(?:booked )?(?:calls?|appointments?) (?:a|per|each) day")
    if wk is None and day is not None: wk = day * days * (closers or 1 if each else 1)
    sr = n(r"(\d{1,3})\s*%\s*show|show(?:[- ]up)?(?: rate)?(?: is| of| at|:)?\s*(\d{1,3})\s*%")
    mx = n(r"max(?:imum)?\s*(?:of\s*)?(\d+)\s*calls?") or 6
    return wk, closers, days, sr, mx

def t_capacity(turn, sid, c, user):
    from . import parity_pack as PP
    turn.step(sid, label="Checking closer capacity", tool="capacity", status="running")
    wk, cl, days, sr, mx = _cap_parse(turn.user_text or "")
    p = _profile(user)
    if cl is None and p.get("team"): cl = _cap_parse(str(p["team"]))[1]       # "2 closers, 1 setter" from onboarding
    if sr is None and p.get("show_rate") not in (None, ""):
        try: sr = float(p["show_rate"])
        except (TypeError, ValueError): pass
    if wk is None or cl is None:
        return _ask(turn, sid, "capacity", "Tell me how many calls get booked a week, how many closers you have, and (optional) your show rate, "
                    "e.g. '60 booked calls a week, 2 closers, 70% show rate'.")
    r = PP.closer_capacity(wk, cl, int(days), int(mx), sr); md = PP.capacity_markdown(r)
    did = _save(turn, user, f"Closer capacity ({r['status']})", md, {"capacity": {"utilisation": r["utilisation"], "status": r["status"]}})
    turn.step(sid, status="done", detail=f"{r['utilisation']}% booked"); turn.say(md)
    return {"tool": "capacity", "final": True, "status": r["status"], "id": did}

def t_offer_ladder(turn, sid, c, user):
    from . import parity_pack as PP
    turn.step(sid, label="Building your offer ladder", tool="offer_ladder", status="running")
    t = turn.user_text or ""; b = _brief(turn, c, user); pf = _profile(user)
    if written := _write_creative(turn, sid, user, "offer_ladder", b): return written
    core = c.get("offer") or b.get("offer") or ""
    m = None   # was unbound when the quoted/`called` branch below found the name (UnboundLocalError at `elif m and not core`)
    if not core:
        named = re.search(r"\b(?:called|named)\s+([A-Z][A-Za-z0-9][A-Za-z0-9'&-]*(?:\s+[A-Z][A-Za-z0-9'&-]*){0,3})", t) or \
                re.search(r"\b(?:core offer|offer|programme|program|package|product)\s+of\s+['\"]([^'\"]{3,80})['\"]", t, re.I) or \
                re.search(r"['\"]([A-Z][^'\"]{2,60})['\"]\s*(?:which is |, )?priced", t) or \
                re.search(r"\baround (?:the |our |my )?(?:core )?(?:language tutor |coaching |service )?package\b", t, re.I)
        if named:
            core = (named.group(1) if named.lastindex else named.group(0)).strip()
            if core.lower().startswith("around"): core = "language tutor package"
    if not core:
        m = re.search(r"\b(?:offer|programme|program|package|service|product)\b[^.?!\n]{0,40}?\b(?:is|called|named)\s+(?:the\s+)?[\"'“‘]([^\"'”’]{3,80})[\"'”’]", t, re.I) or \
            re.search(r"\b((?:[A-Z][\w'&-]*\s+){1,5}(?:[Pp]rogramme|[Pp]rogram|[Pp]ackage|[Pp]lan|[Cc]ourse|[Cc]oaching|[Bb]undle|[Mm]embership|[Ss]ervice|[Ss]ession|[Aa]udit|[Kk]it|[Aa]ccelerator|[Ii]ntensive|[Mm]astermind|[Rr]etainer|[Bb]ootcamp|[Cc]hallenge|[Ww]orkshop))\b", t)
        if m and re.match(r"(?:I|My|Our|The|Hi|Hey|Can|Could)\s", m.group(1)): m = None
        if not m:   # "the Back to Basics physio package we offer for £49" (lower-case joiners inside a name)
            m = re.search(r"\b(?:the|our|my)\s+([A-Z][\w'&-]*(?:\s+[\w'&-]+){0,5}?\s+(?:programme|program|package|plan|course|coaching|bundle|membership|service|session|audit|kit|accelerator|intensive|mastermind|retainer|bootcamp|challenge|workshop))\b", t)
    if not core and not m:
        m = re.search(r"\b(?:for|around|above|below|on top of|under)\s+(?:my|our)\s+(.+?)(?=\s+(?:at|for|priced|which|that|costing)\b|[,.?!\n(]|$)", t, re.I) or \
            re.search(r"\bi (?:sell|offer|run)\s+(?:an?\s+)?(.+?)(?=\s+(?:at|for|priced)\b|[,.?!\n(]|$)", t, re.I)
        if not m:   # "my core offer is the Full Recovery Programme priced at £497" / "Full Recovery Programme (£497)" / "called X"
            m = re.search(r"\b(?:offer|programme|program|package|service|product)\b(?:\s+for\s+[^,.?!\n]{1,40}?)?(?:,)?\s+(?:which\s+)?(?:is|called|named)\s+(?:the\s+|a\s+|an\s+|my\s+|our\s+)?[\"']?(.+?)[\"']?(?=\s+(?:at|for|priced|costing|which|that)\b|\s*[,.?!\n(]|$)", t, re.I) or \
                re.search(r"((?:[A-Z][\w'&-]*\s+){1,5}(?:Programme|Program|Package|Plan|Course|Coaching|Bundle|Membership|Service|Session|Audit|Kit|Accelerator|Intensive|Mastermind|Retainer))\b", t)
        core = m.group(1).strip() if m else (str(pf.get("offer") or "") or b.get("topic", ""))
    elif m and not core: core = m.group(1).strip()
    MON = r"[£$€]\s?[\d,.]+\s*k?\b"
    RNG = MON + r"(?:\s*(?:-|–|to)\s*" + MON + r")?"
    def _v(x):
        x = re.sub(r"[^\d.k]", "", x.lower().split("-")[0].split("–")[0].split("to")[0])
        try: return float(x[:-1]) * 1000 if x.endswith("k") else float(x or 0)
        except ValueError: return 0.0
    ENTRY_W = r"\b(?:entry|low[- ]ticket|starter|front[- ]end|tripwire|first[- ]step|intro(?:ductory)?|starting point|affordable|cheaper|budget option|taster|trial)\b"
    mons = [(mm.start(), mm.end(), mm.group(0)) for mm in re.finditer(RNG, t)]
    entry, pm_txt = "", ""
    if len(mons) >= 2 and re.search(ENTRY_W, t, re.I):
        # "core X priced at £197 ... a starting point around £47-£67": the smaller figure is the entry, the larger the core price
        lo = min(mons, key=lambda x: _v(x[2])); hi = max(mons, key=lambda x: _v(x[2]))
        if lo is not hi: entry, pm_txt = re.sub(r"\s+", "", lo[2]).replace("to", "-"), hi[2]
    elif len(mons) == 1:
        a, z, v = mons[0]
        if re.search(ENTRY_W + r"[^.?!\n]{0,25}$", t[:a], re.I) and not re.search(r"\b(?:priced at|costs?|charge|sell (?:it|this) (?:at|for)|core)\b[^.?!\n]{0,25}$", t[:a], re.I):
            entry = re.sub(r"\s+", "", v).replace("to", "-")
        else: pm_txt = v
    pm = None if (entry or pm_txt) else re.search(r"\b[\d,.]+\s*k?\s*(?:pounds|dollars|gbp|usd)\b", t, re.I)
    if pm_txt: pm = re.search(re.escape(pm_txt), t)
    price = c.get("price") or (pm.group(0) if pm else "")
    if not price and pf.get("price") not in (None, "") and core and core == str(pf.get("offer") or ""): price = pf["price"]
    ctx = t + (" " + " ".join(str(pf.get(k) or "") for k in ("niche", "deliverables")) if pf else "")
    try: r = PP.offer_ladder(core, price, c.get("audience") or b.get("audience", ""), ctx, entry_price=entry)
    except ValueError as e: return _ask(turn, sid, "offer_ladder", str(e) + " e.g. 'offer ladder for my 12-week coaching programme at £3,000'.")
    md = PP.ladder_markdown(r)
    did = _save(turn, user, "Offer ladder", md, {"offer_ladder": {"core": r["core"][:80]}})
    turn.step(sid, status="done", detail="3 tiers"); turn.say(md)
    return {"tool": "offer_ladder", "final": True, "id": did}

def t_comment_dm(turn, sid, c, user):
    from . import parity_pack as PP
    turn.step(sid, label="Drafting your comment-to-DM flow", tool="comment_dm", status="running")
    t = turn.user_text or ""; b = _brief(turn, c, user)
    if written := _write_creative(turn, sid, user, "comment_dm", b): return written
    km = re.search(r"\b(?:keyword|word|comments?|commenting|types?)\s+(?:the\s+)?(?:(?:key)?word\s+)?['\"]([A-Za-z0-9]{2,12})['\"]", t, re.I) or \
        re.search(r"\bcomment(?:ing)?\s+(?:the\s+)?(?:word\s+)?['\"]([A-Za-z0-9]{2,12})['\"]", t, re.I) or \
        re.search(r"\b(?:keyword|word|comments?|commenting)\s+(?:the\s+)?(?:(?:key)?word\s+)?([A-Z0-9]{3,12})\b", t) or \
        re.search(r"\b(?:keyword|word)\s+([A-Za-z0-9]{3,12})(?=\s|[,.?!]|$)", t, re.I)
    kw = c.get("keyword") or (km.group(1) if km and km.group(1).lower() not in ("to", "and", "the", "automation", "trigger", "keyword", "flow", "sequence", "word", "on", "dm") else "")
    offer = c.get("offer") or ""
    if not offer:
        # Prefer the full quoted title after called/named (colons allowed inside quotes).
        m = re.search(r"\b(?:called|named)\s+['\"]([^'\"]{5,120})['\"]", t, re.I) or \
            re.search(r"\b(?:dm|message|link)\s+(?:with|to|containing|for)\s+(?:a link to (?:download )?)?(?:my |our |a |an |the )?((?:free|complimentary)\s+.+?)(?=\s+(?:as|when|so|to|on)\b|[,.?!\n(]|$)", t, re.I) or \
            re.search(r"\b(?:get|receive|send(?:s|ing)? them|deliver)\s+(?:a dm with\s+|a link to\s+(?:download\s+)?)?(?:my |our |a |an |the )?((?:free|complimentary)\s+.+?)(?=\s+(?:as|when|so|to|on)\b|[,.?!\n(]|$)", t, re.I) or \
            re.search(r"\b((?:free|complimentary)\s+['\"]?[\w' -]{3,60}?['\"]?\s*(?:pdf|guide|checklist|voucher|consult(?:ation)?|call|session|template|audit|e-?book|webinar|class|trial|quote|inspection|sample)s?)\b", t, re.I) or \
            re.search(r"\b(?:freebie|lead magnet)\s*[-:]\s*(?:a |an |the )?(?:downloadable\s+)?['\"]([^'\"]{5,120})['\"](?:\s*PDF)?", t, re.I) or \
            re.search(r"['\"]([^'\"]{5,120}(?:Checklist|Guide|Workbook|Timeline|E-?book)[^'\"]*)['\"]", t, re.I)
        if m: offer = re.sub(r"['\"]", "", m.group(1)).strip().rstrip('"').rstrip("'")
    if not offer:
        m = re.search(r"\b(?:for|to (?:get|send|give away|promote)|giving away|promoting|send(?:ing)? them)\s+(?:my |our |a |an |the )?(.+?)(?=\s+(?:to|for|when|with)\b|[,.?!\n(]|$)", t, re.I)
        offer = m.group(1).strip() if m and not re.match(r"(?:comments?|instagram|ig|posts?|people)\b", m.group(1), re.I) else (b.get("offer") or str(_profile(user).get("offer") or ""))
    try: r = PP.comment_dm(offer, kw, c.get("audience") or b.get("audience", ""))
    except ValueError as e: return _ask(turn, sid, "comment_dm", str(e) + " e.g. 'comment-to-DM flow for my free ad checklist, keyword CHECKLIST'.")
    md = PP.comment_dm_markdown(r)
    did = _save(turn, user, "Comment-to-DM flow", md, {"comment_dm": {"keyword": r["keyword"]}})
    turn.step(sid, status="done", detail=f"keyword {r['keyword']}, 3 DMs (drafts)"); turn.say(md)
    return {"tool": "comment_dm", "final": True, "id": did}

def t_simplify(turn, sid, c, user):
    from . import parity_pack as PP
    turn.step(sid, label="Simplifying the wording", tool="simplify", status="running")
    body = _pp_text(turn, c, R["simplify"])
    if len((body or "").split()) < 5: return _ask(turn, sid, "simplify", "Paste the message or copy to simplify.")
    ai = None
    try:
        from . import llm, prompt_library
        if llm.available() or llm._proxied():
            x = prompt_library.run("copy.simplify", max_tokens=1500, temperature=0.2, text=body)
            if not x["flags"].get("blocked") and isinstance(x["out"], dict): ai = x["out"].get("text")
    except Exception: ai = None
    try: r = PP.simplify(body, rewrite=ai)
    except ValueError as e: return _ask(turn, sid, "simplify", str(e))
    md = PP.simplify_markdown(r)
    did = _save(turn, user, "Plain-language rewrite", md, {"simplify": {"before": r["grade_before"], "after": r["grade_after"]}})
    turn.step(sid, status="done", detail=f"grade {r['grade_before']} → {r['grade_after']}"); turn.say(md)
    return {"tool": "simplify", "final": True, "id": did}

def t_strategist(turn, sid, c, user):
    from . import parity_pack as PP
    u = user.get("username") or "anon"; t = turn.user_text or ""
    turn.step(sid, label="Strategist", tool="strategist", status="running")
    st = PP.strat_state(u)
    if st and not _strat_here(st, getattr(turn, "tid", None)) and not STOP_STRAT.search(t): st = None   # another thread's (or a stale) strategist: start fresh here
    if st and STOP_STRAT.search(t):
        PP.strat_save(u, None); turn.step(sid, status="done", detail="stopped")
        turn.say("Strategist stopped. Your answers so far are cleared; say 'walk me through my ad launch' (or offer / webinar) to start again.")
        return {"tool": "strategist", "final": True, "stopped": True}
    if not st or R["strategist"].search(t):
        flow = c.get("flow") or ("webinar" if re.search(r"webinar", t, re.I) else "offer" if re.search(r"\boffer\b", t, re.I) and not re.search(r"\bads?\b", t, re.I) else "ad_launch")
        if flow not in PP.FLOWS: flow = "ad_launch" if "ad_launch" in PP.FLOWS else next(iter(PP.FLOWS))   # 15 Dec: a flow name the planner made up
        st = {"flow": flow, "answers": {}, "started": int(time.time()), "tid": getattr(turn, "tid", None)}; ans = None
    else: ans = t
    answers, pending, problem = PP.strat_step(st["flow"], st["answers"], ans)
    st["answers"] = answers
    if pending:
        PP.strat_save(u, st); md = PP.strat_markdown(st["flow"], answers, pending, problem)
        turn.step(sid, status="blocked", detail=f"step {len(answers) + 1} of {len(PP.FLOWS[st['flow']]['steps'])}"); turn.say(md)
        return {"tool": "strategist", "final": True, "needs": True, "step": len(answers) + 1, "refused": bool(problem)}
    PP.strat_save(u, None); done = PP.strat_plan(st["flow"], answers); md = PP.strat_markdown(st["flow"], answers, None, None, done)
    did = _save(turn, user, done["title"] + " plan", md, {"strategist": {"flow": st["flow"]}})
    turn.step(sid, status="done", detail="plan ready"); turn.say(md)
    return {"tool": "strategist", "final": True, "done": True, "id": did}

TOOLS = {"ad_check": (t_ad_check, "Ad compliance"), "hooks": (t_hooks, "Hooks"), "headlines": (t_headlines, "Headlines"), "market_stage": (t_market_stage, "Market stage"),
         "persona": (t_persona, "Buyer persona"), "convo_audit": (t_convo_audit, "Conversation audit"), "sop": (t_sop, "Process guide"), "prompts": (t_prompts, "Prompt library"),
         "insights": (t_insights, "Insights"), "copy_check": (t_copy_check, "Copy review"), "ad_script": (t_ad_script, "Video ad script"),
         "angles": (t_angles, "Message angles"), "creative_plan": (t_creative_plan, "Creative plan"), "media_check": (t_media_check, "Media rules check"),
         "digest": (t_digest, "Conversation summary"), "grade": (t_grade, "Assignment grading"), "spar": (t_spar, "Pressure test"), "capacity": (t_capacity, "Closer capacity"),
         "offer_ladder": (t_offer_ladder, "Offer ladder"), "comment_dm": (t_comment_dm, "Comment-to-DM flow"), "simplify": (t_simplify, "Plain language"), "strategist": (t_strategist, "Strategist")}

def register():
    for k, (f, label) in TOOLS.items(): agent.TOOLS[k] = f; agent.LABELS[k] = label

if "ad_check" not in agent.TOOLS: register()
