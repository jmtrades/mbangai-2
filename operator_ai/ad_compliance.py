"""methodgap-v1: pre-launch ad compliance check, done for the member (no 'go use tool X').

Paste ad copy (primary text, headline, script, page copy) -> a 0-100 compliance score, every issue with the policy area it touches,
the exact words, why it gets ads rejected or accounts restricted, a fix, and a rewritten compliant version. Zero AI: deterministic
rules (repeatable, free, testable). An optional AI polish of the rewrite runs through the versioned prompt library and is screened
by the same rules again, so the AI can never re-introduce a flagged claim.

Method (internal provenance, never shown to members): a 9-step ad-compliance outline and a hook-compliance guardrail sheet in the
ads library (haynes:doc:3c7569cc052e, haynes:doc:df71d4976827, lesson 2184912845), plus the programme's own no-claims house rules
(guardrails.py). Where they differ the programme wins (e.g. no first-person result stories without verifiable proof).

Nothing here touches an ad account. It only reads the text it is given."""
import re

VERSION = "ad_compliance@1"

def _rx(p): return re.compile(p, re.I)

NUM_MONEY = r"(?:[$£€]\s?\d[\d,.]*(?:\s*(?:k|m|mil(?:lion)?|thousand|grand|figures?)\b)?|\b\d[\d,.]*\s*(?:k|m|grand|thousand|million)\b(?:\s*(?:dollars|pounds|euros|a month|per month|/mo|/month|a year|per year))?|\b(?:six|seven|eight|five|6|7|8|5)[- ]figures?\b|\b\d[\d,.]*\s*(?:dollars|pounds|euros|bucks)\b)"
WORD_NUM = r"(?:one|two|three|four|five|six|seven|eight|nine|ten|eleven|twelve|fourteen|fifteen|twenty|thirty|forty|fifty|sixty|ninety|a|\d{1,3})"
TIME = rf"(?:\b(?:in|within|under|after|by|over|inside)\s+(?:just\s+|only\s+|the\s+next\s+)?{WORD_NUM}\s*(?:hours?|days?|weeks?|months?|minutes?)\b|\bovernight\b|\bthis (?:week|month|weekend)\b|\bby (?:monday|friday|next week|the weekend|christmas)\b|\bper (?:day|week)\b|\ba (?:day|week)\b)"
MONEY_WORD = r"\b(?:make|making|made|earn|earning|earned|generate|generating|bring(?:ing)? in|pull(?:ing)? in|cash|profit|income|revenue|paid|get paid)\b"

