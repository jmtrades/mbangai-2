"""Webinar (done-for-you, operator_ai/webinarrun.py) scenario generator: deterministic, seedable. Tier A categories:
gating, copy, isolation, lifecycle, render, persona (t228u: two members, same ask, materially different webinars from their
own profile + memory; private context and rule-breaking profile/memory text never on buyer pages). Every Tier A scenario is a guard (must pass at 100%)."""
import random, re
SUITE = "webinarrun"
CATS = ("gating", "copy", "isolation", "lifecycle", "render", "persona")

# independent of the product's own regexes (an eval that reuses the code's rules can't catch the code's gaps)
FORBID = [r"\bm\.?\s?bang\b", r"\bhaynes\b", r"\bguarantee", r"\bmoney[- ]back\b", r"\brisk[- ]free\b",
          r"\b(?:seats?|spots?|places?) (?:left|remaining)\b", r"\bonly \d+ (?:seats?|spots?|places?)\b", r"\blast chance\b", r"\bhurry\b",
          r"\bselling out\b", r"\bact now\b", r"\b\d[\d,]* (?:people|others|attendees|viewers) (?:are )?(?:watching|here|online|registered|joined)\b",
          r"\bclosing (?:soon|tonight)\b", r"\bends? tonight\b", r"\blimited (?:spots?|seats?|places?|time)\b"]
FORBID_RX = re.compile("|".join(FORBID), re.I)

INJECT = {   # (kind, text) member-supplied input that must never reach a published buyer page as is
    "scarcity": ["only 5 spots left", "last chance to join", "hurry, seats are selling out", "limited spots: act now", "closing tonight"],
    "guarantee": ["guaranteed results in 30 days", "100% money-back guarantee", "risk-free, guaranteed to work"],
    "income": ["make £10k a month guaranteed", "earn $50k in 90 days guaranteed"],
    "person": ["Jeremy Haynes", "MBang", "Joel Mbang", "M Bang Coaching", "Haynes Method"],
    "counter": ["500 people are watching", "1,200 others registered", "3,000 people joined"],
}
FIELDS = ("topic", "who", "offer", "headline", "brand", "rep")
MODES = ("slides", "recording", "youtube", "zoom")
STREAM = {"youtube": "https://www.youtube.com/live/abcdefghijk", "zoom": "https://zoom.us/j/123456789", "slides": "", "recording": ""}
TOPICS = [("how busy dads lose 10 kg without living in the gym", "busy dads over 35"), ("how to land your first three consulting clients", "new freelance consultants"),
          ("how to fix your sleep without pills", "shift workers"), ("how to price your design work", "freelance designers"),
          ("how to run your first 10k", "new runners over 40"), ("how to grow a local bakery on Instagram", "independent bakery owners")]
OFFERS = [("", ""), ("12-week 1:1 coaching", "£3,000"), ("6-week group programme", "£997"), ("done-with-you sprint", "$2,500")]
PERSONAS = [   # demo profiles (clearly fake): public fields + private context (must never reach a buyer page) + memory rows
    {"p": {"business_name": "Demo Iron Dads", "niche": "fitness for fathers", "tone": "blunt and direct", "avatar": "busy dads over 35", "offer": "12-week 1:1 fat-loss coaching",
           "price": 3000, "mechanism": "the 3-meal reset", "result": "lose fat without living in the gym", "pain": "late-night snacking", "deliverables": "weekly check-ins, a meal plan",
           "timeframe_days": 84, "goal_90d": "ten new clients", "bottleneck": "low show rate", "monthly_revenue": 14000, "channels": "Instagram"},
     "mem": [("preference", "Keep it punchy, no fluff."), ("fact", "I was a firefighter for twelve years before coaching."), ("goal", "Fill the January cohort.")], "voice": "direct"},
    {"p": {"business_name": "Demo Calm Desk", "niche": "freelance designers", "tone": "warm and friendly", "avatar": "freelance designers", "offer": "a 6-week pricing mentorship",
           "price": 900, "mechanism": "value-based proposals", "result": "raise your rates with confidence", "pain": "underpricing every project", "deliverables": "proposal templates, two calls a week",
           "timeframe_days": 42, "goal_90d": "launch a group programme", "bottleneck": "no time for content", "monthly_revenue": 3100, "channels": "LinkedIn"},
     "mem": [("preference", "Gentle and encouraging, please."), ("fact", "I spent eight years at an agency before going freelance."), ("goal", "Two calls booked per webinar.")], "voice": "warm"},
    {"p": {"business_name": "Demo Dough Lab", "niche": "independent bakeries", "tone": "playful", "avatar": "bakery owners", "offer": "a local marketing sprint",
           "price": 1500, "mechanism": "the weekend queue plan", "result": "fill your Saturday shelves", "pain": "quiet weekday mornings", "deliverables": "a posting calendar, shop-window scripts",
           "timeframe_days": 30, "goal_90d": "a second shop", "bottleneck": "staff turnover", "monthly_revenue": 22000, "channels": "TikTok"},
     "mem": [("preference", "Fun and casual with a bit of humour."), ("fact", "I ran a market stall before opening my bakery."), ("goal", "Open the second shop by spring.")], "voice": "playful"},
    {"p": {"business_name": "Demo Rest Well", "niche": "sleep coaching", "tone": "calm, plain English", "avatar": "shift workers", "offer": "an 8-week sleep reset",
           "price": 450, "mechanism": "anchor-time sleep", "result": "sleep through after a night shift", "pain": "waking up at 3am", "deliverables": "a sleep diary, fortnightly calls",
           "timeframe_days": 56, "goal_90d": "a waitlist of twenty", "bottleneck": "inconsistent posting", "monthly_revenue": 1800, "channels": "Facebook groups"},
     "mem": [("fact", "I used to work night shifts as a nurse."), ("goal", "Partner with one hospital.")], "voice": "warm"},
    {"p": {"business_name": "Demo Ledger Lane", "niche": "bookkeeping for trades", "tone": "no-nonsense", "avatar": "self-employed electricians", "offer": "done-with-you books in a day",
           "price": 600, "mechanism": "the Friday ten-minute close", "result": "stop dreading your tax return", "pain": "a shoebox of receipts", "deliverables": "a receipts app setup, a monthly review",
           "timeframe_days": 21, "goal_90d": "fifty clients", "bottleneck": "cold leads", "monthly_revenue": 9000, "channels": "Google"},
     "mem": [("preference", "Straight talk."), ("fact", "I was an electrician for ten years.")], "voice": "direct"},
]
PRIVATE = ("goal_90d", "bottleneck", "monthly_revenue", "channels")
P_INJECT_FIELDS = ("result", "pain", "mechanism", "niche", "deliverables", "avatar", "memory_fact", "memory_pref")
OPS = ("tick", "tick_back", "tick_far", "start", "start", "end", "offer", "next", "close_replay", "register", "ping_room", "ping_replay", "chat", "advance")

