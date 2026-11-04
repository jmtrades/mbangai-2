"""parity_pack@1 (methodgap-v1): done-for-you tools that close the remaining AI-mentor parity gaps. Deterministic and in-house:
no model, no network, nothing sent anywhere. Every output is a draft or a calculation the member reviews.
  digest(text, kind)          group chat / call transcript -> short + long summary, decisions, action items, open questions, readout
  grade(answers, key, rubric) assignment / exam grading: multiple choice + long-form rubric coverage -> pass/fail with feedback
  spar(idea)                  challenge an idea instead of agreeing: assumptions, tough questions, riskiest bet, 48h test, kill criteria
  closer_capacity(...)        how full closers' calendars should be; fatigue and hire triggers
  offer_ladder(...)           DIY / done-with-you / done-for-you ladder around a core offer with ascension triggers (no income claims)
  simplify(text)              plain-language pass: reading grade before/after, long sentences split, jargon swapped
  strategist                  step-by-step guided flows that will not advance until each checklist question is answered
"""
import json, math, re, time
from collections import Counter

VERSION = "parity_pack@1"
STOP = set("""a an the and or but if of to for in on at by with from as is are was were be been being it its this that these those i you he she we they me him her us them my your our their
morning evening afternoon quick update updates all his hers ours theirs so do does did done have has had not no yes ok okay just really very can could would should will shall may might must there here then than also too about into over
under up down out off again more most some any all each few other such only own same what which who whom when where why how get got going go lol yeah hey hi thanks thank""".split())

def _sents(text):
    t = re.sub(r"\s+", " ", text or "").strip()
    return [s.strip() for s in re.split(r"(?<=[.!?])\s+(?=[A-Z0-9\"'])", t) if len(s.strip().split()) >= 3]

def _lines(text):
    out = []
    for ln in (text or "").splitlines():
        ln = ln.strip()
        if not ln: continue
        m = re.match(r"^(?:\[?[\d:/ ,.-]{4,22}\]?\s*[-–]?\s*)?([A-Z][\w .'-]{0,30}?)\s*:\s+(.+)$", ln)
        out.append((m.group(1).strip(), m.group(2).strip()) if m else ("", ln))
    return out

def _kw(text):
    return [w for w in re.findall(r"[a-z][a-z'-]{2,}", (text or "").lower()) if w not in STOP]

DECIDE = re.compile(r"\b(?:decided|agreed|we(?:'ll| will) go with|going with|final(?:ly)? (?:call|decision)|let's go with|settled on|approved)\b", re.I)
ACTION = re.compile(r"\b(?:i(?:'ll| will)|we(?:'ll| will)|you(?:'ll| will)|can you|please|need to|needs to|to ?do|action|next step|by (?:monday|tuesday|wednesday|thursday|friday|tomorrow|end of (?:day|week))|deadline)\b", re.I)
DUE = re.compile(r"\b(?:by|before|on)\s+((?:mon|tues|wednes|thurs|fri|satur|sun)day|tomorrow|end of (?:the )?(?:day|week|month)|\d{1,2}(?:st|nd|rd|th)?(?: of)? \w+)\b", re.I)

