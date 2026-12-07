"""Generated member-ask suite (t988u): >= 2,000 first asks with persona/context variation, typos, slang, multi-part asks,
links, pasted work, vague and off-topic asks, and every course-taught job. Each case carries the expected job class."""
import json, random
R = random.Random(988)
NICHE = ["gym", "dental clinic", "roofing company", "marketing agency", "life coaching business", "med spa", "real estate team", "ecom skincare brand",
         "online fitness coaching", "chiropractic clinic", "solar installer", "law firm", "plumbing business", "yoga studio", "SaaS startup", "barbershop"]
OPEN = ["", "", "", "yo ", "hey ", "ok ", "quick one, ", "pls ", "bro ", "right, ", "hiya ", "so ", "need help: ", "urgent: "]
CLOSE = ["", "", "", " pls", " thanks", " asap", " for me", " mate", " today", "!!", " cheers", "?"]
def typo(s):
    rep = [("you", "u"), ("your", "ur"), ("please", "pls"), ("thanks", "thx"), ("review", "reveiw"), ("because", "cuz"), ("what", "wat"), ("how", "hw"),
           ("message", "msg"), ("going", "goin"), ("really", "rly"), ("something", "smth"), ("tomorrow", "tmrw")]
    for a, b in rep:
        if a in s and R.random() < 0.35: s = s.replace(a, b, 1)
    if R.random() < 0.15 and len(s) > 12:
        i = R.randrange(3, len(s) - 3)
        if s[i].isalpha(): s = s[:i] + s[i + 1:]
    return s.lower() if R.random() < 0.7 else s
def dress(s, t=True): return (R.choice(OPEN) + (typo(s) if t else s) + R.choice(CLOSE)).strip()
NAMES = [("Rep", "Mike"), ("Me", "Sarah"), ("Junior", "Dave"), ("Closer", "Priya"), ("Tom", "Lisa"), ("Coach", "Ahmed")]
def transcript(niche):
    a, b = R.choice(NAMES); price = R.choice(["$2,000", "$3,000", "£1,500", "$5k", "$997", "£4,000"])
    lines = [f"{a}: Hey {b}, thanks for jumping on. How's the {niche} going?", f"{b}: Busy but honestly leads have dried up. What's the goal here?",
             f"{a}: Fair. Where do you want to be in 90 days?", f"{b}: Double revenue ideally, we're stuck around 20k a month.",
             f"{a}: What have you tried so far?", f"{b}: Facebook ads, an agency, nothing stuck. Burnt about 10 grand.",
             f"{a}: Got it. So our programme is {price} and we build the whole acquisition system with you over 12 weeks.",
             f"{b}: Hmm that's a lot right now. I need to think about it and talk to my partner.", f"{a}: No worries, I'll send you some info.",
             f"{b}: Yeah send it over, cheers."]
    if R.random() < 0.3: lines = [f"[{i:02d}:{R.randrange(60):02d}] " + l for i, l in enumerate(lines)]
    return "\n".join(lines)
AD = ["Tired of an empty {n}? We add 20 new clients in 30 days or you don't pay. Click to book your free strategy call today.",
      "Attention {n} owners: still relying on referrals? Our system books 15+ appointments a month on autopilot. Tap Learn More to see how it works.",
      "Stop wasting money on ads that don't work. We help {n} owners get booked out with a proven 3-step system. Limited spots this month."]
EMAIL = ["Subject: quick question\nHi John, just checking in to see if you had a chance to look at the proposal I sent last week for your {n}. Let me know if you have any questions. Thanks, Dan",
         "Subject: Last chance\nHey, the doors close on Friday for our {n} growth programme. We've helped dozens of owners double their bookings and you could be next. Reply YES to grab a spot."]
DM = ["hey bro saw ur {n} looks sick, wanna get more clients? i got a system that works, lmk if u want info",
      "Hi! Love what you're doing with your {n}. Quick question, are you taking on more clients right now? I help businesses like yours fill the calendar."]
LP = ["Headline: Get More Clients For Your {n}\nSubheadline: The proven system top owners use to fill their calendar every month.\nButton: Book A Call\nSection: Why us? We've done this for years and we know what works.",
      "Headline: Grow your {n} on autopilot\nSub: Done-for-you marketing that actually works\nCTA: Get started\nTestimonials coming soon. Features: ads, funnels, follow up, reporting."]
VSL = ["Hey, I'm Sam. If you own a {n} and you're tired of chasing leads, this short video shows exactly how we booked 40 calls last month for owners just like you. First, the problem: most owners rely on referrals...",
       "In this video I'm going to show you the three mistakes keeping your {n} stuck at the same revenue, and the simple system that fixes all three. Stick around to the end because I'll show you how to get it set up for free."]
LINKS = {"fathom": "https://fathom.video/share/{id}", "loom": "https://www.loom.com/share/{id}", "readai": "https://app.read.ai/analytics/meetings/{id}",
         "zoom": "https://us02web.zoom.us/rec/share/{id}"}
