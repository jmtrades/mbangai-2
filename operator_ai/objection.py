"""v5 P0-10: "a prospect says 'I need to talk to my spouse first', what do I say?" gets the words to say for that objection, never a
general four-step summary of a sales call.

- kind(text):   which objection it is ("partner", "think", "price", "time", "trust") or ""
- wants(text):  the member asks how to answer an objection
- plain(kind):  the answer with no writer available, written for that objection
- handle():     the chat turn"""
import json
import logging
import re

_log = logging.getLogger("operator_ai.objection")

_KIND = (
    ("partner", re.compile(r"\b(?:spouse|wife|husband|partner|fianc[\u00e9e]+|significant other|other half)\b", re.I)),
    ("think", re.compile(r"\b(?:think (?:about it|it over|on it|this over)|sleep on it|let me think|time to think|get back to you|mull it over)\b", re.I)),
    ("price", re.compile(r"\b(?:too (?:expensive|pricey|much(?: money)?|dear)|can(?:'|\u2019)?t afford|cannot afford|(?:not in|out of) (?:the|my|our) budget|no budget|don(?:'|\u2019)?t have the (?:money|budget)|costs? too much|price objection|cheaper)\b", re.I)),
    ("time", re.compile(r"\b(?:no time|too busy|(?:not|isn(?:'|\u2019)?t) (?:the right|a good) time|bad time|don(?:'|\u2019)?t have (?:the |enough )?time|timing objection)\b", re.I)),
    ("trust", re.compile(r"\b(?:tried (?:it|this|that|something|everything|a coach|coaching|others?)[^.?!\n]{0,30}before|been burned|(?:is (?:this|it) )?a scam|won(?:'|\u2019)?t work for me|will (?:it|this) work for me|sceptical|skeptical)\b", re.I)),
)
_WORD = re.compile(r"\bobjections?\b", re.I)
_ASK = re.compile(
    r"\b(?:what (?:do|should|can|could|would) (?:i|we|my (?:closer|setter|rep|team)) (?:say|reply|answer|tell)|how (?:do|should|can|could|would|to) (?:i |we |you |my (?:closer|setter|rep|team) )?(?:best )?(?:handle|respond|answer|reply|overcome|deal with|get (?:past|around|over)|address|tackle)|"
    r"(?:script|lines?|words|wording|rebuttals?|responses?|comebacks?) (?:to|for|that|when|i can)|word[- ]for[- ]word|objection (?:script|handling|handler|response|rebuttal)s?|(?:handle|handling|overcome|rebut|answer|respond to) (?:the |this |that |an? |their |\w+ ){0,3}objections?)", re.I)
_SALE = re.compile(r"\b(?:objections?|prospects?|leads?|buyers?|clients?|customers?|patients?|sales? calls?|on (?:a|the|my) call|clos(?:e|er|ing)|pitch|(?:when|if|they|she|he|someone|people|who) (?:just |always |keeps? )?(?:say|says|said|saying|tells?|told))\b", re.I)
_OTHER = re.compile(
    r"\b(?:ads?|adverts?|e-?mails?|landing page|sales page|web ?page|website|webinar|vsl|reels?|posts?|caption|carousel|sequence|campaign|content|faqs?|role[- ]?play|practi[cs]e|playbook|"
    r"quiz|template pack|full (?:sales )?(?:call )?script|(?:entire|whole|complete) (?:sales )?(?:call|script)|sales call script|closing script|review|critique|score|transcript|dms?|direct messages?|inbox|whatsapp|text messages?)\b", re.I)


def kind(text):
    for k, rx in _KIND:
        if rx.search(text or ""): return k
    return ""


def wants(text):
    t = (text or "").strip()
    if not t or len(t) > 900 or t.startswith("/") or "[Attached " in t or "http" in t or t.count("\n") > 4: return False
    k = kind(t)
    if not k and not re.search(r"\bobjections?\b", t, re.I): return False
    if not _ASK.search(t) or not _SALE.search(t) or _OTHER.search(t): return False
    return bool(k)   # "how do I handle objections?" with none named stays a general sales question


