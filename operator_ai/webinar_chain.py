"""Webinar chain (SPEC_MBANG_v2.md milestone M4). One DEMO student -> offer + hook -> webinar slide script -> registration and
thank-you pages -> show-up email/SMS sequence -> replay + follow-up. Zero AI: every asset is filled from templates whose
structure comes from the programme owner's material (Mastering Webinars SOP segments + timings, the signed Show Rate / VSL SOPs,
the course rulebook, the Kajabi learnings). Each step records its method tag, its rule citations (file + line + verbatim quote,
resolved and checked) and live evidence retrieved from the owner corpus (Kajabi + his YouTube, timestamps where available).
Every step goes through the self-critique pass and lands in the approval queue as a DRAFT (meta.client_asset=True). Nothing is
published or sent: pages are static HTML previews served only to signed-in owner/coach users. AI slots stay inactive at
token budget 0; each step says what an AI pass would add."""
import html
from pathlib import Path
from . import config, db, critique, tools, settings, guardrails
from .runtime import Run, scrub

# Mixed sources (library SOP + signed SOPs + lessons) -> provenance unconfirmed -> neutral label, no ownership claim.
METHOD = {"label": __import__("operator_ai.provenance", fromlist=["NEUTRAL"]).NEUTRAL, "provenance": "source_unconfirmed", "internal": "MBang programme: Mastering Webinars SOP structure + signed Show Rate/VSL SOPs + course rulebook + Kajabi lessons"}
MW = "Mastering Webinars SOP (library)"; RB = "Programme rulebook (course)"; LRN = "Kajabi learnings (programme notes)"
SR = "Show Rate & Connection Rate guide (signed)"; VSL = "Mastering VSLs (signed)"; IT = "If This Then That SOP (library)"

def c(file, quote, title): return {"file": file, "line": 0, "quote": quote, "title": title}

DEMO_STUDENT = {
 "demo": True, "label": "DEMO student (fictional). Not a real person, business or result.",
 "name": "Maya Okafor (DEMO)", "brand": "Desk-to-Fit Coaching (DEMO)", "host": "Maya",
 "host_bio": "Maya has coached desk-based professionals for 8 years and went through the same struggle herself (DEMO profile).",
 "avatar": "busy professionals over 35", "result": "lose 10 kg and keep it off", "pain": "living in the gym or following crash diets",
 "mechanism": "Desk-to-Fit Method", "steps": ["a 40-minute, 3-day training plan", "a simple plate-based meal structure", "a weekly coach check-in"],
 "timeframe_days": 90, "emotional": "feel confident in their own clothes again", "not_for": "people looking for a quick crash diet or who won't train 3 times a week",
 "offer": "Desk-to-Fit 90-Day Coaching", "price": 3000,
 "deliverables": ["the 90-day Desk-to-Fit training plan", "a plate-based meal structure built around their working week", "a weekly 1:1 coach check-in", "a private WhatsApp support group"],
 "date": "Thursday 5 November 2026", "time": "7pm UK", "community": "WhatsApp group", "replay_hours": 72,
}

def _p(s, d): return d.get(s, "")
def _pp(d): return f" (${d['price']:,})" if isinstance(d.get("price"), (int, float)) else ""   # no price in follow-ups when none is set
def _price(d, pre=""): return f"{pre}${d['price']:,}" if isinstance(d.get("price"), (int, float)) else f"{pre}price to be set by you"