# id, area (policy area, member wording), severity weight, pattern, why, fix
RULES = [
    ("money_time", "Unrealistic money + time promise", 40, None,
     "A specific money result tied to a timeframe reads as a get-rich-quick promise: it is one of the fastest routes to a disapproval and a restricted account.",
     "Drop the dollar figure and the deadline. Talk about the skill, the process or a non-money outcome (more clients, higher rates) instead."),
    ("income_claim", "Income or earnings claim", 30, _rx(rf"{MONEY_WORD}[^.!?\n]{{0,40}}{NUM_MONEY}|{NUM_MONEY}[^.!?\n]{{0,25}}(?:a|per|each|every)\s+(?:month|week|day|year)\b|\b(?:passive income|financial freedom|get rich|rich quick|quit your (?:9|nine)[- ]?(?:to|-)?[- ]?5|quit your job|replace your (?:income|salary)|money while you sleep|unlimited income|easy money|fast cash)\b"),
     "Earnings claims (a figure, 'passive income', 'quit your job') need proof the platform never accepts in an ad, so they are flagged as misleading.",
     "Describe what they will learn or do, or the number of clients/customers, not what they will earn. If you show a real result, say it is not typical and what is typical."),
    ("guarantee", "Guaranteed outcome", 30, _rx(r"\b(?:guarantee[ds]?|guaranteeing|100\s?%\s+(?:results?|success|guaranteed|proven)|proven to (?:work|make|get)|works for everyone|can'?t fail|cannot fail|never fails?|risk[- ]free results?|results? (?:are )?guaranteed|or your money back,? guaranteed)\b"),
     "Promising a definite result is treated as misleading because the platform can't verify it and the buyer can't rely on it.",
     "Make it conditional and honest: what the programme helps them do, and what they have to do themselves."),
    ("personal_attr", "Personal attributes (calling out who the viewer is)", 35,
     _rx(r"\b(?:are you|you(?:'re| are)|as an?|attention|calling all|hey)\s+(?:an?\s+)?(?:[\w-]+\s+){0,2}?(?:over\s+\d{2}|under\s+\d{2}|in your\s+\d0s|overweight|obese|fat|diabetic|depressed|anxious|bipolar|autistic|adhd|disabled|pregnant|infertile|gay|lesbian|trans(?:gender)?|christian|muslim|jewish|hindu|black|white|asian|latin[oax]|single|divorced|broke|bankrupt|in debt|unemployed|poor|a (?:man|woman|mum|mom|dad|senior)\s+(?:over|under|in)\b|struggling with (?:your )?(?:weight|debt|money|depression|anxiety|addiction|infertility|acne|hair loss))\b"
         r"|\byour\s+(?:debt|bankruptcy|weight problem|depression|anxiety|diabetes|addiction|criminal record|credit score|bad credit|divorce|disability|erectile|acne|hair loss|belly fat|illness)\b"
         r"|\bdo you (?:have|suffer from)\s+(?:diabetes|depression|anxiety|debt|bad credit|acne|hair loss|an addiction|adhd|cancer|arthritis)\b"),
     "Ads can't assert or imply the viewer's health, finances, age, religion, ethnicity, sexuality or similar traits ('Are you in debt?', 'your belly fat').",
     "Talk about the situation, not the person: 'If you're struggling with…' is often flagged too, so prefer 'Many people dealing with X…' or lead with the solution."),
    ("before_after", "Before/after or transformation promise", 25, _rx(r"\bbefore (?:and|&|/) after\b|\b(?:i|we|she|he|they) (?:went|go) from\b[^.!?\n]{1,40}\bto\b|\bi was\b[^.!?\n]{1,40}\bnow i(?:'m| am)\b|\b(?:lose|lost|drop|dropped|shed)\s+\d+\s*(?:lbs?|pounds|kg|kilos|stone|dress sizes?)\b|\btransform your (?:body|life|bank account) in\b"),
     "Implied guaranteed transformations (weight, money, appearance) are restricted and often need proof the platform won't accept.",
     "Use experience or study language: 'participants reported…', 'a habit many use to…', and keep any real story clearly not typical."),
    ("health_claim", "Medical or health claim", 30, _rx(r"\b(?:cure[sd]?|curing|heal(?:s|ed)? your|treat(?:s|ment for)?\s+(?:your\s+)?(?:anxiety|depression|diabetes|cancer|insomnia|adhd|arthritis)|reverse (?:your\s+)?(?:diabetes|aging|ageing|disease)|eliminate (?:your\s+)?(?:pain|anxiety|depression)|clinically proven|doctors? (?:hate|don'?t want you)|miracle|detox your)\b"),
     "Health outcomes are tightly restricted: cures, treatments and 'clinically proven' need evidence and are frequently rejected.",
     "Describe the experience or the routine, cite a real study only if you have it, and avoid promising a medical result."),
    ("trademark", "Platform or brand trademark", 15, _rx(r"\b(?:facebook|instagram|meta|whatsapp|tiktok|youtube|google|amazon|shopify|apple|chatgpt|openai|linkedin|snapchat)\b"),
     "Naming the platform or another company's brand in an ad can be rejected as implying endorsement, and some platforms ban their own name in ad copy.",
     "Refer to it indirectly ('a popular social platform', 'the big online marketplace') or drop it."),
    ("hype", "Hype and sensational wording", 10, _rx(r"\b(?:shocking|you won'?t believe|insane(?:ly)?|crazy results|secret (?:loophole|trick)|loophole|hack the algorithm|explode your|skyrocket|overnight success|instant(?:ly)? (?:rich|results|success)|life[- ]changing money|jaw[- ]dropping|mind[- ]blowing|once in a lifetime)\b"),
     "Hype-heavy copy looks low quality and misleading, gets flagged more, and puts off serious buyers.",
     "Say plainly what it is and who it's for. Realistic, specific copy converts better with buyers who can afford it."),
    ("fake_scarcity", "Scarcity or urgency you can't back up", 15, _rx(r"\b(?:only\s+\d+\s+(?:spots?|places|seats|left)|last chance|ends (?:tonight|today|at midnight)|price (?:goes|going) up (?:tonight|tomorrow)|act now|before it'?s too late|closing (?:forever|soon)|selling out fast|almost gone)\b"),
     "Urgency is fine only when it's true. Invented countdowns and 'only 3 spots' are misleading and are a house rule we never break.",
     "Keep a deadline only if it's real (a live date, a genuine cohort cap) and say exactly what it is."),
    ("engagement_bait", "Engagement bait", 8, _rx(r"\b(?:comment|type)\s+['\"]?(?:yes|me|1|info|below)['\"]?\b|\btag (?:a|your) (?:friend|mate)\b|\bshare (?:this|if you)\b|\blike (?:this|if you)\b"),
     "Asking people to like, tag or comment for reach is demoted and can be flagged as engagement bait.",
     "Use a real call to action that matches the offer ('Book a call', 'Watch the free training')."),
    ("special_category", "Special Ad Category (needs declaring)", 12, _rx(r"\b(?:loans?|mortgages?|credit cards?|credit repair|insurance|refinanc\w*|apartments? for rent|homes? for sale|real estate listing|hiring now|we'?re hiring|job openings?|vacanc(?:y|ies)|salary of|election|vote for|political)\b"),
     "Credit, employment, housing and social-issue ads must be declared as a Special Ad Category and lose some targeting. Not declaring it gets them rejected.",
     "Declare the Special Ad Category when you launch, and keep targeting broad (no age, gender or postcode narrowing)."),
    ("restricted", "Restricted product or business model", 25, _rx(r"\b(?:crypto(?:currency)? (?:signals?|trading)|forex signals?|binary options|trading signals|pump|mlm|multi[- ]level|network marketing opportunity|payday loans?|cbd|weight[- ]loss (?:pills?|supplements?)|diet pills?|fat burners?|steroids?|vape|gambling|casino|betting tips)\b"),
     "These categories are banned or need prior written permission, so the ad is rejected and repeated tries can restrict the account.",
     "Check the category is allowed in your country and whether you need written approval before spending anything."),
    ("caps_punct", "Shouting (all caps / punctuation)", 6, None,
     "Lots of capital letters, '!!!' or symbol spam looks like spam and is often down-ranked or rejected.",
     "Use normal sentence case and one exclamation mark at most."),
    ("no_disclaimer", "Big result shown with no 'not typical' note", 12, None,
     "When you show a big result, the platform and the law expect you to say it isn't typical and what is typical.",
     "Add a short line: 'Results vary and aren't typical. Most clients see [your honest average].'"),
]
BY_ID = {r[0]: r for r in RULES}

