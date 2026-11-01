"""fix3 #2: chat navigation ("take me to my funnels", "open settings", "where are my leads?"). Before this the planner treated these as
build/coach requests: "open the webinar screen" ran the webinar builder and said "Opening…" while nothing moved; "go to settings" got
"No settings here". Rules only, no AI. Returns a nav card (href + label) the chat screen follows; screens the member's role can't open
get a plain answer, never a silent jump to another screen."""
import re
from . import auth

# (hash, feature in auth.ACCESS, label, phrase regex). First match wins, so specific phrases sit above general ones.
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
    ("start", "mbang", "Home (all tools)", r"(?:home|homepage|dashboard|all tools|main menu|tools)"),
    ("agent", "mbang", "AI chat", r"(?:chat|ai chat|new chat)"),
]
_VERB = r"(?:take me(?: back)?(?: to)?|bring me to|go (?:back )?to|navigate to|jump to|switch to|head to|open(?: up)?|show me|bring up|pull up|load|where (?:is|are|do i find|can i (?:find|see))|how do i (?:get to|find)|i want to see|let me see|can i see)"
_LEAD = r"^(?:hey|hi|ok|okay|so|right|please)?[,!. ]*(?:(?:can|could|would) you(?: please)?\s+|please\s+)?"
_TAIL = r"(?:\s+(?:screen|page|tab|section|area|view))?(?:\s+(?:please|now|for me|again))?[\s?.!]*$"
_BUILDY = re.compile(r"\b(?:build|make|write|create|draft|generate|design|launch|fix|improve|edit|rewrite|change|review my|critique|send|post|book)\b", re.I)
_RX = [(h, f, l, re.compile(_LEAD + _VERB + r"\s+(?:(?:my|the|our|your|a|an)\s+)?(?:" + rx + r")" + _TAIL, re.I)) for h, f, l, rx in TARGETS]

def match(text):
    t = (text or "").strip()
    if not t or len(t) > 90 or len(t.split()) > 12 or _BUILDY.search(t): return None
    for h, f, l, rx in _RX:
        if rx.search(t): return {"href": "#/" + h, "feature": f, "label": l}
    return None

def turn(turn_obj, text, user):
    """True when the message was a navigation request and has been answered."""
    m = match(text)
    if not m: return False
    if not auth.allowed(user, m["feature"]):
        turn_obj.emit({"t": "plan", "how": "rules", "tools": []})
        turn_obj.say(f"{m['label'][:1].upper() + m['label'][1:]} isn't part of your workspace for your role, so I haven't moved you. "
                     "Open Home to see every screen you have, or tell me what you want done and I'll do it here.")
        turn_obj.emit({"t": "card", "kind": "nav", "href": "#/start", "label": "Home (all tools)", "auto": False})
        return True
    turn_obj.emit({"t": "plan", "how": "rules", "tools": []})
    import time
    turn_obj.emit({"t": "card", "kind": "nav", "href": m["href"], "label": m["label"], "auto": True, "issued": time.time()})  # "at" is overwritten by the emitter
    turn_obj.say(f"Opening {m['label']}.")
    return True