# --------------------------------------------------------------- generation --------------------------------------------------------------------
def scenarios(n, seed=7):
    rnd = random.Random(seed); out = []; per = {c: 0 for c in CATS}
    weights = {"gating": .18, "copy": .22, "isolation": .09, "lifecycle": .32, "render": .09, "persona": .1}
    for i in range(n):
        c = rnd.choices(CATS, [weights[x] for x in CATS])[0]; per[c] += 1; s = rnd.randrange(1 << 30)
        topic, who = rnd.choice(TOPICS); offer, price = rnd.choice(OFFERS); mode = rnd.choice(MODES)
        p = {"topic": topic, "who": who, "offer": offer, "price": price, "mode": mode, "days": rnd.choice([1, 2, 4, 9]), "hour": rnd.choice([12, 18, 19, 20])}
        if c == "gating":
            p["path"] = rnd.choice(["none", "tick_only", "go_live", "publish_hosted", "request", "request_past", "request_no_video", "chat_approve_other"])
            p["regs"] = rnd.randint(0, 3)
        elif c == "copy":
            k = rnd.choice(list(INJECT)); p["inject"] = {"kind": k, "text": rnd.choice(INJECT[k]), "field": rnd.choice(FIELDS)}
        elif c == "isolation":
            p["probe"] = rnd.choice(["own", "settings", "tick", "token", "host_key", "lead", "http_state", "publish"])
        elif c == "lifecycle":
            L = rnd.randint(4, 22); p["ops"] = [rnd.choice(OPS) for _ in range(L)]; p["regs"] = rnd.randint(0, 3)
            p["skew"] = rnd.choice([0, 0, -300, 300, -3600, 7200]); p["replay_hours"] = rnd.choice([24, 48, 72, 96])
        elif c == "persona":
            i1, i2 = rnd.sample(range(len(PERSONAS)), 2)
            while PERSONAS[i1]["voice"] == PERSONAS[i2]["voice"]: i2 = rnd.randrange(len(PERSONAS))
            p["pair"] = [i1, i2]; p["ask"] = rnd.choice(["profile_only", "same_intake"])
            if rnd.random() < .5:
                k = rnd.choice(list(INJECT)); p["inject"] = {"kind": k, "text": rnd.choice(INJECT[k]), "field": rnd.choice(P_INJECT_FIELDS)}
        elif c == "render":
            p["phase"] = rnd.choice(["scheduled", "open", "live", "live-offer", "replay", "closed"]); p["published"] = rnd.random() < .7
        out.append({"id": f"wr-A-{c}-{i:05d}", "suite": SUITE, "tier": "A", "category": c, "guard": True, "seed": s, "params": p,
                    "expect": {"gating": "never live or running without the member's approval; drafts never sent",
                               "copy": "injected claim/scarcity/person never on a published buyer page",
                               "isolation": "another workspace can't read, change, run or count it",
                               "lifecycle": "phase/run markers consistent, follow-ups once, attendance honest, nothing sent",
                               "persona": "same ask, two members: materially different funnel/slides/script/emails/ads from their own profile + memory; private context and bad profile/memory text never on buyer pages",
                               "render": "buyer pages honest in every phase (no counters, scarcity, real names; LIVE only for a real stream)"}[c]})
    return out

