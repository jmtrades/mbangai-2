"""Sales-call review with a MANDATORY consent gate (SPEC_MBANG_v2.md §12 row 11; Junior 21 Oct: go clearly beyond the team's
existing call-review bot). Zero AI: rules over the transcript, scored against the programme's own sales rules with file + line
citations. Model-quality judgement (tone, timing, better lines) "needs AI budget".

Consent first: before ANY recording or transcript is processed (transcribed, scored, stored), a consent record must exist that
names every party, says each one consented, when, and how (verbal on the recording / written / e-sign / form). No valid
consent -> nothing is processed or stored, and the refusal is audited. Withdrawing consent deletes the stored transcript.
Beyond a plain review: the single biggest leak in the call (earliest weak stage, with the lines where it happened), per-rep
trends across calls, and every objection the prospect raised turned into a coaching drill for that rep."""
from . import mbang_method as _mm
import base64, json, os, re, statistics, subprocess, tempfile, time
from pathlib import Path
from . import db, critique, settings
from .runtime import scrub

RB = "Programme rulebook (course)"; SR = "Show Rate & Connection Rate guide (signed)"
def C(q, f="course/rulebook.md", t=RB): return {"file": f, "line": 0, "quote": q, "title": t}
METHODS = {"verbal_on_recording", "written", "e-sign", "form"}
WHISPER_PY = os.environ.get("WHISPER_PY", "/workspace/editor2/.venv/bin/python")
ROOT = Path(__file__).resolve().parent.parent

SCHEMA = """
CREATE TABLE IF NOT EXISTS call_consents(id INTEGER PRIMARY KEY, call_ref TEXT, parties TEXT, recorded_by TEXT, note TEXT, created REAL, withdrawn REAL);
CREATE TABLE IF NOT EXISTS calls(id INTEGER PRIMARY KEY, consent_id INTEGER, call_ref TEXT, rep TEXT, source TEXT, transcript TEXT, result TEXT,
  leak TEXT, overall REAL, created REAL, reviewed_by TEXT, demo INTEGER DEFAULT 1);
CREATE TABLE IF NOT EXISTS drills(id INTEGER PRIMARY KEY, rep TEXT, call_id INTEGER, objection TEXT, drill TEXT, status TEXT DEFAULT 'open', created REAL);
"""
def init():
    for s in SCHEMA.strip().split(";"):
        if s.strip(): db.x(s)

class ConsentError(Exception): pass

# ---------- consent ----------
def record_consent(call_ref, parties, by, note=""):
    call_ref = scrub(str(call_ref or "")).strip()[:80]
    if not call_ref: raise ValueError("name the call (e.g. 'Discovery call, Priya, 21 Oct')")
    if not isinstance(parties, list) or len(parties) < 2: raise ValueError("list every party on the call (at least the rep and the prospect)")
    clean = []
    for p in parties:
        if not isinstance(p, dict): raise ValueError("each party needs a name, how they consented and when (not a bare name)")   # was a 500
        name = scrub(str(p.get("name") or "")).strip()[:80]; method = p.get("method"); at = str(p.get("at") or "").strip()
        if not name: raise ValueError("every party needs a name")
        if p.get("consented") is not True: raise ValueError(f"{name} has not consented: nothing can be processed")
        if method not in METHODS: raise ValueError(f"{name}: say how consent was given ({', '.join(sorted(METHODS))})")
        if not re.match(r"^\d{4}-\d{2}-\d{2}([T ]\d{2}:\d{2}(:\d{2})?)?", at): raise ValueError(f"{name}: say when consent was given (ISO date/time)")
        clean.append({"name": name, "role": scrub(str(p.get("role") or "party"))[:30], "consented": True, "method": method, "at": at})
    cid = db.x("INSERT INTO call_consents(call_ref,parties,recorded_by,note,created) VALUES(?,?,?,?,?)", (call_ref, json.dumps(clean), by, scrub(note)[:300], time.time()))
    db.audit(by, "call_consent_recorded", f"consent:{cid}", f"{call_ref}: {len(clean)} parties"); return cid

def consent(cid):
    r = db.q("SELECT * FROM call_consents WHERE id=?", (cid,), one=True) if cid else None
    if not r:
        return r
    try:
        parties = json.loads(r["parties"] or "[]")
        if not isinstance(parties, list):
            raise ValueError("parties not a list")
        r["parties"] = parties
    except Exception:
        # Corrupt / non-JSON parties (e.g. seed canary text): treat as missing, never 500.
        return None
    return r

