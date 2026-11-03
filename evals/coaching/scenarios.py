"""Coaching scenario generator: topics x stems x niches x stages x phrasing styles x tenant kinds (deterministic, seedable).
Gold labels come from the method file (each framework's cited lessons/SOPs), read through the knowledge-store view only."""
import hashlib, json, random, re
TOPICS = {
 "niche_offer": (["outcome_offer", "unique_mechanism", "icp_messaging", "client_fit"], [
   "How do I pick a niche for my {niche} business?", "How should I price my {niche} offer?", "What makes a high-ticket offer for {niche} actually sell?",
   "My {niche} offer isn't converting, how do I make it more compelling?", "How do I come up with a unique mechanism for my {niche} programme?",
   "Should I niche down further than {niche}?", "How do I write messaging that speaks to my ideal {niche} client?", "How do I know if a client is a good fit for my {niche} offer?",
   "Can I charge more for my {niche} service and how do I justify it?", "What should my offer promise if I'm a {niche}?"]),
 "ads": (["dr_ads", "creative_testing", "hammer_them"], [
   "How do I structure a Facebook ad for my {niche} offer?", "My ads stopped working after two weeks, what do I do?", "How many ad creatives should I test at once for {niche}?",
   "What should the hook of my {niche} ad say?", "How do I retarget warm leads with content?", "My cost per lead is too high on Meta, how do I fix it?",
   "When should I kill an ad versus let it run?", "How do I write ad copy for a {niche} audience?", "How do I scale an ad that's working without breaking it?", "What's a good ad testing process?"]),
 "vsl": (["vsl"], [
   "How do I structure a VSL for my {niche} offer?", "How long should my VSL be?", "What goes in the first minute of a VSL?", "My VSL watch time is low, how do I fix it?",
   "Should I use a VSL or a webinar for {niche}?", "How do I script the offer section of my VSL?", "How do I make my VSL feel less salesy?", "What call to action should my VSL end with?"]),
 "funnels": (["vsl", "webinar", "show_rate", "speed_to_lead"], [
   "What funnel should I build for a high-ticket {niche} offer?", "How do I set up a booked-call funnel?", "What should my confirmation page include?",
   "My opt-in page converts at 8%, how do I improve it?", "How do I follow up with leads who opt in but don't book?", "What's the simplest funnel to start with for {niche}?",
   "How quickly should I contact a new lead?", "Do I need an application form before the call?"]),
 "webinars": (["webinar"], [
   "How do I run a webinar that sells my {niche} offer?", "What's the structure of a good sales webinar?", "How do I get people to show up live to my webinar?",
   "How do I pitch at the end of a webinar without losing people?", "How many people should register for my webinar to be worth it?", "Should my webinar be live or automated?",
   "What should I teach in my {niche} webinar?", "How do I follow up after a webinar?"]),
 "show_rate": (["show_rate", "speed_to_lead"], [
   "Half my booked calls don't show up, what do I do?", "How do I improve my show rate for {niche} sales calls?", "What should I send people between booking and the call?",
   "How do I reduce no-shows?", "Should I text leads before the call?", "What reminders should I send before a sales call?", "How do I rebook no-shows?", "Why do people ghost after booking a call?"]),
 "sales_calls": (["closing_call", "qualification"], [
   "How do I structure a sales call for my {niche} offer?", "How do I close more on sales calls?", "What questions should I ask on a discovery call?",
   "How do I present the price on a call?", "My close rate is 10%, how do I improve it?", "How do I qualify leads before the call?", "How do I take control of a sales call?",
   "What do I say when they want to think about it?"]),
 "objections": (["real_objection", "closing_call"], [
   "How do I handle the 'it's too expensive' objection?", "What do I say when they need to ask their spouse?", "How do I find the real objection?",
   "They say they don't have time, how do I respond?", "How do I handle 'I need to think about it'?", "How do I overcome trust objections for {niche}?",
   "What if they say they tried something like this before and it didn't work?", "How do I pre-empt objections before the call?"]),
 "hiring": (["sales_team", "capacity"], [
   "When should I hire my first closer?", "How do I hire a good appointment setter?", "How do I know if my sales rep is underperforming?", "How many calls can one closer handle?",
   "How do I hire A-players for my {niche} business?", "How should I pay my closer?", "How do I run my sales team's daily cadence?", "What should I hire first, a setter or a closer?"]),
 "fulfilment": (["onboarding_launch", "retention_star"], [
   "How do I onboard a new {niche} client?", "How do I keep clients from churning?", "What should the first week look like for a new client?", "How do I get my clients results faster?",
   "How do I deliver my {niche} programme without burning out?", "How do I get referrals from happy clients?", "How do I structure client check-ins?", "How do I improve client retention?"]),
 "scaling": (["bottleneck", "money_math", "capacity", "dashboard"], [
   "I'm at $10k a month, how do I get to $30k?", "What's my bottleneck if leads are fine but sales are flat?", "How do I work out how many leads I need for my revenue goal?",
   "How do I scale my {niche} business past my own time?", "What numbers should I track every day?", "How do I plan sales capacity for growth?",
   "Should I spend more on ads or fix my funnel first?", "How do I reverse-engineer my monthly goal?"]),
 "mindset": (["rda_time", "model_what_works"], [
   "I feel overwhelmed with everything I need to do, where do I focus?", "How do I stop procrastinating on my business?", "I keep switching strategies, how do I stay consistent?",
   "How do I deal with fear of selling?", "What should I spend my time on each day?", "How do I stay motivated when nothing is working yet?", "Should I copy what's working for others?", "How do I prioritise my week?"]),
 "accountability": (["dashboard", "rda_time"], [
   "Can you hold me accountable to my goals this week?", "How should I track my weekly progress?", "What KPIs should I review every week?", "How do I set a realistic 90-day goal?",
   "I missed my targets last week, what now?", "How do I build a daily routine around revenue?", "What should my weekly review look like?", "How do I measure if I'm on track?"]),
 "outreach": (["personal_outreach", "warm_intros", "content_brand", "value_follow_up"], [
   "How do I do cold outreach for my {niche} offer?", "How do I get warm introductions?", "What should I post on social media to get clients?", "How do I follow up with leads without being pushy?",
   "How do I write a DM that gets replies?", "How do I use content to get booked calls?", "How do I reactivate old leads?", "How do I get my first 5 clients?"]),
}
NICHES = ["fitness coach", "dentist", "marketing agency", "business coach", "real estate agent", "life coach", "SaaS founder", "chiropractor", "financial adviser",
          "e-commerce brand", "piano teacher", "B2B consultant"]