_PLAIN = {
    "partner": ("The spouse or partner objection",
                "Talking to their spouse is reasonable, and it can also cover a doubt of their own. Agree first, then find out which it is.",
                ["\u201cThat makes complete sense. You should both be happy with it. Before you talk to your spouse, can I ask: if it were only up to you, is this something you'd want to do?\u201d",
                 "If yes: \u201cGreat. What do you think your spouse will want to know most: the money, the time, or whether it will work?\u201d Then answer that one thing.",
                 "\u201cIt's hard to explain a whole call second-hand. Would it help if the three of us spoke for 15 minutes, so your spouse can ask me directly? I have a slot tomorrow or the day after. Which suits you both?\u201d"],
                "If they say no to \u201cif it were only up to you\u201d: \u201cThanks for being straight with me. What's the part you're not sure about?\u201d Their spouse was never the real objection.",
                "Next time, ask before you book: \u201cIs there anyone else who'd be part of this decision? Let's get them on the call too.\u201d"),
    "think": ("The \u201cI need to think about it\u201d objection",
              "This usually means one question hasn't been answered yet. Agree, then ask which one.",
              ["\u201cOf course, it's a real decision. So I can help you think it through: which part do you want to think about most?\u201d",
               "If they're vague: \u201cIs it whether this will work for you, the money, or the timing?\u201d Then stop talking and let them pick one.",
               "Answer that one point, then: \u201cDoes that settle it, or is there something else behind it?\u201d"],
              "If they still want time: \u201cNo problem. Let's put 10 minutes in for Thursday so you can give me a yes or a no. Either is fine.\u201d",
              "Always leave with a time in the diary, not \u201cI'll be in touch\u201d."),
    "price": ("The \u201cit's too expensive\u201d objection",
              "Find out what they're comparing it with before you defend the price or change it.",
              ["\u201cI hear you. When you say it's too expensive, too expensive compared with what?\u201d",
               "\u201cPutting the price aside for a second: is this the right thing for you?\u201d If it isn't, the price was never the problem.",
               "\u201cEarlier you told me what this problem is costing you. If nothing changes in the next six months, what does that come to?\u201d Use only the number they gave you."],
              "If it's cash flow: \u201cSo you want to do it and the issue is paying it all at once. If we split it, what would be comfortable each month?\u201d Offer this only if you have a payment plan.",
              "Don't discount on the spot. If the price goes down, something comes out of the offer."),
    "time": ("The \u201cI don't have time\u201d objection",
             "Being short of time is often the reason they need help. Check whether it's the workload or the priority.",
             ["\u201cThat's fair. How many hours a week are you picturing this taking?\u201d Then tell them the real number.",
              "\u201cIf we wait three months, what will be different about your time then?\u201d",
              "\u201cWhat would have to come off your plate for this to fit? Let's see if we can plan around it now.\u201d"],
             "If the timing really is wrong: \u201cThen let's not force it. When does it get easier? I'll put a call in for that week.\u201d",
             "Never shrink the hours to win the sale. It comes back as a refund request."),
    "trust": ("The \u201cI've tried this before\u201d objection",
              "They're telling you what they're afraid will happen again. Get the story before you explain why you're different.",
              ["\u201cThanks for telling me. What did you try, and where did it fall down?\u201d",
               "Say back what let them down in their own words, then: \u201cHave I got that right?\u201d",
               "\u201cHere's how we handle that part.\u201d Explain one specific thing you do differently, then: \u201cWhat would you need to see to feel comfortable this time?\u201d"],
              "If they ask for a guarantee: \u201cI can't promise a result, because part of it is down to you. I can tell you exactly what I'll do and when.\u201d",
              "Show real proof only, from a client who agreed to be shared."),
}

def render(title, why, say, push, nxt):
    out = [f"**{title}**", why, "**Say this, word for word:**\n" + "\n".join(f"{i}. {x}" for i, x in enumerate(say, 1))]
    if push: out.append("**If they push back:** " + push)
    if nxt: out.append("**Next:** " + nxt)
    return "\n\n".join(out)


def _who(text):
    """The person they named, so the lines say 'your wife' when the member said 'wife'."""
    m = re.search(r"\b(wife|husband|partner|spouse)\b", text or "", re.I)
    return m.group(1).lower() if m else "spouse"


