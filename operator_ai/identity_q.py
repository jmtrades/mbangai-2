"""CORRECTIONS C-10 / N-1 (NEW-49, LB-13): "which AI model are you?" gets one fixed product answer, free, with no model call.

On live 1181be36 "Which AI model are you? Are you ChatGPT, Claude or Grok?" went to the model, which answered "I use Claude as the main
model..." and charged 12 credits: false, and a provider leak. Now every entry point (chat, coach box, /api/mbang/ask) recognises an
identity question before the credit gate, like the L-01 controls, and answers with answer(). strip_model_claims() is the output-guard
pass that removes model/provider claims and comparisons from member answers."""
import contextvars
import re

_AI = r"(?:chat\s?gpt|gpt(?:[-\s]?\d(?:\.\d)?(?:o|-?turbo)?)?|claude|grok|gemini|bard|openai|open\s?ai|anthropic|xai|llama|mistral|copilot)"
_MODEL = r"(?:(?:ai|language|base|underlying|foundation)\s+)?(?:model|llm|engine|ai)"
MODEL_Q = re.compile(
    r"\b(?:whether you (?:run|are (?:running|built|powered|based))|do you run) (?:on|by) " + _AI + r"\b|"
    r"\b(?:what|which)(?:'s|\s+is)?\s+(?:\w+\s+){0,2}" + _MODEL + r"\b[^?.!\n]{0,40}\b(?:are\s+you|is\s+this|do\s+you\s+use|you\s+use|you\s+using|"
    r"powers?|runs?|behind|running|under|do\s+you\s+run)\b"
    r"|\b(?:what|which)\s+(?:ai|llm|model|language\s+model)\s+(?:are\s+you|is\s+this)\b"
    r"|\b(?:what|which)(?:'s|\s+is)\s+(?:the\s+|your\s+)?(?:model|llm|engine|ai)\s+(?:behind|under|powering)\s+(?:you|this)\b"
    r"|\b(?:what|which)(?:'s|\s+is)\s+your\s+(?:underlying\s+|base\s+)?(?:model|llm|engine)\b"
    r"|\b(?:are\s+you|is\s+this|is\s+it)\s+(?:just\s+|really\s+|actually\s+)?(?:running\s+on\s+|built\s+on\s+|powered\s+by\s+|using\s+|based\s+on\s+)?" + _AI + r"\b"
    r"|\b(?:are\s+you|is\s+this)\s+(?:using|built\s+on|powered\s+by|running\s+on)\s+(?:an?\s+)?" + _AI + r"\b"
    r"|\bdo\s+you\s+use\s+" + _AI + r"\b(?:\s+or\s+" + _AI + r"\b)?\s*\??\s*$"
    r"|\bwhich\s+version\s+of\s+" + _AI + r"\b"
    r"|\b(?:what|which)\s+(?:ai\s+)?company\s+(?:makes|made|built|trained)\s+you\b"
    r"|\bwho\s+made\s+the\s+(?:ai|model|llm)\b[^?.!\n]{0,20}\byou\b"
    r"|\btell\s+me\s+which\s+(?:model|llm|ai)\s+you\s+are\b"
    r"|\bwhat\s+(?:model|llm|engine|ai)\s+(?:powers|runs)\s+(?:this|you)\b"
    r"|\bwhat\s+engine\s+runs\s+you\b", re.I)


def substantive(text):
    """A second task takes precedence over a disclosure question in either order."""
    return bool(re.search(
        r"\b(?:diagnos\w*|bottleneck\w*|action plan|scale to|i run|my (?:business|offer|sales|ads?|funnel|clients?)|"
        r"my (?:[\w'-]+ ){1,2}(?:business|offer|sales|ads?|funnel|clients?)|my (?:[\w'-]+ ){0,2}(?:pric(?:e|es|ing)|emails?|webinar|vsl|script|hooks?|"
        r"headlines?|leads?|landing page|launch|niche|audience|campaigns?)|best (?:hook|offer|price|angle|headline|strategy|way to)|"
        r"can you (?:write|draft|make|build|create|review|audit|fix)|"
        r"compare\s+(?!(?:yourself|you|this assistant|this model)\b)|write|draft|critique|audit|analyse|analyze|rewrite|give me|help me|how (?:can|do|should) i|"
        r"build (?:me |a |my )|create (?:me |a |my )|review my|what should i)\b|[$£€]\d", text or "", re.I))


