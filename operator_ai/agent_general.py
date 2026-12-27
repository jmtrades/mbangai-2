"""grokparity: GENERAL CHAT on any topic. Before this, anything that wasn't about the member's business got either a 1-3 sentence
'helpful assistant' line (coach._plain) or a refusal from the planner ("Sorry, I only build growth assets..."). Now a non-business ask
(explain a concept, plan a trip, fix some code, write a personal email, a poem, maths, translation, general advice) gets a full answer in
the same voice as the rest of the app (tools.persona(): MBang AI on programme instances, the neutral brand on buyer tenants), with no pivot
onto their offer, no 'Your move today' and no citations. Business asks keep the coach / build routes. Switch off with OPERATOR_GENERAL_CHAT=0."""
from . import mbang_method as _mm
import os, re, traceback
from . import agent

def on(): return os.environ.get("OPERATOR_GENERAL_CHAT", "1") != "0"

GENERAL_SYS = ("\n\nTHIS MESSAGE IS NOT ABOUT THEIR BUSINESS. Answer supported parts honestly. Never invent a fact, link, action or account value. Label worked examples Illustrative example. "
    "direct, confident, warm, the member’s language (UK spelling for English), no filler openers ('Great question', 'Sure!'), no em dashes. Do the actual task: "
    "an explanation gets a clear explanation with a worked example; a trip or plan gets every day/step laid out; code gets the fix in a fenced "
    "code block plus why; maths gets the working and the answer (double-check the arithmetic); a letter or email gets the full text ready to send; "
    "a poem or story gets the piece itself; a translation gets each language on its own line. Use markdown headings or lists only where they help. "
    "Length: as long as the task needs and no longer (a quick fact is one or two lines; a 3-day plan can be 300+ words). "
    "Do NOT relate it to their business, offer or coaching, do NOT end with 'Your move today', do NOT add [S#] refs or say what the lessons cover, "
    "never refuse an ordinary request and never steer them back to business. For current facts (today's prices, news, live rates) say they "
    "can ask you to search the web for the latest. Legal, medical or tax specifics: give the general picture and say to check with a qualified "
    "professional. Never claim to be a real person; never invent quotes, stories or results attributed to anyone.")

_BIZ_STRONG = re.compile(r"\b(?:my|our)\s+(?:business|offer|course|clients?|customers?|leads?|funnel|ads?|webinar|vsl|pricing|sales|students?|programme|brand|niche|launch|audience)\b|"
                         r"\b(?:icp|cpl|cpa|roas|webinar|vsl|funnel|lead magnet|sales call|closer|setter|objection|ad (?:copy|account|creative)|outreach|cold (?:dm|email|call))\b", re.I)
_GEN = re.compile(r"\b(?:poems?|haikus?|limericks?|sonnet|short story|bedtime story|jokes?|riddle|song lyrics|rap about|"
                  r"translate|in (?:french|spanish|german|italian|portuguese)\b|"
                  r"capital of|population of|who (?:won|invented|wrote|was|is)|when (?:was|did)|how (?:far|tall|old|many \w+ (?:are|is) (?:in|there))|"
                  r"recipes?|cook (?:a|an|me)|weather|"
                  r"trip to|holiday (?:in|to)|itinerary|things to do in|where to eat in|"
                  r"landlord|neighbou?r|council|my (?:mum|mom|dad|gp|doctor|school|bank|kid'?s? teacher)|"
                  r"python|javascript|typescript|sql|regex|bash|excel formula|this (?:code|error|function|script)|stack ?trace|traceback|def \w+\(|console\.log|print\()", re.I)
_GEN_SOFT = re.compile(r"\b(?:explain (?:how|what|why)|how does .{3,60} work|what(?:'s| is| are) (?:a |an |the )?(?:compound interest|inflation|photosynthesis|black holes?|blockchain|quantum \w+|an? api|recursion|dns|the difference between)|"
                       r"\d+(?:\.\d+)?\s*%\s*of\b|calculate|square root|convert \d|what(?:'s| is) \d[\d.,]*\s*[x*/+-]\s*\d)", re.I)
_TOOLY = re.compile(r"\b(?:run|execute|scaffold|build me|make me (?:a|an) (?:working|web|app|word|excel|powerpoint|spreadsheet|deck|pdf|chart|image|video|voice)|"
                    r"generate (?:an? )?(?:image|picture|video)|search the web|look up|latest|current|today'?s|news|remind|remember|voice note|read (?:this|it) back|"
                    r"on your computer|in my sandbox|computer:|\.csv|\.xlsx|spreadsheet|chart|deck|slides?|\[Attached )", re.I)

