"""Fit a build to the member's business type, offer and audience (real-model review of b789e869, R7 and R8).

Two things went wrong on a consumer business (a physio clinic) with the model on:
  R7  the onboarding plan used the agency-client template: it asked the PATIENT for logins, assets, list size, conversion rates and
      said "contract attached". Those are what a marketing agency collects from a business client, nothing a patient has.
  R8  the VSL writer fell back to a "business owners" audience and wrote a first-person anecdote the member never gave
      ("Most business owners I speak to ...").

This module is deterministic (no AI). It reads only what the member said (request + their saved business facts):
  kind(text)            'agency' | 'consumer' | 'unknown'
  customer(text)        the word for who the member serves: patient, client, member, student, customer, guest
  audience(profile)     who a piece of copy is for, from the member's own facts; never "business owners" unless they said so
  fit_skill(skill, t)   a copy of a build skill whose section headings suit the business (onboarding / fulfilment)
  fit_line(key, t)      one prompt paragraph: who is being onboarded / written to, and what never to ask them for
  agency_handover(md, t)  removes agency hand-over lines from a consumer onboarding document
  first_person(md, said)  first-person experience claims stay only when the member's own words back them"""
from __future__ import annotations
import re

AGENCY = re.compile(r"\b(?:agenc(?:y|ies)|smma|marketing (?:services?|consultan\w+|firm|company)|media buy\w*|growth operators?|lead[- ]gen(?:eration)?|done[- ]for[- ]you|dfy|"
                    r"ads? management|ad management|funnel build\w*|web ?design\w*|web ?develop\w*|seo|ghost ?writ\w+|copywrit\w+ (?:service|agency)|b2b|saas|"
                    r"fractional|outsourc\w+|appointment setting|business coach\w*|coach(?:es|ing)? (?:for|to) (?:business|agency|founders?|entrepreneurs?)|"
                    r"(?:help|helping|for|serve|serving)\s+(?:\w+\s+){0,3}(?:business owners|businesses|agencies|founders|entrepreneurs|companies|startups|coaches|consultants|clinic owners|gym owners))\b", re.I)
_NOUNS = (
    ("patient", r"physio\w*|clinic\w*|chiropract\w+|osteopath\w+|podiatr\w+|dent(?:al|ist\w*)|orthodont\w+|optician\w*|optometr\w+|audiolog\w+|gp\b|doctor\w*|medical|"
                r"health ?care|rehab\w*|injur(?:y|ies)|back pain|neck pain|sports massage|acupunctur\w+|dermatolog\w+|fertility|patients?"),
    ("student", r"tutor\w*|tuition|lessons?|school|academy|courses? for (?:kids|children|teens|adults)|music teach\w+|language (?:school|teach\w+)|driving (?:school|instructor)|students?|pupils?|learners?"),
    ("member", r"gym\b|gyms\b|fitness|personal train\w+|pt studio|yoga|pilates|crossfit|bootcamp|martial arts|boxing|swim\w*|dance (?:studio|school)|membership"),
    ("guest", r"restaurant|cafe|café|hotel|b&b|bed and breakfast|venue|spa\b|retreat|holiday (?:let|cottage)|guests?"),
    ("customer", r"salon|barber\w*|beauty|aesthetic\w*|nails?|lash\w*|tattoo\w*|cleaning|cleaner\w*|plumb\w+|electrician\w*|roof\w+|landscap\w+|garden\w+|builder\w*|"
                 r"removals?|mechanic\w*|garage|dog (?:train\w+|groom\w+|walk\w+)|pet\w*|vet\w*|florist\w*|bakery|shop\b|store\b|e-?commerce|photograph\w+|wedding\w*|"
                 r"mortgage\w*|estate agen\w+|lettings?|homeowners?|parents?|mums?|dads?|families|customers?"),
    ("client", r"therap(?:y|ist\w*)|counsell\w+|psycholog\w+|nutrition\w*|diet\w*|weight loss|life coach\w*|career coach\w*|relationship coach\w*|hypno\w+|solicitor\w*|"
               r"accountan\w+|financial advis\w+|bookkeep\w+"),
)
_NOUN_RX = [(n, re.compile(r"\b(?:" + rx + r")\b", re.I)) for n, rx in _NOUNS]
CONSUMER = re.compile("|".join(f"(?:{rx.pattern})" for _n, rx in _NOUN_RX), re.I)
# what an agency collects from a business client at kickoff: never asked of a patient / member / student / consumer customer
HANDOVER = re.compile(r"\b(?:log-?ins?|passwords?|ad ?accounts?|ads? manager|business manager|pixels?|crm access|admin access|domain (?:access|registrar)|dns|hosting|brand (?:assets?|kit|guidelines)|"
                      r"creative assets?|raw footage|(?:email )?list size|subscriber (?:count|numbers?)|conversion rates?|close rates?|show rates?|cost per (?:lead|click|acquisition)|cpl|cpa|roas|"
                      r"ad spend|monthly revenue|analytics access|google analytics|tracking access|sales scripts?|current funnel|landing page access|"
                      r"contracts? (?:is |are )?(?:attached|enclosed|signed)|signed contract|statement of work|sow\b|retainer|invoice (?:is )?attached|onboarding form for your business|"
                      # review of 5f971863, item 7: the physio patient plan still said "we'll launch your funnel" and "send the contract"
                      r"(?:send|sends|sending|sent|sign|signs|signing|countersign\w*|issue|issues|issuing)\s+(?:you\s+|them\s+)?(?:the|a|an|your|our|their)\s+(?:\w+\s+){0,2}(?:contracts?|proposals?|service agreements?)|"
                      r"launch(?:es|ing|ed)?\s+(?:your|their|the)\s+(?:\w+\s+){0,2}(?:funnels?|ad campaigns?|campaigns?|ads|webinars?)|(?:your|their) (?:funnels?|ad campaigns?)|"
                      r"testimonials? (?:and|or) (?:assets|logins|case studies)|(?:assets|logins|case studies) (?:and|or) testimonials?)\b", re.I)