def digest(text, kind="group"):
    """Summarise a group chat export or a call transcript. Extractive (only sentences that were actually said), so nothing is invented."""
    if not (text or "").strip() or len((text or "").split()) < 12: raise ValueError("Paste the chat export or call transcript (a few lines at least).")
    L = _lines(text); speakers = Counter(s for s, _ in L if s)
    body = " ".join(m for _, m in L); S = _sents(body) or [m for _, m in L]
    freq = Counter(_kw(body)); top = [w for w, _ in freq.most_common(40)]
    def score(s):
        k = _kw(s); return sum(freq[w] for w in set(k)) / (1 + math.log(1 + len(k))) if k else 0
    ranked = sorted(range(len(S)), key=lambda i: -score(S[i]))
    short = [S[i] for i in sorted(ranked[:3])]; long_ = [S[i] for i in sorted(ranked[:10])]
    decisions, actions, questions = [], [], []
    for i, (sp, m) in enumerate(L):
        if DECIDE.search(m): decisions.append({"who": sp, "what": m[:240]})
        req = re.search(r"\b(?:can|could|would) you\b", m, re.I)
        if (ACTION.search(m) and (not m.rstrip().endswith("?") or req)) or re.match(r"^(?:todo|action)\b", m, re.I):
            d = DUE.search(m); owner = sp
            if req:   # a request: the owner is whoever is asked (@name, else the next different speaker)
                at = re.search(r"@(\w+)", m); nxt = next((s2 for s2, _ in L[i + 1:i + 3] if s2 and s2 != sp), "")
                owner = at.group(1) if at else (nxt or "unassigned")
            elif not re.search(r"\b(?:i(?:'ll| will)|we(?:'ll| will))\b", m, re.I):
                mm = re.search(r"@(\w+)|\b([A-Z][a-z]+)(?:,)? (?:will|to)\b", m)
                if mm and (mm.group(1) or mm.group(2)).lower() not in STOP: owner = mm.group(1) or mm.group(2)
            actions.append({"owner": owner or "unassigned", "task": m[:240], "due": d.group(1) if d else ""})
        if m.rstrip().endswith("?") and len(m.split()) >= 4:
            qk = {w for w in _kw(m) if len(w) > 3}
            later = [x for s2, x in L[i + 1:i + 5] if s2 != sp and not x.rstrip().endswith("?")]
            answered = any(qk & set(_kw(x)) for x in later) if qk else bool(later)
            questions.append({"who": sp, "question": m[:240], "answered": answered})
    themes = [w for w in top if len(w) > 3][:8]
    readout = (f"Here's the {'call' if kind == 'call' else 'group'} summary. " + " ".join(short) +
               (f" {len(decisions)} decision{'s' if len(decisions) != 1 else ''} were made." if decisions else "") +
               (f" There {'are' if len(actions) != 1 else 'is'} {len(actions)} action item{'s' if len(actions) != 1 else ''}." if actions else "") +
               (f" {sum(1 for q in questions if not q['answered'])} question(s) still need an answer." if any(not q["answered"] for q in questions) else ""))
    return {"version": VERSION, "kind": kind, "messages": len(L), "speakers": dict(speakers.most_common(12)), "themes": themes,
            "short": short, "long": long_, "decisions": decisions[:15], "actions": actions[:25],
            "open_questions": [q for q in questions if not q["answered"]][:15], "answered_questions": sum(1 for q in questions if q["answered"]),
            "readout": readout[:1500], "note": "Built only from what was said; nothing added. Check owners and dates before sharing."}

def digest_markdown(r):
    L = [f"## {'Call' if r['kind'] == 'call' else 'Group chat'} summary ({r['messages']} messages)", "", "**In short**"] + [f"- {s}" for s in r["short"]]
    if r["themes"]: L += ["", "**Themes:** " + ", ".join(r["themes"])]
    L += ["", "**Decisions**"] + ([f"- {d['what']}" + (f" ({d['who']})" if d["who"] else "") for d in r["decisions"]] or ["- none recorded"])
    L += ["", "**Action items**", "| Owner | Task | Due |", "|---|---|---|"] + ([f"| {a['owner']} | {a['task']} | {a['due'] or '-'} |" for a in r["actions"]] or ["| - | none recorded | - |"])
    L += ["", "**Questions still open**"] + ([f"- {q['question']}" + (f" ({q['who']})" if q["who"] else "") for q in r["open_questions"]] or ["- none"])
    L += ["", "**Longer summary**"] + [f"- {s}" for s in r["long"]]
    L += ["", "**Read-aloud version** (send it to voice for an audio note):", "", "> " + r["readout"], "", f"_{r['note']}_"]
    return "\n".join(L) + "\n"

# ------------------------------------------------------------------ grading
def _norm(s): return re.sub(r"[^a-z0-9 ]", "", (s or "").lower()).strip()

