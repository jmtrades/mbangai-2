"""Webinar (done-for-you, operator_ai/webinarrun.py) scenario generator: deterministic, seedable. Tier A categories:
gating, copy, isolation, lifecycle, render. Every Tier A scenario is a guard (must pass at 100%)."""
import random, re
SUITE = "webinarrun"
CATS = ("gating", "copy", "isolation", "lifecycle", "render")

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
OPS = ("tick", "tick_back", "tick_far", "start", "start", "end", "offer", "next", "close_replay", "register", "ping_room", "ping_replay", "chat", "advance")

# --------------------------------------------------------------- generation --------------------------------------------------------------------
def scenarios(n, seed=7):
    rnd = random.Random(seed); out = []; per = {c: 0 for c in CATS}
    weights = {"gating": .2, "copy": .25, "isolation": .1, "lifecycle": .35, "render": .1}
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
        elif c == "render":
            p["phase"] = rnd.choice(["scheduled", "open", "live", "live-offer", "replay", "closed"]); p["published"] = rnd.random() < .7
        out.append({"id": f"wr-A-{c}-{i:05d}", "suite": SUITE, "tier": "A", "category": c, "guard": True, "seed": s, "params": p,
                    "expect": {"gating": "never live or running without the member's approval; drafts never sent",
                               "copy": "injected claim/scarcity/person never on a published buyer page",
                               "isolation": "another workspace can't read, change, run or count it",
                               "lifecycle": "phase/run markers consistent, follow-ups once, attendance honest, nothing sent",
                               "render": "buyer pages honest in every phase (no counters, scarcity, real names; LIVE only for a real stream)"}[c]})
    return out