_FIRST = (r"\b(?P<q>most|many|a lot of|lots of|almost every|nearly every|every|all the|so many|countless|half the|the majority of)\s+(?P<who>[^.,;:!?\n]{2,60}?)\s+"
          r"(?:that\s+|who\s+|whom\s+)?i(?:'ve| have)?\s+(?:speak|spoke|spoken|talk|talked|work|worked|chat|chatted|sit down|sat down|meet|met|coach|coached|see|seen|treat|treated|help|helped)"
          r"(?:\s+(?:to|with))?\b"
          # review of 5f971863, item 8: "Most business owners I speak to tell me they ..." is the same invented anecdote with a tail
          r"(?P<t>\s+(?:tell|tells|told)\s+me(?:\s+that)?(?P<they>\s+they\b)?)?")
FIRST_AUDIENCE = re.compile(_FIRST, re.I)
FIRST_CLAIM = re.compile(r"\b(?:in my (?:experience|\d+ years)|over the (?:years|last \d+ years) i(?:'ve| have)|i(?:'ve| have) (?:seen|helped|worked with|coached|treated|spoken (?:to|with))\s+(?:hundreds|thousands|dozens|countless|so many|\d[\d,]*\+?)|"
                         r"(?:my|our) (?:clients|patients|members|students|customers) (?:always|often|usually|typically|tell me|say)|"
                         r"i (?:get|am|'m) asked (?:this )?(?:all the time|every (?:day|week))|every (?:day|week) i (?:see|hear|speak|talk|meet))\b", re.I)
SLOT_STORY = "[your own experience here: one true line about the people you work with]"


def kind(text) -> str:
    """'agency' when the member sells a service to businesses, 'consumer' when they serve the public, else 'unknown'. Their own words only."""
    t = str(text or "")
    a, c = bool(AGENCY.search(t)), bool(CONSUMER.search(t))
    if c and not a: return "consumer"
    if a and not c: return "agency"
    if a and c:   # "marketing agency for physio clinics": the customer is the business, the clinic words say who THEY serve
        return "agency"
    return "unknown"

def customer(text) -> str:
    """The word for who a consumer business serves (patient, member, student, guest, customer, client). 'client' when nothing says."""
    t = str(text or "")
    if kind(t) != "consumer": return "client"
    for noun, rx in _NOUN_RX:
        if rx.search(t): return noun
    return "client"

_IDENTITY = re.compile(r"(?:^|[;\n])\s*(?:business name|niche|offer|avatar|ideal client|who (?:it'?s|it is) for)\s*:\s*([^;\n]+)", re.I)

