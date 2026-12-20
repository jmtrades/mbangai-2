"""fix3 #2: chat navigation ("take me to my funnels", "open settings", "where are my leads?"). Before this the planner treated these as
build/coach requests: "open the webinar screen" ran the webinar builder and said "Opening…" while nothing moved; "go to settings" got
"No settings here". Rules only, no AI. Returns a nav card (href + label) the chat screen follows; screens the member's role can't open
are done in chat instead (t210u: never a "not here" dead end), never a silent jump to another screen."""
import re
from . import auth

# (hash, feature in auth.ACCESS, label, phrase regex). First match wins, so specific phrases sit above general ones.
CLIENT_CREDITS = r"(?:client|member)s?'?\s+(?:credits?|balances?|wallets?)"
TARGETS = [
    ("agent?lib", "mbang", "your Library (every page and funnel built for you)", r"(?:my |the )?(?:funnels?|landing pages?|sales pages?|opt-?in pages?|pages|sites?|websites?|library|builds|things? (?:you|we) (?:built|made))"),
    ("queue", "queue", "Approvals", r"(?:approval(?:s| queue)?|queue|drafts? (?:waiting|to approve)|things to approve)"),
    ("deliverables", "mbang", "Deliverables", r"(?:deliverables?|documents?|docs|scripts?|vsls?|copy)"),
    ("crm", "crm_ghl", "CRM (GoHighLevel)", r"(?:crm|gohighlevel|go high level|ghl)"),
    ("leads", "leads", "Leads", r"(?:leads?|prospects?)"),
    ("pipeline", "office", "Pipeline", r"pipeline"),
    ("sales", "sales", "Sales", r"sales(?: screen| desk)?"),
    ("calls", "calls", "Call review", r"(?:call reviews?|sales calls?|calls?)"),
    ("ads", "ads", "Ads ops", r"(?:ads?(?: ops| manager| screen)?|campaigns?|ad accounts?)"),
    ("webinar", "webinar", "Webinar ops", r"(?:webinars?(?: ops| screen)?)"),
    ("studio", "studio", "Studio", r"studio"),
    ("goals", "ads", "Goals and swarms", r"(?:goals?(?: and swarms)?|swarms?)"),
    ("reviewer", "review", "Work reviewer", r"(?:work reviewer|reviewer|reviews?)"),
    ("accountability", "accountability", "Accountability", r"accountability"),
    ("checkin", "checkin", "Weekly check-in", r"(?:weekly )?check-?ins?"),
    ("coaching", "coaching", "Coaching", r"coaching(?: screen| sessions?)?"),
    ("coach", "coach", "Coach", r"(?:the )?coach"),
    ("onboarding", "onboarding", "Onboarding", r"onboarding"),
    ("fulfilment", "fulfilment", "Client fulfilment", r"(?:client )?fulfil?ment"),
    # D11: "client credits" is the owner's Client credits screen. Before this it fell past every target, and the "clients" guard sent
    # it to the chat, which could answer with the Students screen. Above students and credits so it wins.
    ("client-credits", "usage_admin", "Client credits", CLIENT_CREDITS),
    ("students", "students", "Students", r"(?:students?|clients list|my clients)"),
    ("diagnostic", "diagnostic", "Bottleneck diagnostic", r"(?:bottleneck )?diagnostic"),
    ("profile", "profile", "Business profile", r"(?:business )?profile"),
    ("credits", "usage", "Credits", r"(?:credits?|balance)"),
    ("billing", "billing", "Plan and billing", r"(?:billing|my plan|plan and billing|subscription)"),
    ("usage", "office", "Usage", r"usage"),
    ("team", "team", "Team", r"(?:my )?team"),
    ("knowledge", "knowledge", "Your knowledge", r"(?:knowledge(?: base)?|my uploads|uploaded docs)"),
    ("setup", "setup", "Get started", r"(?:setup|set-?up|get(?:ting)? started|onboarding checklist)"),
    ("settings", "settings", "Settings", r"(?:settings|preferences|domains?|integrations?|connections?)"),
    ("inbox", "inbox", "Inbox", r"inbox"),
    ("channels", "channels", "Channels", r"channels?"),
    ("audit", "audit", "Audit log", r"audit(?: log)?"),
    ("today", "office", "Today", r"today(?:'s)?(?: screen| view| plan)?"),
    ("help", "help", "Help", r"help(?: page| centre| center)?"),
    ("start", "mbang", "Quick start", r"(?:home|homepage|dashboard|all tools|main menu|tools)"),
    ("agent", "mbang", "AI chat", r"(?:chat|ai chat|new chat)"),
]
_VERB = r"(?:take me(?: back)?(?: to)?|bring me to|go (?:back )?to|navigate to|jump to|switch to|head to|open(?: up)?|show me|bring up|pull up|load|where (?:is|are|do i find|can i (?:find|see))|how do i (?:get to|find)|i want to see|let me see|can i see)"
_LEAD = r"^(?:hey|hi|ok|okay|so|right|please)?[,!. ]*(?:(?:can|could|would) you(?: please)?\s+|please\s+)?"
_TAIL = r"(?:\s+(?:screen|page|tab|section|area|view))?(?:\s+(?:please|now|for me|again))?[\s?.!]*$"
_BUILDY = re.compile(r"\b(?:build|make|write|create|draft|generate|design|launch|fix|improve|edit|rewrite|change|review my|critique|send|post|book)\b", re.I)
_RX = [(h, f, l, re.compile(_LEAD + _VERB + r"\s+(?:(?:my|the|our|your|a|an)\s+)?(?:" + rx + r")" + _TAIL, re.I)) for h, f, l, rx in TARGETS]

