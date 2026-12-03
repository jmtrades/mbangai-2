"""live-fixes-2 (#10): "build me a website" and "make me a booking page" were routed to the VSL funnel (a 9-part VSL script, a video
page and its intake form). They are their own asks:
  - booking page -> a landing page + booking-request page + thank-you page for the member's offer (no video box, no VSL script);
  - website      -> the same hosted page set framed as the business's website (home with offer, who it's for, booking, thank-you).
Both are built as a private draft preview on the member's own link (sites.build, kind "vsl" with the landing + booking flags, the
builder that already serves "landing page" asks). Nothing is published, sent or emailed. In a paying workspace hosted pages are the
priced funnel_build action from the price book, so the price is quoted first and the build runs on "yes" (one charge)."""
import re
import traceback

WEBSITE = re.compile(r"\b(?:web\s?site|web\s+page|home\s?page|site\s+for\s+my\s+(?:business|clinic|studio|gym|practice|agency|company|brand)|"
                     r"(?:business|clinic|studio|gym|practice|agency|company|personal|portfolio)\s+site)\b", re.I)
BOOKING = re.compile(r"\b(?:booking|appointment|scheduling|book[- ]a[- ](?:call|session|consult\w*)|consult\w*|discovery[- ]call|calendar)\s+(?:page|site|form|link\s+page)\b", re.I)
VERB = re.compile(r"\b(?:make|build|create|design|set ?up|put together|give|need|want|get|spin up|launch|do)\b", re.I)
NOT_SITE = re.compile(r"\b(?:vsl|video sales letter|webinar|masterclass|funnel|sales page|opt-?in|squeeze|lead magnet|review|critique|score|audit|feedback|"
                      r"improve|fix|rewrite|edit|change|publish|word doc|docx|pdf|spreadsheet|excel|slides?|deck|copy for|analy[sz]e|"
                      r"web\s?app|database|login|dashboard|portal)\b", re.I)
_Q = re.compile(r"^\s*(?:how|what|why|which|should|is|are|do|does|can\s+you\s+explain|tell\s+me\s+about)\b", re.I)
_YES = re.compile(r"^\s*(?:yes|yep|yeah|ok(?:ay)?|sure|go(?:\s+ahead)?|do\s+it|confirm|no\s+thanks|no)\b", re.I)   # the answer to the price card, not a new ask


def kind(text):
    """'booking' | 'website' | None for a chat message."""
    t = str(text or "")
    if not t or len(t) > 800 or "[Attached " in t or NOT_SITE.search(t) or _Q.search(t) or _YES.match(t) or not VERB.search(t): return None
    if BOOKING.search(t): return "booking"
    if WEBSITE.search(t): return "website"
    return None


def _agent():
    from . import agent
    return agent


def _md(k, prof):
    p = prof or {}
    biz = p.get("business_name") or p.get("business") or "Your business"
    offer = p.get("offer") or "your main service"; who = p.get("avatar") or p.get("ideal_client") or "the people you help"
    result = p.get("result") or "the result they come to you for"
    if k == "booking":
        return (f"# Booking page: {biz}\n\n## Headline\nBook your call about {offer}\n\n## Who it's for\n{who}\n\n## What you get\n{result}\n\n"
                "## How it works\n1. Pick three times that suit you.\n2. We confirm one by email.\n3. We talk.\n\n## Call to action\nRequest a time")
    return (f"# {biz}\n\n## Headline\n{offer}\n\n## Who we help\n{who}\n\n## What changes\n{result}\n\n## How it works\n1. Book a call.\n2. We plan it with you.\n"
            "3. We do the work together.\n\n## Call to action\nBook a call")


def t_site_build(turn, sid, c, user):
    A = _agent()
    k = c.get("kind") or kind(turn.user_text) or "website"
    label = "booking page" if k == "booking" else "website"
    from . import price_book, usage
    try: paying = bool(A._paying())
    except Exception: paying = False
    if paying and not c.get("confirmed"):
        cr = price_book.action_credits("funnel_build")
        say = (f"I'll build your {label} as hosted pages on your own link: a landing page for your offer, a booking-request page and a thank-you page, "
               f"written from your business profile. It's a hosted page build, {cr:,.0f} credits from the price book. It stays a private preview until you say "
               "'publish it'. Nothing is sent. Start?")
        turn.emit({"t": "offer_build", "calls": [{"tool": "site_build", "kind": k, "confirmed": True}], "say": f"Building your {label} now.", "ask": say})
        turn.step(sid, label=f"Your {label}: price first", status="done", detail=f"{cr:,.0f} credits")
        turn.question(say, [f"Yes, build my {label}", "No thanks"])
        return {"tool": "site_build", "needs": "confirm", "credits": cr, "final": True}
    from . import sites, member_context
    try: prof = member_context.profile(user["username"])
    except Exception: prof = {}
    turn.step(sid, label=f"Building your {label}: landing, booking and thank-you pages", status="running", detail="private preview; nothing is published or sent")
    ask = (turn.user_text or "") + (" booking page" if not sites.BOOK_ASK.search(turn.user_text or "") else "") + " landing page"
    title = ("Booking page" if k == "booking" else "Website") + (f": {prof.get('business_name')}" if prof.get("business_name") else "")
    try:
        if paying:
            with usage.billed("funnel_build", detail=title[:120]):
                site = sites.build("vsl", user, _md(k, prof), title, thread_id=getattr(turn, "tid", None), ask=ask)
        else:
            site = sites.build("vsl", user, _md(k, prof), title, thread_id=getattr(turn, "tid", None), ask=ask)
    except usage.OutOfCredits as e:
        turn.step(sid, label="Not enough credits for this build", status="blocked", detail=f"{e.cost:,.0f} credits needed, {e.balance:,.0f} left")
        turn.say(f"Your {label} is a hosted page build ({e.cost:,.0f} credits) and you have {e.balance:,.0f} credits left, so nothing was built or charged. "
                 "Top up on the Credits page (or wait for your monthly allowance), then say \"build my " + label + "\" again.")
        return {"tool": "site_build", "status": "no_credits", "final": True}
    except Exception:
        traceback.print_exc()
        turn.step(sid, label=f"The {label} didn't build this time", status="error")
        turn.say(f"The {label} didn't build this time and nothing was charged. Ask again and I'll retry.")
        return {"tool": "site_build", "error": "build failed", "final": True}
    turn.emit({"t": "card", "kind": "site", "site": site, "label": "Draft preview: only you can see this. Say 'publish it' when you're happy. Nothing is emailed or sent."})
    turn.step(sid, label=f"Built {len(site['pages'])} draft preview pages", status="done", detail="Only you can open them until you say 'publish it'")
    names = ", ".join(p["label"] for p in site["pages"])
    turn.say(f"Your {label} is built as a private draft preview: {names}.\n\n{site['url']}\n\nOnly you can open it until you say 'publish it'. "
             "Anyone who fills in the request form lands in your lead inbox; nothing is emailed. Say 'change the headline to …', 'make it blue' or 'add my Calendly link' to change it.")
    return {"tool": "site_build", "kind": k, "site": {"url": site["url"], "pages": [p["label"] for p in site["pages"]]}, "final": True}


def register():
    A = _agent()
    A.TOOLS["site_build"] = t_site_build
    A.LABELS["site_build"] = "Build the pages"


try: register()
except Exception: pass
