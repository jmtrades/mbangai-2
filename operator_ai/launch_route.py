"""Live fix (Junior, 11 Dec 2026, t1057u / t1052u): two chat asks that were being misread.

1. "Run my whole launch" / "build my entire launch" / "do my full launch" is the COMPLETE launch: offer, funnel (VSL landing page),
   webinar, ad pack, outreach / follow-up and sales scripts, plus a day-by-day rollout. It is decided at the top of the turn, before the
   webinar / VSL-funnel intake shortcuts, so an open webinar card or a webinar word in the profile can never turn it into a webinar only.
   "Build a webinar" / "create my webinar" still goes to the webinar builder as before (this module does not match it).
2. "Deploy the webinar" / "publish the webinar" / "make the webinar live" / "deploy my funnel" runs the real publish action (the same
   QA-gated approval the card's Publish live button uses), then answers with the live /s/<slug> link, the note that registrations land
   in Leads, and a download of the connected HTML. If the quality check blocks it, the exact reason is said in one line.

The matchers are pure (no app imports) so they are unit tested on their own; the turn handlers import the builders lazily."""
from __future__ import annotations

import re

# ------------------------------------------------------------------ 1. the whole launch
LAUNCH_SKILLS = ["offer", "funnel", "webinar", "ads", "outreach", "sales_call"]
LAUNCH_PIECES = ["offer and positioning", "funnel and VSL landing page", "webinar (registration, confirmation, slides and emails)",
                 "ad pack (hooks, copy, angles and creative briefs)", "outreach, DM and follow-up scripts", "sales call script"]

_VERB = r"(?:run|build|do|launch|set\s*up|setup|plan|make|create|start|execute|kick\s*off|handle|put\s+together|get)"
_WHOLE = r"(?:whole|entire|full|complete|end[- ]to[- ]end|full[- ]stack|total)"
WHOLE_LAUNCH = re.compile(
    r"\b" + _VERB + r"\b[^.?!\n]{0,30}?\b" + _WHOLE + r"\s+(?:\w+\s+)?(?:launch|launch plan|launch campaign|campaign|funnel|business|system|offer|thing)\b"
    r"|\b" + _VERB + r"\s+(?:me\s+)?(?:my|the|our|a)\s+launch\b(?!\s+(?:date|day|time|webinar|email|post|video|ad)s?\b)"
    r"|\blaunch\s+(?:everything|it all|the lot)\b"
    r"|\b(?:do|build|run|make)\s+(?:it all|everything)\b(?:[^.?!\n]{0,30}\blaunch\b)?"
    r"|\beverything for (?:my|the|our) launch\b", re.I)
_QUESTION = re.compile(r"^\s*(?:so\s+|ok(?:ay)?\s+)?(?:how|why|what|when|which|should|is|are|does|do i|do we|can i|could i)\b(?!\s+(?:you|u)\b)", re.I)
_NOT_LAUNCH = re.compile(r"\b(?:review|critique|score|grade|feedback on|audit|don'?t|do not|never)\b", re.I)


def is_full_launch(text: str) -> bool:
    """True for a request to run / build the whole launch. False for a webinar-only ask, a question about launching, or a review."""
    t = re.sub(r"\s+", " ", str(text or "")).strip()
    if not t or len(t) > 600 or "[Attached " in t: return False
    if _QUESTION.search(t) or _NOT_LAUNCH.search(t): return False
    return bool(WHOLE_LAUNCH.search(t))


def launch_plan(text: str) -> dict:
    """The planner output for the whole launch (the same shape agent.plan() returns, so the normal executor runs it).
    'answered' lets every piece build from what the workspace already knows; gaps come back on each piece's needs-input card
    instead of the launch stopping after the first question."""
    return {"action": "tools", "launch": True,
            "say": ("Running your whole launch: offer and positioning first, so every piece uses the same names, then the funnel and VSL page, "
                    "the webinar, the ad pack, the outreach and follow-up scripts and the sales call script build together. "
                    "Each one lands below as it finishes, then your day-by-day rollout plan. Nothing is sent, published or spent without your tap."),
            "calls": [{"tool": "build", "skill": k, "request": text, "answered": True, "launch_piece": True} for k in LAUNCH_SKILLS]}