# Screens some roles don't have -> the clear equivalent they do have.
ALT = {"crm": [("leads", "leads", "Leads")], "pipeline": [("leads", "leads", "Leads")], "sales": [("leads", "leads", "Leads")],
       "usage": [("credits", "usage", "Credits")],
       "coaching": [("coach", "coach", "Coach")], "today": [("start", "mbang", "Quick start")], "reviewer": [("calls", "calls", "Call review")]}

_BARE_CC = re.compile(r"^\s*(?:the\s+)?" + CLIENT_CREDITS + r"(?:\s+(?:screen|page|tab))?[\s?.!]*$", re.I)   # D11: just "client credits"
def match(text):
    t = (text or "").strip()
    if not t or len(t) > 90 or len(t.split()) > 12 or _BUILDY.search(t): return None
    # Limit the "show my" shorthand to explicit, existing destinations.
    t = re.sub(r"^show my (?:saved )?(approvals|deliverables)(?=[.?!]*$)", r"show me my \1", t, flags=re.I)
    if _BARE_CC.match(t): return {"href": "#/client-credits", "feature": "usage_admin", "label": "Client credits"}
    for h, f, l, rx in _RX:
        if rx.search(t): return {"href": "#/" + h, "feature": f, "label": l}
    return None

# t210u: "take me to my content calendar" when there's no such screen is a request to get that thing DONE, not a dead end.
_ANY = re.compile(_LEAD + _VERB + r"\s+(?:(?:my|the|our|your|a|an)\s+)?(.{3,60}?)" + _TAIL, re.I)
def do_instead(thing):
    thing = re.sub(r"\s+", " ", (thing or "").strip(" .?!"))[:60]
    return (f"I tried to open '{thing}', which has no screen of its own. Do it for me here instead: work out what '{thing}' should be for my business "
            f"the way the method would, and build it now (the plan, page, asset or drafts), outgoing messages stay drafts until I approve them. "
            f"Don't invent commission rates, payouts, earnings, prices or terms I haven't given you: leave them as [to set] for me to fill in.")

def thing_of(text):
    m = re.match(r"I tried to open '(.+?)', which has no screen", text or "")
    return re.sub(r"\s+(?:screen|page|tab|section|area)$", "", m.group(1), flags=re.I) if m else None