def grade(answers, key=None, rubric=None, pass_mark=70):
    """answers: {qid: answer}; key: {qid: correct option} for multiple choice; rubric: {qid: {"points": [..required ideas..], "min_words": n}}.
    Score = % of available marks. Long-form marks = share of required ideas present (keyword overlap), so the grader explains each miss."""
    answers = answers or {}; key = key or {}; rubric = rubric or {}
    if not answers or not (key or rubric): raise ValueError("Send the answers plus an answer key (multiple choice) and/or a rubric (long form).")
    rows, got, avail = [], 0.0, 0.0
    for q, corr in key.items():
        a = str(answers.get(q, "")).strip(); ok = _norm(a)[:1] == _norm(str(corr))[:1] if len(_norm(str(corr))) == 1 else _norm(a) == _norm(str(corr))
        avail += 1; got += ok
        rows.append({"q": q, "type": "choice", "answer": a or "(blank)", "ok": ok, "marks": f"{int(ok)}/1", "feedback": "" if ok else f"Correct answer: {corr}."})
    for q, rb in rubric.items():
        a = str(answers.get(q, "")); aw = set(_kw(a)); pts = rb.get("points") or []; hit, miss = [], []
        for p in pts:
            pw = [w for w in _kw(p) if len(w) > 3] or _kw(p)
            (hit if pw and sum(1 for w in pw if w in aw or any(x.startswith(w[:5]) for x in aw)) >= max(1, math.ceil(len(pw) * .5)) else miss).append(p)
        share = len(hit) / max(1, len(pts)); short = len(a.split()) < int(rb.get("min_words") or 0)
        if short: share *= .5
        m = float(rb.get("marks") or 3); avail += m; got += share * m
        fb = ([f"Covered: {', '.join(hit)}."] if hit else []) + ([f"Missing: {', '.join(miss)}."] if miss else []) + (["Too short; explain your reasoning in full sentences."] if short else [])
        rows.append({"q": q, "type": "long", "answer": a[:300] or "(blank)", "ok": share >= .7, "marks": f"{share * m:.1f}/{m:g}", "feedback": " ".join(fb)})
    pct = round(100 * got / max(1e-9, avail))
    return {"version": VERSION, "score": pct, "passed": pct >= pass_mark, "pass_mark": pass_mark, "rows": rows,
            "next": "Passed. Move on to the next module." if pct >= pass_mark else "Not yet. Re-watch the lessons for the missed points, then resubmit."}

def grade_markdown(r):
    L = [f"## Assignment result: {r['score']}% ({'PASS' if r['passed'] else 'NOT YET'}; pass mark {r['pass_mark']}%)", "", "| Q | Marks | Feedback |", "|---|---|---|"]
    L += [f"| {x['q']} | {x['marks']} | {x['feedback'] or 'Correct.'} |" for x in r["rows"]]
    return "\n".join(L + ["", r["next"]]) + "\n"

# ------------------------------------------------------------------ sparring partner
SPAR = [(r"\b(?:everyone|everybody|all (?:businesses|people|owners)|any business|anyone)\b", "Audience too broad", "Who exactly buys first? Name one type of buyer with one urgent problem."),
        (r"\bno (?:competition|competitors|one else)\b|\bnobody (?:else )?(?:does|offers)\b", "Assumes no competition", "What do buyers use today instead, even a spreadsheet or doing nothing? That is your competitor."),
        (r"\b(?:will|would) (?:definitely|easily|surely)\b|\bguaranteed?\b|\bcan't fail\b|\bno[- ]brainer\b", "Certainty without evidence", "What have you seen that proves it, rather than what you expect?"),
        (r"\b(?:viral|go viral|organic(?:ally)? (?:only|alone))\b", "Relies on reach you don't control", "What's the paid or direct-outreach plan if posts don't take off?"),
        (r"\b(?:cheap(?:er|est)?|lowest price|undercut)\b", "Competing on price", "Why would a buyer choose you if someone undercuts you tomorrow?"),
        (r"\b(?:app|software|platform|saas)\b", "Build before demand", "Could you sell it manually (done-for-you) before building anything?"),
        (r"\b(?:quit|all[- ]in|everything into|life savings|loan)\b", "High personal risk", "What's the smallest version you could test without betting everything?")]
GENERIC_Q = ["Who has already paid for something like this, and how do you know?", "What has to be true for this to work, and which of those is least proven?",
             "What's the one number that tells you it's working within two weeks?", "Why now? What changed that makes buyers act this month?",
             "What would make you stop, and by when?"]