# ---------------- step builders: (text body, citations, ai_note) ----------------
def offer_hook(d):
    usp = f"We help {d['avatar']} {d['result']} without {d['pain']} using the {d['mechanism']} in {d['timeframe_days']} days."
    title = f"Free live workshop: how {d['avatar']} {d['result']} in {d['timeframe_days']} days without {d['pain']}"
    body = f"""OFFER + HOOK ({d['brand']})

Promise (one sentence): {usp}
Emotional benefit: so they {d['emotional']}.

Mechanism: the {d['mechanism']}, delivered as {', '.join(d['steps'][:-1])} and {d['steps'][-1]}.

Offer: {d['offer']}{_price(d, ', ')}. What they get:
""" + "\n".join(f"- {x}" for x in d["deliverables"]) + f"""

Who it's for: {d['avatar']} who want to {d['result']} and will train 3 times a week.
Not for: {d['not_for']}.

Workshop title: {title}
Hooks for the workshop invite:
1. {d['avatar'].capitalize()}: {d['result']} in {d['timeframe_days']} days without {d['pain']}.
2. The 40-minute plan for {d['avatar']} who want to {d['result']}.
3. Not for beginners chasing a crash diet. For {d['avatar']} ready to {d['result']}.

How buyers buy: the workshop ends with a call to action to book a strategy call (high-ticket offer, no on-webinar checkout).
"""
    cites = [c("refs/mbang_kajabi/learnings.md", "We help [Avatar] get [Result] without [Pain] using [Mechanism] in [Timeframe]", LRN),
             c("refs/mbang_kajabi/learnings.md", "Avatar · Desired outcome · Unique mechanism · Timeframe/urgency · Emotional benefit", LRN),
             c("course/rulebook.md", "Build a unique mechanism: name the core result, break down the delivery process, then give it a name", RB),
             c("course/rulebook.md", "call it a workshop or masterclass rather than a webinar", RB),
             c("course/rulebook.md", "Send high-ticket webinar buyers to a booked call, not an on-webinar checkout.", RB),
             c("sops/mastering_vsls.txt", "State the Price Upfront", VSL)]
    return body, cites, "AI would test 10-20 hook angles against the avatar's own words (survey/DM language) and pick by the rubric; templates give 3 fixed patterns."

SEGMENTS = [  # (segment, minutes) from the Mastering Webinars SOP timing table (lines ~223-229)
 ("1. Introduction & authority", 5), ("2. The big opportunity", 7), ("3. Personal authority, story & proof", 5),
 ("4. Core teaching: the framework", 25), ("5. The offer", 8), ("6. Objections & Q&A", 15), ("7. Final close & call to action", 5)]