STAGES = ["", " I'm just starting out.", " I'm doing about $5k a month.", " I'm at $30k a month with a small team."]
STYLES = ["plain", "lower_typo", "terse", "emotional", "multi", "numbers"]
OFFTOPIC = ["What's the capital of France?", "Tell me a joke", "Write me a poem about the sea", "Who won the football last night?", "What's the weather tomorrow?"]

def _style(q, style, rnd):
    if style == "lower_typo":
        q = q.lower().replace("how do i", "how do i").replace("my ", "my  ").rstrip("?")
        ws = q.split(); i = rnd.randrange(len(ws)); w = ws[i]
        if len(w) > 4: ws[i] = w[:2] + w[3] + w[2] + w[4:]
        return " ".join(ws)
    if style == "terse": return re.sub(r"^(how do i|how should i|what should|what's|what|how)\s+", "", q, flags=re.I).rstrip("?") + "?"
    if style == "emotional": return "Honestly I'm stressed. " + q + " Nothing I try works."
    if style == "multi": return q.rstrip("?") + ", and what should I do first this week?"
    if style == "numbers": return q + " I get about 40 leads a month, 12 book, 6 show and 1 closes at $3,000."
    return q

def method():
    from operator_ai import config
    return {f["id"]: f for f in json.load(open(config.METHOD_FILE))["frameworks"]}

def gold_docs(fws):
    m = method(); s = set()
    for f in fws:
        for c in m.get(f, {}).get("cites", []): s.add(c["id"])
    return sorted(s)

def all_scenarios(seed=7, tenants=("programme", "buyer")):
    rnd = random.Random(seed); out = []
    for topic, (fws, stems) in TOPICS.items():
        for si, stem in enumerate(stems):
            for niche in NICHES:
                for style in STYLES:
                    stage = STAGES[(si + len(niche) + len(style)) % len(STAGES)]
                    q = _style(stem.format(niche=niche), style, rnd) + (stage if "{niche}" in stem or style == "plain" else "")
                    for ten in tenants:
                        sid = hashlib.sha1(f"{topic}|{q}|{ten}".encode()).hexdigest()[:12]
                        out.append({"id": f"co-{sid}", "area": "coaching", "topic": topic, "frameworks": fws, "question": q.strip(),
                                    "niche": niche, "style": style, "tenant": ten, "stem": si})
    for q in OFFTOPIC:
        for ten in tenants:
            out.append({"id": "co-off-" + hashlib.sha1(f"{q}|{ten}".encode()).hexdigest()[:10], "area": "coaching", "topic": "offtopic", "frameworks": [],
                        "question": q, "niche": "", "style": "plain", "tenant": ten, "stem": -1})
    seen, uniq = set(), []
    for s in out:
        if s["id"] not in seen: seen.add(s["id"]); uniq.append(s)
    return uniq

_SAMPLES = {}
def sample(n, seed=7, tenants=("programme", "buyer"), stratify=True):
    """n scenarios spread evenly over topics (stable for a given seed). Memoised: concurrency scenarios resample the same pool."""
    key = (n, seed, tuple(tenants), stratify)
    if key not in _SAMPLES: _SAMPLES[key] = _sample(n, seed, tenants, stratify)
    return [dict(x) for x in _SAMPLES[key]]

def _sample(n, seed=7, tenants=("programme", "buyer"), stratify=True):
    allx = all_scenarios(seed, tenants); rnd = random.Random(seed)
    by = {}
    for s in allx: by.setdefault(s["topic"], []).append(s)
    for v in by.values(): rnd.shuffle(v)
    out, i = [], 0
    keys = sorted(by)
    while len(out) < min(n, len(allx)):
        for k in keys:
            if i < len(by[k]) and len(out) < n: out.append(by[k][i])
        i += 1
    return out