def _money_time(t):
    out = []
    for m in re.finditer(NUM_MONEY, t, re.I):
        s, e = max(0, m.start() - 70), min(len(t), m.end() + 70)
        win = t[s:e]
        tm = re.search(TIME, win, re.I)
        if tm: out.append((s + min(tm.start(), m.start() - s), s + max(tm.end(), m.end() - s)))
    return out

def _sentences(t): return [x for x in re.split(r"(?<=[.!?])\s+|\n+", t or "") if x.strip()]

def _hits(text):
    t = text or ""
    found = []
    for rid, area, w, rx, why, fix in RULES:
        spans = []
        if rid == "money_time": spans = _money_time(t)
        elif rid == "caps_punct":
            caps = [m.span() for m in re.finditer(r"\b[A-Z]{4,}\b", t) if m.group(0) not in ("FREE", "LIVE", "ASAP", "FAQS", "USA", "UK") or len(re.findall(r"\b[A-Z]{4,}\b", t)) > 2]
            if len(caps) >= 3: spans = caps[:3]
            for m in re.finditer(r"[!?]{3,}|[$€£]{2,}|(?:[\U0001F4B0\U0001F4B5\U0001F4B8\U0001F911\U0001F525]\s*){3,}", t): spans.append(m.span())
        elif rid == "no_disclaimer": continue
        else: spans = [m.span() for m in rx.finditer(t)]
        if spans:
            found.append({"rule": rid, "area": area, "weight": w, "why": why, "fix": fix, "quotes": list(dict.fromkeys(t[a:b].strip() for a, b in spans if b > a))[:4], "spans": spans[:4]})
    ids = {f["rule"] for f in found}
    if ids & {"income_claim", "money_time", "before_after"} and not re.search(r"\b(?:not typical|results (?:vary|may vary)|atypical|individual results|no guarantee|aren'?t typical|isn'?t typical)\b", t, re.I):
        r = BY_ID["no_disclaimer"]; found.append({"rule": "no_disclaimer", "area": r[1], "weight": r[2], "why": r[4], "fix": r[5], "quotes": [], "spans": []})
    if "money_time" in ids and "income_claim" in ids:   # one money claim counted once at the higher weight
        for f in found:
            if f["rule"] == "income_claim": f["weight"] = 12
    return found

