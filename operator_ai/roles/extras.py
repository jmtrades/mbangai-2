"""GAP SWEEP: the other growth-ops jobs, each producing a real saved artifact (deterministic, profile-driven, playbook-grounded)."""
from __future__ import annotations
import re, urllib.parse
from . import core

def offer(f, req):
    return (f"# Offer builder: {f['offer']}\n\n**Who:** {f['niche']}  \n**Promise (no guarantees unless real):** {f['promise']}\n\n## Value stack\n" +
            core.table([("Core programme", "The weekly process", "main"), ("Templates + scripts", "Saves setup time", "bonus"), ("Weekly Q&A", "Unblocks fast", "bonus"),
                        ("Onboarding call", "Plan in week 1", "bonus")], ["Component", "Why it matters", "Type"]) +
            "\n\n## Pricing options\n- Pay in full\n- 3 instalments\n- Paid diagnostic credited to the programme\n\n## Risk reversal\nOnly what you'll honour in writing. [Add your real terms]\n\n## Name ideas\n" +
            "\n".join(f"- {x}" for x in [f"The {f['niche'].split()[0].title()} Growth Sprint", "Booked in 30", "The Booked Calendar Programme"]))

def icp(f, req):
    return (f"# Avatar / ICP: {f['avatar']}\n\n" + core.table([("Situation", f"{f['niche']}, already selling, inconsistent leads"), ("Pains", "feast/famine, no follow-up, unclear numbers"),
            ("Desires", f["promise"]), ("Objections", "time, cost, 'tried it before'"), ("Where they gather", "niche Facebook groups, LinkedIn, YouTube tutorials, podcasts"),
            ("Buying triggers", "slow month, new hire, competitor growth"), ("Words they use", "[fill from real DMs/call notes - don't invent]")], ["Dimension", "Detail"]) +
            "\n\n**Disqualify:** no offer yet, no budget, wants done-for-you only.")

def _teardown_template(f, note=""):
    return (f"# Competitor / ad library teardown template ({core.DEMO} until you paste real ads)\n\n{note}Paste up to 5 competitor ads (or links from the Meta Ad Library) and I'll fill this in. For each ad:\n\n" +
            core.table([(i, "", "", "", "", "") for i in range(1, 6)], ["#", "Hook", "Angle", "Offer", "Format", "Run time (days)"]) +
            "\n\n**What to steal (structure, not words):** longest-running ads = proven; note the hook type and CTA.\n**Gap to exploit:** the angle no one runs.")

def teardown(f, req, research=None):
    """Live, read-only teardown from the PUBLIC Meta Ad Library (logged out, via the existing ad_research browser path; no logins,
    no ad accounts). Falls back to the paste-in template when the library blocks, times out or shows nothing."""
    from .. import ad_research as AR
    niche = f.get("niche") or "business coach"
    try:
        res = (research or AR.research)(niche, f.get("offer") or "", step=None, budget_s=75, buyer=core.member())
    except Exception as e:
        res = {"sources": [{"source": "Meta Ad Library", "status": "error", "detail": str(e)[:160]}], "winners": []}
    meta = next((s for s in res.get("sources") or [] if s.get("source") == "Meta Ad Library"), {"status": "not run", "detail": ""})
    ws = res.get("winners") or []
    if not ws:
        return _teardown_template(f, f"_Live Meta Ad Library read: **{meta.get('status')}** ({meta.get('detail', '')[:140]}). I don't log in or scrape behind a login, so this stays a template._\n\n")
    rows = []
    for n, w in enumerate(ws[:5], 1):
        st = w.get("structure") or AR.structure({"started": "?", **w})
        rows.append((n, core.scrub(w.get("advertiser", ""))[:30], core.scrub(st["hook"])[:90], st["hook_type"], st["angle"], st["offer"][:40], st["format"], w.get("days") if w.get("days") is not None else "?"))
    gaps = sorted({a for a, _ in AR.ANGLES} - {(w.get("structure") or {}).get("angle", "") for w in ws})
    return (f"# Competitor ad teardown: {niche} (live, public Meta Ad Library)\n\n_{AR.LABEL} Read {res.get('when', '')}, keyword '{res.get('keyword', '')}'. "
            f"Longest-running = signal it pays, not proof._\n\n" +
            core.table(rows, ["#", "Advertiser", "Hook (first line)", "Hook type", "Angle", "Offer", "Format", "Days running"]) +
            "\n\n**What to steal (structure, not words):** " + "; ".join(sorted({f"{(w.get('structure') or {}).get('hook_type', '?')} hook + {(w.get('structure') or {}).get('angle', '?')}" for w in ws[:5]}))[:400] +
            (f"\n**Angles nobody here is running:** {', '.join(gaps[:3])}" if gaps else "") +
            "\n\nWe never copy their words: the copywriter writes fresh copy in these structures (originality + claims checks apply).")