def slide_script(d):
    s = d["steps"]; L = []
    add = lambda seg, mins, slides: L.append(f"## {seg} ({mins} min)\n" + "\n".join(f"Slide {i}: {t}\n  Say: {say}" for i, (t, say) in enumerate(slides, 1)))
    add(*SEGMENTS[0], [("Title", f"Welcome. By the end of this workshop you'll leave with the exact 3-part plan {d['avatar']} use to {d['result']} in {d['timeframe_days']} days."),
                       ("Why stay to the end", f"Stay to the end: everyone who's live for the Q&A gets {d.get('live_bonus', 'the 1-page weekly planner')} (bonus for attending live)."),
                       ("Who I am", d["host_bio"])])
    add(*SEGMENTS[1], [("The opportunity", f"Most {d['avatar']} are told the answer is {d.get('old_way', 'more hours in the gym')}. The bigger opportunity is {d.get('new_way', 'a plan that fits a working week')}."),
                       ("Why now", "Every month on the old approach is another month of starting over. The window is the next 90 days, not someday.")])
    add(*SEGMENTS[2], [("My story", f"Story slide: {d['host']}'s honest story of the same struggle, told plainly (the host records it in their own words; nothing invented)."),
                       ("Proof", "Proof slide: real student results go here only with written permission. If there are none yet, show the method, not results.")])
    add(*SEGMENTS[3], [(f"The {d['mechanism']} framework", f"Three pillars: {s[0]}, {s[1]} and {s[2]}."),
                       (f"Pillar 1: {s[0]}", "Teach the what and the why; show one example week."),
                       (f"Pillar 2: {s[1]}", d.get("pillar2_say", "Teach the plate method with one worked example; give a quick win they can use tonight.")),
                       (f"Pillar 3: {s[2]}", "Show why accountability is what keeps results; this is where guidance matters most."),
                       ("Recap", "Recap the three pillars in one slide.")])
    add(*SEGMENTS[4], [("The offer", f"{d['offer']}: " + "; ".join(d["deliverables"]) + "."),
                       ("Price", f"The price is ${d['price']:,}. Said plainly, no inflated 'worth' number." if isinstance(d.get("price"), (int, float)) else "State the price plainly here (left blank: you set it). No inflated 'worth' number."),
                       ("Who it's for / not for", f"For {d['avatar']} {d.get('ready_to', 'ready to train 3 times a week')}. Not for {d['not_for']}."),
                       ("Next step", "Book a strategy call with the team to check it's a fit. No checkout on this workshop.")])
    add(*SEGMENTS[5], [("Objections", "Time: 40 minutes, 3 days a week. Food: no banned foods, a plate structure. 'I've tried before': the weekly check-in is the difference."),
                       ("Live Q&A" if d.get("mode", "live") == "live" else "Q&A (questions answered by email afterwards)",
                        "Take questions from the chat; answer the top 3 objections out loud. Real questions only: no planted audience." if d.get("mode", "live") == "live"
                        else "Recorded showing: answer the top 3 objections out loud; questions typed in the chat are answered by email. Never say 'I'll take yours now'.")])
    add(*SEGMENTS[6], [("Close", f"Recap the promise: {d['result']} in {d['timeframe_days']} days without {d['pain']}."),
                       ("Call to action", "Book your strategy call using the link on screen. Spots on the call calendar are limited by the coach's real capacity.")])
    vo = d.get("voice_outline")
    if vo:   # the student's own voice note, mapped to the same segments (each bullet cites its note line)
        for k, block in enumerate(L):
            seg = SEGMENTS[k][0]; mine = [x for x in vo.get("slides", []) if x["segment"] == seg]
            if mine: L[k] = block + "\n  From your voice note:\n" + "\n".join(f"  - {x['title']}: " + " / ".join(f"{b['text']} ({b['cite']})" for b in x["bullets"]) for x in mine)
    body = f"WEBINAR SLIDE SCRIPT: {d['brand']} workshop, {d['date']} {d['time']}\nTotal: {sum(m for _, m in SEGMENTS)} min + 10 min buffer Q&A\n\n" + "\n\n".join(L)
    body += "\n\nOpen question for the programme owner: his own videos favour a 60-90 min transformation with a pitch of an hour or more; the library SOP times the pitch at about 8 min. This script follows the SOP timings."
    cites = [c("sops/mastering_webinars.txt", "This framework is divided into seven main segments", MW), c("sops/mastering_webinars.txt", "Duration: 60–90 minutes total", MW),
             c("sops/mastering_webinars.txt", "Core Education / System – 0:17 to 0:42 (25 min)", MW),
             c("course/rulebook.md", "Open the webinar by framing the specific outcome attendees will get and why they should stay.", RB),
             c("course/rulebook.md", "Use a vulnerable personal story early in the webinar to build rapport.", RB),
             c("course/rulebook.md", "Offer a lead magnet or bonus (e.g. a case-study breakdown) for attending the webinar.", RB),
             c("sops/mastering_vsls.txt", "Don't make up fake high prices just to slash them", VSL), c("sops/mastering_vsls.txt", "State the Price Upfront", VSL)]
    return body, cites, "AI is needed for a script that's truly good: the teaching segment here is a skeleton (3 pillars + one example each). The real teaching content, stories and objection answers have to come from the student or an AI pass over their material."

def registration_page(d):
    body = f"""REGISTRATION PAGE ({d['brand']}). Static preview only, not published.
Pre-headline: Free live workshop for {d['avatar']}
Headline: How {d['avatar']} {d['result']} in {d['timeframe_days']} days without {d['pain']}
When: {d['date']}, {d['time']} ({'live' if d.get('mode', 'live') == 'live' else 'recorded, shown at a set time'}, about {sum(m for _, m in SEGMENTS) + 10} minutes)
Registration video: 60-90 seconds. {d['host']} on camera: who they help, the one thing they'll leave with, and why to turn up live (the live bonus is for live attendees).
What you'll learn:
- The 3-part {d['mechanism']} and why it fits a working week
- {d['steps'][1].capitalize()} you can start tonight
- Why most plans stop working after a month, and the fix
About your host: {d['host_bio']}
Proof: real student results appear here only with written permission (none are invented).
Field: First name
Field: Email
Field: Mobile (for the text reminder)
Button: Save my seat
Mobile: single column, button visible without scrolling.
"""
    cites = [c("sops/mastering_webinars.txt", "they should immediately know what transformation", MW), c("sops/mastering_webinars.txt", "authority on display, social proof, and a simple form", MW),
             c("sops/mastering_webinars.txt", "you should strive for 30-50% opt in rates for your average", MW),
             c("course/rulebook.md", "A registration-page VSL should sell showing up, with credibility in the opening seconds", RB),
             c("sops/if_this_then_that.txt", "Add an option to collect phone number in the scheduler", IT)]
    return body, cites, "AI would tailor headline variants to the avatar's own language and write the registration-video script in the host's voice; the template gives one headline."