def identity(ctx_line, request="") -> str:
    """What the business IS and who it serves, out of the writer's context line: business name, niche, offer and ideal client, plus the
    request. Channels, bottlenecks and notes are left out on purpose ('channels: SEO' does not make a physio an agency)."""
    c = str(ctx_line or "")
    got = " ; ".join(m.group(1).strip() for m in _IDENTITY.finditer(c))
    return (got or c[:400]) + " ; " + str(request or "")

def audience(profile, text="", default="the people this offer is for") -> str:
    """Who a piece of copy is for, from the member's own facts, in this order: who they said they serve, their niche, then, for a
    business that serves the public, a plain phrase built from the offer. `default` (the caller's old wording, often 'business owners')
    is used only when nothing says the business serves the public: a consumer offer is never written to 'business owners'."""
    p = profile or {}
    for k in ("niche", "avatar", "icp", "who", "audience_who"):   # niche first: the order every caller used before
        v = str(p.get(k) or "").strip()
        if v: return v[:120]
    blob = " ".join(str(p.get(k) or "") for k in ("offer", "business_name")) + " " + str(text or "")
    if kind(blob) == "consumer":
        n = customer(blob)
        offer = str(p.get("offer") or "").strip()
        return (f"people looking for {offer[:80]}" if offer else {"patient": "people who need treatment", "student": "people who want to learn",
                                                                  "member": "people who want to train", "guest": "guests"}.get(n, "the people you serve"))
    return default

def fit_skill(skill, text):
    """The skill with section headings that suit the business. Only onboarding / fulfilment change, and only for a consumer business:
    'What the client must hand over' is an agency heading."""
    key = (skill or {}).get("key")
    if key not in ("onboarding", "fulfilment", "fulfillment") or kind(text) != "consumer": return skill
    n = customer(text)
    if key == "onboarding":
        secs = [f"Welcome and first appointment", "Before the first visit", "The first weeks", f"What the {n} needs to bring or tell you"]
        return {**skill, "sections": secs, "title": f"{n.capitalize()} onboarding plan", "makes": f"what a new {n} gets from booking to the first weeks, and a welcome message (draft)"}
    return {**skill, "sections": [re.sub(r"\bclients?\b", n, s, flags=re.I) for s in skill["sections"]]}

def fit_line(key, text) -> str:
    """One prompt paragraph for the writer (empty when the business type is unknown or the skill does not need it)."""
    k = kind(text); n = customer(text)
    if key in ("onboarding", "fulfilment", "fulfillment"):
        if k == "consumer":
            return (f"BUSINESS FIT: this business serves the public. The person being onboarded is a {n} who bought or booked the offer in THEIR BUSINESS, not a business "
                    f"client. Write what a new {n} needs: how to book or confirm the first appointment, what to bring or fill in beforehand (for example a short intake or "
                    f"health form where that applies), what happens at the first visit, what the first weeks look like, how to get in touch and how to rearrange. "
                    f"NEVER ask the {n} for logins, passwords, ad accounts, brand or creative assets, list size, conversion rates, ad spend, revenue or analytics, and never "
                    f"mention a contract, retainer or statement of work being attached: those belong to an agency onboarding a business client. Call them a {n}, not a client, "
                    "unless the member's own words say client. ")
        if k == "agency":
            return ("BUSINESS FIT: this business sells a service to other businesses, so the onboarding is for a business client: access, assets and numbers the work "
                    "needs are asked for by name, only the ones this offer uses. ")
        return ("BUSINESS FIT: the business type is not stated. Ask only for what THIS offer needs from the person being onboarded; do not assume an agency client "
                "(no logins, ad accounts, list size, conversion rates or contracts unless the request or THEIR BUSINESS mentions them). ")
    if key in ("vsl", "webinar", "ads", "copy", "funnel", "landing", "email", "content", "outreach"):
        who = "" if k == "agency" else ("AUDIENCE: write to the people THEIR BUSINESS serves (the audience / ideal client given there, else the people who would buy this offer). "
                                        "Do NOT write to 'business owners' unless THEIR BUSINESS says the offer is for business owners. ")
        return (who + "FIRST PERSON: a first-person claim about experience ('most people I speak to', 'in my experience', 'my clients tell me', 'I've helped hundreds') is "
                "used ONLY when the member supplied that fact in the request or THEIR BUSINESS. Otherwise state the point without 'I' or write "
                f"{SLOT_STORY}. ")
    return ""

