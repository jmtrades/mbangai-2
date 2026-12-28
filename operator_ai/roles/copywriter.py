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
    if re.search(r"\bdms?\b|direct messages?",t) and not re.search(r"\be-?mails?\b",t): return "dm"
    for k, rx in (("vsl", r"\bvsl|video sales"), ("email", r"\bemails?|sequence|newsletter"), ("landing", r"landing|opt[- ]?in page|sales page|page copy"),
                  ("webinar", r"webinar"), ("dm", r"\bdms?\b|direct message|outreach|opener"), ("hooks", r"\bhooks?\b"), ("ads", r"\bads?\b|ad copy|headline")):
        if re.search(rx, t): return k
    return "ads"

SYS = ("You are a direct-response copywriter for the business in this request. Match the business model, buyer, product, price, currency and channel. A shop sells products, never coaching calls. Direct messages have no subject lines or generic signatures. Write the requested asset in plain British English, specific to the business. "
       "Use the playbook excerpts for structure. Never invent testimonials, results, income figures or guarantees; omit missing proof and merge fields. "
       "Do NOT state numbers of clients, members, percentages, kg/lbs, money or time-bound results unless they appear in BUSINESS or MEMBER MEMORY; "
       "do not write 'my clients' or case stories unless given. Write for the audience named in the REQUEST. Plain, specific, no hype words (amazing, insane, life-changing). "
       "Never mention any course author by name. " + "{HONEST}" + "Reply as JSON {\"title\": str, \"markdown\": str}.")

# Addendum 1 (t985u) items 1 and 4. Live (deliverable 271): a VSL script said "I charged dentists and ecommerce skincare brands for my
# help" for a member who never said so; a 5-email sequence wrote "$3000", named the price in 4 emails, put body text above "Hi," and
# said "predictable result" in every email (our own default promise, handed to the writer as if it were a fact).
HONEST = ("You know NOTHING about this person's past. Never write what they did before, who they worked with or charged, which industries they "
          "served, how long they have done this, or any result, unless it is in BUSINESS, MEMBER MEMORY or the REQUEST. Where the asset needs "
          "their story, write this one line and nothing more: [Your story: how you came to do this work, in your own words]. Where a fact is "
          "marked 'not given', write a short [placeholder] that names what goes there; never make a value up. Write only for the audience "
          "given: never name any other industry or niche, even when a playbook excerpt or example does (the excerpts show structure only). "
          "Never mention the playbook, a method, or how this was written. Write money with thousands separators ($3,000). ")
SYS = SYS.replace("{HONEST}", HONEST)
EMAIL_RULES = ("EMAIL LAYOUT: each email is '## Email N' then '**Subject:**', '**Preview:**', then the greeting on its own line, then the body: "
               "nothing sits between the preview and the greeting. Name the price in at most two emails (the offer email and the last one). "
               "Each email makes a different point in different words: never reuse a phrase or sentence from another email.")
_DEFAULTS = {"offer": core.DEFAULT_OFFER, "niche": "business owners", "promise": "a predictable result"}


def _given(f, k):
    """A profile fact for the prompt, or 'not given' when it is only our own default (a default is not a fact about the member)."""
    v = str(f.get(k) or "").strip()
    return v if v and v != _DEFAULTS.get(k) else "not given: write a [placeholder]" if k != "price" else "not given: leave the price out"


def known(request, user, f, mem):
    """Everything this member really told us: the request, their saved profile and facts, and the facts in play (never our defaults)."""
    from .. import gen_guard
    try: prof = core.profile(user["username"])
    except Exception: prof = {}
    return gen_guard.known_text(request, prof, mem, {k: v for k, v in f.items() if v and v != _DEFAULTS.get(k) and v != "your ideal client"})