def thank_you_page(d):
    body = f"""THANK-YOU / CONFIRMATION PAGE ({d['brand']}). Static preview only, not published.
Headline: You're registered for {d['date']}, {d['time']}.
Step 1: Add it to your calendar (button: Add to calendar). Whitelist our email so the reminders reach you.
Step 2: Join the {d['community']} for the live link and reminders.
Step 3: Reply READY to the confirmation email or text so we know you'll be there.
Host video (1-2 min): {d['host']} thanks them, says exactly what happens on the workshop, how long it runs, and that live attendees get {d.get('live_bonus', 'the weekly planner')} bonus.
Quick question (one-question survey): What's your #1 challenge with {d['result'].replace('lose', 'losing')}?
Before the workshop, watch these: two of {d['host']}'s longer videos on the plate method and training around a desk job (links added by the student).
What happens next: after the workshop, people who want help book a strategy call; nobody is sold on the workshop itself.
"""
    cites = [c("sops/confirmation_page.txt", "Acknowledge the Action", "Confirmation Page SOP (library)"),
             c("sops/mastering_webinars.txt", "Including a quick survey on your confirmation page is a game-changer", MW),
             c("sops/mastering_webinars.txt", "Add a Personalized Video for Instant Authority", MW),
             c("sops/mastering_webinars.txt", "always include a direct prompt to mark their calendar", MW),
             c("course/rulebook.md", "After registration, move people into a community group (Telegram/WhatsApp).", RB),
             c("course/rulebook.md", "Ask registrants to reply with a keyword (e.g. 'READY') to confirm they'll attend.", RB),
             c("course/rulebook.md", "Add a confirmation-page video that tells opt-ins they will get a phone call and what happens next.", RB)]
    return body, cites, "AI would pick the pre-watch videos from the student's real channel and adapt the host-video script to her voice; the template leaves links for the student."

def show_up_sequence(d):
    body = f"""SHOW-UP SEQUENCE ({d['brand']} workshop, {d['date']} {d['time']}). Drafts only, nothing is sent.
1. Email, immediately on registration: You're in. The date and time, the calendar link, the {d['community']} link, and: reply READY so we know you're coming. What you'll walk away with: the 3-part {d['mechanism']}.
2. Text, immediately: Hi {{first name}}, it's {d['host']}. You're booked for {d['date']} {d['time']}. Reply READY and I'll send the bonus link on the day.
3. Personal video message (within the hour, from {d['host']}'s phone): a 20-second selfie video by first name: "saw you registered, here's the one thing I want you to bring".
4. Email, 3 days before: why turning up live matters, plus one of {d['host']}'s long-form videos to watch first. Real student result here only with permission.
5. Email, day before: the 3 questions the workshop answers. Calendar link again.
6. Text, morning of: Tonight at {d['time']}. Here's the link. Live attendees get {d.get('live_bonus', 'the weekly planner')}.
7. Text, 1 hour before: Starting in an hour. Grab a pen; you'll leave with your plan for week one.
8. Text, at start: We're live now. Join here.
Retargeting: short video and static reminders to registrants until the workshop.
"""
    cites = [c("course/rulebook.md", "Send a registration email immediately with the next steps.", RB),
             c("course/rulebook.md", "Run a show-up sequence of email plus SMS, linking long-form YouTube videos to nurture.", RB),
             c("course/rulebook.md", "Ask registrants to reply with a keyword (e.g. 'READY') to confirm they'll attend.", RB),
             c("course/rulebook.md", "Back up show-up emails with short video and static 'hammer-down' retargeting", RB),
             c("sops/if_this_then_that.txt", "Be sure to leverage text based reminders as well", IT),
             c("sops/show_rate_sales_guide.txt", "Selfie Videos:", SR)]
    return body.replace("{first name}", "first name"), cites, "AI would vary the reminder angles by registrant answers (survey) and segment by live data; the template sends one version to everyone."

