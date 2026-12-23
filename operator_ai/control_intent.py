"""FULL_AUTONOMY A-01 (NEW-15): control intents are always free.

"pause autopilot", "stop everything", "resume", "kill switch", "turn it off" and close variants are recognised here, once, so the
chat entry points can let them past the credit gate (a member at 0 credits must still be able to stop their own ads and jobs) and
the chat router can run them before anything that costs money.

parse(text) -> {"op": "pause" | "resume" | "stop", "area": None | "ads" | ..., "kill": bool} or None.

A control is a whole short command made only of control words. A question about the subject ("how do I stop my ads from fatiguing?",
"should I pause my ads on weekends?") or a longer sentence is never a control.
"""
import re

_VERBS = (   # longest first; each phrase -> op
    ("start again", "resume"), ("turn back on", "resume"), ("switch back on", "resume"), ("turn on again", "resume"),
    ("pick up again", "resume"),
    ("turn off", "stop"), ("switch off", "stop"), ("shut down", "stop"), ("shut off", "stop"), ("power off", "stop"),
    ("turn on", "resume"), ("switch on", "resume"),
    ("pause", "pause"), ("hold", "pause"), ("freeze", "pause"), ("suspend", "pause"),
    ("resume", "resume"), ("unpause", "resume"), ("restart", "resume"), ("unfreeze", "resume"),
    ("stop", "stop"), ("halt", "stop"), ("cancel", "stop"), ("kill", "stop"), ("abort", "stop"),
)
_AREAS = {"ad": "ads", "ads": "ads", "advert": "ads", "adverts": "ads", "campaign": "ads", "campaigns": "ads",
          "funnel": "funnel", "funnels": "funnel", "webinar": "webinar", "webinars": "webinar",
          "outreach": "outreach", "followup": "outreach", "followups": "outreach",
          "organic": "organic", "posting": "organic", "posts": "organic", "content": "organic"}
_OBJECTS = {"autopilot", "auto pilot", "job", "jobs", "everything", "all", "it", "automation", "automations", "operator",
            "work", "tasks", "task", "things", "stuff", "that", "this", "goal", "goals", "agent"}
_FILLER = {"please", "pls", "now", "my", "the", "all", "of", "right", "immediately", "asap", "again", "back", "can", "could",
           "would", "will", "you", "just", "for", "me", "i", "want", "to", "need", "thanks", "thank", "ok", "okay", "hey", "and",
           "up", "running", "on", "off", "at", "once", "straight", "away", "yes", "go", "ahead", "hit", "press", "a",
           "every", "single", "today", "whole", "completely", "entirely", "mbang", "ai", "everything's"}
_QUESTION = re.compile(r"\b(?:how|why|when|what|which|should|whether|if|does|do|is|are|will it|would it|tips?|ideas?|ways?|best)\b", re.I)
_KILL = re.compile(r"\b(?:kill[\s-]?switch|emergency\s+stop|panic\s+button|big\s+red\s+button)\b", re.I)


def _norm(text):
    t = (text or "").strip().lower()
    t = t.replace("auto-pilot", "autopilot").replace("follow-ups", "followups").replace("follow-up", "followup").replace("follow ups", "followups").replace("follow up", "followup")
    t = re.sub(r"[^\w\s']", " ", t)
    t = re.sub(r"\bad\s+sets?\b", "ads", " ".join(t.split()))   # "pause my ad sets" is about the ads on Meta, same as "pause my ads"
    t = re.sub(r"\b(turn|switch|shut|power)\s+((?:\w+\s+){1,3}?)(off|down|on)\b", r"\1 \3 \2", t)   # "turn it off" -> "turn off it"
    t = re.sub(r"^(autopilot|everything|it all|all|jobs)\s+(off|on)$", lambda m: ("turn " + m.group(2) + " " + m.group(1)), t)
    return " ".join(t.split())


_STATUS = re.compile(r"^(?:(?:can|could)\s+you\s+|please\s+)?(?:(?:show|list|see|check)\s+(?:me\s+)?(?:all\s+)?(?:of\s+)?(?:my\s+|the\s+)?"
                     r"(?:autopilot\s+)?(?:jobs?|autopilot)(?:\s+status)?|what(?:\s+is|'s|s)\s+(?:my\s+)?autopilot\s+doing(?:\s+(?:now|right now))?|"
                     r"(?:my\s+)?autopilot\s+status|is\s+(?:my\s+)?autopilot\s+(?:on|running|paused)(?:\s+(?:right\s+)?now)?)(?:\s+please)?\s*$")