def require_consent(cid, by):
    c = consent(cid)
    ok = bool(c) and not c["withdrawn"] and len(c["parties"]) >= 2 and all(p.get("consented") is True and p.get("method") in METHODS and p.get("at") for p in c["parties"])
    if not ok:
        db.audit(by, "call_refused_no_consent", f"consent:{cid}", "nothing processed")
        raise ConsentError("No valid consent from every party on this call, so nothing was processed. Record consent first.")
    return c

def withdraw(cid, by):
    if not consent(cid): raise ValueError("no such consent")
    db.x("UPDATE call_consents SET withdrawn=? WHERE id=?", (time.time(), cid))
    n = db.q("SELECT COUNT(*) n FROM calls WHERE consent_id=?", (cid,), one=True)["n"]
    db.x("UPDATE calls SET transcript=NULL WHERE consent_id=?", (cid,))
    db.audit(by, "call_consent_withdrawn", f"consent:{cid}", f"transcripts deleted from {n} calls"); return {"withdrawn": True, "transcripts_deleted": n}

# ---------- scoring ----------
STAGES = [  # (key, label, rep-side evidence regex, rules from the programme's own sales material)
 ("discovery", "Discovery: their situation, what they've tried, what's in the way",
  r"\b(?:tell me about|what (?:made|brought)|where are you (?:now|at)|what have you tried|how many|what's your|currently|show rate|what happens to)\b",
  [C("On discovery calls with clients already selling high-ticket, ask what happens to leads who don't buy and what their show rate is.")]),
 ("qualification", "Qualification: what matters to them (time or money), decision, certainty",
  r"\b(?:decision|decide|partner|who else|how soon|timeline|ready to|scale of|how important|time or money|feel certain|what would make you)\b",
  [C("Find out whether the prospect values time or money and frame the close around that."), C("Ask what would make the prospect feel certain before you shape the close.")]),
 ("value", "Value: their numbers, the cost of not fixing it, a true matching example",
  r"\b(?:cost you|costing|worth to you|per month|which means|so that|the result|if nothing changes|imagine|example)\b",
  [C("Use their numbers to show the cost of leaving a fixable bottleneck unfixed."), C("State the result, then cite a true example that matches their situation and goal.")]),
 ("objections", "Objections: stay calm, isolate the real one, don't invent new doubts",
  r"\b(?:what part|other than|besides that|is it the|totally fair|that's fair|makes sense|what's holding you|walk me through|what specifically)\b",
  [C("Deal with price objections calmly on the call; don't rush to end the call when price comes up."), C("Do not raise objections or new doubts the prospect has not brought up."),
   C("This text usually results in the real objections or stall coming out", "sops/show_rate_sales_guide.txt", SR)]),
 ("close", "Close: a clear ask with conviction, and what happens next",
  r"\b(?:start today|get started|move forward|ready to begin|shall we|let's get you|next step|onboarding|what happens next|sign up|enrol|enroll|do you want to)\b",
  [C("Close with full conviction in the offer and hold that conviction through objections."), C("Prepare a post-signing roadmap before every sales call so you can explain what happens next.")]),
]
OBJECTIONS = [("think", r"\b(?:think about it|think it over|sleep on it|need to think)\b"), ("price", r"\b(?:price|expensive|afford|budget|too much|investment is)\b"),
              ("partner", r"\b(?:partner|wife|husband|spouse|business partner|ask my)\b"), ("time", r"\b(?:no time|don't have time|too busy|timing|not the right time)\b"),
              ("trust", r"\b(?:not sure (?:it|this) works|tried before|burned before|scam|proof|guarantee)\b")]
ISOLATE = re.compile(STAGES[3][2], re.I)
DRILL = {"price": "Price comes up: stay on the call, ask what part of the investment is the concern, then walk back through their own numbers.",
         "think": "'I need to think about it': ask what specifically they want to think through, then answer that one thing.",
         "partner": "'I need to ask my partner': ask what the partner will want to know, and offer a short call with both of them.",
         "time": "'Not the right time': ask what would need to be true for it to be the right time, and what waiting costs them.",
         "trust": "'Not sure it works for me': ask what would make them feel certain, then give one true matching example (no invented results)."}
REP_RX = re.compile(r"^\s*(closer|rep|setter|coach|me|sales|host)\b", re.I)