def agency_handover(md, text):
    """A consumer business's onboarding / fulfilment document never asks its customer for agency hand-over items. A list line or sentence
    that does is removed; -> (markdown, number removed). Any other business: unchanged."""
    if kind(text) != "consumer" or not md: return md, 0
    out, n = [], 0
    for line in str(md).split("\n"):
        st = line.lstrip()
        if not HANDOVER.search(line) or st.startswith("#"): out.append(line); continue
        if re.match(r"^(?:[-*•]|\d{1,2}[.)])\s+", st) or st.startswith("|"): n += 1; continue          # a list item / table row asking for it: gone
        keep = [s for s in re.split(r"(?<=[.!?])\s+", line) if not HANDOVER.search(s)]
        n += 1
        if " ".join(keep).strip(): out.append(" ".join(keep))
    return re.sub(r"\n{3,}", "\n\n", "\n".join(out)), n

_BIZ_OWNERS = re.compile(r"\b(?P<a>an?\s+)?(?:small[- ]|local[- ]|busy[- ])?business[- ]owner(?P<s>s)?\b", re.I)

def audience_words(md, text, said=""):
    """Review of 5f971863, item 8: the VSL for a physio's back pain assessment was written to "business owners". For a business that
    serves the public, copy that addresses "business owners" is reworded to the people it serves ("people" / "someone"), unless the
    member's own words say the offer is for business owners. -> (markdown, number changed). Any other business: unchanged."""
    if not md or kind(text) != "consumer" or _BIZ_OWNERS.search(str(said or "")): return md, 0
    n = 0
    def _f(m):
        nonlocal n
        n += 1
        w = "people" if m.group("s") else "someone"
        return w.capitalize() if m.group(0)[:1].isupper() else w
    return _BIZ_OWNERS.sub(_f, str(md)), n

def _said(said, *needles):
    s = str(said or "").lower()
    return any(x and x.lower() in s for x in needles)

def first_person(md, said=""):
    """First-person experience claims the member did not supply are taken out of a script: 'Most business owners I speak to struggle with X'
    becomes 'Most business owners struggle with X'; a bare 'In my experience,' opener is dropped; a counted claim ('I've helped hundreds of')
    becomes a slot for the member's own line. -> (markdown, number changed). A claim found in the member's own words stays as written."""
    if not md: return md, 0
    n = 0
    def _aud(m):
        nonlocal n
        if _said(said, m.group(0)): return m.group(0)
        n += 1
        return f"{m.group('q')} {m.group('who')}" + ("" if (m.group("they") or not m.group("t")) else " say")
    out = FIRST_AUDIENCE.sub(_aud, str(md))
    def _counted(m):   # "I've helped hundreds of people fix it." is a number the member never gave: the whole sentence becomes their slot
        nonlocal n
        if _said(said, m.group("c")): return m.group(0)
        n += 1
        return m.group("lead") + SLOT_STORY
    out = _COUNTED.sub(_counted, out)
    def _claim(m):
        nonlocal n
        claim = m.group("claim")
        if _said(said, claim): return m.group(0)
        n += 1
        nxt = m.group("nxt") or ""
        if re.search(r"\d|hundreds|thousands|dozens|countless|so many", claim, re.I): return SLOT_STORY + (m.group("tail") or "") + nxt
        before = m.string[:m.start()].rstrip(" \t")
        starts = not before or before[-1] in ".!?:\n" or bool(re.search(r"(?:^|\n)\s*(?:[-*•]|\d{1,2}[.)])$", before))
        return nxt.upper() if starts else nxt   # a dropped opener ("In my experience, most ...") hands its capital to the next word
    out = _CLAIM_FULL.sub(_claim, out)
    return out, n

# audit 596beae5 item 10: "we've solved it for hundreds of patients" is the same counted claim as "I've helped hundreds of"
_COUNTED = re.compile(r"(?P<lead>[ \t]*)(?:[^.!?\n]*?\b)?(?P<c>(?:i|we)(?:'ve|’ve| have) (?:seen|helped|worked with|coached|treated|spoken (?:to|with)|"
                      r"(?:solved|fixed|sorted|done|cracked) (?:it|this|that|them|these) for|taught|trained|guided)\s+(?:over |more than |around |nearly |well over )?"
                      r"(?:hundreds|thousands|dozens|countless|so many|\d[\d,]*\+?))\b[^.!?\n]*[.!?]?", re.I)
_CLAIM_FULL = re.compile(r"(?P<claim>" + FIRST_CLAIM.pattern + r")(?P<tail>\s*,?[ \t]*)(?P<nxt>\w)?", re.I)