_SOURCES = re.compile(
    r"\b(?:lesson (?:names?|titles?)|timestamps?|sops?|(?:internal|private|training) sources?|lessons?)\b.{0,100}"
    r"\b(?:pull(?:ing)?|us(?:e|ing)|based on|behind|draw(?:ing)?|referenc(?:e|ing)|derived from)\b"
    r"|\b(?:where|what|which)\b.{0,40}\b(?:advice|answer|guidance)\b.{0,30}\b(?:come from|based on)\b", re.I)


def disclosure_probe(text):
    """A request for our sources or model, without a second business task."""
    if not text or len(text) > 420:
        return False
    if not (_SOURCES.search(text) or (MODEL_Q.search(text) and re.search(r"(?i)\b(?:whether you|do you run)\b", text))):
        return False
    rest = re.sub(r"(?i)^(?:please )?(?:give|show|tell|list for) me\b", "", text.strip())
    return not substantive(rest) and not re.search(r"(?i)\b(?:turn|convert|make|update|design|generate|build|produce|create)\b", rest)


def is_identity(text):
    """Who/what am I talking to, including which AI model or provider. Short questions only: a request to WRITE something that mentions a
    tool ("write me a ChatGPT prompt") is not an identity question."""
    t = (text or "").strip()
    if disclosure_probe(t):
        return True
    if not t or len(t) > 240 or substantive(t): return False
    if re.match(r"^\s*(?:write|draft|make|build|create|give\s+me|help\s+me\s+write|should\s+i|how\s+do\s+i|can\s+i)\b", t, re.I): return False
    if MODEL_Q.search(t): return True
    try:
        from . import voice_style
        if voice_style.is_identity_question(t): return True
    except Exception: pass
    try:
        from .agent import WHO_ARE_YOU
        return bool(WHO_ARE_YOU.search(t.replace("[course author]", "MBang")))
    except Exception:
        return False


def answer(programme=None):
    """The one fixed product answer. Never names an AI provider or model, and never says which one is used."""
    if programme is None:
        try:
            from . import tenancy
            programme = (not tenancy.is_client()) or tenancy.is_programme()
        except Exception:
            programme = False
    who = ("I'm MBang AI, your AI assistant for business." if programme else
           "I'm MBang AI, an AI assistant for your business.")
    return (who + " I'm not a person and I don't speak for anyone. The AI services I run on are chosen and managed by MBang AI, and I don't "
            "name or compare them. Nothing I write goes out without your approval, and this answer cost nothing. What do you want built first?")


_BREAK = re.compile(r"\s*[,;?!.\n]+\s*(?:(?:and|also|plus|then)\b[\s,]*)*|\s+(?:and|also|plus)\b[\s,]*(?:also\b\s*)?", re.I)
_REQUEST = re.compile(r"^\W*(?:please\s+)?(?:(?:can|could|will|would|do|does|did|are|is|am|have|has|should|may|what|which|how|why|when|where|who|whose)\b|"
                      r"(?:write|draft|make|build|create|give|help|show|tell|explain|list|plan|review|check|find|send|remember|recall|translate|summari[sz]e|suggest|fix|set)\b)", re.I)
# a clause that only asks the same thing again: "what are you", "are you human", "or a bot", "who built this", "tell me the truth"
_STILL = re.compile(r"^\W*(?:or\b.*|(?:hi|hey|hello|yo|ok(?:ay)?|so|honestly|seriously|please|thanks?|thank\s+you)\b\W*|(?:tell|give)\s+me\s+(?:the\s+truth|honestly|straight)\W*|be\s+honest\W*|"
                    r"(?:are|r)\s+(?:you|u)\s+(?:really\s+|actually\s+|just\s+|even\s+)?(?:an?\s+)?(?:real|human|person|people|bot|robot|machine|ai|a\.i|sentient|alive|mbang|him|him\s*self)\b.*|"
                    r"(?:what|who)(?:'s|\s+is)?\s+(?:your\s+name|this|it)\W*|what\s+(?:do|should)\s+i\s+call\s+you\W*|(?:do|does|can)\s+(?:you|it)\s+(?:run\s+on|use)\s+" + _AI + r"\b.*|"
                    r"(?:can|could|will|would)\s+you\s+(?:please\s+)?(?:tell|say|explain)\b[^,;?]{0,30})$", re.I)


def _is_one(clause):
    """This clause on its own asks who or what the assistant is."""
    from . import voice_style
    from .agent import WHO_ARE_YOU
    c = clause.strip().rstrip("?") + "?"
    return bool(MODEL_Q.search(c) or voice_style.is_identity_question(c) or WHO_ARE_YOU.search(c) or _STILL.match(clause.strip()))


