"""t978u (live, 6 Dec): "create a 5 day challenge for my audience" came back as a few paragraphs of advice, with no pages and no
schedule. A challenge ask now builds the real thing:
  - hosted pages on the member's own link (sign-up page, the challenge page with the day-by-day plan, a call-request page and a
    thank-you page), the same page builder, design system, preview, edits and publish flow as the website / landing builds;
  - the schedule: one session a day at 7pm UK time from next Monday, as a calendar file (.ics) and a Word / PDF / preview plan.
Paying workspaces get the price first (the hosted page build from the price book) and it builds on "yes". Nothing is published or
sent: the pages are a private draft preview until the member says 'publish it'. Dates are a suggested default, said plainly."""
import datetime as dt
import re
import traceback
from zoneinfo import ZoneInfo

Z = ZoneInfo("Europe/London")
NUM = {"three": 3, "five": 5, "seven": 7, "ten": 10, "fourteen": 14, "twenty-one": 21, "thirty": 30}
ASK = re.compile(r"\b(?:create|build|make|set\s*up|run|launch|plan|design|put\s+together|host|start|give\s+me|i\s+(?:want|need))\b[^.?!\n]{0,50}?"
                 r"\b(?P<n>\d{1,2}|three|five|seven|ten|fourteen|twenty-one|thirty)[- ]day\s+(?:\w+\s+){0,2}?challenge\b", re.I)
NOT = re.compile(r"\b(?:how\s+(?:do|to|can|should)|what\s+is|ideas?\s+for|tips?\s+(?:for|on)|review|critique|just\s+(?:the\s+)?(?:copy|emails?|posts?)|"
                 r"emails?\s+for|posts?\s+for|captions?\s+for|ads?\s+for|script\s+for)\b", re.I)
THEMES = ("Where you are now, and the one result we're working on", "The biggest mistake that keeps people stuck",
          "The simple plan: what to do every day", "Making it fit a busy week", "Your next step, and how to keep going",
          "Habits that last past the first week", "Putting it all together")


DAYS_IN = re.compile(r"\b(?P<n>\d{1,2}|three|five|seven|ten|fourteen|twenty-one|thirty)[- ]day\s+(?:\w+\s+){0,2}?challenge\b", re.I)


def days_in(text):
    """t984u: "write me a 3 day challenge outline" was built as 5 days (the ask verb list has no 'write'); read the day count wherever it sits."""
    m = DAYS_IN.search(text or "")
    if not m: return None
    n = m.group("n").lower(); n = int(n) if n.isdigit() else NUM.get(n, 5)
    return max(1, min(n, 30))


def wants(text):
    t = (text or "").strip()
    if not t or len(t) > 800 or "[Attached " in t or NOT.search(t): return None
    m = ASK.search(t)
    if not m: return None
    n = m.group("n").lower()
    n = int(n) if n.isdigit() else NUM.get(n, 5)
    return max(1, min(n, 30))


def _start(now=None):
    now = (now or dt.datetime.now(Z)).astimezone(Z)
    d = now.date() + dt.timedelta(days=(7 - now.weekday()) or 7)   # next Monday
    return dt.datetime(d.year, d.month, d.day, 19, 0, tzinfo=Z)


def _day_label(at):
    """'Mon 7 Dec, 9am'. Built by hand: the %-d / %-I strftime codes are glibc-only and raise ValueError on Windows."""
    return f"{at.strftime('%a')} {at.day} {at.strftime('%b')}, {at.hour % 12 or 12}{'pm' if at.hour >= 12 else 'am'}"


def plan(n, prof, now=None):
    offer = str(prof.get("offer") or "").strip(); who = str(prof.get("avatar") or prof.get("niche") or "").strip()
    result = str(prof.get("result") or "").strip()
    start = _start(now); days = []
    for i in range(n):
        at = start + dt.timedelta(days=i)
        theme = THEMES[i] if i < len(THEMES) - 1 or n == len(THEMES) else THEMES[min(i, len(THEMES) - 2)]
        if i == n - 1: theme = THEMES[4]
        days.append({"day": i + 1, "at": at, "label": _day_label(at), "theme": theme,
                     "task": ("Write down where you are today and the one result you want from this challenge." if i == 0 else
                              "Do today's one action and post a quick win in the group." if i < n - 1 else
                              "Pick your next step: keep going on your own, or book a call to talk about " + (offer or "working together") + ".")})
    title = f"{n}-Day Challenge" + (f" for {who}" if who else "") + (f": {result}" if result else "")
    return {"title": title[:110], "days": days, "offer": offer, "who": who, "result": result, "n": n}


