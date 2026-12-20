"""Per-action automation settings (owner-set, per workspace).

INTERNAL action types (drafting, research, scheduling internal tasks, building assets) can be set to "auto" (default: I just do it
when asked or when a schedule fires) or "ask" (I stop, show what I'm about to do, and wait for "go ahead" in the chat).

OUTWARD action types (sending to a person, posting/publishing, booking with someone, ad spend, money) are LOCKED to approval:
they always go through the approval queue (exec_hub.propose -> queue) and can't be switched to automatic here or anywhere else
(exec_hub.standing() is hard-locked off). set_mode() refuses them with PermissionError.
"""
import json, re, time
from . import db

INTERNAL = {
    "draft": ("Drafting", "Copy, replies, follow-up drafts, reviews and reports. Drafts never leave the app."),
    "research": ("Research", "Web research, prospect research and client research."),
    "schedule": ("Scheduling internal tasks", "Recurring check-ins and reminders inside the app (nothing is sent to anyone)."),
    "build": ("Building assets", "Funnels, mini-apps, ad creatives, assistants and multi-step goals."),
}
LOCK_MSG = ("Locked to approval: anything that sends to a person, posts, books, or touches ad spend or money always waits for your tap. "
            "This can't be switched to automatic.")
LOCKED = {
    "send": ("Sending messages", "Email, SMS, DMs, Slack/Telegram/WhatsApp, follow-ups and lead replies."),
    "post": ("Posting and publishing", "Social posts, scheduled posts, publishing sites and domains."),
    "book": ("Booking with other people", "Calendar invites and booking links sent to someone."),
    "spend": ("Ad spend", "Launching, scaling or changing Meta, Google and TikTok campaigns."),
    "money": ("Money", "Payment links, invoices, refunds."),
}
TOOL_KIND = {
    **{t: "research" for t in ("research", "browse", "client_research", "prospect_find", "find_leads", "screen_applicants")},
    **{t: "draft" for t in ("review_work", "review_call", "video_review", "edit", "email_sequence", "social_schedule_plan", "scaling_plan", "report_now", "plan_goal", "hire", "followups_now")},
    **{t: "schedule" for t in ("schedule", "schedule_change", "schedule_from_parent")},
    **{t: "draft" for t in ("assistant_edit", "scaling_edit", "crm_tag")}, **{t: "build" for t in ("creative_edit",)}, **{t: "book" for t in ("booking_change",)},
    **{t: "build" for t in ("build", "creative", "video_ads", "funnel_edit", "assistant_create", "goal_start")},
    **{t: "send" for t in ("email_send", "notify_send", "social_reply", "ghl_enroll", "ghl_add", "calendly_link")},
    **{t: "post" for t in ("social_post", "netlify_publish", "funnel_domain", "netlify_domain", "social_schedule_queue")},
    **{t: "book" for t in ("booking_book",)},
    **{t: "spend" for t in ("meta_launch", "meta_scale", "meta_make_run", "meta_schedule", "meta_daily", "meta_cap", "meta_pause", "meta_budget", "meta_resume", "gads_pause", "tt_pause", "gads_run", "tt_run", "video_ads_launch", "video_ads_tiktok")},
    **{t: "money" for t in ("stripe_invoice", "stripe_link")},
}
KEY = "automation_internal"
MODES = ("auto", "ask")

def _settings():
    from . import settings
    try:
        v = settings.get(KEY, {})
        if isinstance(v, dict) and all(m in MODES for m in v.values()):
            return {k: m for k, m in v.items() if k in INTERNAL}
    except Exception:
        pass
    return dict.fromkeys(INTERNAL, "ask")

def mode(kind):
    if kind in LOCKED: return "approval"
    return _settings().get(kind, "auto") if kind in INTERNAL else "auto"

def set_mode(kind, value, by):
    if kind in LOCKED: raise PermissionError(LOCK_MSG)
    if kind not in INTERNAL: raise KeyError(kind)
    if value not in MODES: raise ValueError("Choose auto or ask.")
    from . import settings
    settings.change_choice(KEY, kind, value, MODES, by, "automation_set")
    return {"kind": kind, "mode": value}

def view():
    s = _settings()
    return {"internal": [{"id": k, "label": l, "hint": h, "mode": s.get(k, "auto")} for k, (l, h) in INTERNAL.items()],
            "locked": [{"id": k, "label": l, "hint": h, "mode": "approval", "locked": True, "why": LOCK_MSG} for k, (l, h) in LOCKED.items()],
            "choices": [{"id": "auto", "label": "Just do it"}, {"id": "ask", "label": "Ask me first"}]}

def kind_of(call): return TOOL_KIND.get((call or {}).get("tool"))

def needs_ask(calls):
    """Internal kinds in this plan that the owner set to 'ask'. Outward kinds aren't listed: the approval queue already holds them."""
    out = []
    for c in calls or []:
        k = kind_of(c)
        if k in INTERNAL and mode(k) == "ask" and k not in out: out.append(k)
    return out

# ---- pending "ask me first" plans, one per thread
GO = re.compile(r"^\s*(?:go ahead|go|yes|yep|yeah|do it|ok(?:ay)?|sure|run it|proceed|approved?)\b[\s.!]*$", re.I)
STOP = re.compile(r"^\s*(?:no|nope|not now|cancel|stop|don'?t|skip)\b", re.I)
_ready = set()
def _init():
    p = str(db.path())
    if db.prepared(_ready, "automation_pending"): return
    db.x("CREATE TABLE IF NOT EXISTS automation_pending(thread_id INTEGER PRIMARY KEY, plan TEXT, how TEXT, text TEXT, kinds TEXT, created REAL)")
    _ready.add(p)

def hold(tid, plan, how, text, kinds):
    _init()
    db.x("INSERT OR REPLACE INTO automation_pending(thread_id, plan, how, text, kinds, created) VALUES(?,?,?,?,?,?)",
         (tid, json.dumps(plan, default=str), how, text, json.dumps(kinds), time.time()))

def take(tid, ttl=6 * 3600):
    """Pop the pending plan for this thread (None if there isn't a fresh one)."""
    _init()
    r = db.q("SELECT * FROM automation_pending WHERE thread_id=?", (tid,), one=True)
    if not r: return None
    db.x("DELETE FROM automation_pending WHERE thread_id=?", (tid,))
    if time.time() - (r["created"] or 0) > ttl: return None
    return {"plan": json.loads(r["plan"]), "how": r["how"], "text": r["text"], "kinds": json.loads(r["kinds"] or "[]")}

def peek(tid):
    _init(); return db.q("SELECT thread_id FROM automation_pending WHERE thread_id=?", (tid,), one=True) is not None

def ask_text(kinds, calls):
    names = ", ".join(INTERNAL[k][0].lower() for k in kinds)
    steps = [c.get("skill") or c.get("tool") for c in calls or []][:6]
    return (f"You've set {names} to \"ask me first\", so I've paused before starting. "
            f"Here's what I'd do: {', '.join(str(s).replace('_', ' ') for s in steps)}. Nothing has run yet and nothing is sent. Shall I go ahead?")