# ---------- deterministic compliant rewrite ----------
SWAPS = [
    (r"\bpassive income\b", "passive returns"), (r"\bfinancial freedom\b", "more control over your time"), (r"\bget rich\b", "build something steady"),
    (r"\bquit your (?:9|nine)[- ]?(?:to|-)?[- ]?5\b|\bquit your job\b", "build a business on the side"), (r"\breplace your (?:income|salary)\b", "build another source of work"),
    (r"\bmoney while you sleep\b", "a business that runs on a system"), (r"\b(?:fast cash|easy money)\b", "a skill clients pay for"),
    (r"\b(?:results? (?:are )?guaranteed|guaranteed results?)\b", "a clear process"), (r"(?:^|(?<=[.!?] ))\s*guaranteed[.!]*\s*", ""), (r"\bguarantee(?:d|s)?\b", "designed"), (r"\bproven to\b", "built to"), (r"\bcan'?t fail\b|\bcannot fail\b|\bnever fails?\b", "has a clear process"),
    (r"\bworks for everyone\b", "is built for people who'll do the work"),
    (r"\b(?:shocking|insane(?:ly)?|jaw[- ]dropping|mind[- ]blowing|crazy)\s*", ""), (r"\byou won'?t believe\b", "here's"), (r"\bsecret (?:loophole|trick)\b|\bloophole\b", "approach"),
    (r"\bskyrocket\b|\bexplode\b", "grow"), (r"\bovernight success\b", "steady progress"), (r"\binstant(?:ly)? (?:rich|results|success)\b", "consistent results"),
    (r"\bclinically proven\b", "evidence-informed"), (r"\bcure[sd]?\b|\bcuring\b", "help with"), (r"\bmiracle\b", "simple"),
    (r"\bfacebook\b|\binstagram\b|\bmeta\b|\btiktok\b", "a popular social platform"), (r"\byoutube\b", "a popular video platform"), (r"\bgoogle\b", "a major search engine"),
    (r"\bamazon\b", "a large online marketplace"), (r"\bchatgpt\b|\bopenai\b", "an AI assistant"),
    (r"\bonly\s+\d+\s+(?:spots?|places|seats)\s+left\b", "places are limited for each intake"), (r"\b(?:act now|before it'?s too late|last chance)\b", "when you're ready"),
    (r"\bends (?:tonight|today|at midnight)\b", "closes on the date shown"), (r"\b(?:selling out fast|almost gone)\b", "open now"),
    (r"\b(?:comment|type)\s+['\"]?(?:yes|me|1|info|below)['\"]?\s*(?:below)?", "tap the button below"), (r"\btag (?:a|your) (?:friend|mate)\b[^.!?]*", ""),
    (r"\bare you (?:an?\s+)?(?:[\w-]+\s+){0,2}?(?:over|under)\s+\d{2}(?:\s+and)?\s*", "For anyone "),
    (r"\bare you (?:overweight|obese|fat|diabetic|depressed|anxious|broke|bankrupt|in debt|unemployed|poor|single|divorced)\b\??", "Many people find this hard."),
    (r"\byour (debt|weight problem|depression|anxiety|diabetes|addiction|credit score|bad credit|belly fat|acne|hair loss)\b", r"\1"),
    (r"\bdo you (?:have|suffer from)\s+", "for anyone dealing with "),
]