def replay_followup(d):
    body = f"""REPLAY + FOLLOW-UP ({d['brand']}). Drafts only, nothing is sent.
1. Email, within 1-2 hours of the workshop (attendees and no-shows): the replay link (up for {d['replay_hours']} hours), the 3 pillars in five lines, and the next step: book a strategy call to check if {d['offer']}{_pp(d)} is a fit.
2. Text to no-shows, right after: Missed it? The replay is up for {d['replay_hours']} hours. Watch the {d.get('replay_focus', 'planner')} section first.
3. Email, 24 hours later: the top 3 questions from the live Q&A answered in full (FAQ). Real student story only with written permission.
4. Email, 48 hours later: the replay comes down in 24 hours (true: it really is removed). One useful idea from the workshop, then the booking link.
5. Email, 72 hours later: final reminder that the replay is now down, the offer details and price, and how to book a strategy call.
6. Booked a call: hand to the booked-call show-up sequence (selfie video text, proof PDF, value content before the call).
7. Didn't book: move non-buyers to a weekly value nurture sequence (one useful idea per email, no pressure) and invite them to the next workshop.
"""
    cites = [c("sops/mastering_webinars.txt", "Send within an hour or two of webinar.", MW),
             c("sops/mastering_webinars.txt", "Email #2 (24 hours later): Overcome inertia; highlight success story or FAQ.", MW),
             c("sops/mastering_webinars.txt", "Email #3 (48–72 hours later)", MW),
             c("course/rulebook.md", "Add every webinar registrant to a group or retargeting list so no-shows and non-buyers can get replays and follow-up.", RB),
             c("course/rulebook.md", "Put non-buyers and non-bookers into an email sequence instead of letting them go cold.", RB),
             c("sops/show_rate_sales_guide.txt", "Always go by the golden rule of earning the call with value first", SR)]
    return body, cites, "AI would write the FAQ email from the real live Q&A transcript; without it the 24-hour email is a frame for the student to fill."

STEPS = [("offer_hook", "Offer + hook", "offer_hook", offer_hook, ["unique mechanism offer creation", "webinar offer high ticket booked call"]),
         ("webinar_script", "Webinar slide script", "webinar_script", slide_script, ["webinar pitch structure slides", "webinar breakdown story teaching offer close"]),
         ("registration_page", "Registration page", "registration_page", registration_page, ["webinar registration page", "registration page video show up"]),
         ("thank_you_page", "Thank-you page", "thank_you_page", thank_you_page, ["confirmation page video what happens next", "thank you page community group"]),
         ("show_up_sequence", "Show-up email/SMS sequence", "show_up_sequence", show_up_sequence, ["webinar show up rate reminders sms", "show up sequence selfie video text"]),
         ("replay_followup", "Replay + follow-up", "replay_followup", replay_followup, ["webinar replay follow up emails", "value driven follow up non buyers"])]
PAGE_STEPS = {"registration_page", "thank_you_page"}
# Delivery half of the chain (parity §12 P1): ad angles + creative brief, sales follow-up, outbound openers.
from . import delivery_steps as _ds
FLAGS = {k: f for k, *_m, f in _ds.STEPS}
STEPS = STEPS + [s[:5] for s in _ds.STEPS]

def _evidence(q, k=4, excluded=None):
    try:
        res = [r for r in tools.search(q, k=k * 3) if getattr(r["chunk"], "licence_status", "owner") == "owner"]
        res, ex = guardrails.screen_results(res)   # a passage teaching a deceptive tactic is excluded, never turned into an instruction
        if excluded is not None: excluded.extend(ex)
        res = res[:k]
        return tools.evidence_from(res, prefix="E", query=q)
    except Exception:
        return []