def _parts(k, text=""):
    title, why, say, push, nxt = _PLAIN[k]; w = _who(text)
    if k != "partner" or w == "spouse": return title, why, say, push, nxt
    named = lambda x: re.sub(r"\bspouse\b", w, x)
    return "The partner objection" if w == "partner" else f"The \u201cI need to ask my {w}\u201d objection", named(why), [named(x) for x in say], named(push), named(nxt)


def plain(k, text=""):
    return render(*_parts(k, text))


def card(k, text=""):
    """The same answer as a title and numbered steps (the coach's no-writer card)."""
    title, why, say, push, nxt = _parts(k, text)
    return title, [why, *say, push, nxt]


_SYSTEM = """You coach a business owner on live sales calls. They tell you one objection. Give the exact words to say back, for that objection only.
Return JSON {"why": "...", "say": ["...", "...", "..."], "push": "...", "next": "..."}.
why: one or two short sentences on what this objection usually means.
say: three or four lines to say out loud, in order, in quotation marks, each short and natural. Name the objection's own subject (their spouse, the money, the time).
push: what to say if they still hesitate, in quotation marks. next: one practical step for next time.
Calm and respectful. Never pressure, shame, trick or rush them, never belittle the person they want to talk to, and accept a no.
Use only facts in the request or the profile. Never invent results, clients, prices, discounts, guarantees, payment plans or scarcity, and never promise an outcome.
No brackets, no placeholders, no links, no headings. Never name a course, a lesson, a framework or a teacher."""
_BAD = re.compile(r"[\[\]{}<>]|https?://|\bas an ai\b|\b(?:lesson|module|sop|framework|programme's method|passages?)\b", re.I)


def _usable(d, k):
    if not isinstance(d, dict): return False
    say = d.get("say")
    if not isinstance(say, list) or not 2 <= len(say) <= 6 or not all(isinstance(x, str) and 4 <= len(x.split()) <= 90 for x in say): return False
    if not isinstance(d.get("why"), str) or not d["why"].strip(): return False
    body = " ".join([d["why"], *say, str(d.get("push") or ""), str(d.get("next") or "")])
    return not _BAD.search(body) and (k != "partner" or bool(dict(_KIND)["partner"].search(" ".join(say))))


def _write(request, k, user, history):
    from . import llm, member_context, member_method
    if not (llm.available() or llm._proxied()): return None
    prof = {}
    try:
        p = member_context.profile(user) or {}
        prof = {x: str(p[x])[:300] for x in ("business_name", "offer", "price", "ideal_client", "avatar", "niche") if p.get(x)}
    except Exception: pass
    for attempt in (1, 2):
        try:
            d, _ = member_method.writer_chat(member_method.writer_notes("sales_call", request) if attempt == 1 else (), _SYSTEM,
                                             json.dumps({"request": request[:900], "objection": k, "profile": prof, "earlier": history}, ensure_ascii=False),
                                             json_mode=True, max_tokens=800, temperature=0.4)
        except (llm.LLMError, ValueError, TypeError) as e:
            _log.warning("objection attempt %d: %s", attempt, type(e).__name__); continue
        if _usable(d, k): return d
        _log.warning("objection attempt %d: unusable draft", attempt)
    return None


def answer(request, user=None, history=()):
    """The full answer for a named objection, written when a writer is available."""
    from . import guardrails
    k = kind(request); d = _write(request, k, user, list(history))
    if d:
        title = plain(k, request).split("\n", 1)[0].strip("*")
        text = render(title, d["why"].strip(), [x.strip() for x in d["say"]], str(d.get("push") or "").strip(), str(d.get("next") or "").strip())
        clean = guardrails.redact_deceptive(text)[0].strip()
        if clean == text: return text
    return plain(k, request)


def handle(turn, user):
    raw = (getattr(turn, "raw_text", "") or getattr(turn, "user_text", "") or "").strip()
    if getattr(turn, "att_kinds", None) or getattr(turn, "edit_job", None) or not wants(raw): return False
    from . import agent
    turn.emit({"t": "plan", "how": "answer", "tools": ["answer"]})
    turn.step("objection", status="running", label="Writing the words to say", tool="answer")
    earlier = [] if getattr(turn, "discard_context", False) else [[h["role"], h["text"][:500]] for h in agent._prior_turns(turn.tid, 4)]
    text = answer(raw, user, earlier)
    turn.step("objection", status="done", label="Wrote the words to say", tool="answer")
    turn.say(text, pace=False)
    return True