def md(p, prof, request):
    biz = prof.get("business_name") or p["offer"] or ""
    lines = [f"# {p['title']}", "", "## Headline", f"The free {p['n']}-day challenge" + (f" for {p['who']}" if p["who"] else "") + (f": {p['result']}" if p["result"] else ""), "",
             "## Who it's for", p["who"] or "", "", "## What happens each day"]
    lines += [f"- Day {d['day']} ({d['label']}): {d['theme']}" for d in p["days"]]
    lines += ["", "## How it works", "1. Sign up with your name and email.", f"2. Join one short live session a day for {p['n']} days.",
              "3. Do one small action after each session.", "", "## Offer", p["offer"] or "", "", "## Call to action", "Join the free challenge", "",
              "## The member's brief", str(request or "")[:600], "", "## Business", str(biz)]
    return "\n".join(x for x in lines if x is not None)


def ics(p, biz):
    def f(t): return t.astimezone(dt.timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    out = ["BEGIN:VCALENDAR", "VERSION:2.0", "PRODID:-//MBang AI//Challenge//EN", "CALSCALE:GREGORIAN"]
    stamp = f(dt.datetime.now(Z))
    for d in p["days"]:
        out += ["BEGIN:VEVENT", f"UID:challenge-{d['at']:%Y%m%d}-{d['day']}@mbangai", f"DTSTAMP:{stamp}", f"DTSTART:{f(d['at'])}", f"DTEND:{f(d['at'] + dt.timedelta(minutes=45))}",
                f"SUMMARY:{p['title'][:60]} - Day {d['day']}: {d['theme'][:60]}".replace(",", "\\,"), f"DESCRIPTION:{d['task']}".replace(",", "\\,"), "END:VEVENT"]
    out.append("END:VCALENDAR")
    return ("\r\n".join(out) + "\r\n").encode("utf-8")


def schedule_files(user, p, biz):
    from . import build_kit, system_builder as SB
    B = [("h1", p["title"]), ("note", "Suggested dates: one session a day at 7pm UK time from next Monday. Change them to suit you.")]
    for d in p["days"]:
        B += [("h2", f"Day {d['day']}: {d['label']}"), ("p", d["theme"]), ("check", d["task"])]
    fn = SB._slug(p["title"])
    files = {f"{fn}.docx": build_kit.docx_bytes(B, p["title"]), f"{fn}.pdf": build_kit.pdf_bytes(B, p["title"]),
             f"{fn}.html": SB.preview_html({"title": p["title"]}, B), f"{fn}.ics": ics(p, biz)}
    m = SB.save(user, "docx", p["title"], files, {"ai": False, "challenge": True})
    return [{"fmt": "Calendar (.ics)", "url": SB.url(m["id"], f"{fn}.ics")}, {"fmt": "DOCX", "url": SB.url(m["id"], f"{fn}.docx")},
            {"fmt": "PDF", "url": SB.url(m["id"], f"{fn}.pdf")}, {"fmt": "Preview", "url": SB.url(m["id"], f"{fn}.html", view=True)}]


def t_challenge(turn, sid, c, user):
    from . import agent as A, member_context as MC, price_book, usage, site_ask as SA
    request = c.get("request") or turn.user_text or ""
    n = int(c.get("days") or wants(request) or days_in(request) or 5)
    try: prof = SA.merged(MC.profile(user["username"]), request)
    except Exception: prof = SA.merged({}, request)
    if not (prof.get("business_name") or prof.get("offer")):
        say = ("Happy to build your challenge. So the pages are about your business and not placeholder text, tell me in one message: your business name, "
               "what you sell and who the challenge is for. For example: \"5-day challenge: Acme Fitness, 12-week programme, busy dads\".")
        turn.step(sid, label="Your challenge: a few details first", status="done")
        turn.question(say, [])
        return {"tool": "challenge_build", "needs": "details", "final": True}
    try: paying = bool(A._paying())
    except Exception: paying = False
    if paying and not c.get("confirmed"):
        cr = price_book.action_credits("funnel_build")
        say = (f"I'll build your {n}-day challenge as hosted pages on your own link: a sign-up page, the challenge page with the day-by-day plan, "
               f"a call-request page and a thank-you page, plus the schedule as a calendar file and a PDF. It's a hosted page build, {cr:,.0f} credits "
               "from the price book. It stays a private preview until you say 'publish it'. Nothing is sent. Start?")
        turn.emit({"t": "offer_build", "calls": [{"tool": "challenge_build", "confirmed": True, "days": n, "request": request[:800]}],
                   "say": f"Building your {n}-day challenge now.", "ask": say})
        turn.step(sid, label=f"Your {n}-day challenge: price first", status="done", detail=f"{cr:,.0f} credits")
        turn.question(say, [f"Yes, build my {n}-day challenge", "No thanks"])
        return {"tool": "challenge_build", "needs": "confirm", "credits": cr, "final": True}
    from . import sites
    p = plan(n, prof)
    biz = prof.get("business_name") or p["offer"] or ""
    turn.step(sid, label=f"Building your {n}-day challenge: sign-up, challenge, call and thank-you pages", status="running", detail="private preview; nothing is published or sent")
    lock = {k: prof[k] for k in ("offer",) if prof.get(k)}
    if prof.get("business_name"): lock["brand"] = prof["business_name"]
    ask = f"{request} opt-in funnel for a free {n}-day challenge"
    try:
        if paying:
            with usage.billed("funnel_build", detail=p["title"][:120]):
                site = sites.build("vsl", user, md(p, prof, request), p["title"], thread_id=getattr(turn, "tid", None), lock=lock, ask=ask, facts=SA.facts(request))
        else:
            site = sites.build("vsl", user, md(p, prof, request), p["title"], thread_id=getattr(turn, "tid", None), lock=lock, ask=ask, facts=SA.facts(request))
    except usage.OutOfCredits as e:
        turn.step(sid, label="Not enough credits for this build", status="blocked", detail=f"{e.cost:,.0f} credits needed, {e.balance:,.0f} left")
        turn.say(f"Your challenge is a hosted page build ({e.cost:,.0f} credits) and you have {e.balance:,.0f} credits left, so nothing was built or charged. "
                 "Top up on the Credits page, then ask again.")
        return {"tool": "challenge_build", "status": "no_credits", "final": True}
    except Exception:
        traceback.print_exc()
        turn.step(sid, label="The challenge pages didn't build this time", status="error")
        turn.say("The challenge pages didn't build this time and nothing was charged. Ask again and I'll retry.")
        return {"tool": "challenge_build", "error": "build failed", "final": True}
    files = []
    try: files = schedule_files(user, p, biz)
    except Exception: traceback.print_exc()
    turn.emit({"t": "card", "kind": "site", "site": site, "label": "Draft preview: only you can see this. Say 'publish it' when you're happy. Nothing is emailed or sent."})
    if files: turn.emit({"t": "card", "kind": "files", "title": f"{p['title']}: schedule", "files": files})
    turn.step(sid, label=f"Built {len(site['pages'])} draft preview pages and the {n}-day schedule", status="done", detail="Only you can open them until you say 'publish it'")
    try:
        from .webapp_chat import _base
        full = _base() + site["url"]
    except Exception: full = site["url"]
    sched = "\n".join(f"- Day {d['day']}, {d['label']}: {d['theme']}" for d in p["days"][:7]) + ("\n- …" if n > 7 else "")
    if getattr(turn, "evidence", None):
        turn.evidence.sources.add(full)
    turn.say(f"Your {n}-day challenge is built as a private draft preview: {', '.join(pg['label'] for pg in site['pages'])}. [Open the preview]({full})\n\n"
             f"**Schedule** (suggested: 7pm UK time from next Monday; tell me other dates and I'll change them):\n{sched}\n\n"
             + ("The calendar file and a PDF of the plan are on the card. " if files else "")
             + "Sign-ups land in your lead inbox; nothing is emailed. Only you can open the pages until you say 'publish it'.")
    return {"tool": "challenge_build", "site": {"url": site["url"], "pages": [pg["label"] for pg in site["pages"]]}, "final": True}


def router(t, tid, user):
    if not wants(t): return None
    return {"action": "tools", "say": "", "calls": [{"tool": "challenge_build"}]}, "fast"


def chat(X):
    X.add_area_chat({"challenge_build": t_challenge}, "Build the challenge", router,
                    "- challenge_build: an N-day challenge as hosted pages (sign-up, challenge, call, thank-you) plus the schedule (.ics + PDF). \"create a 5 day challenge\". args: none")
    if router in X.EXTRA_FAST:
        X.EXTRA_FAST.remove(router); X.EXTRA_FAST.insert(0, router)
