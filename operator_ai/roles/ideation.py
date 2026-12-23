"""IDEATION role: campaign / offer / angle / hook ideas from the course material + the member's own profile and memory, ranked with reasoning."""
from __future__ import annotations
import re
from . import core

# 15 Dec sweep (seen live): one idea came back four times and another row's text was only "Fitness coach:". A row is kept only when
# its idea and its reason are whole sentences, and the same idea is never listed twice.
_DANGLING = re.compile(r"(?:[:;,(/&\u2013\u2014-]|\b(?:and|or|the|a|an|to|for|of|with|in|on|at|by|from|your|my|their|that|which|vs))\s*$", re.I)

def whole(text, min_words=3):
    """The text when it reads as finished, else ''. Cut-off text ("Fitness coach:", "7-day reel series for the") is not finished."""
    t = re.sub(r"\s+", " ", str(text or "")).strip().strip("\"'\u201c\u201d\u2018\u2019 ").strip()
    if len(t.split()) < min_words or len(re.sub(r"[^A-Za-z]", "", t)) < 4 * min(min_words, 2) or _DANGLING.search(t): return ""
    return t

def same_key(text):
    """Two ideas are the same when their words match, whatever the case, punctuation or numbering."""
    return " ".join(re.findall(r"[a-z0-9]+", re.sub(r"^\s*(?:idea\s+)?\d{1,2}\s*[.):]\s+", "", str(text or "").lower())))

def unique(rows, at=1):
    """Rows in their order with repeats of the same idea (column `at`) left out."""
    seen, out = set(), []
    for r in rows:
        k = same_key(r[at])
        if not k or k in seen: continue
        seen.add(k); out.append(r)
    return out

def short(text, cap):
    """At most `cap` characters, ending on a whole word (never mid-word)."""
    t = str(text or "").strip()
    if len(t) <= cap: return t
    return t[:cap].rsplit(" ", 1)[0].rstrip(" ,;:-")

def ideas(request, user, n=None):
    n = n or core.count(request, "idea", 8, lo=3, hi=12)   # perfect-v1: '5 ideas' gives 5
    f = core.facts(user["username"], request); mem = core.memory_lines(user["username"])
    ev = core.ground(request, ["offer ideas angles campaign", "lead magnet", "hooks angles"])
    base = [
        ("Offer", f"Done-with-you 30-day sprint: {f['promise']}", 5, 4, 3, "Short commitment lowers risk; maps to a clear promise"),
        ("Lead magnet", f"'{f['niche'].title()} scorecard' quiz -> personalised plan", 4, 5, 4, "Quizzes segment leads and feed the setter's qualifying questions"),
        ("Campaign", "Webinar -> call funnel with 3 reminder emails", 5, 3, 3, "Teaches before selling; course playbook favours education-first"),
        ("Angle", f"Contrarian: 'more leads won't fix it, follow-up will'", 4, 5, 5, "Cheap to test as hooks; challenges a belief the avatar holds"),
        ("Hook set", "5 pain hooks from member's own words (DMs/calls)", 4, 5, 5, "Voice-of-customer copy usually beats invented phrasing"),
        ("Campaign", "Retarget video viewers with a 3-step process ad", 3, 5, 4, "Warm traffic, low CPM; needs pixel + video views"),
        ("Offer", f"Paid diagnostic call that credits towards {f['offer']}", 4, 3, 4, "Filters tyre-kickers; covers setter cost"),
        ("Content", "Weekly 'teardown' post of a public ad in the niche", 3, 4, 5, "Authority builder; feeds organic + retargeting pools"),
        ("Lead magnet", f"Free 5-day email challenge for {f['niche']}", 4, 4, 4, "Daily touchpoints build trust before the call ask"),
        ("Angle", f"Identity: 'for {f['niche']} who want a plan, not hype'", 3, 4, 5, "Easy hook test; filters for serious buyers"),
        ("Campaign", "Re-engage cold leads with a 3-message 'still interested?' sequence", 4, 4, 5, "Old leads are the cheapest pipeline you have"),
        ("Offer", f"Small starter version of {f['offer']} as an entry step", 4, 3, 3, "Lower first commitment; upgrade path to the full offer"),
    ]
    _ns, ctx = core.method_context(request + " campaign offer ideas", ev)   # members: private method notes; owner: cited excerpts
    ai = core.ai_json("You are a growth strategist for coaches and service businesses. Reply JSON {\"ideas\": [{\"type\": one of Offer|Lead magnet|Campaign|Angle|Hook set|Content, "
                      "\"idea\": str (specific to the audience, <=120 chars), \"impact\": 1-5, \"confidence\": 1-5, \"ease\": 1-5, \"why\": str (<=110 chars)}] x " + str(max(8, n)) + "}. "
                      "Ideas must be specific to the OFFER and AUDIENCE, mix types, and be testable in a week. No income/weight/result promises, no invented stats, no course-author names.",
                      f"BUSINESS: {f.get('business') or '-'}\nOFFER: {f['offer']}\nAUDIENCE: {f['niche']}\nREQUEST: {request[:400]}\nMEMBER MEMORY: {'; '.join(mem) or '-'}\n{ctx}", max_tokens=1200)
    got = []
    for x in (ai or {}).get("ideas") or []:
        try:
            idea = whole(short(core.scrub(str(x["idea"])), 140)); why = whole(short(core.scrub(str(x.get("why") or "")), 120), min_words=1)
            if not idea or not why or core.tainted(x["idea"]) or core.tainted(x.get("why")) or "[PROOF" in idea + why or "placeholder" in idea: continue
            got.append((str(x.get("type") or "Idea").strip()[:14] or "Idea", idea, *(max(1, min(5, int(x[k]))) for k in ("impact", "confidence", "ease")), why))
        except Exception: continue
    got = unique(got)
    ai_ok = len(got) >= min(5, n)
    if ai_ok: base = got   # t211: AI ideas for this business only; the staples below are the labelled fallback
    if mem:
        base.append(("From your memory", f"Build around what you told me: {mem[0][:90]}", 5, 4, 4, "Uses your saved goals/preferences"))
    scored = sorted(unique(base), key=lambda x: -(x[2] * 0.45 + x[3] * 0.35 + x[4] * 0.2))[:n]
    rows = [(i + 1, t, idea, imp, conf, ease, round(imp * 0.45 + conf * 0.35 + ease * 0.2, 2), why) for i, (t, idea, imp, conf, ease, why) in enumerate(scored)]
    md = ("" if ai_ok else core.FALLBACK_NOTE) + (f"# Ranked ideas for {f['offer']} ({f['niche']})\n\nScored ICE-style: impact 45%, confidence 35%, ease 20%.\n\n" +
          core.table(rows, ["#", "Type", "Idea", "Impact", "Confidence", "Ease", "Score", "Why"]) +
          "\n\n**Next step:** say 'copywriter: write ads for idea 1' or 'media buyer: plan a campaign for idea 1'.")
    return md, ev, rows