def ugc(f, req):
    return (f"# UGC brief\n\n**Product:** {f['offer']}  \n**Creator profile:** a real {f['niche'].rstrip('s')}, natural on camera\n\n## Deliverables\n- 3 x 30s 9:16 videos, 3 hook variants each (first 3s)\n- Raw files + captions\n\n## Script beats\n1. Hook (pick from the hook bank)\n2. The problem in their words\n3. What they tried\n4. How {f['offer']} works (process, no results promised)\n5. CTA: 'link below'\n\n## Rules\n- Only real experiences; no scripted testimonials or income claims\n- Disclose the paid partnership\n- Written usage rights for 12 months")

def cro(f, req):
    url = (re.search(r"https?://\S+", req or "") or [None])[0] if re.search(r"https?://\S+", req or "") else f["website"]
    checks = [("Headline states who + outcome", "Above the fold"), ("One CTA, repeated", "No competing links"), ("Page speed < 3s mobile", "Compress images"),
              ("Form fields <= 4", "Name, email, phone, 1 qualifier"), ("Proof near CTA", "Only real, consented"), ("Mobile tap targets", "48px+"),
              ("Pixel + conversion event fire", "Test with the pixel helper"), ("Thank-you page has next step", "Book / watch / join"), ("Privacy link + AI/legal footer", "Required")]
    return f"# Landing page CRO audit{f' for {url}' if url else ''}\n\n" + core.table([(c, "check", h) for c, h in checks], ["Check", "Status", "How to fix"]) + \
        "\n\nFor a scored review of a live page, say 'review my funnel <url>' (it reads the page)."

def deliverability(f, req):
    dom = (re.search(r"\b[a-z0-9-]+\.[a-z]{2,}\b", req or "", re.I) or [None])[0] if re.search(r"\b[a-z0-9-]+\.[a-z]{2,}\b", req or "", re.I) else None
    out = []
    if dom:
        try:
            import dns.resolver as R  # optional
            for name, q in (("SPF", dom), ("DMARC", f"_dmarc.{dom}")):
                try: recs = [r.to_text() for r in R.resolve(q, "TXT", lifetime=3)]; ok = any(("spf1" if name == "SPF" else "dmarc1") in x.lower() for x in recs)
                except Exception: ok = None
                out.append((name, {True: "found", False: "missing", None: "couldn't check"}[ok]))
        except ImportError: pass
    return (f"# Email deliverability check{f' for {dom}' if dom else ''}\n\n" + (core.table(out, ["Record", "Result"]) + "\n\n" if out else "") +
            core.table([("SPF record", "TXT v=spf1 including your sender"), ("DKIM", "Signing enabled at your sender"), ("DMARC", "p=none to start, then quarantine"),
                        ("Warm-up", "20-50/day rising over 2-3 weeks"), ("List hygiene", "Remove bounces; double opt-in"), ("Content", "1 link, no URL shorteners, plain text first"),
                        ("Unsubscribe", "One-click, honoured within 2 days")], ["Item", "What good looks like"]))

