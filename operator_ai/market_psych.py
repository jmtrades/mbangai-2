"""methodgap-v1: market psychology toolkit, done for the member.

stages(answers)  -> market awareness stage (1-5) + sophistication stage (1-5) from plain yes/no style answers, with the messaging
                    strategy for that combination and example opening lines built from the member's own offer.
desire(offer)    -> which mass desire the offer serves (health, wealth, relationships, time/freedom, status/identity) and what that
                    means for the message.
majority_hook()  -> picks the pain the most buyers share (programme rule: write the hook for the majority, not the edge case).
biases()         -> the ethical persuasion checklist: each bias, the honest way to use it, and the line not to cross.
persona(brief)   -> two-step buyer persona (psyche analysis -> persona). Deterministic skeleton from the member's answers; AI fills
                    gaps through prompt_library 'persona.psyche'/'persona.build' when available, marked as assumptions.
Internal provenance: ads-library lessons on audience psyche + persona workflow, marketing psychology and awareness/sophistication
teaching; the programme's creative.12 (majority hook) wins on conflicts. Member text never names a person."""
import re

VERSION = "market_psych@1"
AWARE = {
    1: ("Unaware", "They don't know they have the problem yet.", "Lead with a story or a familiar situation they recognise; name the problem before mentioning any solution or product."),
    2: ("Problem aware", "They feel the problem but don't know solutions exist.", "Lead with the pain in their own words, then show that a solution exists and why it works."),
    3: ("Solution aware", "They know solutions exist but not yours.", "Lead with the result they want and show why your way (the mechanism) gets it more reliably than the alternatives."),
    4: ("Product aware", "They know your offer but aren't sure yet.", "Lead with proof, specifics and risk reversal; answer the objections that stop them."),
    5: ("Most aware", "They know and want it; they need a reason to act now.", "Lead with the offer itself: what they get, the price, any honest deadline, and how to start."),
}
SOPH = {
    1: ("First to market", "Nobody else makes this claim.", "State the claim simply and directly."),
    2: ("Some competition", "Others make the same claim.", "Make the claim bigger or more specific than theirs (honestly, with proof)."),
    3: ("Crowded", "They've heard the claims and are tired of them.", "Introduce a new mechanism: explain *how* yours works and why it's different."),
    4: ("Copied mechanisms", "Competitors copy mechanisms too.", "Expand the mechanism: make it easier, faster to start, or remove a pain point the others keep."),
    5: ("Sceptical market", "They no longer believe any claim.", "Lead with identification: show you understand who they are and their situation; let the story and proof do the selling."),
}

def _yes(v):
    if isinstance(v, bool): return v
    return bool(re.match(r"^\s*(?:y|yes|true|1|mostly|definitely|they do)\b", str(v or ""), re.I))

def awareness(a):
    """a: knows_problem, knows_solutions, knows_you, wants_it"""
    if not _yes(a.get("knows_problem")): return 1
    if not _yes(a.get("knows_solutions")): return 2
    if not _yes(a.get("knows_you")): return 3
    if not _yes(a.get("wants_it")): return 4
    return 5

def sophistication(a):
    """a: competitors (count), heard_claims, tired_of_claims, mechanisms_copied"""
    try: n = int(re.sub(r"[^\d]", "", str(a.get("competitors") or "0")) or 0)
    except ValueError: n = 0
    if _yes(a.get("distrust_all")): return 5
    if _yes(a.get("mechanisms_copied")): return 4
    if _yes(a.get("tired_of_claims")) or n >= 10: return 3
    if _yes(a.get("heard_claims")) or n >= 2: return 2
    return 1

def stages(a):
    aw, so = awareness(a), sophistication(a)
    offer = (a.get("offer") or "your offer").strip(); aud = (a.get("audience") or "your buyers").strip()
    pain = (a.get("pain") or "the problem").strip(); outcome = (a.get("outcome") or "the result they want").strip(); mech = (a.get("mechanism") or "your method").strip()
    openers = {1: f"Most {aud} don't realise why {pain} keeps happening. Here's what's going on.",
               2: f"If {pain} sounds familiar, there's a way to fix it that most {aud} never hear about.",
               3: f"Here's why {mech} gets {aud} to {outcome} more reliably than the usual options.",
               4: f"Still deciding on {offer}? Here's exactly what's included and what other {aud} found.",
               5: f"{offer}: here's what you get and how to start today."}
    soph_line = {1: f"{offer} helps {aud} get {outcome}.", 2: f"The more specific way {aud} get {outcome}, with proof you can check.",
                 3: f"It's not more effort. It's {mech}. Here's how it works.", 4: f"{mech}, without the part {aud} hate about the alternatives.",
                 5: f"If you're one of the {aud} who's tried everything, this is for you."}
    return {"version": VERSION, "awareness": {"stage": aw, "name": AWARE[aw][0], "means": AWARE[aw][1], "strategy": AWARE[aw][2]},
            "sophistication": {"stage": so, "name": SOPH[so][0], "means": SOPH[so][1], "strategy": SOPH[so][2]},
            "openers": [openers[aw], soph_line[so]],
            "rule": "Match the message to the stage: the less aware the market, the later the product appears; the more sophisticated, the more the mechanism and identification matter."}

DESIRES = [("health", r"weight|fat|fit|gym|diet|health|pain|sleep|energy|skin|nutrition|wellness|therapy|dental|clinic"),
           ("wealth", r"money|income|revenue|sales|clients|customers|profit|business|agency|leads|invest|trading|real estate|career|job"),
           ("relationships", r"dating|marriage|relationship|partner|parent|family|friends|confidence|social"),
           ("time and freedom", r"time|automate|freedom|hours|stress|overwhelm|productivity|delegate|systems"),
           ("status and identity", r"status|brand|authority|recognition|luxury|influence|leader|respect")]