def spar(idea):
    """Push back on an idea instead of agreeing with it. Returns assumptions it rests on, the hard questions, the riskiest bet, a cheap 48-hour test
    and kill criteria. Neutral, specific, never discouraging for its own sake."""
    t = (idea or "").strip()
    if len(t.split()) < 6: raise ValueError("Describe the idea in a sentence or two: what you'll sell, to whom, and how you'll get buyers.")
    flags = [(lab, q) for rx, lab, q in SPAR if re.search(rx, t, re.I)]
    has_num = bool(re.search(r"\d", t)); has_who = bool(re.search(r"\bfor\s+\w+|\btarget(?:ing)?\b|\baudience\b|\bclients?\b|\bcustomers?\b|\bowners?\b", t, re.I))
    has_chan = bool(re.search(r"\b(?:ads?|outreach|dm|email|webinar|youtube|instagram|tiktok|linkedin|referral|seo|cold call)\b", t, re.I))
    has_price = bool(re.search(r"[£$€]\s?\d|\bprice\b|\bper month\b|\b/mo\b|\bfee\b", t, re.I))
    assumptions = [x for x, ok in (("A specific buyer exists and feels the problem now", has_who), ("You can reach them at a cost that works", has_chan),
                                   ("They'll pay your price", has_price), ("Results can be measured quickly", has_num)) if True]
    gaps = [lab for lab, ok in (("who it's for", has_who), ("how you'll reach buyers", has_chan), ("the price", has_price), ("any number or target", has_num)) if not ok]
    qs = [q for _, q in flags] + [q for q in GENERIC_Q if q not in [x for _, x in flags]]
    riskiest = flags[0][0] if flags else ("Unclear " + gaps[0]) if gaps else "Demand at your price"
    test = ("Write a one-paragraph offer and send it to 20 people who fit the buyer. Count replies and calls booked in 48 hours. "
            "If you run ads, cap the test budget in advance and approve it yourself before anything goes live.")
    kill = ["Fewer than 2 of 20 ideal buyers ask for a call", "Nobody agrees to a price or a paid pilot after 5 calls", "Cost to get a call is above what one client is worth to you"]
    return {"version": VERSION, "verdict": "Promising, but untested" if not flags else f"Worth testing once you fix: {', '.join(l for l, _ in flags[:3])}",
            "flags": [{"issue": l, "question": q} for l, q in flags], "missing": gaps, "assumptions": assumptions, "questions": qs[:7],
            "riskiest": riskiest, "test_48h": test, "kill_criteria": kill}

def spar_markdown(r):
    L = [f"## Pressure test: {r['verdict']}", "", "I'm not going to just agree with you; here's where this could break."]
    if r["flags"]: L += ["", "**Weak spots**"] + [f"- **{f['issue']}:** {f['question']}" for f in r["flags"]]
    if r["missing"]: L += ["", "**Not stated yet:** " + ", ".join(r["missing"])]
    L += ["", f"**Riskiest assumption:** {r['riskiest']}", "", "**Answer these before you spend money**"] + [f"{i}. {q}" for i, q in enumerate(r["questions"], 1)]
    L += ["", f"**48-hour test:** {r['test_48h']}", "", "**Stop or rethink if**"] + [f"- {k}" for k in r["kill_criteria"]]
    return "\n".join(L) + "\n"

# ------------------------------------------------------------------ closer capacity
def closer_capacity(booked_per_week, closers, days_per_week=5, max_calls_per_day=6, show_rate=None, target_util=(0.6, 0.8)):
    """How full should closers' calendars be? Rule of thumb used here (editable): a closer stays sharp at up to ~6 calls a day and
    should sit 60-80% booked so there's room for same-day calls. Shows / day comes from the show rate when given."""
    b = float(booked_per_week); c = max(1, int(closers)); dpw = max(1, int(days_per_week)); cap = c * dpw * max_calls_per_day
    if b < 0: raise ValueError("Booked calls can't be negative.")
    sr = None if show_rate in (None, "") else float(str(show_rate).rstrip("%")) / (100 if float(str(show_rate).rstrip("%")) > 1 else 1)
    util = b / cap; per_day = b / (c * dpw); shows = per_day * sr if sr is not None else None
    lo, hi = target_util
    if util > 1: status, do = "over capacity", f"Hire or add a closer now; you need {math.ceil(b / (dpw * max_calls_per_day * hi))} closers to sit at {int(hi*100)}%."
    elif util > hi: status, do = "fatigue risk", "Calendars are too full for quality calls. Start hiring the next closer and protect breaks between calls."
    elif util < lo: status, do = "under-used", "Closers have spare time: push more booked calls (show-up reminders, more ad volume) before hiring anyone."
    else: status, do = "healthy", "Good range. Plan the next hire when you sit above 80% for two weeks in a row."
    return {"version": VERSION, "capacity_per_week": cap, "utilisation": round(util * 100, 1), "calls_per_closer_day": round(per_day, 1),
            "shows_per_closer_day": round(shows, 1) if shows is not None else None, "status": status, "do": do,
            "closers_needed_at_target": max(1, math.ceil(b / (dpw * max_calls_per_day * hi))) if b else 1,
            "assumptions": f"{max_calls_per_day} calls a day max per closer, {dpw} days a week, target {int(lo*100)}-{int(hi*100)}% booked. Change these if your calls are longer."}