def is_prefilled(text):
    """Round on 53d72055, C-8: the ask an unknown '#/hash' pre-fills into the chat box ("I tried to open '<thing>' ..."), in the URL
    form or typed. It is navigation help only: the member did not write a build request, the app did."""
    # N-1: only the app's own template (or a bare "I tried to open X" with nothing else) is navigation help. A real request that
    # merely starts with those words ("I tried to open Canva but it's down, so write me captions") is the member's own sentence.
    t = text or ""
    if re.match(r"\s*I tried to open\b", t, re.I) and "which has no screen of its own" in t: return True
    return bool(_BARE_OPEN.fullmatch(t))
_BARE_OPEN = re.compile(r"\s*I tried to open\s+['\"<‘“]?[\w\-/#?=&. ]{1,40}?['\">’”]?(?:\s*(?:…|\.\.\.|,|and)?\s*do it (?:for me )?here(?: instead)?)?\s*[.?!…]*\s*", re.I)
def prefilled_thing(text):
    m = re.match(r"\s*I tried to open\s+['\"<‘“]?(.+?)['\">’”]?(?:\s*,|\s*…|\.\.\.|\s+which\b|\s+(?:and\s+)?do it\b|[.?!]|$)", text or "", re.I)
    return re.sub(r"\s+(?:screen|page|tab|section|area)$", "", m.group(1).strip(), flags=re.I)[:60] if m else None

def is_do_instead(text): return (text or "").startswith("I tried to open '") and "which has no screen of its own. Do it for me here instead" in text

def unknown(text):
    """The thing a short 'take me to / open / show me X' asks for, when X matches no screen. None otherwise."""
    t = (text or "").strip()
    if not t or len(t) > 90 or len(t.split()) > 12 or _BUILDY.search(t) or match(t): return None
    m = _ANY.search(t)
    if not m: return None
    x = m.group(1).strip()
    if re.match(r"^(?:it|this|that|them|there|here|me|you|up|in|out|more|again|back)$", x, re.I) or "http" in x.lower(): return None
    if re.match(r"^(?:how|what|why|when|who|which|whether|if|where|an? example|examples?)\b", x, re.I): return None   # "show me how to…" is a question
    if re.match(r"^(?:all\s+)?(?:of\s+)?(?:my\s+)?clients?\b", x, re.I): return None   # t214: client memory answers in chat (clients card), it's not a missing screen
    if re.search(r"\band\s+(?:what|how|who|which|when|where|why)\b", x, re.I): return None   # "show me X and what's next for each" is a question, not a screen
    return x

def turn(turn_obj, text, user):
    """True when the message was a navigation request and has been answered; a str (a do-it-here request to run instead)
    when it asked for a screen this member doesn't have; False otherwise."""
    m = match(text)
    if not m:
        x = unknown(text)
        return do_instead(x) if x else False
    if not auth.allowed(user, m["feature"]):
        for h, f, l in ALT.get(m["href"][2:], []):   # the closest real screen this role has, when the alias is clear
            if auth.allowed(user, f): m = {"href": "#/" + h, "feature": f, "label": l}; break
    if m["href"] == "#/client-credits":   # D11: a member workspace has no Client credits screen; their own balance is Credits
        from . import tenancy
        if tenancy.is_client(): m = {"href": "#/credits", "feature": "usage", "label": "Credits"}
    if not auth.allowed(user, m["feature"]) and m["href"] == "#/students": return False   # t214: a member's "my clients" is their client memory (chat card)
    if not auth.allowed(user, m["feature"]) and m["href"] == "#/queue":
        turn_obj.say("Your role cannot open Approvals. Ask the workspace owner to review pending items. Nothing was sent or approved.")
        return True
    if not auth.allowed(user, m["feature"]):
        return do_instead(re.sub(r"\s*\(.*\)$", "", m["label"]))
    turn_obj.emit({"t": "plan", "how": "rules", "tools": []})
    import time
    turn_obj.emit({"t": "card", "kind": "nav", "href": m["href"], "label": m["label"], "auto": True, "issued": time.time()})  # "at" is overwritten by the emitter
    turn_obj.say(f"Opening {m['label']}.")
    return True