def desire(offer):
    t = (offer or "").lower(); hits = [(d, len(re.findall(p, t))) for d, p in DESIRES]; hits.sort(key=lambda x: -x[1])
    top = [d for d, n in hits if n] or ["wealth"]
    note = {"health": "Speak to how they want to feel and look, never shame a body or call out a condition.",
            "wealth": "Speak to the business outcome (clients, sales, time back), never an income figure or a get-rich promise.",
            "relationships": "Speak to connection and confidence, never insecurity or loneliness as a call-out.",
            "time and freedom": "Speak to the hours and stress removed, with a concrete picture of the week after.",
            "status and identity": "Speak to who they become and how they're seen, backed by real proof."}
    return {"primary": top[0], "secondary": top[1:3], "message_note": note[top[0]], "categories": [d for d, _ in DESIRES]}

def majority_hook(pains):
    """pains: list of str or (pain, count/share). -> the shared pain + hook guidance."""
    items = []
    for p in pains or []:
        if isinstance(p, (list, tuple)): items.append((str(p[0]), float(p[1] or 0)))
        else: items.append((str(p), 1.0))
    if not items: raise ValueError("List the pains your buyers mention (ideally with how many said each).")
    agg = {}
    for p, n in items: k = re.sub(r"\s+", " ", p.strip().lower()); agg[k] = agg.get(k, 0) + n
    ranked = sorted(agg.items(), key=lambda x: -x[1]); tot = sum(agg.values())
    top, n = ranked[0]
    return {"majority_pain": top, "share": round(n / tot, 2), "ranked": [{"pain": p, "share": round(c / tot, 2)} for p, c in ranked],
            "guidance": "Lead the main ad with the pain most buyers share; test the smaller pains as separate angles, not in the main hook.",
            "hook": f"If {top} keeps holding you back, you're not the only one. Watch this."}

BIASES = [("Social proof", "Show real numbers of people served or real, permissioned reviews.", "No invented testimonials, inflated counts or fake reviews."),
          ("Scarcity", "Mention genuine limits (cohort size, your capacity).", "No fake countdowns or 'only 2 left' that resets."),
          ("Urgency", "Use real deadlines (a price change, a start date).", "No deadlines that quietly extend."),
          ("Authority", "Show real credentials, experience and results you can document.", "No borrowed logos, 'as seen on' you can't back up, or implied endorsements."),
          ("Reciprocity", "Give something genuinely useful first (a guide, a free audit).", "No 'free' that hides a charge."),
          ("Anchoring", "Compare the price to the real cost of the problem or a real alternative.", "No made-up 'was' prices."),
          ("Loss aversion", "Show what staying stuck costs them, honestly.", "No fear-mongering or shaming."),
          ("Commitment and consistency", "Ask small yeses first (watch, apply, book).", "No trick questions or pressure to commit on the spot."),
          ("Specificity", "Use precise, true details (steps, timelines of the process).", "No precise-sounding fake numbers."),
          ("Contrast", "Show before vs after of the process or the week, not a body or a bank balance.", "No before/after results imagery in ads."),
          ("Liking and similarity", "Show you understand their world; use their words.", "No pretending to be someone you're not."),
          ("Framing", "Frame the offer around the outcome they want.", "No framing that hides key terms.")]
def biases(): return [{"bias": b, "use": u, "never": n} for b, u, n in BIASES]

def persona(b):
    """b: offer, audience, pains, desires, objections, failed_solutions, words, where (attention). Deterministic skeleton."""
    L = lambda k: [x.strip() for x in (b.get(k) if isinstance(b.get(k), list) else re.split(r"[;\n]|,(?=\s)", str(b.get(k) or ""))) if x and x.strip()]
    if not (b.get("audience") or b.get("offer")): raise ValueError("Tell me who the buyer is and what you sell.")
    psyche = {"pains": L("pains"), "fears": L("fears"), "desires": L("desires"), "beliefs": L("beliefs"), "failed_solutions": L("failed_solutions"),
              "objections": L("objections"), "their_words": L("words")}
    missing = [k for k, v in psyche.items() if not v]
    st = stages(b)
    pers = {"who": b.get("audience"), "situation": b.get("situation") or "[describe their day-to-day situation]",
            "goals": psyche["desires"] or ["[what they want]"], "pains": psyche["pains"] or ["[what hurts]"], "objections": psyche["objections"] or ["[what stops them]"],
            "buy_triggers": L("triggers") or ["[what makes them act now]"], "attention": L("where") or ["[where they spend attention]"],
            "desire": desire(f"{b.get('offer','')} {b.get('audience','')} {' '.join(psyche['desires'])}")["primary"],
            "awareness_stage": st["awareness"]["stage"],
            "core_message": f"For {b.get('audience') or 'buyers'} who want {(psyche['desires'] or ['a better result'])[0]} without {(psyche['pains'] or ['the usual struggle'])[0]}."}
    return {"version": VERSION, "step1_psyche": psyche, "step2_persona": pers, "missing": missing,
            "next": ("Answer these to sharpen it: " + ", ".join(missing)) if missing else "Use the core message as the spine of your hooks and headlines."}

def markdown_stages(r):
    a, s = r["awareness"], r["sophistication"]
    return (f"## Market stage\n\n**Awareness: stage {a['stage']} ({a['name']}).** {a['means']} {a['strategy']}\n\n"
            f"**Sophistication: stage {s['stage']} ({s['name']}).** {s['means']} {s['strategy']}\n\n**Openers to test**\n" + "\n".join(f"- {o}" for o in r["openers"]) + f"\n\n{r['rule']}\n")