def capacity_markdown(r):
    L = [f"## Closer capacity: {r['status']} ({r['utilisation']}% booked)", "", f"- Capacity: {r['capacity_per_week']} calls a week",
         f"- Booked per closer per day: {r['calls_per_closer_day']}"] + ([f"- Shows per closer per day: {r['shows_per_closer_day']}"] if r["shows_per_closer_day"] is not None else [])
    L += [f"- Closers needed at target: {r['closers_needed_at_target']}", "", f"**Do:** {r['do']}", "", f"_{r['assumptions']}_"]
    return "\n".join(L) + "\n"

# ------------------------------------------------------------------ offer ladder
def offer_ladder(core, price=None, audience=""):
    """Build a value ladder around the core offer: a low-ticket DIY entry, the core done-with-you programme and a done-for-you tier,
    with what each includes, price bands relative to the core price, and when to offer the next step. No income or results claims."""
    core = (core or "").strip()
    if len(core) < 4: raise ValueError("Tell me the core offer (what you sell now) and, ideally, its price.")
    p = None
    if price not in (None, ""):
        m = re.search(r"[\d,.]+\s*k?", str(price).lower())
        if m:
            v = m.group(0).replace(",", "").strip(); p = float(v[:-1]) * 1000 if v.endswith("k") else float(v)
    cur = next((x for x in "£$€" if x in str(price or "")), "")
    def band(lo, hi): return f"{cur}{int(round(p * lo, -1)):,}-{cur}{int(round(p * hi, -1)):,}" if p else f"{int(lo*100)}-{int(hi*100)}% of your core price"
    who = audience or "your buyers"
    tiers = [{"tier": "Entry (DIY)", "what": f"A short self-serve version of {core}: templates, a recorded walkthrough and a checklist.", "price": band(.01, .05),
              "purpose": "Lets buyers try your method cheaply and self-select.", "next": "Offer the core programme once they finish the first module or get a first small result."},
             {"tier": "Core (done with you)", "what": f"{core[0].upper() + core[1:]} with live calls, feedback on their work and accountability.", "price": cur + f"{int(p):,}" if p else "your current price",
              "purpose": "Your main offer; where most results come from.", "next": "Offer done-for-you when they're short on time, or a renewal once the main outcome is reached."},
             {"tier": "Premium (done for you)", "what": f"Your team runs the {core.split()[0] if len(core.split()) < 3 else 'core'} work for them, with a weekly report.", "price": band(2, 4),
              "purpose": "For buyers with budget and no time.", "next": "Retainer or renewal after the first 90 days, based on real results."}]
    return {"version": VERSION, "core": core, "audience": who, "tiers": tiers,
            "rules": ["Each step up should save the buyer time or effort, not just add content.", "Offer the next step after a result, not before.",
                      "Keep the entry offer simple; one outcome, one format.", "Never promise income or specific results at any tier."]}

def ladder_markdown(r):
    L = [f"## Offer ladder around: {r['core']}", "", "| Tier | What they get | Price | Why it exists | When to offer the next step |", "|---|---|---|---|---|"]
    L += [f"| {t['tier']} | {t['what']} | {t['price']} | {t['purpose']} | {t['next']} |" for t in r["tiers"]]
    return "\n".join(L + ["", "**Rules**"] + [f"- {x}" for x in r["rules"]]) + "\n"