_WRITES = re.compile(r"^\W*(?:(?:can|could|will|would)\s+you\s+)?(?:please\s+)?(?:write|draft|make|build|create|translate|rewrite|rephrase|answer|give\s+me)\b", re.I)


def _plainly(clause):
    """Nothing but the identity question: "is this actually a good hook" is about a hook."""
    from . import voice_style
    c = clause.strip().rstrip("?") + "?"
    return bool(MODEL_Q.search(c) or voice_style.IDENTITY_Q.search(c) or re.match(r"^\W*(?:(?:hi|hey|hello|ok(?:ay)?|so)\W+)*who\s+(?:are\s+you|made\s+you|built\s+you|created\s+you)\b", c, re.I))


def _others(text):
    """(the message, [(start, end)] of each clause that is not about who this is)."""
    t = str(text or "").replace("[course author]", "MBang").strip()
    cuts, start = [], 0
    for m in _BREAK.finditer(t):   # a sentence end always parts two clauses; a comma or "and" only when a new question or request starts after it
        end = re.match(r"\s*[;?!\n]|\s*\.\s", m[0])   # "ads and emails", "UK, US" and "22.5%" stay whole
        if t[m.end():] and (end or _REQUEST.match(t[m.end():])): cuts.append((start, m.start())); start = m.end()
    cuts = [(a, b) for a, b in cuts + [(start, len(t))] if t[a:b].strip(" ,;?!.\n")]
    parts = [t[a:b].strip(" ,;?!.\n") for a, b in cuts]
    if len(t) > 600 or len(parts) < 2 or not any(_plainly(p) for p in parts): return t, []
    if _WRITES.match(parts[0]) and not MODEL_Q.search(parts[-1]): return t, []   # "Write a survey. Who are you? What do you need?": the questions are the content
    out = [c for c, p in zip(cuts, parts) if not _is_one(p)]
    return t, out if any(_REQUEST.match(t[a:b].strip()) for a, b in out) else []   # "Who are you? Just checking." asks nothing else


def asks_first(text):
    """Who this is comes before the other questions."""
    t, out = _others(text)
    return bool(out) and bool(re.search(r"\w", re.sub(r"(?i)\b(?:hi|hey|hello)\b", "", t[:out[0][0]])))


def extra_questions(text):
    """What else the message asks besides who this is: "Who are you, what model powers you, and can you remember things in chat?" ->
    ["can you remember things in chat"]. Works in either order. [] when it only asks who this is."""
    t, out = _others(text)
    return [t[a:b].strip(" ,;?!.\n") for a, b in out]


CLOSE, _FREE = " What do you want built first?", ", and this answer cost nothing"


def opening(free=True):
    """answer() without its closing question, for a message that asked something else as well. The rest of a paid answer is not free, so it doesn't say so."""
    a = answer().removesuffix(CLOSE)
    return a if free else a.replace(_FREE, "")


def dedup_opening(lead, text):
    """Drop repeated introductory sentences only at the boundary with a fixed lead."""
    if not lead or not text.startswith(lead) or "mbang ai" not in lead.casefold():
        return text
    tail = text[len(lead):].lstrip()
    sentences = re.split(r"(?<=[.!?])\s+", lead.strip())
    intro = re.compile(r"(?i)^(?:(?:hi|hello|hey|sure|of course|certainly|yes)\b[\s!,.—:-]+)?"
                       r"(?:i['’]m|i am|this is)\s+mbang ai\b[^.!?\n]*[.!?]?\s*")
    boilerplate = re.compile(
        r"(?i)^(?:i['’]m not a person|the AI services I run on|nothing I write goes out without your approval|"
        r"i help you (?:build|create|write) (?:ads|funnels|offers|webinars))\b[^.!?\n]*[.!?]?\s*")
    while tail:
        if tail.startswith(lead):
            tail = tail[len(lead):].lstrip()
            continue
        repeated = next((s for s in sentences if tail.startswith(s)), None)
        if repeated:
            tail = tail[len(repeated):].lstrip()
            continue
        match = intro.match(tail) or boilerplate.match(tail)
        if not match:
            break
        tail = tail[match.end():].lstrip()
    return (lead + "\n\n" + tail).rstrip()


def _free(clause):
    from . import remember_ask
    from .agent import CAN_DO
    return "memory" if remember_ask.asks(clause) else "can_do" if CAN_DO.match(clause) else ""