def parse(text):
    raw = (text or "").strip()
    if not raw or len(raw) > 80: return None
    t = _norm(raw)
    if not t: return None
    if _STATUS.match(t): return {"op": "status", "area": None, "kill": False, "pause_ads": False}   # L-01: reading status is free too
    words = t.split()
    if len(words) > 10: return None
    polite = re.match(r"^(?:(?:can|could|would|will)\s+you|please)\b", t)
    if "?" in raw and not polite: return None
    if _QUESTION.search(t) and not polite: return None
    kill = bool(_KILL.search(t))
    if kill:   # "kill switch", "hit the kill switch", "emergency stop": stop everything
        rest = _KILL.sub(" ", t)
        left = [w for w in rest.split() if w not in _FILLER and w not in _OBJECTS and w not in ("on", "use", "activate", "pull", "flip", "throw", "engage", "stop", "kill", "ads", "pause")]
        if left: return None
        return {"op": "stop", "area": None, "kill": True, "pause_ads": bool(re.search(r"\bpause\b[^.]*\bads?\b|\bads?\b[^.]*\bpause", t))}
    op = None; pos = None
    for phrase, o in _VERBS:
        m = re.search(r"\b" + re.escape(phrase) + r"\b", t)
        if m: op, pos = o, m; break
    if not op: return None
    rest = (t[:pos.start()] + " " + t[pos.end():]).split()
    if any(phrase == w for phrase, _ in _VERBS for w in rest if w not in ("on", "off", "back", "up")): return None   # two verbs: not a plain command
    area = None; obj = False
    for w in rest:
        if w in _AREAS:
            if area and _AREAS[w] != area: return None
            area = _AREAS[w]; continue
        if w in _OBJECTS or w == "auto" or w == "pilot": obj = True; continue
        if w in _FILLER: continue
        return None   # any other word: a sentence about something else, not a control
    if not obj and not area and len(words) > 1 and op != "resume": return None   # "stop" alone is the chat STOP (handled in agent); "pause now" -> nothing to name
    if not obj and not area and len(words) > 2: return None
    if words in (["stop"], ["cancel"], ["kill"]): return None   # bare STOP / END / CANCEL keep the opt-out handling (also free)
    return {"op": op, "area": area, "kill": False, "pause_ads": False}


def live_ads(text):
    """True for "pause my ads" / "stop my campaigns": the ads running on Meta. Naming the job or Autopilot ("pause my ads job") still means
    the background job (v6 P0-2: a member who asked to pause their ads was told no ads job was running)."""
    p = parse(text)
    return bool(p and p["op"] in ("pause", "stop") and p["area"] == "ads" and not p["kill"]
                and not re.search(r"\b(?:jobs?|auto[\s-]?pilot|automations?|tasks?|goals?|work)\b", str(text), re.I))


def is_control(text):
    """True for a control intent or a bare STOP (both are free at 0 credits)."""
    if parse(text): return True
    try:
        from .optout import is_optout_message
        return bool(re.fullmatch(r"\W*(?:stop|end|cancel|quit)\W*", text or "", re.I)) and is_optout_message(text)
    except Exception: return False


class _Collect:
    """A stand-in for the chat turn so operator_brain.control_turn can run from the coach box or /api/mbang/ask."""
    def __init__(self): self.said = []
    def say(self, t): self.said.append(str(t))
    def emit(self, *_a, **_k): pass


def run_free(text, username):
    """Run a control intent outside chat (L-01): same state change as chat, no model call, no charge. Returns the reply or None."""
    if not parse(text): return None
    if live_ads(text):   # the ad account is paused from a chat, where the approval card can be shown
        return "To pause the ads running on Meta, send \"pause my ads\" in a chat. I'll list them there and pause them once you approve. Nothing has changed yet."
    from . import operator_brain
    t = _Collect()
    if not operator_brain.control_turn(t, text, {"username": username}): return None
    return " ".join(t.said).strip()


def run_as_answer(text, username, agent="coach", _started=None):
    """A finished run whose output has the coach answer shape, so the Coach screen shows the control reply like any answer."""
    from .runtime import Run
    r = Run(agent, f"Control: {str(text)[:80]}", {"question": text, "control": True}, subject=username or "")
    if _started: _started(r.id)
    msg = run_free(text, username) or "Nothing to change. This cost nothing."
    return r.finish({"answer": msg, "covered": "yes", "citations": [], "control": True})
