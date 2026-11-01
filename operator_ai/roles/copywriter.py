"""COPYWRITER role: ads, email sequences, VSL scripts, landing pages, webinar copy, DMs, hooks.
Grounded in the course transcripts + SOPs via retrieval (read-only index). AI when available, a structured rules draft otherwise."""
from __future__ import annotations
import re
from . import core

ASSETS = {
    "ads": ("Ad copy set", ["primary text hook story offer call to action", "ad copy angles"], "3 ads: each with hook, primary text (80-150 words), headline (<40 chars), description, CTA"),
    "hooks": ("Hook bank", ["hooks scroll stopping opening line", "pattern interrupt"], "15 hooks grouped by angle (pain, curiosity, contrarian, proof-of-process, identity)"),
    "email": ("Email sequence", ["email sequence follow up nurture", "subject lines"], "5-email sequence: subject, preview, body (120-200 words), CTA, send day"),
    "vsl": ("VSL script", ["vsl script structure hook problem mechanism offer close", "video sales letter"], "VSL script: hook, problem, story, mechanism, proof-of-process, offer stack, guarantee only if real, close, timings"),
    "landing": ("Landing page copy", ["landing page opt in headline bullets", "funnel page copy"], "landing page: headline, subhead, 5 bullets, how it works (3 steps), who it's for / not for, FAQ (5), CTA"),
    "webinar": ("Webinar copy", ["webinar registration page reminder emails", "webinar pitch"], "registration headline + bullets, 3 reminder emails, 2 replay emails, the pitch transition"),
    "dm": ("DM scripts", ["dm outreach opener setter script", "conversation starter"], "5 openers + follow-up ladder (day 1/3/7) + qualifying questions; drafts only"),
}

def kind_of(t):
    t = (t or "").lower()
    for k, rx in (("vsl", r"\bvsl|video sales"), ("email", r"\bemails?|sequence|newsletter"), ("landing", r"landing|opt[- ]?in page|sales page|page copy"),
                  ("webinar", r"webinar"), ("dm", r"\bdms?\b|direct message|outreach|opener"), ("hooks", r"\bhooks?\b"), ("ads", r"\bads?\b|ad copy|headline")):
        if re.search(rx, t): return k
    return "ads"

SYS = ("You are a direct-response copywriter for a coaching/agency business. Write the requested asset in plain British English, specific to the business. "
       "Use the playbook excerpts for structure. Never invent testimonials, results, income figures or guarantees; mark where real proof goes as [PROOF: ...]. "
       "Do NOT state numbers of clients, members, percentages, kg/lbs, money or time-bound results unless they appear in BUSINESS or MEMBER MEMORY; "
       "do not write 'my clients' or case stories unless given. Write for the audience named in the REQUEST. Plain, specific, no hype words (amazing, insane, life-changing). "
       "Never mention any course author by name. Reply as JSON {\"title\": str, \"markdown\": str}.")