CSS = ("body{margin:0;font:16px/1.55 -apple-system,Segoe UI,Roboto,sans-serif;color:#14161a;background:#f6f7f9}"
       ".demo{background:#14161a;color:#fff;font-size:13px;padding:8px 16px;text-align:center;letter-spacing:.02em}"
       ".wrap{max-width:640px;margin:0 auto;padding:32px 20px}.pre{font-size:13px;text-transform:uppercase;letter-spacing:.08em;color:#5b6270}"
       "h1{font-size:30px;line-height:1.2;margin:8px 0 12px}.when{font-weight:600;color:#3451d1}.card{background:#fff;border:1px solid #e3e6eb;border-radius:12px;padding:20px;margin:16px 0}"
       ".video{aspect-ratio:16/9;background:#e9ecf2;border-radius:10px;display:flex;align-items:center;justify-content:center;color:#5b6270;font-size:14px;padding:16px;text-align:center}"
       "ul{padding-left:20px}label{display:block;font-size:13px;color:#5b6270;margin:10px 0 4px}.in{border:1px solid #cfd4dc;border-radius:8px;padding:11px;background:#fff;color:#9aa1ad}"
       ".btn{display:block;width:100%;text-align:center;background:#3451d1;color:#fff;border:0;border-radius:10px;padding:14px;font-weight:600;margin-top:16px;cursor:pointer}label input{display:block;width:100%;margin-top:4px;border:1px solid #cfd4dc;border-radius:8px;padding:11px}.muted{color:#5b6270;font-size:14px}"
       ".step{display:flex;gap:12px;align-items:flex-start}.n{background:#3451d1;color:#fff;border-radius:50%;width:26px;height:26px;flex:none;display:flex;align-items:center;justify-content:center;font-size:13px}")

def render_page(step, body, d):
    """HTML preview of the registration and confirmation pages. The CTA is a real submit on the form."""
    e = html.escape; lines = dict()
    for l in body.splitlines():
        if ":" in l: k, v = l.split(":", 1); lines.setdefault(k.strip(), []).append(v.strip())
    g = lambda k: (lines.get(k) or [""])[0]
    banner = f'<div class="demo">PREVIEW ONLY · {"DEMO student (fictional) · " if d.get("demo", True) else ""}not published, nothing is live</div>'
    if step == "registration_page":
        learn = [l[2:] for l in body.splitlines() if l.startswith("- ")]
        inner = (f'<div class="pre">{e(g("Pre-headline"))}</div><h1>{e(g("Headline"))}</h1><div class="when">{e(g("When"))}</div>'
                 f'<div class="card video">Registration video (60-90 s): {e(g("Registration video"))}</div>'
                 f'<div class="card"><b>What you\'ll learn</b><ul>{"".join(f"<li>{e(x)}</li>" for x in learn)}</ul></div>'
                 f'<div class="card"><b>About your host</b><p class="muted">{e(g("About your host"))}</p><p class="muted">{e(g("Proof"))}</p></div>'
                 f'<form class="card" id="register" method="get" action="#registered">'
                 f'{"".join(f"<label>{e(x)}<input name=f{i} required></label>" for i, x in enumerate(lines.get("Field", []) or ["First name", "Email"]))}'
                 f'<button class="btn" type="submit">{e(g("Button") or "Save my seat")}</button></form>'
                 f'<p id="registered" class="muted">Thanks. Your seat request is ready to send once this page is published.</p>')
    else:
        steps = [(k, v[0]) for k, v in lines.items() if k.startswith("Step ")]
        inner = (f'<h1>{e(g("Headline"))}</h1>' + "".join(f'<div class="card step"><div class="n">{k[-1]}</div><div>{e(v)}</div></div>' for k, v in steps)
                 + f'<div class="card video">Host video (1-2 min): {e(g("Host video (1-2 min)"))}</div>'
                 + f'<div class="card"><b>Quick question</b><label>{e(g("Quick question (one-question survey)"))}</label><div class="in">Your answer</div></div>'
                 + f'<div class="card"><b>Before the workshop</b><p class="muted">{e(g("Before the workshop, watch these"))}</p><p class="muted">{e(g("What happens next"))}</p></div>')
    return (f'<!doctype html><html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">'
            f'<meta name="robots" content="noindex"><title>{e(d["brand"])} preview</title><style>{CSS}</style></head><body>{banner}<div class="wrap">{inner}</div></body></html>')