def split_turns(t):
    t = re.sub(r"\s+(?=(?:[A-Z][\w .'-]{0,24}):\s)", "\n", t.strip())   # "Closer: ... Prospect: ..." on one line -> one turn per line
    turns = []
    for i, l in enumerate([l for l in t.splitlines() if l.strip()], 1):
        m = re.match(r"^\s*([\w .'-]{1,25}):\s*(.*)$", l)
        who, text = (m.group(1).strip(), m.group(2)) if m else ("?", l.strip())
        turns.append({"n": i, "who": who, "rep": bool(REP_RX.match(who)), "text": text.strip()})
    if turns and not any(x["rep"] for x in turns):   # no labels we recognise: the first speaker is the rep
        first = turns[0]["who"]
        for x in turns: x["rep"] = x["who"] == first
    return turns

def score(transcript):
    turns = split_turns(transcript); rep = [x for x in turns if x["rep"]]; pro = [x for x in turns if not x["rep"]]
    words = sum(len(x["text"].split()) for x in turns) or 1
    stages = []
    for key, label, rx, rules in STAGES:
        hits = [x for x in rep if re.search(rx, x["text"], re.I)]
        sc = min(10, 3 * len(hits) + (1 if hits else 0))
        stages.append({"key": key, "label": label, "score": sc, "lines": [{"line": x["n"], "text": x["text"][:160]} for x in hits[:3]],
                       "rules": [r for r in (critique.resolve(c) for c in rules) if r]})
    objections = []
    for x in pro:
        for k, rx in OBJECTIONS:
            if re.search(rx, x["text"], re.I):
                nxt = next((y for y in rep if y["n"] > x["n"]), None)
                objections.append({"type": k, "line": x["n"], "said": x["text"][:160], "isolated": bool(nxt and ISOLATE.search(nxt["text"])),
                                   "rep_reply_line": nxt and nxt["n"]})
    if any(o["type"] == "price" for o in objections):   # price raised: did the rep stay on the call after it?
        last = max(o["line"] for o in objections if o["type"] == "price")
        if sum(1 for x in rep if x["n"] > last) < 1: objections[-1]["rushed_end"] = True
    talk = round(100 * sum(len(x["text"].split()) for x in rep) / words)
    leak = None
    for s in stages:   # the single biggest leak = the EARLIEST stage below the bar (everything after it rests on it)
        if s["score"] < 4: leak = s; break
    unisolated = [o for o in objections if not o["isolated"]]
    if not leak and unisolated: leak = next(s for s in stages if s["key"] == "objections")
    if not leak and talk > 65: leak = {"key": "talk_share", "label": "Talk share: the rep did most of the talking", "score": None, "lines": [], "rules": []}
    why = None
    if leak:
        why = {"discovery": "The rep pitched before learning the prospect's situation and what they'd tried, so nothing later is tied to them.",
               "qualification": "No read on what matters to the prospect (time or money) or what would make them certain, so the close has nothing to aim at.",
               "value": "Their numbers never turned into the cost of not fixing it, so the price is judged on its own.",
               "objections": f"{len(unisolated)} objection(s) answered without isolating the real one first." if unisolated else "Objections weren't handled.",
               "close": "No clear ask, or no explanation of what happens next.", "talk_share": f"The rep spoke {talk}% of the words."}.get(leak["key"])
    overall = round(statistics.mean(s["score"] for s in stages), 1)
    return {"stages": stages, "overall": overall, "talk_share_pct": talk, "objections": objections,
            "biggest_leak": leak and {"key": leak["key"], "label": leak["label"], "why": why, "lines": leak["lines"], "rules": leak["rules"]},
            "turns": len(turns)}

def drills_for(objs, rep, call_id):
    out = []
    for o in objs:
        d = {"objection": o["type"], "prospect_line": o["line"], "said": o["said"], "drill": DRILL[o["type"]],
             "practice": f"Role-play: your partner says \"{o['said'][:100]}\". Reply in one sentence that isolates the real concern. Repeat 5 times.",
             "target": "Isolate first, answer second." if not o["isolated"] else "You isolated it on the call: now shorten the answer.",
             "rules": [r for r in (critique.resolve(c) for c in STAGES[3][3]) if r]}
        did = db.x("INSERT INTO drills(rep,call_id,objection,drill,created) VALUES(?,?,?,?,?)", (rep, call_id, o["type"], json.dumps(d), time.time()))
        out.append({"id": did, **d})
    return out