def _strip_money_time(t):
    t = re.sub(rf"\b(?:make|making|earn|earning|generate|generating|bring in|pull in)\s+(?:an?\s+(?:extra\s+)?|over\s+|up to\s+|at least\s+)?{NUM_MONEY}(?:\s*(?:a|per|each|every)\s+(?:month|week|day|year))?", "win more clients", t, flags=re.I)
    t = re.sub(rf"{NUM_MONEY}(?:\s*(?:a|per|each|every)\s+(?:month|week|day|year))?", "real results", t, flags=re.I)
    t = re.sub(rf"\s*{TIME}", "", t, flags=re.I)
    return t

def rewrite(text, ids=None):
    t = text or ""
    ids = set(ids) if ids is not None else {f["rule"] for f in _hits(t)}
    t = re.sub(r"\b(?:i|we|she|he|they) (?:went|go) from\b[^.!?\n]{1,40}\bto\b[^.!?\n]*", "Here's the process we follow", t, flags=re.I)
    t = re.sub(r"\b(?:see\s+)?(?:my|our|the|these|her|his|their)?\s*before\s*(?:and|&|/)\s*after\b(?:\s+(?:photos?|pics?|pictures?|shots?|results?))?\s*[:\-]?\s*", "See how the process works. ", t, flags=re.I)
    t = re.sub(r"\b\d+\s*(?:lbs?|pounds|kg|kilos|stone|dress sizes?)\s+(?:gone|lost|down|off)\b[!.]*\s*", "", t, flags=re.I)
    t = re.sub(r"\b(?:(?:i|we|she|he|they)\s+)?(?:lose|lost|drop|dropped|shed)\s+\d+\s*(?:lbs?|pounds|kg|kilos|stone|dress sizes?)\b", "build a routine that sticks", t, flags=re.I)
    if ids & {"money_time", "income_claim"}: t = _strip_money_time(t)
    for p, r in SWAPS: t = re.sub(p, r, t, flags=re.I)
    t = re.sub(r"\b[A-Z]{4,}\b", lambda m: m.group(0) if m.group(0) in ("FREE", "LIVE", "UK", "USA") else m.group(0).capitalize(), t)
    t = re.sub(r"!{2,}", "!", t); t = re.sub(r"\?{2,}", "?", t); t = re.sub(r"[$€£]{2,}", "", t)
    t = re.sub(r"(?:[\U0001F4B0\U0001F4B5\U0001F4B8\U0001F911\U0001F525]\s*){2,}", "", t)
    t = re.sub(r"\breal results real results\b", "real results", t, flags=re.I)
    t = re.sub(r"[ \t]{2,}", " ", t); t = re.sub(r"\s+([.,!?])", r"\1", t); t = re.sub(r"(^|[.!?]\s+)([a-z])", lambda m: m.group(1) + m.group(2).upper(), t)
    return t.strip()