DEFAULT_N = {"hooks": 15, "ads": 3, "email": 5, "dm": 5}
NOUN = {"hooks": "hook", "ads": "ad", "email": "email", "dm": "opener"}
def how_many(kind, request):
    """perfect-v1: respect the number asked for ('10 hooks', 'five ads', 'a 7-email sequence')."""
    if kind not in DEFAULT_N: return None
    hi = {"hooks": 30, "ads": 8, "email": 10, "dm": 10}[kind]
    n = core.count(request, NOUN[kind], DEFAULT_N[kind], hi=hi)
    if kind=="dm":
        count=re.search(r"\b(\d{1,2})[- ]messages?\b",request,re.I)
        if count: return max(1,min(hi,int(count[1])))
    if kind == "dm" and n == DEFAULT_N[kind]: n = core.count(request, "dm", n, hi=hi)
    return n

def _spec(kind, n):
    spec = ASSETS[kind][2]
    if n is None: return spec
    return {"hooks": f"exactly {n} hooks, one per bullet line ('- **Angle:** hook'), grouped by angle (pain, curiosity, contrarian, proof-of-process, identity)",
            "ads": f"exactly {n} ads: each with hook, primary text (80-150 words), headline (<40 chars), description, CTA",
            "email": f"exactly {n}-email sequence: subject, preview, body (120-200 words), CTA, send day",
            "dm": f"exactly {n} openers + follow-up ladder (day 1/3/7) + qualifying questions; drafts only"}[kind]

_EXTRA_HOOKS = [("Pain", "You're busy every day and still not sure what's working."), ("Curiosity", "The question we ask before any {n} spends a penny on ads."),
    ("Contrarian", "You don't need a bigger audience."), ("Process", "The weekly checklist behind {o}."), ("Identity", "For {n} who'd rather have a system than a hack."),
    ("Question", "If you could fix one thing this month, what would it be?"), ("Story", "What we noticed after reading 100 enquiry forms."), ("Direct", "Want {pr}? Here's the first step."),
    ("Pain", "Doing everything yourself is why it feels stuck."), ("Curiosity", "Why the best {n} say less in their ads."), ("Contrarian", "Discounts are costing you clients."),
    ("Process", "Step 1 takes 10 minutes. Here it is."), ("Identity", "Built for {n} who keep their promises."), ("Question", "Who answers your enquiries at 9pm?"), ("Story", "The call that changed how we sell {o}.")]