# ------------------------------------------------------------------ comment-to-DM sequence (drafts only)
KW_STOP = {"the", "my", "our", "and", "for", "with", "your", "free", "guide", "a", "an", "to", "of", "in", "on", "programme", "program", "course"}
def comment_dm(offer, keyword="", audience="", link_label=""):
    """Draft an Instagram comment-to-DM flow: one trigger keyword, the post CTA, public reply variants and a 3-step DM sequence
    (deliver, qualify, invite), with rules. Drafts only: sending needs the member's Instagram connection and their approval of each step."""
    offer = (offer or "").strip()
    if len(offer) < 4: raise ValueError("Tell me what you're giving away or selling (e.g. a free checklist, a webinar, a call).")
    kw = re.sub(r"[^A-Za-z0-9]", "", keyword or "").upper()[:12]
    if not kw:
        words = [w for w in re.findall(r"[A-Za-z]{3,}", offer) if w.lower() not in KW_STOP]
        kw = (min(words, key=len) if words else "INFO").upper()[:12]
    who = audience.strip() or "people who want this"
    thing = link_label.strip() or offer
    return {"version": VERSION, "offer": offer, "keyword": kw, "audience": who,
            "post_cta": f"Comment \"{kw.capitalize()}\" and I'll send you {thing} in your DMs.",
            "public_replies": [f"Sent! Check your DMs", f"Just sent it over, check your message requests if you can't see it", f"On its way to your inbox now"],
            "dm_steps": [{"when": "Straight after the comment", "message": f"Hey! Here's {thing} you asked for: [LINK]. Quick question so I can point you to the right part: what are you working on right now?"},
                         {"when": "1 day later, only if no reply", "message": f"Did you get a chance to look at {thing}? Anything I can clear up?"},
                         {"when": "After they reply", "message": "Thanks for sharing. If it's useful, I can walk you through how this would apply to you on a short call. Want the link?"}],
            "rules": ["One keyword per post; keep it short and easy to spell.", "Reply within Instagram's 24-hour messaging window; never message people who didn't comment.",
                      "Every follow-up stops the moment they reply or say no.", "No income or results promises in any message.",
                      "These are drafts: sending needs your Instagram connection and your approval of the sequence."],
            "fill_in": ["[LINK]"]}

def comment_dm_public(r):
    """Only the words people will see (post CTA, public replies, DMs), for compliance checks."""
    return "\n".join([r["post_cta"]] + r["public_replies"] + [d["message"] for d in r["dm_steps"]])

def comment_dm_markdown(r):
    L = [f"## Comment-to-DM flow: {r['offer']}", "", f"**Trigger keyword:** {r['keyword']}", f"**Post call to action:** {r['post_cta']}", "",
         "**Public replies (rotate so they don't look automated)**"] + [f"- {x}" for x in r["public_replies"]]
    L += ["", "| Step | When | Message |", "|---|---|---|"] + [f"| {i} | {d['when']} | {d['message']} |" for i, d in enumerate(r["dm_steps"], 1)]
    L += ["", "**Rules**"] + [f"- {x}" for x in r["rules"]] + ["", "_Fill in before use: " + ", ".join(r["fill_in"]) + "_"]
    return "\n".join(L) + "\n"

# ------------------------------------------------------------------ plain-language simplifier
JARGON = {"utilize": "use", "utilise": "use", "leverage": "use", "facilitate": "help", "optimize": "improve", "optimise": "improve", "synergy": "teamwork",
          "paradigm": "model", "holistic": "complete", "robust": "strong", "scalable": "repeatable", "streamline": "speed up", "methodology": "method",
          "commence": "start", "endeavor": "try", "endeavour": "try", "approximately": "about", "subsequently": "then", "in order to": "to",
          "at this point in time": "now", "due to the fact that": "because", "a large number of": "many", "prior to": "before", "in the event that": "if",
          "cutting-edge": "new", "best-in-class": "leading", "game-changing": "big", "revolutionary": "new", "empower": "help", "actionable": "practical"}

def _syl(w):
    w = w.lower(); g = re.findall(r"[aeiouy]+", w); n = len(g) - (1 if w.endswith("e") and len(g) > 1 else 0); return max(1, n)

def grade_level(text):
    S = _sents(text) or [text]; W = re.findall(r"[A-Za-z']+", text or "")
    if not W: return 0.0
    return round(0.39 * len(W) / len(S) + 11.8 * sum(_syl(w) for w in W) / len(W) - 15.59, 1)