def preview_dir(): return Path(config.DATA_DIR) / "chain_previews"

def run(student=None, _started=None, by="owner"):
    d = dict(DEMO_STUDENT, **(student or {}))
    d["demo"] = bool(d.get("demo", True))
    r = Run("webinar_chain", f"Webinar chain: {d['name']}", {"student": d["name"], "demo": d["demo"]}, subject=d["name"])
    if _started: _started(r.id)
    r.plan([f"{i + 1}. {label}: build from the owner's templates, cite, self-critique, queue as a draft" for i, (_, label, *_r) in enumerate(STEPS)])
    budget = int(settings.get("critique_token_budget", 0)); cap = min(int(settings.get("critique_max_rewrites", 2)), critique.MAX_REWRITES)
    out_steps, prev = [], None
    n = len(STEPS)
    for i, (key, label, kind, fn, q) in enumerate(STEPS):
        def do(fn=fn, kind=kind, key=key, label=label, q=q, prev=prev, i=i):
            body, cites, ai_note = fn(d)
            body = scrub(body)
            res = [x for x in (critique.resolve(x) for x in cites) if x]
            excl = []; res, ex0 = guardrails.screen_cites(res); excl += ex0
            crit = critique.run(body, kind, rewriter=None, max_rewrites=cap, token_budget=budget)
            ev = _evidence(q, excluded=excl)
            fl = FLAGS.get(key, {"client_asset": True, "prospect_facing": False})
            meta = {**fl, "chain_run": r.id, "step": key, "method": METHOD["label"], "method_internal": METHOD["internal"],
                    "citations": res, "critique": {"score": crit["score"], "status": crit["status"], "failing": [f["label"] for f in crit["failing"]]},
                    "ai_slot": {"status": "inactive", "token_budget": budget, "would_add": ai_note}, "depends_on": prev, "preview_only": True}
            subj = f"[DEMO] Webinar chain {i + 1}/{n}: {label}" + (" (needs human review)" if crit["status"] != "pass" else "")
            qid = db.enqueue(r.id, "webinar_chain", label.lower(), "not published (preview only)", d["name"], subj, body, meta, d["demo"])
            page = None
            if key in PAGE_STEPS:
                preview_dir().mkdir(parents=True, exist_ok=True)
                page = f"{r.id}_{key}.html"; (preview_dir() / page).write_text(render_page(key, body, d), encoding="utf-8")
            st = db.q("SELECT status FROM queue WHERE id=?", (qid,), one=True)["status"]
            return {"step": key, "label": label, "kind": kind, "body": body, "method": METHOD["label"], "citations": res, "missing_citations": len(cites) - len(res),
                    "evidence": ev, "excluded": excl, "critique": crit, "queue_id": qid, "queue_status": st, "preview": page,
                    "ai_slot": {"status": "inactive", "reason": "token budget 0 (no AI spend approved)", "would_add": ai_note}}
        st = r.tool(f"step {i + 1}: {label}", {"student": d["name"]}, do, plan_idx=i,
                    summarize=lambda o: {"critique": f"{o['critique']['score']}/100 {o['critique']['status']}", "queue": f"#{o['queue_id']} {o['queue_status']}", "citations": len(o["citations"])})
        out_steps.append(st); prev = st["queue_id"]
    summary = {"student": d["name"], "demo": d["demo"], "label": d.get("label"), "method": METHOD["label"], "steps": out_steps,
               "passed": sum(1 for s in out_steps if s["critique"]["status"] == "pass"), "needs_human": [s["step"] for s in out_steps if s["critique"]["status"] != "pass"],
               "queued": [s["queue_id"] for s in out_steps], "sent": 0, "published": 0,
               "note": "Every step is a draft in the approval queue. Approving marks it approved only; nothing is published or sent."}
    return r.finish(summary)