def score_of(found):
    return max(0, 100 - sum(f["weight"] for f in found))

def verdict(score, found):
    if any(f["rule"] in ("restricted",) for f in found) or score < 50: return "high_risk", "Likely to be rejected, and repeated tries can restrict the account."
    if score < 80: return "medium_risk", "At risk of rejection. Fix the flagged lines before launching."
    if found: return "low_risk", "Low risk. A couple of small fixes will make it cleaner."
    return "clear", "No compliance issues found by the checklist."

CHECKLIST = [
    ("no_money_time", "No money + timeframe promises", ("money_time",)),
    ("no_income", "No earnings or income claims", ("income_claim",)),
    ("no_guarantee", "No guaranteed outcomes", ("guarantee",)),
    ("no_attr", "Doesn't call out the viewer's personal traits", ("personal_attr",)),
    ("no_transform", "No before/after or transformation promises", ("before_after", "health_claim")),
    ("no_tm", "No platform or brand trademarks", ("trademark",)),
    ("plain", "Plain, hype-free wording", ("hype", "caps_punct", "engagement_bait")),
    ("honest_urgency", "Only real urgency", ("fake_scarcity",)),
    ("disclaimer", "Big results carry a 'not typical' note", ("no_disclaimer",)),
    ("category", "Special or restricted category handled", ("special_category", "restricted")),
]

def check(text, kind="ad"):
    """-> {score, verdict, summary, issues[], checklist[], rewrite, rewrite_check{score, issues}, version}. Pure, deterministic."""
    t = (text or "").strip()
    if not t: raise ValueError("Paste the ad copy (or script/page text) you want checked.")
    if len(t) > 20000: t = t[:20000]
    found = _hits(t)
    sc = score_of(found); v, say = verdict(sc, found)
    rw = rewrite(t, {f["rule"] for f in found}) if found else t
    found2 = [f for f in _hits(rw) if f["rule"] not in ("special_category",)]   # a declared category isn't fixed by rewording
    ids = {f["rule"] for f in found}
    cl = [{"id": cid, "label": lab, "passed": not (ids & set(rs))} for cid, lab, rs in CHECKLIST]
    issues = [{k: f[k] for k in ("rule", "area", "why", "fix", "quotes")} | {"severity": "high" if f["weight"] >= 25 else "medium" if f["weight"] >= 12 else "low"}
              for f in sorted(found, key=lambda f: -f["weight"])]
    pre = ("Before launch, also check the landing page uses the same honest wording, and keep records of any proof you reference. ")
    return {"version": VERSION, "kind": kind, "score": sc, "verdict": v, "summary": say, "passed": sum(c["passed"] for c in cl), "of": len(cl),
            "issues": issues, "checklist": cl, "rewrite": rw, "rewrite_check": {"score": score_of(found2), "issues": [f["rule"] for f in found2]},
            "tips": pre + ("Declare the Special Ad Category at launch." if "special_category" in ids else ""), "label": "Compliance check (rules-based, no AI)"}

def markdown(r):
    L = [f"## Ad compliance check: {r['score']}/100 ({r['verdict'].replace('_', ' ')})", "", r["summary"], "",
         f"Checklist: {r['passed']} of {r['of']} passed.", ""]
    for c in r["checklist"]: L.append(f"- {'✅' if c['passed'] else '❌'} {c['label']}")
    if r["issues"]:
        L += ["", "### What to fix"]
        for i in r["issues"]:
            q = "; ".join(f"\"{x[:80]}\"" for x in i["quotes"][:3])
            L.append(f"- **{i['area']}** ({i['severity']}){': ' + q if q else ''}. {i['why']} Fix: {i['fix']}")
        L += ["", "### Compliant version", "", r["rewrite"], "", f"Re-checked: {r['rewrite_check']['score']}/100."]
    if r.get("tips"): L += ["", r["tips"].strip()]
    return "\n".join(L)