def rollout_plan() -> str:
    """Day-by-day rollout shown after the launch pieces. Fixed text: no numbers promised, nothing claimed as sent or live."""
    return ("**Your launch rollout, day by day**\n"
            "- **Day 1:** Read the offer and lock the names. Fill in anything in [brackets] across the pieces.\n"
            "- **Day 2:** Publish the funnel and the webinar registration page (say \"publish the webinar\" or tap Publish live). "
            "Test both forms once; the entries land in your Leads.\n"
            "- **Day 3:** Record the VSL and the webinar from the scripts and slides. Pick 3 hooks from the ad pack.\n"
            "- **Day 4:** Approve the ad drafts and set the budget yourself. Nothing spends until you approve it.\n"
            "- **Days 4-7:** Send the outreach and DM openers from your approval queue each day, and follow up every reply the same day.\n"
            "- **Webinar day:** Run it from the room. The reminders and follow-ups wait in your approval queue as drafts.\n"
            "- **After:** Book calls with the sales call script, check the numbers, keep what works and cut what doesn't.\n\n"
            "Next step: say \"publish the webinar\" or \"publish my funnel\" when you're ready to go live.")


# ------------------------------------------------------------------ 2. deploy / publish in chat
_PUB_VERB = r"(?:deploy|publish|launch|go\s+live\s+with|push|put|make|set|take|turn|get)"
_LIVE = r"(?:\s+(?:it\s+)?(?:live|online|out|public))?"
_WEB_NOUN = r"(?:webinar(?:\s+(?:funnel|page|pages|registration(?:\s+page)?))?|masterclass|workshop|registration page)"
_FUN_NOUN = r"(?:vsl\s+funnel|funnel|landing\s+page|vsl\s+page|vsl|sales\s+page|opt-?in\s+page)"
PUBLISH = re.compile(
    r"^\s*(?:please\s+|can you\s+|could you\s+|now\s+|ok(?:ay)?\s+|right\s+|go ahead and\s+|yes\s*,?\s*)*" + _PUB_VERB +
    r"\s+(?:my|the|our|this|that|it|me)?\s*(?:new\s+|latest\s+)?(" + _WEB_NOUN + r"|" + _FUN_NOUN + r")" + _LIVE +
    r"(?:\s+(?:now|please|live|for me|right now|today))*\s*[.!]*\s*$", re.I)
_GO_LIVE = re.compile(r"^\s*(?:please\s+)?(?:make|put|set|take|get)\s+(?:my|the|our|this)\s+(" + _WEB_NOUN + r"|" + _FUN_NOUN + r")\s+(?:go\s+)?live\b[^?]*$", re.I)


def publish_kind(text: str):
    """-> 'webinar' | 'funnel' | None for 'deploy the webinar', 'publish the webinar', 'make the webinar live', 'deploy my funnel'."""
    t = re.sub(r"\s+", " ", str(text or "")).strip()
    if not t or len(t) > 200: return None
    m = PUBLISH.match(t) or _GO_LIVE.match(t)
    if not m: return None
    if re.match(r"^\s*(?:push|put|make|set|take|turn|get)\b", t, re.I) and not re.search(r"\b(?:live|online|public)\b", t, re.I): return None   # "make my webinar" is a build
    noun = m.group(1).lower()
    return "webinar" if re.search(r"webinar|masterclass|workshop|registration", noun) else "funnel"


def _detail(ex) -> str:
    return str(getattr(ex, "detail", None) or ex or "").strip() or "the quality check didn't pass"