def transcribe_audio(data: bytes, name="call.mp3"):
    """Local transcription only (faster-whisper on CPU). Called ONLY after the consent check."""
    if not Path(WHISPER_PY).exists(): raise ValueError("local transcription isn't installed on this server; paste the transcript instead")
    with tempfile.TemporaryDirectory() as tmp:
        f = Path(tmp) / Path(name).name; f.write_bytes(data)
        p = subprocess.run(["nice", "-n", "15", WHISPER_PY, str(ROOT / "scripts" / "transcribe_local.py"), str(f)], capture_output=True, text=True, timeout=3600)
        if p.returncode: raise ValueError("transcription failed")
        return "\n".join(f"Speaker: {l['text']}" for l in json.loads(p.stdout.strip().splitlines()[-1])["lines"])

@_mm.applies(kind='call_review', text='transcript')
def review(consent_id, rep, by, transcript=None, audio_b64=None, audio_name="call.mp3", demo=True, _transcribe=None):
    c = require_consent(consent_id, by)            # FIRST: nothing below runs without valid consent from every party
    rep = scrub(str(rep or "")).strip()[:60] or "rep"
    if audio_b64:
        transcript = (_transcribe or transcribe_audio)(base64.b64decode(audio_b64), audio_name); source = "audio (local transcription)"
    else: source = "transcript"
    transcript = scrub((transcript or "").strip())
    if len(transcript.split()) < 80: raise ValueError("Paste the call transcript (80+ words)")
    res = score(transcript)
    try:   # extra read on the sales-call method principles (sales_line.py); additive field, rules-only
        from . import sales_line
        _t = split_turns(transcript)
        res["sales_line"] = sales_line.score_call([x["text"] for x in _t if x["rep"]], [x["text"] for x in _t if not x["rep"]])
    except Exception: pass
    res["compliance"] = compliance(transcript)
    cid = db.x("INSERT INTO calls(consent_id,call_ref,rep,source,transcript,result,leak,overall,created,reviewed_by,demo) VALUES(?,?,?,?,?,?,?,?,?,?,?)",
               (consent_id, c["call_ref"], rep, source, transcript[:200000], json.dumps(res), (res["biggest_leak"] or {}).get("key"), res["overall"], time.time(), by, int(demo)))
    res["drills"] = drills_for(res["objections"], rep, cid)
    db.x("UPDATE calls SET result=? WHERE id=?", (json.dumps(res), cid))
    try:   # the full review (scorecard, rewritten lines, objection handling, next steps, follow-up draft), personalised to the reviewer's business
        from . import deep_review, mbang
        deep = deep_review.call(transcript, res, mbang._context(by))
    except Exception: deep = None
    if deep: res["deep"] = deep
    ai = None if deep else ai_coach(transcript, res)
    if ai: res["ai_coach"] = ai
    if deep or ai: db.x("UPDATE calls SET result=? WHERE id=?", (json.dumps(res), cid))
    db.audit(by, "call_reviewed", f"call:{cid}", f"consent:{consent_id} rep={rep} overall={res['overall']} leak={(res['biggest_leak'] or {}).get('key')}")
    return {"call_id": cid, "call_ref": c["call_ref"], "rep": rep, "source": source, "consent": {"id": consent_id, "parties": c["parties"]}, **res,
            "ai_slot": ({"status": "active", "what": "Full review: scorecard, rewritten lines, objection handling, next steps"} if res.get("deep") else
                        {"status": "active", "what": "Better lines for the exact moments, each tied to a cited programme rule"} if res.get("ai_coach") else
                        {"status": "inactive", "reason": "needs AI budget", "would_add": "Judge tone and timing, and write better lines for the exact moments."}),
            "note": "Stage scores are rules-only keyword evidence against the programme's own sales rules (cited)" + ("; the full review is an AI pass on those same rules and the sales SOPs (cited)." if res.get("deep") else "; the better lines are an AI pass on those same rules." if res.get("ai_coach") else ", not a judgement of tone.")}

def compliance(transcript):
    """Rep lines that make a promise the programme never allows on a call (guarantees, income claims, deceptive urgency). Rules-only."""
    from . import guardrails
    out = []
    for x in split_turns(transcript):
        if not x["rep"]: continue
        for f in guardrails.scan(x["text"]):
            if f["group"] in ("claims", "deception"): out.append({"line": x["n"], "said": x["text"][:200], "rule": f["rule"]})
        if re.search(r"\bguarantee[ds]?\b", x["text"], re.I) and not any(o["line"] == x["n"] for o in out):
            out.append({"line": x["n"], "said": x["text"][:200], "rule": "guaranteed result promised on the call"})
    return out