def _rules(kind, f, n=None):
    o, n_, pr = f["offer"], short_niche(f["niche"]), f["promise"]
    want = n
    n = n_
    if kind == "ads":
        body = "\n\n".join(f"## Ad {i + 1}: {ang}\n**Hook:** {h}\n\n**Primary text:** {h} Most {n} try harder at the wrong thing. {o} gives you a simple, repeatable process for {pr}. "
                           f"No hype, just the steps.\n\n**Headline:** {hl}\n**Description:** For {n} who want {pr}\n**CTA:** Learn more"
                           for i, (ang, h, hl) in enumerate([("Pain", f"Still guessing where your next {n.split()[0]} client comes from?", "Stop guessing. Start booking"),
                                                             ("Curiosity", f"The one change behind {pr}.", f"The {o} method"),
                                                             ("Process", f"How {o} works, in 3 steps.", "See the 3 steps"),
                                                             ("Contrarian", "More effort won't fix this. A process will.", "Swap effort for a process"),
                                                             ("Identity", f"For {n} who want a plan, not hype.", f"Built for {n}"[:39]),
                                                             ("Question", f"What would {pr} change for you this quarter?", "Start with one question"),
                                                             ("Objection", f"Think {o} won't fit your week? It's built around it.", "Fits a busy week"),
                                                             ("Direct", f"{o}: book a short call and get your plan.", "Book your plan call")][:want or 3]))
    elif kind == "hooks":
        body = "\n".join(f"- **{a}:** {h}" for a, h in [x for x in [("Pain", f"If you're {n} and still chasing leads, read this."), ("Pain", "Your offer isn't the problem. Your follow-up is."),
            ("Curiosity", f"The boring step most {n} skip."), ("Curiosity", f"What changed when we stopped doing X for {pr}."), ("Contrarian", "Stop posting more content."),
            ("Contrarian", "More leads won't fix this."), ("Process", f"{o} in 3 steps."), ("Process", "The 15-minute daily routine."), ("Identity", f"For {n} who are done guessing."),
            ("Identity", "Built for operators, not gurus."), ("Question", f"What would {pr} change for you?"), ("Question", "How many leads did you lose last week?"),
            ("Story", "The week the calendar finally filled."), ("Story", "Why we rebuilt our funnel from scratch."), ("Direct", f"{o}: book a call.")]
            + [(a, h.format(n=n, o=o, pr=pr)) for a, h in _EXTRA_HOOKS]][:want or 15])
    elif kind == "email":
        k = want or 5
        days = [0, 1, 3, 5, 7, 9, 11, 14, 17, 21][:k]
        subs = (["Your next step", f"The real reason {n} stall", "The 3-step process", "Questions people ask", "What a normal week looks like", "The mistake we see most",
                 "Is this right for you?", "One thing to try today", "Still thinking it over?", "Last note on this"][:k - 1] + ["Last note on this"])[:k]
        opens = ["Thanks for joining.", "Most people think it is effort.", "Here is how it works.", "You asked good questions.", "Here's what a normal week looks like.",
                 "The most common mistake is doing everything at once.", "This isn't for everyone, and that's fine.", "Try this today: write down your last 10 enquiries.",
                 "No pressure, just a quick check-in.", "I will keep this short."]
        opens = (opens[:k - 1] + ["I will keep this short."])[:k]
        # addendum 1 item 4: each email says something different (the same promise line used to sit in every one)
        mids = [f"{o} helps {n} get {pr} with a clear process.", "What holds most people back is doing the right steps in the wrong order.",
                "There are three steps, and they run in the same order every week.", "The questions that come up most are about time, cost and fit.",
                "A short plan on Monday, the work midweek and a check on Friday.", "Picking one thing and finishing it beats starting five.",
                "It suits people who will follow a plan for a few weeks before judging it.", "The pattern in that list usually shows where to start.",
                "If the timing is wrong, say so and I will stop writing.", "Is there anything you’d like to know before deciding?"]
        mids = (mids[:k - 1] + [mids[-1]])[:k]
        pres = [f"quick one about {pr}", "it usually isn't effort", "three steps, same order", "the honest answers", "Monday to Friday", "one thing at a time",
                "who this suits", "a ten-minute job", "a quick check-in", "the last one from me"]
        pres = (pres[:k - 1] + [pres[-1]])[:k]
        action = f"Explore {o}" if f.get("store") else "Reply with your biggest question."
        body = "\n\n".join(f"## Email {i + 1} (day {d})\n**Subject:** {s}\n**Preview:** {pres[i]}\n\nHi,\n\n"
                           f"{opens[i]} {mids[i]}\n\n**CTA:** {action}"
                           for i, (d, s) in enumerate(zip(days, subs)))
    elif kind == "vsl":
        body = "\n".join(f"### {t} ({tm})\n{b}\n" for t, tm, b in [("Hook", "0:00-0:30", f"If you're {n} and want {pr}, the next few minutes show you exactly how."),
            ("Problem", "0:30-2:00", "Name the 3 symptoms they feel daily, in their words."), ("Story", "2:00-4:00", "How the process was found; one honest turning point."),
            ("Mechanism", "4:00-7:00", f"{o}: the 3 steps and why each works."), ("Proof-of-process", "7:00-9:00", "[PROOF: real screenshots or consented case study]"),
            ("Offer stack", "9:00-11:00", f"What's inside {o}, who it's for and not for."), ("Close", "11:00-12:00", "One clear CTA: book a call. No fake scarcity.")])
    elif kind=="landing" and f.get("store"):
        body = f"# {o}\n\nFor {n}.\n\n## Product details\n{o} {f.get('price') or ''}\n\n**Shop {o}**"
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
            "Do you track how many leads go cold each week?", "Quick one: what's working best for you on new clients right now?", "Saw you're growing. Who handles your follow-ups?",
            "Honest question: what would you fix first if you had an extra day a week?", "What made you start working with clients in this space?", "Are enquiries steady, or more feast and famine?"][:want or 5], 1)) + "\n\n**Follow-up ladder:** day 1 value note, day 3 question, day 7 close the loop.\n\n**Qualify:** goal, timeline, budget, decision maker."
    return body