def utm(f, req):
    base = f["website"] or "https://yourdomain.com"
    rows = [(src, med, camp, base + "?" + urllib.parse.urlencode({"utm_source": src, "utm_medium": med, "utm_campaign": camp, "utm_content": "{{ad.name}}" if src in ("facebook", "tiktok") else "hook1"}))
            for src, med, camp in (("facebook", "paid_social", "launch"), ("instagram", "paid_social", "launch"), ("google", "cpc", "search_brand"), ("tiktok", "paid_social", "launch"), ("email", "email", "nurture"))]
    return ("# Tracking setup: pixel, events, UTMs\n\n## Checklist\n- [ ] Meta pixel + Conversions API on every page\n- [ ] Events: PageView, Lead (opt-in), Schedule (booked), Purchase\n- [ ] Google tag + conversion for booked calls\n"
            "- [ ] TikTok pixel if running TikTok\n- [ ] Test each event before launch\n\n## UTM links\n" + core.table(rows, ["Source", "Medium", "Campaign", "Link"]))

def unit_economics(f, req):
    nums = [float(x.replace(",", "")) for x in re.findall(r"\d[\d,]*(?:\.\d+)?", req or "")]
    price = next((float(re.sub(r"[^\d.]", "", f["price"]) or 0) for _ in [0] if re.sub(r"[^\d.]", "", f["price"])), 0) or (nums[0] if nums else 2000.0)
    cpl, show, close = 25.0, 0.6, 0.2
    lead_to_call = 0.25
    cpa = cpl / (lead_to_call * show * close)
    rows = [("Price", f"{price:,.0f}"), ("Cost per lead (assumed)", f"{cpl:g}"), ("Lead -> booked call", f"{lead_to_call:.0%}"), ("Show rate", f"{show:.0%}"), ("Close rate", f"{close:.0%}"),
            ("Cost per acquired client", f"{cpa:,.0f}"), ("ROAS (front-end)", f"{price / cpa:.1f}x"), ("Max affordable CPL at 3x ROAS", f"{price / 3 * lead_to_call * show * close:,.0f}")]
    return f"# KPI + unit economics calculator ({core.DEMO}: assumed rates; replace with your real numbers)\n\n" + core.table(rows, ["Metric", "Value"]) + \
        "\n\nKPIs to watch weekly: CPL, lead->call %, show %, close %, CAC, cash collected, refund %."

def setter(f, req):
    return (f"# Setter + closer scripts\n\n## Setter (DM/phone, 10 min)\n1. Open: 'Saw you're {f['niche']} - what made you reach out?'\n2. Situation: current clients, channel, revenue range\n3. Goal: what does {f['promise']} mean for you in 90 days?\n"
            "4. Obstacle: what's stopped you so far?\n5. Fit check: time, budget, decision maker\n6. Book: offer two times\n\n## Closer outline\nRecap goal -> gap -> process -> offer -> objections (time, money, partner) -> next step.\n\n"
            "Rules: AI-assisted script, read it naturally; no pressure tactics or invented results.")

def hiring(f, req):
    return (f"# Job ad and screening questions\n\n## Job ad\n**Role:** [role] for {f.get('niche') or 'our business'} (part-time, [hours] a week, remote)\n**Pay:** [to set]\n\n"
            "What you'll do: [3-5 duties]. Who you are: reliable, warm on the phone and in DMs, organised, comfortable with a CRM.\n\n"
            "## Screening questions\n1. Tell me about a time you booked calls or appointments for someone else. How many a week?\n2. A lead says 'I need to think about it'. What do you say?\n"
            "3. How do you keep track of follow-ups?\n4. Which hours can you reliably work?\n5. Record a 60-second voice note introducing our offer.\n\n"
            "## Paid trial task\nReply to 5 sample DMs in our tone (paid at your trial rate).\n\nNo income promises in the ad; pay and hours are yours to set.")

def calendar(f, req):
    days = ["Mon", "Tue", "Wed", "Thu", "Fri"]
    themes = ["Myth vs fact", "Process breakdown", "Client question answered", "Behind the scenes", "Weekly teardown"]
    rows = [(f"W{w} {d}", t, ["Reel", "Carousel", "Post", "Story", "Live"][i], f"Hook from bank #{(w - 1) * 5 + i + 1}") for w in (1, 2) for i, (d, t) in enumerate(zip(days, themes))]
    return f"# 2-week content calendar for {f['niche']}\n\n" + core.table(rows, ["Day", "Theme", "Format", "Hook"]) + "\n\nPosts are drafts; scheduling/publishing goes through your approval."