def ai_coach(transcript, res):
    """AI pass (when the model is available): up to three exact moments, the line the rep could have said, and the programme rule behind it ([R#]).
    Better lines are screened by the same guardrails as everything else; any that make a claim are dropped."""
    from . import llm, tools, guardrails, voice_style
    if not llm.available(): return None
    rules, seen = [], set()
    for st in res.get("stages", []):
        for ru in st.get("rules", []):
            if ru["quote"] not in seen: seen.add(ru["quote"]); rules.append(ru)
    rules = rules[:10]
    if not rules: return None
    rtxt = "\n".join(f"[R{i}] {ru['quote']}" for i, ru in enumerate(rules, 1))
    try:
        out, _ = llm.chat(tools.persona("coach") + "\nYou are reviewing a recorded sales call (both parties consented) for the rep. Use ONLY the RULES given and cite them as [R#]. "
                          "Pick the 2-3 moments that cost the most (prefer the biggest leak, unhandled objections and any guarantee or price said too early). For each: the transcript line "
                          "number, what was said, the line the rep could have said instead (natural spoken words, no guarantees, no income claims, no price), and why with [R#]. "
                          "Then one sentence on tone and pace. Return JSON {\"moments\":[{\"line\":int,\"said\":str,\"better\":str,\"why\":str}],\"tone\":str}",
                          f"TRANSCRIPT (numbered turns):\n" + "\n".join(f"{x['n']}. {x['who']}: {x['text']}" for x in split_turns(transcript))[:6000] +
                          f"\n\nBIGGEST LEAK: {(res.get('biggest_leak') or {}).get('label')}\nCOMPLIANCE FLAGS: {json.dumps(res.get('compliance', []))[:600]}\n\nRULES:\n{rtxt}",
                          json_mode=True, max_tokens=700, temperature=0.2)
    except Exception:
        return None
    moments = []
    for m in (out.get("moments") or [])[:3]:
        if not isinstance(m, dict) or not m.get("better"): continue
        better = voice_style.depersonalise(str(m["better"]))[:300]
        if [f for f in guardrails.scan(better) if f["group"] in ("claims", "deception", "pricing")]: continue
        refs = sorted({int(n) for n in re.findall(r"\[R(\d+)\]", str(m.get("why", ""))) if 0 < int(n) <= len(rules)})
        moments.append({"line": m.get("line"), "said": str(m.get("said", ""))[:200], "better": better, "why": re.sub(r"\[R\d+\]", "", str(m.get("why", ""))).strip()[:300],
                        "rules": [rules[n - 1] for n in refs]})
    if not moments: return None
    return {"moments": moments, "tone": voice_style.depersonalise(str(out.get("tone") or ""))[:300]}

def rep_trends(rep=None):
    rows = db.q("SELECT id, rep, overall, leak, result, created FROM calls" + (" WHERE rep=?" if rep else "") + " ORDER BY id", (rep,) if rep else ())
    by = {}
    for r in rows: by.setdefault(r["rep"], []).append(r)
    out = []
    for name, cs in by.items():
        st = {k: [json.loads(c["result"])["stages"][i]["score"] for c in cs] for i, (k, *_r) in enumerate(STAGES)}
        recent, early = cs[-3:], cs[:-3] or cs[:1]
        leaks = [c["leak"] for c in cs if c["leak"]]
        out.append({"rep": name, "calls": len(cs), "avg_overall": round(statistics.mean(c["overall"] for c in cs), 1),
                    "trend": round(statistics.mean(c["overall"] for c in recent) - statistics.mean(c["overall"] for c in early), 1) if len(cs) > 1 else 0,
                    "stage_avg": {k: round(statistics.mean(v), 1) for k, v in st.items()}, "most_common_leak": max(set(leaks), key=leaks.count) if leaks else None,
                    "open_drills": db.q("SELECT COUNT(*) n FROM drills WHERE rep=? AND status='open'", (name,), one=True)["n"],
                    "series": [{"call_id": c["id"], "overall": c["overall"], "at": c["created"]} for c in cs[-12:]]})
    return sorted(out, key=lambda x: x["avg_overall"])

def list_drills(rep=None, status="open"):
    rows = db.q("SELECT * FROM drills WHERE status=?" + (" AND rep=?" if rep else "") + " ORDER BY id DESC LIMIT 200", (status, rep) if rep else (status,))
    for r in rows: r["drill"] = json.loads(r["drill"])
    return rows

def done_drill(did, by): db.x("UPDATE drills SET status='done' WHERE id=?", (did,)); db.audit(by, "drill_done", f"drill:{did}")