_PAIR = re.compile(r"(?mi)^\s*(?:[-*]|\d+[.)])\s+\*{0,2}Angle:?\*{0,2}:?\s*(.+?)\s*\n\s*(?:[-*]|\d+[.)])?\s*\*{0,2}Hook:?\*{0,2}:?\s*(.+)$")
_LONE_ANGLE = re.compile(r"(?mi)^\s*(?:[-*]|\d+[.)])\s+\*{0,2}Angle:?\*{0,2}:?\s*[^\n]*$\n?")
def norm_hooks(md):
    """'- **Angle:** pain' + '- **Hook:** text' -> '- **Pain:** text'; drops an angle line with no hook under it."""
    md = _PAIR.sub(lambda m: f"- **{m.group(1).strip(' *').capitalize()}:** {m.group(2).strip()}", md)
    md = re.sub(r"\n{3,}", "\n\n", _LONE_ANGLE.sub("", md)).strip()
    if len(re.findall(r"(?m)^\s*(?:[-*]|\d+[.)])\s+\S", md)) < 2:   # fix4 hunt: hooks written as plain lines are still hooks: bullet them so they count
        md = "\n".join("- " + ln.strip() if (15 <= len(ln.strip()) <= 220 and not re.match(r"\s*(?:#|>|\*\*[^*]+:\*\*\s*$|_|\[)", ln)
                                              and not ln.strip().endswith(":") and not re.match(r"(?i)\s*(?:here (?:are|is)|these|below|use (?:these|them))\b", ln)) else ln for ln in md.split("\n"))
    return md

def short_niche(n):
    """'Adults in Leeds who have avoided the dentist. Not for cosmetic deals.' -> 'adults in Leeds' (rule-set top-ups read as one sentence)."""
    n = re.split(r"\.\s|;|\s+who\s+|\s+that\s+|\s+-\s+|,(?!\d{3}(?!\d))", (n or "").strip(), maxsplit=1)[0].strip(" .")
    return (n[:1].lower() + n[1:] if n[:2] != n[:2].upper() else n)[:60] or "your ideal clients"

# 15 Dec evening, item 5: the long pieces need more room than a short one, or the answer is cut off and nothing is saved
ROOM = {"vsl": 3000, "landing": 2400, "email": 2400}

def grounded_copy(text, evidence):
    from .. import member_face
    pattern = re.compile(r"(?i)[£$€]\s*\d[\d,.]*[km]?(?:\s*/\s*(?:month|mo))?|\b(?:[6-9]|six|seven|eight|nine)[ -]figures?\b")
    def values(s): return {m[0].lower().replace(",","").replace(" ","").rstrip(".,") for m in pattern.finditer(s)}
    known = values(evidence)
    return member_face.clean_draft("".join(line for line in re.split(r"(?<=[.!?\n])(?=\s|[A-Z])", text) if not values(line)-known), evidence)