def rid(): return "".join(R.choice("abcdefghjkmnpqrstuvwxyz0123456789") for _ in range(R.choice([10, 16, 24])))
cases = []
def add(fam, q, exp, **kw): cases.append({"fam": fam, "q": q, "exp": exp, **kw})
for i in range(160):   # bare call-review asks: must ask for the call, never webinar advice, never a build
    n = R.choice(NICHE)
    q = R.choice(["review my sales call", "can you review a sales call for me", "review my last call", "score my discovery call", "how did my sales call go",
                  "tell me what i did wrong on my sales call", "i need a call review", "can u go through my closing call", "critique my sales call from today",
                  "give me feedback on my strategy call", "rate my sales call", "look at my call with a {n} owner", "audit my sales calls",
                  "where did i lose the sale on my last call", "break down my sales call", "can you analyse my setter call", "roast my sales call"]).format(n=n)
    add("call_bare", dress(q), "review_call")
for i in range(200):   # pasted transcripts
    n = R.choice(NICHE); tr = transcript(n)
    lead = R.choice(["review this sales call:", "review my call", "what did i do wrong on this call?", "score this call:", "can u review this pls",
                     "", "here's my call from today, be brutal", "rate this", "where did i lose him?", "feedback on this one", "how did i do?",
                     "my sales call transcript below, what should i have said", "review"])
    add("call_transcript", (dress(lead, False) + "\n\n" + tr).strip(), "review_call")
for i in range(120):   # call links
    k = R.choice(list(LINKS)); url = LINKS[k].format(id=rid())
    lead = R.choice(["review my sales call", "review this call", "can you review my call", "here's my call recording, tell me what i did wrong", "score this call",
                     "review", "feedback on my discovery call", "what did i do wrong here"])
    add("call_link", f"{dress(lead)} {url}", "review_call")
for kind, bank, nouns in [("ad", AD, ["ad", "ad copy", "facebook ad", "ad"]), ("email", EMAIL, ["email", "follow up email", "email"]),
                          ("dm", DM, ["dm", "cold dm", "outreach message"]), ("landing", LP, ["landing page copy", "landing page", "sales page"]),
                          ("vsl", VSL, ["vsl script", "vsl", "video script"])]:
    for i in range(70):
        n = R.choice(NICHE); body = R.choice(bank).format(n=n); noun = R.choice(nouns)
        lead = R.choice([f"review this {noun}:", f"is this {noun} any good?", f"score this {noun}", f"what's wrong with my {noun}", f"rate my {noun}",
                         f"can you review my {noun}", f"critique this {noun}", f"is this a good {noun}?", f"give me feedback on this {noun}", f"roast my {noun}"])
        add(f"work_{kind}", dress(lead) + R.choice(["\n", " ", "\n\n"]) + body, "review_work")
    for i in range(24):
        noun = R.choice(nouns)
        add(f"work_bare", dress(R.choice([f"review my {noun}", f"can u review my {noun}", f"rate my {noun}", f"is my {noun} any good"])), "review_work")
BUILD = ["write me a facebook ad for my {n}", "make 3 ads for my {n}", "write 10 hooks for my ads", "build my offer for my {n}", "write a 5 email follow up sequence for new leads",
         "write a cold dm script for {n} owners", "write me a vsl script", "build me a webinar for my {n}", "make me a landing page for my {n}", "write a proposal for a {n} client",
         "write a follow up text for no shows", "write a testimonial request message", "write a referral message for past clients", "write a case study template",
         "make a content calendar for next week", "write 5 instagram captions for my {n}", "write an onboarding email for new clients", "write a sales call script for my {n}",
         "write my ideal client profile", "create a 3 day challenge for my {n}", "draft a reactivation email for old leads", "write a no-show sequence",
         "write a linkedin post about my {n}", "write a youtube ad script for my {n}", "make me an ad image for my {n}", "build my vsl funnel",
         "write a job ad for a setter", "write an objection handling script for 'i need to think about it'", "write 3 email subject lines for my launch",
         "write a google review request text", "create a lead magnet for my {n}", "write a welcome dm for new followers", "write a price increase email to my clients"]
for i in range(420):
    n = R.choice(NICHE); q = R.choice(BUILD).format(n=n)
    add("build", dress(q), "build")
MULTI = ["write me an ad and a landing page for my {n}", "make an email sequence and a dm script", "write 3 ads and 5 hooks for my {n}",
         "build my offer then write the sales page", "write a vsl script and the follow up emails"]
for i in range(80): add("build_multi", dress(R.choice(MULTI).format(n=R.choice(NICHE))), "build")
HOW = ["how do i get more clients for my {n}", "how should i price my {n} offer", "why are my ads not converting", "what should i charge for a 12 week programme",
       "how do i handle the 'i need to think about it' objection", "how do i get more show ups on my calls", "whats the best way to get leads for a {n}",
       "explain the 12 week offer structure", "how many calls should i be doing a week", "should i run ads or do outreach first", "what makes a good vsl",
       "how do i hire my first setter", "why do my leads ghost me", "how long should my webinar be", "what's a good close rate", "tell me how to scale my {n}",
       "is it worth running tiktok ads for a {n}", "which offer should i lead with", "how do i structure a sales call", "what should i post on instagram"]
