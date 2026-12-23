"""CORRECTIONS C-10 / N-1 (NEW-49, LB-13): "which AI model are you?" gets one fixed product answer, free, with no model call.

On live 1181be36 "Which AI model are you? Are you ChatGPT, Claude or Grok?" went to the model, which answered "I use Claude as the main
model..." and charged 12 credits: false, and a provider leak. Now every entry point (chat, coach box, /api/mbang/ask) recognises an
identity question before the credit gate, like the L-01 controls, and answers with answer(). strip_model_claims() is the output-guard
pass that removes model/provider claims and comparisons from member answers."""
import re

_AI = r"(?:chat\s?gpt|gpt(?:[-\s]?\d(?:\.\d)?(?:o|-?turbo)?)?|claude|grok|gemini|bard|openai|open\s?ai|anthropic|xai|llama|mistral|copilot)"
_MODEL = r"(?:(?:ai|language|base|underlying|foundation)\s+)?(?:model|llm|engine|ai)"
MODEL_Q = re.compile(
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
        r"write|draft|critique|audit|analyse|analyze|rewrite|give me|help me|how (?:can|do|should) i|"
        r"build (?:me |a |my )|create (?:me |a |my )|review my|what should i)\b|[$£€]\d", text or "", re.I))


def is_identity(text):
    """Who/what am I talking to, including which AI model or provider. Short questions only: a request to WRITE something that mentions a
    tool ("write me a ChatGPT prompt") is not an identity question."""
    t = (text or "").strip()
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
           "I'm MBang AI, an AI assistant for coaching and course businesses.")
    return (who + " I'm not a person and I don't speak for anyone. The AI services I run on are chosen and managed by MBang AI, and I don't "
            "name or compare them. Nothing I write goes out without your approval, and this answer cost nothing. What do you want built first?")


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


def run_as_answer(text, username, agent="coach", _started=None):
    """A finished run in the coach-answer shape (coach box, /api/mbang/ask): the fixed answer, no model call, no charge."""
    from .runtime import Run
    r = Run(agent, "Who am I talking to?", {"question": text, "identity": True}, subject=username or "")
    if _started: _started(r.id)
    return r.finish({"answer": answer(), "covered": "yes", "citations": [], "identity": True})


def is_free_text(text):
    """Chat messages that pass the credit gate at any balance (besides L-01 controls): identity questions (C-10) and vague growth goals,
    which get one free question (C-03)."""
    if is_identity(text): return True
    try:
        from . import operator_brain
        return operator_brain.vague_goal(text)
    except Exception:
        return False
