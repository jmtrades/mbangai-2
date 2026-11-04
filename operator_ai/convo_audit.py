"""methodgap-v1: sales-conversation audit for DMs, setter chats, WhatsApp/SMS exports and call transcripts (text).

audit(text, rep=None) parses the conversation, works out who the rep is, and measures: talk ratio, questions asked (open vs closed),
qualification coverage (situation, problem, goals, budget, timeline, decision maker), whether it pitched or asked for the call before
qualifying, objections raised and whether each was answered with a question, where the prospect went quiet, follow-ups after that,
walls of text and reply speed (when timestamps exist). -> score 0-100, findings and fixes, plus a suggested next message.
Programme rules applied: run DMs as a structured conversation that uncovers situation, problem and goals before any call ask; never
book an unqualified call just to hit volume; no pressure lines. Deterministic; optional AI coaching via prompt_library 'convo.coach'."""
import re, statistics
from datetime import datetime

VERSION = "convo_audit@1"
LINE = [re.compile(r"^\[?(?P<d>\d{1,4}[/.-]\d{1,2}[/.-]\d{2,4}),?\s+(?P<t>\d{1,2}:\d{2}(?::\d{2})?\s*(?:[ap]\.?m\.?)?)\]?\s*(?:-\s*)?(?P<n>[^:]{1,40}):\s?(?P<m>.*)$", re.I),
        re.compile(r"^\[?(?P<t>\d{1,2}:\d{2}(?::\d{2})?\s*(?:[ap]m)?)\]?\s*(?:-\s*)?(?P<n>[^:]{1,40}):\s?(?P<m>.*)$", re.I),
        re.compile(r"^(?P<n>[A-Za-z][\w .'-]{0,38}):\s?(?P<m>.*)$")]
REP_NAMES = re.compile(r"^(?:me|rep|setter|closer|agent|sales|us|you \(rep\)|coach)$", re.I)
QUAL = {
    "situation": (r"\b(?:what do you do|tell me (?:a bit )?about|currently|right now|at the moment|how (?:long|many)|where are you|what's your (?:business|role|setup))\b", r"\b(?:i run|i own|i'm a|we are|we have|currently|right now|at the moment)\b"),
    "problem": (r"\b(?:struggl|challenge|problem|what's (?:stopping|holding)|biggest|frustrat|not working|issue|why now)\w*", r"\b(?:struggl|problem|issue|can't|cannot|not working|frustrat|stuck|hard to)\w*"),
    "goals": (r"\b(?:goals?|what (?:do|would) you (?:want|like) to|hoping|where do you want|ideal|in (?:\d+|six|twelve) months|achieve|what would .* look like)\b", r"\b(?:i want|goal|hoping|would love|aim|looking to)\b"),
    "budget": (r"\b(?:budget|invest|spend|afford|price range|resources set aside)\w*", r"\b(?:budget|afford|can spend|invest|\$|£|€)\w*"),
    "timeline": (r"\b(?:when (?:are you|do you|would you)|timeline|how soon|by when|start date|this month|asap)\b", r"\b(?:asap|this month|next month|soon|by (?:the )?(?:end|summer|january|q\d))\b"),
    "decision_maker": (r"\b(?:anyone else|partner|spouse|wife|husband|business partner|decision|who else|just you)\b", r"\b(?:my (?:partner|wife|husband|spouse|cofounder)|just me|i decide)\b"),
}
PITCH = re.compile(r"\b(?:book (?:a|your)|hop on a (?:quick )?call|jump on a (?:quick )?call|schedule a call|calendly|calendar link|link to book|grab a time|strategy call|discovery call|our (?:program|programme|offer|package)|it costs|the price is|investment is)\b", re.I)
OBJ = [("price", r"\b(?:too expensive|can't afford|cost too|price|money's tight|budget)\b"), ("time", r"\b(?:no time|too busy|don't have time)\b"),
       ("think_about_it", r"\b(?:think about it|let me think|get back to you|not sure)\b"), ("partner", r"\b(?:ask my|talk to my|check with my) (?:partner|wife|husband|spouse|cofounder)\b"),
       ("trust", r"\b(?:scam|legit|trust|sounds too good)\b"), ("timing", r"\b(?:not now|not the right time|maybe later|next year)\b"),
       ("tried_before", r"\b(?:tried (?:it|that|this) before|didn't work for me|been burned)\b")]
PRESSURE = re.compile(r"\b(?:last chance|only \d+ spots? left|offer expires (?:tonight|today)|you'll regret|don't miss out|act now|before it's too late)\b", re.I)

def _ts(d, t):
    t = (t or "").replace(".", "").upper().strip()
    for f in ("%d/%m/%Y %H:%M", "%d/%m/%y %H:%M", "%m/%d/%Y %H:%M", "%Y-%m-%d %H:%M", "%d/%m/%Y %I:%M %p", "%d/%m/%y %I:%M %p", "%m/%d/%y %I:%M %p", "%d/%m/%Y %H:%M:%S", "%H:%M", "%I:%M %p"):
        try: return datetime.strptime(f"{d} {t}".strip() if d else t, f)
        except ValueError: continue
    return None