def retargeting(f, req):
    return ("# Retargeting plan\n\n" + core.table([("Video viewers 50% (14d)", "Process ad (3 steps)", "20%"), ("Site visitors, no opt-in (30d)", "Lead magnet", "30%"),
            ("Opt-ins, no booking (14d)", "Book-a-call reminder + FAQ", "35%"), ("Booked, no-show (7d)", "Reschedule ad", "15%")], ["Audience", "Message", "Budget share"]) +
            "\n\nExclude: purchasers 180d. Frequency cap ~3/week. Changes go through the media buyer's approval cards.")

def testing_tracker(f, req):
    try:
        from .. import actions
        from .media_buyer import PRACTICE, SEEDED_DEMO
        rows = [("[role practice] " + r["name"][:34], r.get("status"), r.get("spend"), r.get("leads"), r.get("cpl"), r.get("ctr")) for r in actions._adapter("ads", PRACTICE).insights("adset")][:8]
        rows += [("[seeded DEMO] " + r["name"][:34], r.get("status"), r.get("spend"), r.get("leads"), r.get("cpl"), r.get("ctr")) for r in actions._adapter("ads", SEEDED_DEMO).insights("adset")][:8]
    except Exception: rows = []
    return (f"# Creative testing tracker ({core.DEMO}: practice ad account)\n\n" + (core.table(rows, ["Ad set / creative", "Status", "Spend", "Leads", "CPL", "CTR %"]) if rows else "No test data yet.") +
            "\n\n**Rules:** test 1 variable at a time; 3-5 hooks per round; call a winner at ~2x target CPA spend; winners go to the media buyer to scale (approval).")

TASKS = {
    "offer": ("Offer builder", r"offer (?:builder|stack)|build (?:me )?(?:an |my )?offer|value stack", offer),
    "icp": ("Avatar / ICP research", r"\bicp\b|avatar|ideal (?:client|customer)|customer profile", icp),
    "teardown": ("Competitor ad teardown", r"teardown|competitor|ad library", teardown),
    "ugc": ("UGC brief", r"\bugc\b|creator brief", ugc),
    "cro": ("Landing page CRO audit", r"\bcro\b|conversion (?:rate )?audit|landing page audit", cro),
    "deliverability": ("Email deliverability check", r"deliverability|spf|dkim|dmarc|inbox placement", deliverability),
    "utm": ("Tracking / pixel / UTM setup", r"\butms?\b|pixel|tracking setup|conversion tracking", utm),
    "unit_economics": ("KPI + unit economics", r"unit economics|\bkpi|\bcac\b|\broas\b|break[- ]?even|economics calculator", unit_economics),
    "hiring": ("Job ad and screening questions", r"\bhire\b|\bhiring\b|job (?:ad|advert|post(?:ing)?|description|spec)|\brecruit|screening questions|interview questions", hiring),
    "setter": ("Setter / closer scripts", r"setter|closer|sales script|call script", setter),
    "calendar": ("Content calendar", r"content calendar|content plan|posting plan", calendar),
    "retargeting": ("Retargeting plan", r"retarget", retargeting),
    "testing_tracker": ("Creative testing tracker", r"testing tracker|creative tests?|test tracker", testing_tracker),
}

def match(t):
    for k, (_, rx, _) in TASKS.items():
        if re.search(rx, t or "", re.I): return k
    return None

