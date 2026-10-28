"""Sales-training module (27 Oct): role-play drills graded on straight-line selling principles, layered on the programme's own
objection rules. Principles are summarised in our own words from the public enrichment layer (corpus ref_sales_line; students see
only the neutral label "Sales-call method"). No quotes, no names, no income claims; grading is rules-based (no AI needed), so it
works with the AI budget at 0. The drill cards live in the existing objection drill bank (beyond.py section 8)."""
import re

SOURCE = "Sales-call method (reference) + programme objection rules"
# key, principle (our wording), how the grader spots it in a typed line
PRINCIPLES = [
    ("acknowledge", "Acknowledge the concern calmly without agreeing with it or arguing",
     re.compile(r"\b(i hear you|i get (it|that)|totally (fair|get)|that'?s fair|fair (enough|point)|makes sense|i understand|appreciate (that|you)|good question|completely understand|of course)\b", re.I)),
    ("question", "Keep control by asking, not telling: a question moves the call forward",
     re.compile(r"\?")),
    ("isolate", "Isolate the real concern before answering it ('other than that, is there anything else?')",
     re.compile(r"\b(other than|apart from|besides|aside from|is that the only|only thing|anything else|what specifically|what part|which part|what exactly|is it the)\b", re.I)),
    ("certainty", "Re-present to raise certainty in the offer, in you and in the company, using what they told you",
     re.compile(r"\b(you (told|said|mentioned)|based on what you|earlier you|because|the reason|what that means|that'?s exactly why|so you can|which means)\b", re.I)),
    ("next_step", "Lower the action threshold: end with one clear, easy next step and ask for it",
     re.compile(r"\b(shall we|should we|let'?s|ready to|book|next step|get (you )?started|lock (it|that) in|does that (work|sound)|would (it|you)|can we|are you open)\b", re.I)),
    ("brevity", "Stay on the line: one or two sentences, no pitch-dump, no tangent", None),
]
RULES = [p[1] for p in PRINCIPLES] + ["Never pressure, never guarantee a result, never invent scarcity or proof; no price in writing"]

DRILLS = [
    ("think", "Prospect: \"I need to think about it.\" Loop it: acknowledge, isolate, re-present, ask again."),
    ("money", "Prospect: \"It's a lot of money right now.\" Find out whether it's the money or the certainty."),
    ("partner", "Prospect: \"I need to run it by my partner.\" Keep the deal alive without pressure."),
    ("trust", "Prospect: \"How do I know this will work for me?\" Raise certainty without promising a result."),
    ("time", "Prospect: \"I just don't have the time.\" Isolate it and make the next step feel small."),
    ("send_info", "Prospect: \"Can you just send me some info?\" Stay on the call and steer back to the next step."),
    ("opening", "First 10 seconds of a booked call: take control. Say your opening line and the one question you start with."),
    ("tangent", "Prospect goes off on a long tangent about a past agency that burned them. Bring the call back onto the line."),
    ("rep_training", "You manage two closers. One keeps pitching before asking questions. Write the one-line correction you'd give him."),
    ("follow_up", "Prospect went quiet after the call. Write the one-line follow-up that re-opens the conversation (no price, no pressure)."),
]

def grade(answer):
    """Rules-based score of one typed line against the principles. Returns {score, max, hits, missed, next}."""
    a = (answer or "").strip()
    if not a: return None
    words = len(a.split()); hits, missed = [], []
    for key, text, rx in PRINCIPLES:
        ok = (words <= 60 and len(re.findall(r"[.!?]", a)) <= 4) if rx is None else bool(rx.search(a))
        (hits if ok else missed).append({"key": key, "principle": text})
    from . import guardrails
    g = guardrails.check(a, prospect=True)
    score = len(hits) - (2 if g["blocked"] else 0)
    # feedback in the programme's coaching voice (docs/VOICE_PROFILE.md): the one fix, then the rep
    nxt = (f"Next rep, one fix: {missed[0]['principle'][0].lower()}{missed[0]['principle'][1:]}. Make sure that's in the line, then run it again."
           if missed else "Clean line. Now say it out loud with calm certainty, like it's a real call. That's the rep. Let's go.")
    return {"score": max(0, score), "max": len(PRINCIPLES), "hits": [h["key"] for h in hits], "missed": [m["key"] for m in missed],
            "blocked": g["blocked"], "next": nxt, "method": "Sales-call method principles (rules-based grading, no AI)"}

def score_call(rep_lines, prospect_lines):
    """Whole-call read on the same principles, for call reviews: talk share, questions asked, objections looped, a clear ask at the end."""
    rep = " ".join(rep_lines or []); pros = " ".join(prospect_lines or [])
    rw, pw = len(rep.split()), len(pros.split())
    qs = rep.count("?")
    loops = len(re.findall(PRINCIPLES[2][2], rep))
    ask = bool(PRINCIPLES[4][2].search(" ".join((rep_lines or [])[-4:])))
    share = round(100 * rw / max(1, rw + pw))
    tips = []
    if share > 65: tips.append("You talked most of the call. Ask more, pitch less: the prospect should be doing the talking.")
    if qs < 5: tips.append("Fewer than 5 questions. Make sure you gather the facts before you present anything.")
    if not loops: tips.append("No objection was isolated. Ask 'other than that, is there anything else?' before you answer it.")
    if not ask: tips.append("No clear next step at the end. Always ask for one: that's the whole point of the call.")
    return {"rep_talk_share_pct": share, "questions": qs, "isolations": loops, "clear_ask_at_end": ask,
            "score": 4 - len(tips), "max": 4, "tips": tips or ["That's how you run it: questions first, objections isolated, a clear ask. Keep doing that."]}