def parse(text):
    msgs = []
    for raw in (text or "").splitlines():
        line = raw.strip()
        if not line: continue
        m = None
        for rx in LINE:
            m = rx.match(line)
            if m: break
        if m and len(m.group("n").split()) <= 4 and not re.search(r"https?$", m.group("n")):
            msgs.append({"who": m.group("n").strip(), "text": m.group("m").strip(), "ts": _ts(m.groupdict().get("d"), m.groupdict().get("t"))})
        elif msgs: msgs[-1]["text"] += " " + line
    msgs = [x for x in msgs if x["text"] and not re.match(r"^<?(?:media omitted|image omitted|this message was deleted)>?$", x["text"], re.I)]
    return msgs

def _rep(msgs, rep):
    names = list(dict.fromkeys(x["who"] for x in msgs))
    if rep:
        for n in names:
            if n.lower() == rep.lower() or rep.lower() in n.lower(): return n
    for n in names:
        if REP_NAMES.match(n): return n
    q = {n: sum(x["text"].count("?") for x in msgs if x["who"] == n) for n in names}
    return max(names, key=lambda n: (q[n], -names.index(n))) if names else None

def audit(text, rep=None):
    msgs = parse(text)
    if len(msgs) < 2: raise ValueError("Paste the conversation with one message per line as 'Name: message' (WhatsApp, Instagram or SMS exports work).")
    r = _rep(msgs, rep); names = list(dict.fromkeys(x["who"] for x in msgs))
    R = [i for i, x in enumerate(msgs) if x["who"] == r]; P = [i for i, x in enumerate(msgs) if x["who"] != r]
    rw = sum(len(msgs[i]["text"].split()) for i in R); pw = sum(len(msgs[i]["text"].split()) for i in P)
    talk = round(rw / max(1, rw + pw), 2)
    qs = [(i, s.strip()) for i in R for s in re.findall(r"[^.?!]*\?", msgs[i]["text"])]
    open_q = [q for _, q in qs if re.match(r"^\s*(?:what|how|why|tell me|walk me|where|which)\b", q, re.I)]
    cov = {}
    for k, (qrx, arx) in QUAL.items():
        asked = next((i for i in R if re.search(qrx, msgs[i]["text"], re.I) and "?" in msgs[i]["text"]), None)
        said = next((i for i in P if re.search(arx, msgs[i]["text"], re.I)), None)
        cov[k] = {"asked": asked is not None, "known": said is not None, "at": asked if asked is not None else said}
    covered = [k for k, v in cov.items() if v["asked"] or v["known"]]
    core_ok = all(cov[k]["asked"] or cov[k]["known"] for k in ("situation", "problem", "goals"))
    pitch_at = next((i for i in R if PITCH.search(msgs[i]["text"])), None)
    core_done_at = max([cov[k]["at"] for k in ("situation", "problem", "goals") if cov[k]["at"] is not None] or [10**9])
    early_pitch = pitch_at is not None and (pitch_at < core_done_at or sum(1 for i in P if i < pitch_at) < 2)
    objections = []
    for i in P:
        for kind, rx in OBJ:
            if re.search(rx, msgs[i]["text"], re.I):
                nxt = next((j for j in R if j > i), None)
                handled = nxt is not None and "?" in msgs[nxt]["text"] and not PRESSURE.search(msgs[nxt]["text"])
                objections.append({"kind": kind, "at": i, "said": msgs[i]["text"][:120], "answered_with_question": handled}); break
    last_p = P[-1] if P else -1
    trailing = [i for i in R if i > last_p]
    ghost = {"went_quiet_after": msgs[last_p]["text"][:120] if trailing and last_p >= 0 else None, "follow_ups_after": len(trailing),
             "last_rep_before_silence": msgs[trailing[0]]["text"][:160] if trailing else None}
    walls = [msgs[i]["text"][:80] + "..." for i in R if len(msgs[i]["text"].split()) > 60]
    pressure = [msgs[i]["text"][:100] for i in R if PRESSURE.search(msgs[i]["text"])]
    lat = []
    for i in R:
        prev = i - 1
        if prev >= 0 and msgs[prev]["who"] != r and msgs[i]["ts"] and msgs[prev]["ts"]:
            d = (msgs[i]["ts"] - msgs[prev]["ts"]).total_seconds() / 60
            if 0 <= d < 60 * 24 * 14: lat.append(d)
    med = round(statistics.median(lat), 1) if lat else None
    score, fixes, good = 100, [], []
    if talk > 0.65: score -= 15; fixes.append(f"You did {int(talk*100)}% of the talking. Ask more and say less; aim for under 60%.")
    else: good.append(f"Balanced talk ratio ({int(talk*100)}% you).")
    if len(qs) < 2: score -= 15; fixes.append("Ask more questions. Each reply should end with one question that moves the conversation on.")
    if qs and len(open_q) / len(qs) < 0.4: score -= 5; fixes.append("Most questions were yes/no. Use open questions (what, how, why) to get them talking.")
    miss_core = [k for k in ("situation", "problem", "goals") if k not in covered]
    if miss_core: score -= 8 * len(miss_core); fixes.append("Not uncovered yet: " + ", ".join(m.replace("_", " ") for m in miss_core) + ". Get these before any call ask.")
    else: good.append("Covered situation, problem and goals.")
    miss_more = [k for k in ("budget", "timeline", "decision_maker") if k not in covered]
    if miss_more: score -= 3 * len(miss_more); fixes.append("Still unknown: " + ", ".join(m.replace("_", " ") for m in miss_more) + ". Ask before (or on) the call.")
    if early_pitch: score -= 15; fixes.append("You pitched or asked for the call before you understood their situation, problem and goals. Earn the ask first.")
    elif pitch_at is not None: good.append("Asked for the call after qualifying.")
    if pitch_at is not None and not core_ok: fixes.append("Don't book unqualified calls to hit numbers; they waste closer time and lower show and close rates.")
    if pitch_at is None and core_ok and not trailing: score -= 5; fixes.append("They look qualified but you never invited them to the next step. Make a clear, low-pressure ask.")
    unh = [o for o in objections if not o["answered_with_question"]]
    if unh: score -= 8 * len(unh); fixes.append("Objections answered without a question: " + ", ".join(o["kind"].replace("_", " ") for o in unh) + ". Acknowledge, then ask what's behind it.")
    if 2 <= ghost["follow_ups_after"] <= 3 and ghost["went_quiet_after"] is not None: fixes.append("They went quiet. Send one or two value-first follow-ups over the next week, not 'just checking in'.")
    if ghost["follow_ups_after"] >= 4: score -= 6; fixes.append(f"{ghost['follow_ups_after']} follow-ups with no reply. Stop chasing; send one last useful message and park it.")
    if walls: score -= min(10, 4 * len(walls)); fixes.append(f"{len(walls)} wall-of-text message(s). Keep DMs short: two or three lines.")
    if pressure: score -= 15; fixes.append("Pressure lines found. Remove fake urgency; it breaks trust and platform rules.")
    if med is not None and med > 240: score -= 5; fixes.append(f"Median reply time {med:.0f} min. Faster replies (under an hour in working hours) keep conversations alive.")
    stage = "qualified" if core_ok and not miss_more else ("discovering" if covered else "opening")
    nxt_q = {"situation": "What does your business look like right now?", "problem": "What's the biggest thing getting in the way at the moment?",
             "goals": "Where would you like this to be in six months?", "budget": "Have you set aside a budget to fix this?",
             "timeline": "How soon do you want this sorted?", "decision_maker": "Is anyone else involved in the decision?"}
    want = (miss_core + miss_more)
    next_msg = (f"Thanks for sharing that. {nxt_q[want[0]]}" if want else "Sounds like it could be a fit. Would a short call this week to map out next steps be useful?")
    return {"version": VERSION, "score": max(0, score), "stage": stage, "rep": r, "people": names, "messages": len(msgs), "talk_ratio_rep": talk,
            "questions": len(qs), "open_questions": len(open_q), "coverage": {k: (v["asked"] or v["known"]) for k, v in cov.items()},
            "pitched_at_message": (pitch_at + 1) if pitch_at is not None else None, "early_pitch": early_pitch, "objections": objections, "ghost": ghost,
            "walls_of_text": len(walls), "pressure_lines": pressure, "median_reply_minutes": med, "went_well": good, "fixes": fixes, "next_message": next_msg}

def markdown(a):
    cov = " · ".join(("✅ " if v else "⬜ ") + k.replace("_", " ") for k, v in a["coverage"].items())
    L = [f"## Conversation audit: {a['score']}/100 ({a['stage']})", "", f"{a['messages']} messages · you talked {int(a['talk_ratio_rep']*100)}% · {a['questions']} question{'s' if a['questions'] != 1 else ''} ({a['open_questions']} open)"
         + (f" · median reply {a['median_reply_minutes']:.0f} min" if a["median_reply_minutes"] is not None else ""), "", "**Qualification:** " + cov, ""]
    if a["went_well"]: L += ["**Went well**"] + [f"- {g}" for g in a["went_well"]] + [""]
    if a["fixes"]: L += ["**Fix next time**"] + [f"- {f}" for f in a["fixes"]] + [""]
    if a["objections"]: L += ["**Objections**"] + [f"- {o['kind'].replace('_',' ')}: \"{o['said'][:80]}\" " + ("(answered with a question ✅)" if o["answered_with_question"] else "(not explored ⚠️)") for o in a["objections"]] + [""]
    L += ["**Suggested next message**", f"> {a['next_message']}"]
    return "\n".join(L) + "\n"