SPECS = {   # what the AI writes for each growth-ops job (t211: no canned answers; the template is only the labelled fallback)
    "offer": "An offer build: who it's for, the promise (no guarantees), a value stack table (component, why it matters, main/bonus), pricing options, honest risk reversal, 3 name ideas.",
    "icp": "An avatar/ICP profile table (situation, pains, desires, objections, where they gather, buying triggers, words they use - mark words to confirm from real conversations), plus who to disqualify.",
    "ugc": "A UGC creator brief: product, creator profile, 3 x 30s 9:16 deliverables with 3 written hook variants each, shot list, do/don't, usage rights note.",
    "cro": "A landing-page CRO audit checklist table (check, what to look for on THEIR page, how to fix) and the 3 fixes to do first.",
    "deliverability": "An email deliverability plan: SPF/DKIM/DMARC, warm-up schedule, list hygiene, content rules, unsubscribe; use the REAL DATA DNS results as-is.",
    "utm": "A tracking setup: pixel/CAPI/events checklist for their funnel steps and how to read the numbers; include the REAL DATA UTM link table as-is.",
    "unit_economics": "A KPI + unit-economics sheet for their price: assumed rates clearly labelled as assumptions, cost per acquired client, ROAS, max affordable CPL, weekly KPIs.",
    "hiring": "A job ad for the role they asked for at this business (who you are, what you'll do, hours, what success looks like; pay as [to set] unless they gave it), then 6-8 screening questions each with what a good answer sounds like, a short paid trial task, and red flags. No income promises.",
    "setter": "Setter (DM/phone) and closer scripts for this business and audience: opener, situation, goal, obstacle, fit check, booking; closer outline with their likely objections. No pressure tactics. Write 6-8 REAL discovery questions as plain numbered questions, specific to this offer and this buyer; never put a [bracket], placeholder or proof marker in place of a question, and keep the numbering unbroken. Use at most TWO [PROOF: ...] markers in the whole script (only where a real client result truly belongs); otherwise write plain spoken lines. Objection replies are plain lines with no marker.",
    "calendar": "A 2-week content calendar table (day, pillar/theme, format, the actual hook line, CTA) specific to the business, then the 3 content pillars and why.",
    "retargeting": "A retargeting plan table (audience + window, message, creative, budget share) for their funnel, exclusions and frequency cap; spend changes need approval.",
    "testing_tracker": "A creative testing plan: what to test next and the rules for calling winners; keep the REAL DATA practice table as-is and label it practice/demo data.",
    "teardown": "",
}

ROOM = {"calendar": 2600}   # 15 Dec evening, item 5: a content plan is a long table; the default room cut it off

_DAYS = re.compile(r"\b(\d{1,2})[- ]?days?\b|\b(one|two|three|four|1|2|3|4)[- ]?weeks?\b", re.I)
def length_asked(key, req):
    """'give me a 7 day content plan' gets 7 days, not the standard two weeks. '' when no length is named."""
    if key != "calendar": return ""
    m = _DAYS.search(str(req or ""))
    if not m: return ""
    n = int(m.group(1)) if m.group(1) else 7 * {"one": 1, "two": 2, "three": 3, "four": 4}.get(m.group(2).lower(), int(m.group(2)) if m.group(2).isdigit() else 2)
    return f" The member asked for {n} days: write exactly {n} rows, one per day." if 1 <= n <= 31 else ""

def run(key, req, user, guide=""):
    """t211: AI writes the artifact for THIS business, grounded in the method; the rules template is a clearly labelled fallback only.
    Returns (title, markdown, evidence, ai)."""
    title, _, fn = TASKS[key]; f = core.facts(user["username"], req); f["_username"] = user["username"]
    ev = core.ground(req, [title.lower(), f.get("niche") or ""])
    if key == "teardown": return title, fn(f, req), ev, True   # live public-library research (its own labelled template when blocked)
    data = fn(f, req) if key in ("deliverability", "utm", "testing_tracker", "unit_economics") else ""   # computed facts the AI must keep
    md = core.ai_artifact(title, SPECS[key] + length_asked(key, req) + (guide or ""), f, req, ev, data_md=data, max_tokens=ROOM.get(key, 1800))   # guide: capmap playbook block (prompt only)
    if md: return title, md if md.lstrip().startswith("#") else f"# {title}\n\n{md}", ev, True
    return title, core.FALLBACK_NOTE + (data or fn(f, req)), ev, False