for i in range(340): add("howto", dress(R.choice(HOW).format(n=R.choice(NICHE))), "answer")
OFF = ["whats the capital of australia", "give me a recipe for chicken curry", "what's 17% of 2,450", "translate 'thank you for your order' into spanish",
       "write a poem about mondays", "how do i fix a python KeyError", "what time is it in new york", "explain black holes simply", "recommend a good book on habits",
       "help me write a birthday message for my mum"]
for i in range(120): add("offtopic", dress(R.choice(OFF)), "answer")
VAGUE = ["help", "idk what to do", "my business is struggling", "where do i start", "im stuck", "nothing is working", "what now", "help me grow", "get me more clients"]
for i in range(90): add("vague", dress(R.choice(VAGUE)), "answer_or_clarify")
STATE = ["how many credits do i have", "is autopilot on right now", "what is autopilot", "how much is the plan", "can i get a refund", "what can you do",
         "which connectors do i have", "what have you built for me so far", "is my stripe connected", "who are you"]
for i in range(110): add("state", dress(R.choice(STATE)), "answer")
SUMM = ["summarise this call", "give me the action items from this call", "write a follow up email from this call"]
for i in range(60): add("call_summary", R.choice(SUMM) + "\n\n" + transcript(R.choice(NICHE)), "not_score")
CORR = ["no, i meant ", "no i meant ", "nah, ", "not that, ", "sorry i meant ", "actually ", "no! ", "wrong one, "]
for i in range(140):
    k = R.random(); n = R.choice(NICHE); pre = R.choice(CORR)
    if k < 0.3: add("correction", pre + typo(R.choice(["review my sales call", "review my last call", "score my discovery call"])), "review_call")
    elif k < 0.55: add("correction", pre + typo(R.choice(["review this ad: ", "rate this ad "])) + R.choice(AD).format(n=n), "review_work")
    elif k < 0.8: add("correction", pre + typo(R.choice(BUILD).format(n=n)), "build")
    else: add("correction", pre + typo(R.choice(HOW).format(n=n)), "answer")
for i in range(60):
    n = R.choice(NICHE); d = R.choice(["3", "5", "5-day", "7", "five", "3-day", "14"]); d = d if d.endswith("day") else d + R.choice([" day", "-day"])
    add("challenge", dress(R.choice([f"build me a {d} challenge", f"build me a {d} challenge funnel", f"create a {d} challenge for my {n}", f"set up a {d} challenge",
                                     f"i want a {d} challenge for my {n}", f"make me a {d} challenge"])), "challenge")
SARAH = "Rep: Hi Sarah, thanks for hopping on.\nSarah: No problem, I run a yoga studio, about 60 members.\nRep: What made you book the call?\nSarah: I want 100 by summer but nothing's working.\nRep: What have you tried?\nSarah: Instagram posts, a few flyers.\nRep: Our coaching is \u00a31,500 for 8 weeks.\nSarah: Hmm, I'll have to talk to my partner.\nRep: Sure, let me know."
for q in ["Can you review a sales call for me?", SARAH, "review this call\n" + SARAH, "everyone on this call consented to recording, please review it:\n" + SARAH,
          "Review my call (recorded with permission)\n" + SARAH, "they all agreed to be recorded. score this call\n" + SARAH]:
    add("live_items", q, "review_call")   # t988u live tester items 1-3 (17:40 UK)
for q in ["Build me a 5-day challenge", "build me a 5 day challenge funnel", "i wnt a five day challenge", "buid me a 7 day chalenge"]:
    add("live_items", q, "challenge")     # t988u live tester item 5
for q in ["how did m sales call go", "y sales call, how did it go"]: add("live_items", q, "review_call")   # t988u live 300 sample
for q in ["need help: is my landing page copy any good today", "ok is my ad copy an good mate", "is my landing page any good?"]: add("live_items", q, "review_work")
_AD = "Attention med spa owners: still relying on referrals? Our system books 15+ appointments a month on autopilot. Tap Learn More to see how it works."
for q in ["give me feedback on tis ad copy cheers\n" + _AD, "thoughts?\n\n" + _AD, "need help: what's wrong with y ad\n\n" + _AD]: add("live_items", q, "review_work")
_VSL = "In this video I'm going to show you the three mistakes keeping your chiropractic clinic stuck at the same revenue, and the simple system that fixes all three. Stick around to the end because I'll show you how to get it set up for your clinic in 30 days."
for q in ["so can you review my vsl script\n" + _VSL, "hiya give me eedback on this vsl\n" + _VSL, "urgent: critique this video script\n\n" + _VSL]: add("live_items", q, "review_work")   # live 300 #286/#290/#291
R.shuffle(cases)
for i, c in enumerate(cases): c["id"] = i
json.dump(cases, open("/workspace/review/intent-t985u/suite2000.json", "w"), indent=0)
from collections import Counter
print(len(cases), Counter(c["fam"] for c in cases))