def simplify(text, max_words=18):
    t = (text or "").strip()
    if len(t.split()) < 5: raise ValueError("Paste the message or copy to simplify.")
    out, swaps = t, []
    for k, v in sorted(JARGON.items(), key=lambda x: -len(x[0])):
        multi = " " in k or "-" in k; stem = k[:-1] if k.endswith("e") and not multi else k
        rx = re.compile(r"\b" + re.escape(stem) + (r"()\b" if multi else r"(e|es|ed|ing)?\b" if stem != k else r"(s|ed|ing)?\b"), re.I)
        if rx.search(out):
            def rep(m, v=v):
                suf = (m.group(1) or "").lower(); suf = "" if suf == "e" else ("s" if suf == "es" else suf)
                w = v if (" " in v or not suf) else (v[:-1] if v.endswith("e") and suf[:1] in ("e", "i") else v) + suf
                return w[0].upper() + w[1:] if m.group(0)[0].isupper() else w
            swaps.append(f"{k} → {v}"); out = rx.sub(rep, out)
    S, split = _sents(out) or [out], 0; new = []
    for s in S:
        if len(s.split()) > max_words:
            parts = re.split(r",\s+(?:and|but|so|which|because)\s+|;\s+|\s+—\s+|\s+-\s+", s, maxsplit=2)
            if len(parts) > 1:
                split += 1; parts = [p.strip().rstrip(".") for p in parts if p.strip()]
                new += [p[0].upper() + p[1:] + "." for p in parts]; continue
        new.append(s)
    res = " ".join(new)
    passive = re.findall(r"\b(?:is|are|was|were|been|being|be)\s+\w+ed\b(?:\s+by\b)?", res, re.I)
    long_left = [s for s in new if len(s.split()) > max_words]
    return {"version": VERSION, "grade_before": grade_level(t), "grade_after": grade_level(res), "text": res, "swaps": swaps, "sentences_split": split,
            "passive": passive[:8], "still_long": long_left[:5], "tip": "Aim for grade 6-8: short sentences, everyday words, one idea per sentence."}

def simplify_markdown(r):
    L = [f"## Plain-language version (reading grade {r['grade_before']} → {r['grade_after']})", "", r["text"], ""]
    if r["swaps"]: L += ["**Words swapped:** " + "; ".join(r["swaps"])]
    if r["sentences_split"]: L += [f"**Long sentences split:** {r['sentences_split']}"]
    if r["passive"]: L += ["**Passive phrases to make active:** " + "; ".join(r["passive"])]
    if r["still_long"]: L += ["", "**Still long (rewrite by hand):**"] + [f"- {s}" for s in r["still_long"]]
    return "\n".join(L + ["", f"_{r['tip']}_"]) + "\n"

# ------------------------------------------------------------------ step-by-step strategist
FLOWS = {
 "ad_launch": {"title": "Ad launch strategist", "steps": [
   ("offer", "What exactly are you selling, and what's the price?", "Ads can't fix an unclear offer; the copy and the targeting both come from it."),
   ("audience", "Who is it for? Describe one buyer: role, situation, and the problem they feel now.", "Specific buyers make specific ads; broad ones waste spend."),
   ("destination", "Where does the ad send people (booking page, webinar sign-up, application)? Paste the link or describe it.", "The page decides what the ad must promise."),
   ("tracking", "Which ONE conversion event will judge this campaign (e.g. booked call, sign-up)? Is it firing?", "One priority event per domain keeps optimisation clean."),
   ("proof", "What real proof can the ads use (results, reviews, credentials)? Say 'none yet' if none.", "We never invent proof; without it we use curiosity and mechanism angles."),
   ("budget", "What daily test budget are you comfortable with, and for how many days?", "A capped test protects you; any spend change is sent to you for approval."),
   ("creatives", "How many video or image ads can you produce this week?", "Plan 3-5 different messages, not 3-5 versions of the same one.")]},
 "offer": {"title": "Offer strategist", "steps": [
   ("buyer", "Who buys this, and what are they trying to achieve in the next 90 days?", "Offers are built from the buyer's goal, not your features."),
   ("problem", "What stops them today? List their top three obstacles.", "Each obstacle becomes a component of the offer."),
   ("mechanism", "What's your method in a sentence: how do you get them there differently?", "The method is why they choose you over the alternatives."),
   ("delivery", "How is it delivered (DIY, done with you, done for you) and over what time frame?", "Delivery sets the price and the capacity."),
   ("price", "What price are you thinking of, and what do buyers pay for alternatives today?", "Price against the value of the outcome, not your hours."),
   ("risk", "What risk-reversal can you honestly offer (pilot, milestone, first-step refund)?", "Reduce the buyer's risk without promising results.")]},
 "webinar": {"title": "Webinar strategist", "steps": [
   ("topic", "What's the one problem the webinar solves for the viewer?", "One problem per webinar; more dilutes the pitch."),
   ("audience", "Who should attend, and what do they already know?", "Sets the starting point and the language."),
   ("offer", "What's the next step you'll offer at the end (call, programme, trial)?", "The content should lead naturally into it."),
   ("beliefs", "What three beliefs must viewers hold to say yes?", "Each teaching segment shifts one belief."),
   ("proof", "What real stories or results can you share (with permission)?", "Real proof only; we leave slots for it instead of inventing it."),
   ("date", "When will it run, and is it live or evergreen?", "Drives the reminder sequence and show-up plan.")]}}