def _rules(kind, f):
    o, n, pr = f["offer"], f["niche"], f["promise"]
    if kind == "ads":
        body = "\n\n".join(f"## Ad {i + 1}: {ang}\n**Hook:** {h}\n\n**Primary text:** {h} Most {n} try harder at the wrong thing. {o} gives you a simple, repeatable process for {pr}. "
                           f"No hype, just the steps.\n\n**Headline:** {hl}\n**Description:** For {n} who want {pr}\n**CTA:** Learn more"
                           for i, (ang, h, hl) in enumerate([("Pain", f"Still guessing where your next {n.split()[0]} client comes from?", "Stop guessing. Start booking"),
                                                             ("Curiosity", f"The one change behind {pr}.", f"The {o} method"),
                                                             ("Process", f"How {o} works, in 3 steps.", "See the 3 steps")]))
    elif kind == "hooks":
        body = "\n".join(f"- **{a}:** {h}" for a, h in [("Pain", f"If you're {n} and still chasing leads, read this."), ("Pain", "Your offer isn't the problem. Your follow-up is."),
            ("Curiosity", f"The boring step most {n} skip."), ("Curiosity", f"What changed when we stopped doing X for {pr}."), ("Contrarian", "Stop posting more content."),
            ("Contrarian", "More leads won't fix this."), ("Process", f"{o} in 3 steps."), ("Process", "The 15-minute daily routine."), ("Identity", f"For {n} who are done guessing."),
            ("Identity", "Built for operators, not gurus."), ("Question", f"What would {pr} change for you?"), ("Question", "How many leads did you lose last week?"),
            ("Story", "The week the calendar finally filled."), ("Story", "Why we rebuilt our funnel from scratch."), ("Direct", f"{o}: book a call.")])
    elif kind == "email":
        days = [0, 1, 3, 5, 7]
        subs = ["Your next step", f"The real reason {n} stall", "The 3-step process", "Questions people ask", "Last note on this"]
        body = "\n\n".join(f"## Email {i + 1} (day {d})\n**Subject:** {s}\n**Preview:** quick one about {pr}\n\nHi {{first_name}},\n\n"
                           f"{['Thanks for joining.', 'Most people think it is effort.', 'Here is how it works.', 'You asked good questions.', 'I will keep this short.'][i]} "
                           f"{o} helps {n} get {pr} with a clear process. [PROOF: add a real, consented result if you have one]\n\n**CTA:** Book a call -> {{booking_link}}"
                           for i, (d, s) in enumerate(zip(days, subs)))
    elif kind == "vsl":
        body = "\n".join(f"### {t} ({tm})\n{b}\n" for t, tm, b in [("Hook", "0:00-0:30", f"If you're {n} and want {pr}, the next few minutes show you exactly how."),
            ("Problem", "0:30-2:00", "Name the 3 symptoms they feel daily, in their words."), ("Story", "2:00-4:00", "How the process was found; one honest turning point."),
            ("Mechanism", "4:00-7:00", f"{o}: the 3 steps and why each works."), ("Proof-of-process", "7:00-9:00", "[PROOF: real screenshots or consented case study]"),
            ("Offer stack", "9:00-11:00", f"What's inside {o}, who it's for and not for."), ("Close", "11:00-12:00", "One clear CTA: book a call. No fake scarcity.")])
    elif kind == "landing":
        body = (f"# {pr.capitalize()} for {n}, without the guesswork\n_{o} gives you a simple process you can run every week._\n\n" +
                "\n".join(f"- {b}" for b in ["A clear weekly plan", "Scripts you can use today", "Numbers you can track", "Support when you get stuck", "No long contracts"]) +
                "\n\n## How it works\n1. Book a call\n2. Get your plan\n3. Run it with us\n\n## Who it's for\n" + f"{n} ready to follow a process.\n\n## Not for\nAnyone looking for a shortcut.\n\n"
                "## FAQ\n" + "\n".join(f"**{q}** {a}" for q, a in [("How long?", "Most see progress within weeks; results vary."), ("Cost?", "Covered on the call."),
                ("Time needed?", "About 30 minutes a day."), ("Refunds?", "Only if stated in your terms."), ("Who runs it?", "You do, with our support.")]) + "\n\n**[Book your call]**")
    elif kind == "webinar":
        body = (f"## Registration\n**Headline:** Free training: {pr} for {n}\n- What to fix first\n- The 3-step process\n- The plan for next week\n\n" +
                "\n".join(f"## Reminder {i}\n**Subject:** {s}\nWe go live {w}. Bring one question." for i, (s, w) in enumerate([("You're in", "on {date}"), ("Tomorrow", "tomorrow"), ("Starting in 1 hour", "in an hour")], 1)) +
                "\n\n## Replay 1\nThe replay is up for 48 hours.\n## Replay 2\nLast day for the replay.\n\n## Pitch transition\n\"If you want help doing this, here's how we work together...\"")
    else:
        body = "\n".join(f"- **Opener {i}:** {x}" for i, x in enumerate([f"Hey {{name}}, saw your post about {n}. Quick question: what's your main channel for new clients?",
            "Curious, are you doing outreach yourself or is someone helping?", f"Not pitching, just asking: is {pr} a goal this quarter?", "Liked your last post. What's the biggest bottleneck right now?",
            "Do you track how many leads go cold each week?"], 1)) + "\n\n**Follow-up ladder:** day 1 value note, day 3 question, day 7 close the loop.\n\n**Qualify:** goal, timeline, budget, decision maker."
    return body

def write(request, user, kind=None):
    kind = kind or kind_of(request); title, qs, spec = ASSETS[kind]; f = core.facts(user["username"], request)
    ev = core.ground(request, qs + [f["niche"]]); mem = core.memory_lines(user["username"])
    ctx = "\n".join(f"[{e.get('ref')}] {str(e.get('quote') or '')[:300]}" for e in ev[:6])
    out = core.ai_json(SYS, f"ASSET: {spec}\nBUSINESS: offer={f['offer']}; niche={f['niche']}; promise={f['promise']}; price={f['price']}\nMEMBER MEMORY: {'; '.join(mem) or '-'}\n"
                            f"REQUEST: {request[:800]}\nPLAYBOOK EXCERPTS:\n{ctx}")
    md = (out or {}).get("markdown") if isinstance((out or {}).get("markdown"), str) and len((out or {}).get("markdown")) > 200 else None
    md = core.scrub(md) if md else _rules(kind, f)
    full = f"# {title}: {f['offer']}\n\n" + md
    return kind, title, full, ev, bool(md and out)