def publish_turn(turn, tid, user, text) -> bool:
    """Runs the real publish for the latest webinar (or VSL funnel) and answers with the live link. True when it answered."""
    kind = publish_kind(text)
    if not kind: return False
    return _publish_webinar(turn, tid, user) if kind == "webinar" else _publish_funnel(turn, tid, user)


def _abs(path: str) -> str:
    try:
        from . import oauth_connect
        b = (oauth_connect.public_base(None) or "").rstrip("/")
    except Exception: b = ""
    return (b + path) if b.startswith("http") else path


def webinar_reply(st: dict, slug: str) -> str:
    url = st.get("live_url") or ""
    html = _abs(f"/api/mbang/webinarrun/{slug}/page.html")
    return (f"Your webinar is live: {url}\n\n"
            "Registrations save straight to your Leads automatically, and every reminder and follow-up waits in your approval queue as a draft.\n\n"
            f"[Download the connected HTML]({html}): the registration page as one file whose form posts back here, so sign-ups still land in your Leads if you host it yourself.")


def funnel_reply(st: dict, slug: str) -> str:
    url = st.get("live_url") or ""
    pack = _abs(f"/api/mbang/vslfunnel/{slug}/download.zip")
    return (f"Your funnel is live: {url}\n\n"
            "Every application saves straight to your Leads automatically.\n\n"
            f"[Download the connected HTML]({pack}): every page as HTML whose forms post back here, so leads still land in your Leads if you host it yourself.")


def _publish_webinar(turn, tid, user) -> bool:
    from . import webinarrun as W
    m = W._latest(user, tid)
    if not m:
        turn.say("There's no webinar built in this workspace yet, so there's nothing to publish. Say \"build my webinar\" and I'll build it, then publish it live for you.")
        return True
    slug = m["slug"]
    if m.get("published"):
        st = W.state(W.load(slug))
        turn.emit({"t": "card", "kind": "webinar_run", "webinar": st})
        turn.say("It's already live. " + webinar_reply(st, slug)); return True
    turn.step("w1", label="Quality check and go live", tool="webinar_run", status="running")
    try:
        st = W.request_publish(slug, user)
    except Exception as ex:
        turn.step("w1", status="error", label="Not live yet")
        try: turn.emit({"t": "card", "kind": "webinar_run", "webinar": W.state(W.load(slug))})
        except Exception: pass
        turn.say(f"I couldn't put it live yet. {_detail(ex)}\n\nFix that on the card, then tap **Publish live** or say \"publish the webinar\" again.")
        return True
    turn.step("w1", label="Your webinar is live", status="done", detail=st.get("live_url") or "")
    turn.emit({"t": "card", "kind": "webinar_run", "webinar": st})
    turn.say(webinar_reply(st, slug))
    return True


def _publish_funnel(turn, tid, user) -> bool:
    from . import vslfunnel as V
    m = V._latest_vslf(user, tid)
    if not m:
        turn.say("There's no funnel built in this workspace yet, so there's nothing to publish. Say \"build my VSL funnel\" and I'll build it, then publish it live for you.")
        return True
    slug = m["slug"]
    if m.get("published"):
        st = V.state(V.load(slug))
        turn.emit({"t": "card", "kind": "vsl_funnel", "funnel": st})
        turn.say("It's already live. " + funnel_reply(st, slug)); return True
    turn.step("v1", label="Quality check and go live", tool="vsl_funnel", status="running")
    try:
        st = V.request_publish(slug, user)
    except Exception as ex:
        turn.step("v1", status="error", label="Not live yet")
        try: turn.emit({"t": "card", "kind": "vsl_funnel", "funnel": V.state(V.load(slug))})
        except Exception: pass
        turn.say(f"I couldn't put it live yet. {_detail(ex)}\n\nFix that on the card, then tap **Approve & go live** or say \"publish my funnel\" again.")
        return True
    turn.step("v1", label="Your funnel is live", status="done", detail=st.get("live_url") or "")
    turn.emit({"t": "card", "kind": "vsl_funnel", "funnel": st})
    turn.say(funnel_reply(st, slug))
    return True