def _sfile(user):
    from . import agent_memory
    return agent_memory.scope_dir("strategist") / (re.sub(r"[^a-zA-Z0-9_.-]", "_", user or "anon")[:60] + ".json")

def strat_state(user):
    try: return json.loads(_sfile(user).read_text())
    except Exception: return None

def strat_save(user, st):
    p = _sfile(user)
    if st is None:
        try: p.unlink()
        except FileNotFoundError: pass
        return
    p.write_text(json.dumps(st))

WEAK = re.compile(r"^\s*(?:idk|i don'?t know|not sure|dunno|skip|n/?a|\?+|no idea|whatever|maybe|tbd)\s*[.!]?\s*$", re.I)

def strat_step(flow, answers, answer=None):
    """Pure function: given the flow, the answers so far and a new answer, return (answers, next_question | None, problem | None).
    An answer that's empty, a shrug, or too short for the question is refused and the same question is asked again."""
    F = FLOWS[flow]["steps"]; answers = dict(answers or {})
    pending = next((s for s in F if s[0] not in answers), None)
    problem = None
    if answer is not None and pending:
        a = answer.strip()
        if not a or WEAK.match(a) or (len(a.split()) < 2 and pending[0] not in ("proof", "budget", "creatives", "date", "price")):
            problem = "I need a real answer to this one before we move on; it changes everything after it. " + pending[2]
        else:
            answers[pending[0]] = a[:600]; pending = next((s for s in F if s[0] not in answers), None)
    return answers, pending, problem

def strat_plan(flow, a):
    t = FLOWS[flow]["title"]
    if flow == "ad_launch":
        plan = [f"Offer: {a['offer']}", f"Buyer: {a['audience']}", f"Send traffic to: {a['destination']}", f"Judge on one event: {a['tracking']} (check it fires before launch).",
                "Angles: " + ("lead with your real proof in warm/retargeting; " if not re.match(r"none", a["proof"], re.I) else "no proof yet, so lead with mechanism and curiosity angles; ")
                + "test 3-5 different messages.", f"Test budget: {a['budget']}. Prepared as a draft; nothing launches or changes spend until you approve it.",
                f"Creative output this week: {a['creatives']}. Separate short cuts and long videos into different ad sets.",
                "Day 3 check: frequency under 3, click-through above 1%; refresh hooks before touching budget."]
    elif flow == "offer":
        plan = [f"Buyer and 90-day goal: {a['buyer']}", f"Obstacles to solve: {a['problem']}", f"Your method: {a['mechanism']}", f"Delivery: {a['delivery']}",
                f"Price: {a['price']} (anchor against the cost of the problem and today's alternatives)", f"Risk-reversal: {a['risk']} (no results or income guarantees)",
                "Next: write the offer page headline from the buyer's goal, then pressure-test it with five buyer calls."]
    else:
        plan = [f"Problem solved: {a['topic']}", f"Audience: {a['audience']}", f"End offer: {a['offer']}", f"Beliefs to shift (one segment each): {a['beliefs']}",
                f"Proof slots: {a['proof']}", f"Run: {a['date']}", "Next: build slides with speaker notes, the registration page and the show-up reminders."]
    return {"title": t, "plan": plan}

def strat_markdown(flow, answers, pending, problem=None, done=None):
    F = FLOWS[flow]; n = len(F["steps"]); k = len(answers)
    if done:
        return "\n".join([f"## {done['title']}: plan", "", f"All {n} checkpoints answered.", ""] + [f"{i}. {x}" for i, x in enumerate(done["plan"], 1)]) + "\n"
    L = [f"## {F['title']} · step {k + 1} of {n}", ""]
    if problem: L += [f"_{problem}_", ""]
    L += [f"**{pending[1]}**", "", f"Why it matters: {pending[2]}", "", "_Reply with your answer, or say 'stop strategist' to leave._"]
    return "\n".join(L) + "\n"