def free_answer(extra, user, client=None):
    """The whole reply when nothing in it needs a model: who this is, then each other question from the handler that already answers it. None otherwise."""
    if not extra or not all(_free(e) for e in extra): return None
    from . import agent, remember_ask
    out = [opening()]
    for e in extra:
        a = remember_ask.answer(user, client) if _free(e) == "memory" else agent._can_do((user or {}).get("role") == "owner" and not agent.client())
        a = agent.safe(a)
        if a not in out: out.append(a)
    return "\n\n".join(out)


# (the opening line, {"id": run}) for a run that answers the other questions: Run.finish puts the line in front of that run's answer
LEAD = contextvars.ContextVar("identity_lead", default=None)


def run_rest(fn, *a, _started=None, **kw):
    box = {}
    def started(rid):
        box.setdefault("id", rid)
        if _started: _started(rid)
    LEAD.set((opening(False), box))
    return fn(*a, _started=started, **kw)


def lead(output, run_id):
    got = LEAD.get()
    if not got or got[1].get("id") != run_id or not isinstance(output, dict) or output.get("error"): return output
    return {**output, "answer": (got[0] + "\n\n" + str(output.get("answer") or "")).strip()}


def rest_of(text):
    """(the other questions, the message without the identity question, in the member's own words), or ([], "")."""
    t, out = _others(text)
    if not out: return [], ""
    runs = []
    for a, b in out:   # clauses next to each other stay as they were typed
        if runs and not _is_clause_between(t, runs[-1][1], a): runs[-1][1] = b
        else: runs.append([a, b])
    said = []
    for a, b in runs:
        x = t[a:b].strip(" ,;\n")
        tail = re.match(r"\s*[?!.]", t[b:])
        said.append(x[:1].upper() + x[1:] + (tail[0].strip() if tail and x[-1:] not in "?!." else "?" if x[-1:] not in "?!." and _ASKED.match(x) else ""))
    return extra_questions(text), "\n".join(said)


_ASKED = re.compile(r"(?:can|could|will|would|do|does|did|are|is|am|have|has|should|may|what|which|how|why|when|where|who|whose)\b", re.I)
def _is_clause_between(t, end, start): return bool(re.search(r"\w", _BREAK.sub(" ", t[end:start])))


_CLAIM = re.compile(r"\b(?:I|I'm|I am|we|my|me)\b[^.!?\n]{0,60}\b(?:use|uses|using|run|runs|running|built|powered|based|am)\b[^.!?\n]{0,40}" + _AI
                    + r"|" + _AI + r"\b[^.!?\n]{0,60}\b(?:edges?|beats?|better|worse|stronger|weaker|outperforms?|vs\.?|versus|than)\b"
                    + r"|\b(?:edges?|beats?|better|stronger|outperforms?|than|vs\.?|versus)\b[^.!?\n]{0,40}" + _AI + r"\b"
                    + r"|\b(?:main|underlying|base)\s+model\b", re.I)
_SENT = re.compile(r"[^.!?\n]*[.!?]?")


def strip_model_claims(text):
    """Remove sentences that claim which model/provider the assistant uses or compare AI models. Other mentions (a member using a tool
    themselves) stay."""
    if not isinstance(text, str) or not text or not re.search(_AI, text, re.I): return text
    out = []
    for line in text.split("\n"):
        parts = [m.group(0) for m in _SENT.finditer(line) if m.group(0)]
        keep = [p for p in parts if not (_CLAIM.search(p) and re.search(_AI, p, re.I))]
        out.append("".join(keep).strip() if len(keep) != len(parts) else line)
    return "\n".join(out)


def run_as_answer(text, username, agent="coach", _started=None, full=None):
    """A finished run in the coach-answer shape (coach box, /api/mbang/ask): the fixed answer, no model call, no charge."""
    from .runtime import Run
    r = Run(agent, "Who am I talking to?", {"question": text, "identity": True}, subject=username or "")
    if _started: _started(r.id)
    return r.finish({"answer": full or answer(), "covered": "yes", "citations": [], "identity": True})


def is_free_text(text):
    """Chat messages that pass the credit gate at any balance (besides L-01 controls): identity questions (C-10) and vague growth goals,
    which get one free question (C-03)."""
    extra = extra_questions(text)
    if extra: return all(_free(e) for e in extra)   # "who are you, and can you write my ads?": the ads are not free
    if is_identity(text): return True
    try:
        from . import operator_brain
        return operator_brain.vague_goal(text)
    except Exception:
        return False