def write(request, user, kind=None):
    kind = kind or kind_of(request); title, qs, _ = ASSETS[kind]; f = core.facts(user["username"], request)
    from .. import offer_scope
    brief=offer_scope.CURRENT.get() or offer_scope.resolve(request)
    if brief and brief.get("offer"):
        f.update(store=True,offer=brief["offer"],niche=brief.get("audience") or "shoppers",price=brief.get("price") or "")
    n = how_many(kind, request); spec = _spec(kind, n)
    ev = core.ground(request, qs + [f["niche"]]); mem = core.memory_lines(user["username"])
    _ns, ctx = core.method_context(request + " " + title, ev)   # members: private method notes (no names/quotes); owner: cited excerpts
    from .. import gen_guard
    stated = re.search(r"[$£€]\s?\d[\d,.]*[kK]?", request)
    f = {**f, "price": stated[0].rstrip(".,") if stated else gen_guard.fmt_money(f["price"])}
    from .. import member_context
    thread = "\n".join(member_context.THREAD_SAID.get())
    from .. import chat_capture
    overrides = {}
    for line in (*member_context.THREAD_SAID.get(), request):
        overrides.update(chat_capture.facts(chat_capture.NO_SAVE_MEMORY.sub("",line)))
        if re.search(r"(?i)\bavoid (?:mondays?|tuesdays?|wednesdays?|thursdays?|fridays?|saturdays?|sundays?)",line):
            overrides["pref:schedule"] = line
    if "price" in overrides:
        f["price"] = overrides["price"].split(": ")[-1]
        mem = [line for line in mem if not chat_capture.MONEY.search(line)]
    if "offer" in overrides: f["offer"] = overrides["offer"].split(": ")[-1]
    mem = [line for line in mem if not any(k.split(":")[-1] in line.lower() for k in overrides)]
    mem.extend(overrides.values())
    prompt = ("Current-thread facts, price updates and scheduling constraints override saved memory. Use only supplied proof. Never invent clients, testimonials, weights, percentages, revenue or transformations. "
              "If proof is absent, demonstrate the mechanism instead. Omit story slots and all fill-in text.\n"
              f"ASSET: {spec}\n" + (EMAIL_RULES + "\n" if kind == "email" else "") +
              f"BUSINESS: {f.get('business') or '-'}; offer={_given(f, 'offer')}; niche={_given(f, 'niche')}; promise={_given(f, 'promise')}; price={_given(f, 'price')}\n"
              f"MEMBER MEMORY: {'; '.join(mem) or '-'}\nREQUEST: {request[:800]}\n{ctx}")
    out = core.ai_json(SYS, prompt, max_tokens=ROOM.get(kind, 1400))
    _md = lambda o: (o or {}).get("markdown") if isinstance((o or {}).get("markdown"), str) and len((o or {}).get("markdown")) > 200 else None
    md = _md(out)
    kn = known(request, user, f, mem)
    if md:   # the draft is checked before anyone sees it; a failing draft is written once more with its problems named, the better one is kept
        bad = gen_guard.problems(md, kn, kind, f["price"])
        if bad:
            try:
                out2 = core.ai_json(SYS, prompt + "\n\nYOUR FIRST DRAFT HAD THESE PROBLEMS. Write it again in full and fix every one:\n- " + "\n- ".join(bad)[:1500], max_tokens=ROOM.get(kind, 1400))
                md2 = _md(out2)
                if md2 and len(gen_guard.problems(md2, kn, kind, f["price"])) < len(bad): md, out = md2, out2
            except Exception: pass
        # the backstop, whatever the writer did: invented history becomes a marked placeholder, other industries and internal words go,
        # money is written properly and a sequence has the greeting first and the price in at most two emails
        md = gen_guard.clean(md, kn, kind, f["price"]) or None
    if md and kind == "hooks": md = norm_hooks(md)   # fix4: 'Angle:' / 'Hook:' pairs count as ONE hook
    if md and n and kind in ("hooks", "dm"):   # the model must give the number asked for; short lists are topped up from the rules set
        have = len(re.findall(r"(?m)^\s*(?:[-*]|\d+[.)])\s+\S", md))
        if have < n:
            extra = [l for l in _rules(kind, f, 30 if kind == "hooks" else 10).splitlines() if l.strip().startswith("- ")][:n - have]
            md = md.rstrip() + "\n" + "\n".join(extra)
        elif kind == "hooks" and have > n:   # asked for 5, got 12: keep the first n
            kept, out_lines = 0, []
            for l in md.splitlines():
                if re.match(r"^\s*(?:[-*]|\d+[.)])\s+\S", l):
                    kept += 1
                    if kept > n: continue
                out_lines.append(l)
            md = "\n".join(out_lines)
    md = gen_guard.fmt_money(core.scrub_for(user["username"], request, md)) if md else core.FALLBACK_NOTE + gen_guard.fmt_money(_rules(kind, f, n))
    full =f"# {title}: {f['offer']}\n\n" + md
    return kind, title, grounded_copy(full, request+"\n"+thread+"\n"+str(mem)), ev, bool(md and out)