def wants(text):
    """A clearly general ask (not their business, not a tool job like run/build/search/remind/make a file)."""
    t = (text or "").strip()
    if not on() or not t or len(t) > 4000: return False
    if _TOOLY.search(t) or _BIZ_STRONG.search(t): return False
    try:   # NEW-58: "turn this script into a video ad" is a render from the member's script, not a code question about "this script"
        from . import chat_quote
        if chat_quote.renders_from_script(t) and agent.creative_intent(t): return False
    except Exception: traceback.print_exc()
    if re.search(r"\bwrite\b.{0,40}\b(?:email|letter|message)\b", t, re.I) and not re.search(r"\b(?:landlord|neighbou?r|council|mum|mom|dad|doctor|gp|school|bank|teacher|friend|insurer|airline|hotel|complaint|apolog)", t, re.I):
        return False   # 'write an email' with no personal recipient may be marketing: let the normal routes decide
    if _GEN.search(t): return True
    from . import member_method
    return bool(_GEN_SOFT.search(t)) and not member_method._BIZ.search(re.sub(r"\bpercent\w*|\btotal\b", "", t))

def fast(text, tid, user):
    try:
        if wants(text): return {"action": "tools", "say": "", "calls": [{"tool": "answer"}]}, "general"
    except Exception: traceback.print_exc()
    return None

def _history(tid, n=6):
    try: rows = agent._prior_turns(tid, n)
    except Exception: rows = []
    return "\n".join(f"{h['role'].upper()}: {(h.get('text') or '')[:700]}" for h in rows[-n:])

@_mm.applies(kind='coaching', text=0)
def answer_text(question, history="", mem="", max_tokens=1400):
    """Non-streaming general answer (coach off-topic path, channels). None if AI is unavailable or the answer trips a guard."""
    from . import llm, tools, guardrails, voice_style
    try:
        out, _ = llm.chat(tools.persona() + GENERAL_SYS + " Return JSON: {\"answer\": \"markdown\"}",
                          (f"EARLIER IN THIS CHAT:\n{history}\n\n" if history else "") + (mem + "\n\n" if mem else "") + f"MESSAGE: {question}",
                          json_mode=True, max_tokens=max_tokens, temperature=0.4)
        a = (out.get("answer") or "").strip()
    except Exception:
        return None
    if not a: return None
    a, _ = guardrails.redact_deceptive(a)
    a = voice_style.depersonalise(a)
    return agent.safe(a).strip() or None

def t_answer(turn, sid, c, user):
    from . import llm, tools, guardrails, voice_style, agent_memory
    if c.get("scope"):
        from . import request_scope
        request_scope.answer(turn,c["scope"],user)
        return {"tool":"answer","final":True}
    q = agent.scrub(turn.user_text)[:4000]
    turn.step(sid, label="Thinking it through", tool="answer", status="running")
    if not (llm.available() or llm._proxied()):
        turn.step(sid, status="done")
        turn.say("I need the AI switched on to answer that one properly. Ask me anything about your business and I'll work from your profile.")
        return {"tool": "answer", "final": True, "ai": False}
    hist = _history(turn.tid)
    try: mem = agent_memory.block(user["username"], q)
    except Exception: mem = ""
    def _post(x):   # runs on each segment BEFORE it is shown, so nothing already on screen is ever rewritten
        x, _red = guardrails.redact_deceptive(x)
        return agent.unbacked_claims(voice_style.depersonalise(x), [{"tool": "answer"}])   # gp5: a general answer makes no file, so it never says one is ready
    turn.stream(tools.persona() + GENERAL_SYS, (f"EARLIER IN THIS CHAT:\n{hist}\n\n" if hist else "") + (mem + "\n\n" if mem else "") + f"MESSAGE: {q}",
                "I couldn't finish that one just now. Ask me again and I'll pick it straight back up.", max_tokens=int(c.get("max_tokens") or 1400), post=_post)
    turn.step(sid, status="done", detail="General answer")
    return {"tool": "answer", "answered": True, "final": True}

TOOL_DOC = ("- answer: a full answer to anything that is NOT about their business: general knowledge, explanations, travel, personal emails or letters, "
            "poems and stories, code questions, maths, translations, everyday advice. Never refuse these and never steer back to business. args: none")

def register():
    agent.TOOLS["answer"] = t_answer; agent.LABELS["answer"] = "Answer"

if "answer" not in agent.TOOLS: register()
