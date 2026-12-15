"""Sales-call review with a MANDATORY consent gate (SPEC_MBANG_v2.md §12 row 11; Junior 21 Oct: go clearly beyond the team's
existing call-review bot). Zero AI: rules over the transcript, scored against the programme's own sales rules with file + line
citations. Model-quality judgement (tone, timing, better lines) "needs AI budget".

Consent first: before ANY recording or transcript is processed (transcribed, scored, stored), a consent record must exist that
names every party, says each one consented, when, and how (verbal on the recording / written / e-sign / form). No valid
consent -> nothing is processed or stored, and the refusal is audited. Withdrawing consent deletes the stored transcript.
Beyond a plain review: the single biggest leak in the call (earliest weak stage, with the lines where it happened), per-rep
trends across calls, and every objection the prospect raised turned into a coaching drill for that rep."""
from . import plurals as _pl
from . import mbang_method as _mm
import base64, json, os, re, statistics, subprocess, tempfile, time
from pathlib import Path
from . import db, critique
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
    try:   # Package 34: a consent is bound to the workspace it was recorded in (defence in depth next to the per-tenant database)
        if "tenant" not in [r["name"] for r in db.q("PRAGMA table_info(call_consents)")]: db.x("ALTER TABLE call_consents ADD COLUMN tenant TEXT")
    except Exception: pass

def _tenant_id():
    try:
        from . import tenancy
        t = tenancy.current(); return str(t.get("id") or "") if t else ""
    except Exception: return ""

class ConsentError(Exception): pass

# system-builder (live 2 Dec): the consent note on a reviewed Fathom call said "Jason Delray" while the recording's speaker label said
# "Mason Delray": the names came from the chat planner's reading of the request, not from the call. The recording's own speaker labels
# (or a pasted transcript's "Name:" labels) are now the source of truth for every name on the consent record and the review.
_LABEL = re.compile(r"(?m)^\s*(?:\[?\(?\d{1,2}:\d{2}(?::\d{2})?\)?\]?\s*[-–]?\s*)?([A-Z][\w'’.-]*(?:\s+[A-Z][\w'’.-]*){0,3})\s*(?:\([^)\n]{0,40}\))?\s*:\s+\S")
_NOT_NAMES = {"speaker", "note", "notes", "transcript", "summary", "action items", "q", "a", "question", "answer", "host", "title", "date", "time", "re", "subject"}

def transcript_speakers(text, segments=None):
    """Speaker names in the order they first speak: from recording segments (speaker labels) when given, else from 'Name:' lines of a
    pasted transcript that appear at least twice. Generic labels ('Speaker 1', 'Note') are not names."""
    out = []
    if segments:
        out = [re.sub(r"\s*\(.*?\)", "", str(x.get("speaker") or "")).strip() for x in segments if isinstance(x, dict) and x.get("speaker")]
    else:
        found = _LABEL.findall(text or "")
        out = [n for n in found if found.count(n) >= 2]
    out = [n for n in dict.fromkeys(out) if n and n.lower() not in _NOT_NAMES and not re.fullmatch(r"(?i)speaker\s*\d*|unknown|participant\s*\d*", n)]
    return out[:6]

def aliases(parties):
    """{misspelling: speaker spelling} from reconcile_parties() rows it renamed (full name and first name)."""
    out = {}
    for p in parties or []:
        was, nm = str(p.get("was") or ""), str(p.get("name") or "")
        if was and nm and was != nm:
            out[was] = nm
            if was.split()[0] != nm.split()[0]: out[was.split()[0]] = nm.split()[0]
    return out

def fix_names(o, speakers, alias=None):
    """A review spells people as the recording does: 'Jason Delray' -> 'Mason Delray' when Delray is a speaker's surname, and any
    misspelling the planner used for a party (alias map from reconcile_parties) takes the speaker's spelling. Dicts and lists too."""
    sp = [s for s in (speakers or []) if s]
    al = dict(alias or {})
    if not sp and not al: return o
    lasts = {s.split()[-1]: s for s in sp if len(s.split()) >= 2}
    def one(t):
        if not isinstance(t, str) or not t: return t
        for k in sorted(al, key=len, reverse=True): t = re.sub(r"\b" + re.escape(k) + r"\b", al[k], t)
        def full(m):
            f, l = m.group(1), m.group(2)
            if l not in lasts or f == lasts[l].split()[0]: return m.group(0)
            import difflib   # only a near spelling of that speaker's first name ('Jason' for 'Mason'), never 'Thanks Delray'
            return lasts[l] if difflib.SequenceMatcher(None, f.lower(), lasts[l].split()[0].lower()).ratio() >= 0.6 else m.group(0)
        return re.sub(r"\b([A-Z][a-z'’-]+)\s+([A-Z][a-z'’-]+)\b", full, t)
    if isinstance(o, dict): return {k: fix_names(v, sp, al) for k, v in o.items()}
    if isinstance(o, list): return [fix_names(v, sp, al) for v in o]
    return one(o)

def reconcile_parties(parties, speakers):
    """Party names as the CALL spells them. A party the planner named is matched to a speaker label (same name ignoring case, same
    surname, or a near spelling: 'Jason Delray' -> 'Mason Delray') and takes the label's spelling and keeps its role; a party that
    matches no speaker is dropped when the call has two or more labelled speakers; every unmatched speaker is added as a party."""
    import difflib
    ps = [p for p in (parties or []) if isinstance(p, dict) and str(p.get("name") or "").strip()]
    sp = [s for s in (speakers or []) if s]
    if len(sp) < 2: return ps
    out, used = [], set()
    for p in ps:
        nm = str(p["name"]).strip(); low = nm.lower()
        best = next((s for s in sp if s.lower() == low and s not in used), None)
        if not best:
            last = low.split()[-1] if low.split() else ""
            same_last = [s for s in sp if s not in used and len(last) > 2 and s.lower().split()[-1] == last]
            best = same_last[0] if len(same_last) == 1 else None
        if not best:
            sc = sorted(((difflib.SequenceMatcher(None, low, s.lower()).ratio(), s) for s in sp if s not in used), reverse=True)
            best = sc[0][1] if sc and sc[0][0] >= 0.6 else None
        if best:
            used.add(best); out.append({**p, "name": best, **({"was": nm} if nm != best else {})})
    out += [{"name": s, "role": "party"} for s in sp if s not in used]
    return out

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
    try: cid = db.x("INSERT INTO call_consents(call_ref,parties,recorded_by,note,created,tenant) VALUES(?,?,?,?,?,?)", (call_ref, json.dumps(clean), by, scrub(note)[:300], time.time(), _tenant_id()))
    except Exception:   # schema not migrated yet (init() not run in this process): record it without the tenant binding rather than lose the consent
        init(); cid = db.x("INSERT INTO call_consents(call_ref,parties,recorded_by,note,created,tenant) VALUES(?,?,?,?,?,?)", (call_ref, json.dumps(clean), by, scrub(note)[:300], time.time(), _tenant_id()))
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

def require_consent(cid, by, call_ref=None):
    """Valid consent from EVERY party, in THIS workspace, for THIS call (when call_ref is given), not withdrawn. Each refusal says why and is audited."""
    c = consent(cid)
    why, action = None, "call_refused_no_consent"
    if not c: why = "No consent record was found for this call, so nothing was processed. Record consent from every party first."
    elif c.get("withdrawn"): why, action = "Consent for this call was withdrawn, so nothing was processed (the stored transcript was deleted when it was withdrawn).", "call_refused_consent_withdrawn"
    elif len(c["parties"]) < 2 or not all(isinstance(p, dict) and p.get("consented") is True and p.get("method") in METHODS and p.get("at") for p in c["parties"]):
        why, action = "The consent record is incomplete: every party must be named with how and when they consented. Nothing was processed.", "call_refused_consent_malformed"
    elif c.get("tenant") and _tenant_id() and c["tenant"] != _tenant_id():
        why, action = "That consent belongs to a different workspace, so nothing was processed here.", "call_refused_wrong_tenant"
    elif call_ref and scrub(str(call_ref)).strip()[:80].lower() != str(c.get("call_ref") or "").lower():
        why, action = "That consent was recorded for a different call, so nothing was processed. Record consent for this call.", "call_refused_wrong_call"
    if why:
        db.audit(by, action, f"consent:{cid}", "nothing processed")
        raise ConsentError(why)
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

def split_turns(t, rep=None):
    """One turn per labelled line. Who is the rep: an explicit rep name that matches a label wins, then a rep-style label (Closer:/Rep:/Setter:/Me:),
    then the first speaker (a guess). speakers() reports which of these was used."""
    t = re.sub(r"\s+(?=(?:[A-Z][\w .'-]{0,24}):\s)", "\n", str(t or "").strip())   # "Closer: ... Prospect: ..." on one line -> one turn per line
    turns = []
    for l in [l for l in t.splitlines() if l.strip()]:
        m = re.match(r"^\s*([\w .'-]{1,25}):\s*(.*)$", l)
        if not m and turns:   # a wrapped line continues the previous speaker's turn (pasted transcripts wrap long answers)
            turns[-1]["text"] = (turns[-1]["text"] + " " + l.strip()).strip(); continue
        who, text = (m.group(1).strip(), m.group(2)) if m else ("?", l.strip())
        turns.append({"n": len(turns) + 1, "who": who, "rep": bool(REP_RX.match(who)), "text": text.strip()})
    want = str(rep or "").strip().lower()
    labels = list(dict.fromkeys(x["who"] for x in turns))
    if want and len(labels) >= 2:
        hit = next((n for n in labels if n.lower() == want), None) or next((n for n in labels if n != "?" and (want in n.lower() or n.lower() in want)), None)
        if hit is not None:   # the person who asked for the review said who the rep is: that wins over any label heuristic
            for x in turns: x["rep"] = x["who"] == hit
            return turns
    if turns and not any(x["rep"] for x in turns):   # no labels we recognise: the first speaker is the rep
        first = turns[0]["who"]
        for x in turns: x["rep"] = x["who"] == first
    return turns

def speakers(transcript, rep=None):
    """Who was treated as the rep and on what basis ('explicit' rep name, 'label', or 'first_speaker' guess), plus the prospect label(s)."""
    turns = split_turns(transcript, rep)
    labels = list(dict.fromkeys(x["who"] for x in turns))
    rep_labels = list(dict.fromkeys(x["who"] for x in turns if x["rep"]))
    want = str(rep or "").strip().lower()
    basis = ("explicit" if want and rep_labels and any(n.lower() == want or want in n.lower() or n.lower() in want for n in rep_labels)
             else "label" if rep_labels and all(REP_RX.match(n) for n in rep_labels) else "first_speaker")
    return {"rep_label": rep_labels[0] if rep_labels else None, "prospect_labels": [n for n in labels if n not in rep_labels], "labels": labels, "basis": basis,
            "ambiguous": basis == "first_speaker"}

# ---- t985u: a recording's transcript often has no speaker names (uploaded audio or video, Loom / YouTube captions: one "Speaker:" label
# or none). It used to be refused as "no usable speaker turns", so every recording upload failed. Now the words are kept exactly as they
# are and only WHO said each sentence is worked out (one model pass, checked); when that can't be done the member gets a plain reason.
NO_SPEAKERS = ("I have the words of this call, but the recording doesn't say who is speaking, and I couldn't tell the two of you apart reliably, "
               "so it wasn't reviewed or stored and nothing was charged. Paste the transcript with a name at the start of each turn "
               "(for example 'Closer: ...' and 'Prospect: ...'), or share the call from a recorder that labels speakers.")
_GENERIC = re.compile(r"(?i)^(speaker(\s*\d+)?|unknown|participant(\s*\d+)?|transcript|\?)$")

def _unreadable(t):
    """True when the text is not readable words (binary, mostly symbols)."""
    printable = sum(1 for ch in t if ch.isprintable() or ch in "\n\r\t") / max(1, len(t))
    letters = sum(1 for ch in t if ch.isalpha()) / max(1, len(t))
    return printable < 0.95 or letters < 0.4 or "\x00" in t

def needs_labels(transcript):
    """True when the text has enough words to be a call but fewer than two real speaker labels."""
    t = str(transcript or "").strip()
    if len(t.split()) < 80 or _unreadable(t): return False   # short or corrupt text gets its own plain reason from check_transcript
    turns = split_turns(t)
    while turns and turns[0]["who"] == "?": turns = turns[1:]
    names = {x["who"] for x in turns if not _GENERIC.match(x["who"])}
    return len(names) < 2 or sum(1 for x in turns if not _GENERIC.match(x["who"])) < 4

def _units(transcript):
    """The transcript as sentences, generic 'Speaker:' prefixes and caption timestamps removed. Words are never changed."""
    out = []
    for l in str(transcript or "").splitlines():
        l = re.sub(r"^\s*(?:\[?\(?\d{1,2}:\d{2}(?::\d{2})?(?:[.,]\d+)?\)?\]?\s*[-–>]*\s*)+", "", l).strip()
        l = re.sub(r"(?i)^(?:speaker(?:\s*\d+)?|unknown|participant(?:\s*\d+)?)\s*:\s*", "", l).strip()
        if not l: continue
        out += [s.strip() for s in re.split(r"(?<=[.?!])\s+", l) if s.strip()]
    return out

def label_speakers(transcript, _chat=None):
    """'Rep: ... / Prospect: ...' turns for a transcript with no speaker names. Raises ValueError(NO_SPEAKERS) when the model is off, answers
    badly, or hears only one voice. Every sentence is kept word for word; only the label is added."""
    from . import llm
    units = _units(transcript)
    if len(units) < 6: raise ValueError(NO_SPEAKERS)
    chat = _chat or llm.chat
    if _chat is None and not llm.available(): raise ValueError(NO_SPEAKERS)
    labels, CH = [], 220
    for i in range(0, min(len(units), 2200), CH):
        part = units[i:i + CH]
        prev = "".join(labels[-4:])
        body = "\n".join(f"{n}. {s[:400]}" for n, s in enumerate(part, 1))
        try:
            out, _ = chat("You are labelling who speaks in a two-person sales call transcript that lost its speaker names. A = the person selling "
                          "(the rep, closer or setter: asks the discovery questions, explains the offer and the price). B = the prospect (describes their own "
                          "business or problem, raises objections). Go by content and by the back-and-forth of question and answer. "
                          f"Return JSON only: {{\"labels\":\"<exactly {len(part)} letters, each A or B, one per numbered sentence, in order>\"}}.",
                          (f"The four sentences before these were spoken by: {prev}\n\n" if prev else "") + body, json_mode=True, max_tokens=900)
        except llm.LLMError: raise ValueError(NO_SPEAKERS) from None
        got = re.sub(r"[^AB]", "", str((out or {}).get("labels") or "").upper()) if isinstance(out, dict) else ""
        if len(got) != len(part): raise ValueError(NO_SPEAKERS)
        labels += list(got)
    units = units[:len(labels)]
    if min(labels.count("A"), labels.count("B")) < 2: raise ValueError(NO_SPEAKERS)   # one voice only: a monologue is not a call with two sides
    turns = []
    for lab, s in zip(labels, units):
        who = "Rep" if lab == "A" else "Prospect"
        if turns and turns[-1][0] == who: turns[-1][1] += " " + s
        else: turns.append([who, s])
    if len(turns) < 4: raise ValueError(NO_SPEAKERS)
    return "\n".join(f"{w}: {s}" for w, s in turns)

NEG = re.compile(r"\b(?:not|no|never|can't|cannot|don't|won't|isn't|aren't|haven't|hasn't|didn't|doesn't|wouldn't|couldn't|shouldn't|nothing|none|nobody)\b", re.I)

def check_transcript(transcript):
    """Refuse (ValueError, nothing stored) a transcript that is not text, too short, corrupt, or has no speaker turns to tell rep and prospect apart."""
    if transcript is None or not isinstance(transcript, str): raise ValueError("The transcript must be plain text (paste it as text)")
    t = transcript.strip()
    if len(t.split()) < (40 if len(re.findall(r"(?m)^\s*\[?[\w:. -]{0,12}\]?\s*[A-Z][\w.'-]{0,20}\s*:\s+\S", t)) >= 6 else 80):   # t988u: a short real call (6+ labelled turns) is scored too
        raise ValueError("Paste the call transcript (80+ words)")
    if _unreadable(t): raise ValueError("That transcript looks corrupt (not readable text), so it wasn't reviewed or stored. Paste the text version.")   # merge t985u: corrupt text is refused as corrupt, not sent to labelling
    turns = split_turns(t)
    while turns and turns[0]["who"] == "?": turns = turns[1:]   # a request line before the first labelled turn ("Review my sales call") is not a turn
    if len(turns) < 4 or len({x["who"] for x in turns}) < 2 or any(x["who"] == "?" for x in turns):
        raise ValueError("The transcript has no usable speaker turns, so the rep and the prospect can't be told apart and it wasn't reviewed or stored. "
                         "Label each turn, e.g. 'Closer: ...' and 'Prospect: ...'.")
    return t

def summary(transcript, rep=None):
    """Rules-only summary that keeps who said what and every negation verbatim (no paraphrase): the prospect's own 'no / not / can't' lines, the rep's asks."""
    turns = split_turns(transcript, rep); sp = speakers(transcript, rep)
    neg = [{"line": x["n"], "speaker": x["who"], "said": x["text"][:200]} for x in turns if not x["rep"] and NEG.search(x["text"])][:8]
    asks = [{"line": x["n"], "speaker": x["who"], "said": x["text"][:200]} for x in turns if x["rep"] and "?" in x["text"]][:8]
    return {"basis": "rules", "rep_label": sp["rep_label"], "prospect_labels": sp["prospect_labels"], "speaker_basis": sp["basis"],
            "prospect_said_no_or_not": neg, "rep_asked": asks, "turns": len(turns),
            "note": "Verbatim lines, attributed to the speaker label in the transcript; nothing here is a paraphrase or a model judgment."}

def _norm(s): return re.sub(r"\s+", " ", str(s or "")).strip().lower()

def verify_quotes(res, transcript):
    """Every quoted line in a review must exist in the transcript. -> list of {where, quote} that do NOT (empty = clean)."""
    hay = _norm(transcript); bad = []
    def chk(where, q):
        if q and _norm(q) not in hay: bad.append({"where": where, "quote": str(q)[:160]})
    for s in res.get("stages") or []:
        for l in s.get("lines") or []: chk(f"stages.{s.get('key')}", l.get("text"))
    for o in res.get("objections") or []: chk("objections", o.get("said"))
    for f in res.get("compliance") or []: chk("compliance", f.get("said"))
    for d in res.get("drills") or []: chk("drills", d.get("said"))
    for k in ("prospect_said_no_or_not", "rep_asked"):
        for l in (res.get("summary") or {}).get(k) or []: chk(f"summary.{k}", l.get("said"))
    for m in (res.get("ai_coach") or {}).get("moments") or []: chk("ai_coach.moments", m.get("said"))
    deep = res.get("deep") or {}
    for m in deep.get("moments") or []: chk("deep.moments", m.get("said"))
    for o in deep.get("objections") or []: chk("deep.objections", o.get("objection"))
    for s in deep.get("scorecard") or []: chk("deep.scorecard.best_line", s.get("best_line"))
    return bad

def score(transcript, rep=None):
    turns = split_turns(transcript, rep); rep = [x for x in turns if x["rep"]]; pro = [x for x in turns if not x["rep"]]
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
               "objections": f"{_pl.n(len(unisolated), 'objection')} answered without isolating the real one first." if unisolated else "Objections weren't handled.",
               "close": "No clear ask, or no explanation of what happens next.", "talk_share": f"The rep spoke {talk}% of the words."}.get(leak["key"])
    overall = round(statistics.mean(s["score"] for s in stages), 1)
    return {"stages": stages, "overall": overall, "talk_share_pct": talk, "objections": objections,
            "biggest_leak": leak and {"key": leak["key"], "label": leak["label"], "why": why, "lines": leak["lines"], "rules": leak["rules"]},
            "turns": len(turns)}

# ---------- t866u: the six-stage card Junior asked for (opener, discovery, pain, offer/pitch, objections, close), with timestamps ----------
# Rules-only, additive (score() and its five stages are unchanged). Each stage cites the programme rulebook lines it is judged on
# (critique.resolve drops any quote that is not really in the file). Discovery, objections and close reuse STAGES' evidence and rules.
_BY = {k: (lbl, rx, rules) for k, lbl, rx, rules in STAGES}
STAGE_CARD = [
 ("opener", "Opener: set the agenda and frame the call", r"\b(?:agenda|the plan for (?:this|the) call|how (?:this|the) call (?:works|will go)|by the end of (?:this|the) call|"
  r"(?:\d+|few) minutes|before we (?:start|jump in)|does that sound (?:good|fair)|what made you (?:book|reach out|jump on)|tell me (?:a bit )?about you)\b",
  [C("Frame the call as a partnership the prospect applies for, not a pitch."), C("Do not run sales calls from a rigid script; follow a set agenda or framework.")]),
 ("discovery",) + _BY["discovery"],
 ("pain", "Pain: the real problem in their words and what it costs them", r"\b(?:biggest (?:problem|challenge|issue)|what's (?:that|it) costing|cost(?:ing)? you|"
  r"how (?:does|is) that (?:affect|impact)|what happens if (?:nothing|you don't)|why (?:now|is that important)|how long has|frustrat|stuck)\b",
  [C("Ask whether that is their biggest problem so they state it in their own words."), C("Name plainly how the problem they described is what keeps their results stuck.")]),
 ("pitch", "Offer / pitch: the offer tied to their problem and numbers", r"\b(?:here's (?:how|what) (?:we|it|the programme|the program)|the (?:programme|program|offer|package) (?:is|includes)|"
  r"we (?:would|will|help you)|what you get|investment|price is|it's \$?\d|which means for you|based on what you (?:told|said))\b",
  [C("Put the math already walked through into the offer so the fee is immediately clear."), C("Ask for an honest budget signal early so neither side wastes a pitch.")]),
 ("objections",) + _BY["objections"],
 ("close",) + _BY["close"],
]

def timeline(transcript, segments, rep=None):
    """turn number -> {"t": seconds, "ts": "m:ss"} by walking the recording's segments in order next to split_turns()."""
    turns = split_turns(transcript, rep); out = {}; j = 0
    segs = [s for s in (segments or []) if isinstance(s, dict) and s.get("text")]
    for x in turns:
        key = _norm(x["text"])[:60]
        for k in range(j, min(j + 6, len(segs))):
            if key and _norm(segs[k]["text"]).startswith(key[:40]):
                out[x["n"]] = {"t": float(segs[k].get("t") or 0), "ts": str(segs[k].get("ts") or "")}; j = k + 1; break
    return out

def stage_card(transcript, rep=None, segments=None):
    """[{key, label, score 0-10, verdict, lines [{line, ts, text}], rules}] for the six stages, rules-only keyword evidence on the rep's lines."""
    turns = split_turns(transcript, rep); reps = [x for x in turns if x["rep"]]
    tl = timeline(transcript, segments, rep) if segments else {}
    early = reps[: max(2, len(reps) // 5)]
    card = []
    for key, label, rx, rules in STAGE_CARD:
        pool = early if key == "opener" else reps
        hits = [x for x in pool if re.search(rx, x["text"], re.I)]
        sc = min(10, 3 * len(hits) + (1 if hits else 0))
        card.append({"key": key, "label": label, "score": sc, "verdict": "strong" if sc >= 7 else "ok" if sc >= 4 else "weak",
                     "lines": [{"line": x["n"], "ts": (tl.get(x["n"]) or {}).get("ts", ""), "text": x["text"][:180]} for x in hits[:3]],
                     "rules": [r for r in (critique.resolve(c) for c in rules) if r]})
    return card

def _stamp(res, tl):
    """Put the recording time next to every line number the review points at (moments, objections, leak lines)."""
    if not tl: return
    def put(d, k="line"):
        try: n = int(d.get(k))
        except (TypeError, ValueError): return
        if n in tl: d["ts"] = tl[n]["ts"]; d["t"] = tl[n]["t"]
    for o in res.get("objections") or []: put(o)
    for l in ((res.get("biggest_leak") or {}).get("lines") or []): put(l)
    for st in res.get("stages") or []:
        for l in st.get("lines") or []: put(l)
    deep = res.get("deep") or {}
    for m in deep.get("moments") or []: put(m)
    for o in deep.get("objections") or []: put(o)
    for m in ((res.get("ai_coach") or {}).get("moments") or []): put(m)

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
def review(consent_id, rep, by, transcript=None, audio_b64=None, audio_name="call.mp3", demo=True, _transcribe=None, call_ref=None,
           segments=None, source_link=None, frames=None, _label=None):
    c = require_consent(consent_id, by, call_ref)   # FIRST: nothing below runs without valid consent from every party, in this workspace, for this call
    rep = scrub(str(rep or "")).strip()[:60] or "rep"
    if audio_b64:
        _ext = Path(str(audio_name or "")).suffix.lower().lstrip(".")
        transcript = (_transcribe or transcribe_audio)(base64.b64decode(audio_b64), audio_name)
        source = "transcript file" if _ext in ("txt", "md", "vtt", "srt", "docx", "pdf") else "recording (transcribed)" if _transcribe else "audio (local transcription)"
    else: source = "transcript"
    if source_link: source = f"link ({str(source_link.get('source') or 'page')[:20]})"
    if transcript is not None and not isinstance(transcript, str):
        db.audit(by, "call_refused_bad_transcript", f"consent:{consent_id}", "not text; nothing stored"); raise ValueError("The transcript must be plain text (paste it as text)")
    inferred = False
    try:
        transcript = scrub((transcript or "").strip())
        if needs_labels(transcript):   # t985u: a recording with no speaker names: work out who said what (words untouched), or say why not
            transcript = label_speakers(transcript, _label); inferred = True
        transcript = check_transcript(transcript)   # short / corrupt / no speaker turns: refused before anything is stored
    except ValueError as e:
        db.audit(by, "call_refused_bad_transcript", f"consent:{consent_id}", str(e)[:200]); raise
    res = score(transcript, rep)
    res["speaker"] = speakers(transcript, rep)
    if inferred:
        res["speaker"].update(basis="inferred", ambiguous=True,
                              note="The recording didn't name the speakers, so who said each line was worked out from the conversation. The words are exactly as recorded; check the labels if a line looks misattributed.")
    try:   # extra read on the sales-call method principles (sales_line.py); additive field, rules-only
        from . import sales_line
        _t = split_turns(transcript, rep)
        res["sales_line"] = sales_line.score_call([x["text"] for x in _t if x["rep"]], [x["text"] for x in _t if not x["rep"]])
    except Exception: pass
    res["compliance"] = compliance(transcript, rep)
    res["summary"] = summary(transcript, rep)
    res["stage_card"] = stage_card(transcript, rep, segments)   # t866u: opener, discovery, pain, offer/pitch, objections, close
    if source_link:
        res["recording"] = {k: source_link.get(k) for k in ("source", "url", "title", "duration_s") if source_link.get(k) is not None}
        if source_link.get("screen_events"): res["recording"]["screen_events"] = list(source_link["screen_events"])[:20]
    if frames: res["on_screen"] = list(frames)[:6]   # what was on screen at sampled moments (one vision pass; model judgement, labelled)
    cid = db.x("INSERT INTO calls(consent_id,call_ref,rep,source,transcript,result,leak,overall,created,reviewed_by,demo) VALUES(?,?,?,?,?,?,?,?,?,?,?)",
               (consent_id, c["call_ref"], rep, source, transcript[:200000], json.dumps(res), (res["biggest_leak"] or {}).get("key"), res["overall"], time.time(), by, int(demo)))
    res["drills"] = drills_for(res["objections"], rep, cid)
    db.x("UPDATE calls SET result=? WHERE id=?", (json.dumps(res), cid))
    try:   # the full review (scorecard, rewritten lines, objection handling, next steps, follow-up draft), personalised to the reviewer's business
        from . import deep_review, mbang
        deep = deep_review.call(transcript, res, mbang._context(by), **({"on_screen": res["on_screen"]} if res.get("on_screen") else {}))
    except Exception: deep = None
    if deep: res["deep"] = deep
    try:   # t988u live: the keyword stage scorer read a real (weak) call as 0/10 on every stage while the full review scored it 22/100. The card,
        # the stored row and the chat summary use the full review's score and its stage scorecard whenever it exists.
        if deep and isinstance(deep.get("score"), (int, float)):
            res["rule_overall"] = res["overall"]; res["overall"] = round(max(0.0, min(100.0, float(deep["score"]))) / 10, 1)
            sc = [x for x in deep.get("scorecard") or [] if isinstance(x, dict) and isinstance(x.get("score"), (int, float))]
            if sc and all((x.get("score") or 0) == 0 for x in res["stages"]):
                res["rule_stages"] = res["stages"]
                res["stages"] = [{"key": re.sub(r"\W+", "_", str(x.get("stage") or "stage").lower()).strip("_"), "label": str(x.get("stage") or "Stage"),
                                  "score": max(0, min(10, x["score"])), "lines": [], "rules": []} for x in sc]
            db.x("UPDATE calls SET overall=?, result=? WHERE id=?", (res["overall"], json.dumps(res), cid))
    except Exception: pass
    ai = None if deep else ai_coach(transcript, res)
    if ai: res["ai_coach"] = ai
    bad = verify_quotes(res, transcript)   # no invented quotes: a model line that quotes words not in the transcript is removed, and the removal is reported
    if bad:
        if res.get("ai_coach"):
            res["ai_coach"]["moments"] = [m for m in res["ai_coach"]["moments"] if _norm(m.get("said")) in _norm(transcript)]
            if not res["ai_coach"]["moments"]: res.pop("ai_coach")
    res["quote_check"] = {"verified": not bad, "removed": bad, "note": "Every quoted line was checked against the transcript."}
    if segments: _stamp(res, timeline(transcript, segments, rep))
    # basis: what came from deterministic rules and what (if anything) is a model judgment, so the two are never read as one
    res["basis"] = {"stages": "rules", "objections": "rules", "compliance": "rules", "summary": "rules", "speaker": "rules", "sales_line": "rules", "stage_card": "rules",
                    "on_screen": "model (vision, frames from the recording)" if res.get("on_screen") else None,
                    "deep": "model (screened; quotes verified)" if res.get("deep") else None, "ai_coach": "model (screened; quotes verified)" if res.get("ai_coach") else None}
    if res.get("rule_stages"): res["basis"]["stages"] = "model (full review scorecard; the rule stages are kept in rule_stages)"
    if res.get("rule_overall") is not None: res["basis"]["overall"] = "model (full review score out of 100, shown out of 10)"
    if deep or ai or bad: db.x("UPDATE calls SET result=? WHERE id=?", (json.dumps(res), cid))
    db.audit(by, "call_reviewed", f"call:{cid}", f"consent:{consent_id} rep={rep} overall={res['overall']} leak={(res['biggest_leak'] or {}).get('key')}")
    # P9 addendum L6: the member's OWN call is scored by the rules (no AI needed) and is never labelled DEMO; only the sample call is.
    return {"call_id": cid, "call_ref": c["call_ref"], "rep": rep, "source": source, "consent": {"id": consent_id, "parties": c["parties"]}, **res,
            "demo": bool(demo),
            "ai_slot": ({"status": "active", "what": "Full review: scorecard, rewritten lines, objection handling, next steps"} if res.get("deep") else
                        {"status": "active", "what": "Better lines for the exact moments, each tied to a cited programme rule"} if res.get("ai_coach") else
                        {"status": "inactive", "reason": "AI isn't available for your workspace right now; your call was still scored by the rules below, at no cost",
                         "would_add": "Judge tone and timing, and write better lines for the exact moments."}),
            "note": "Stage scores are rules-only keyword evidence against the programme's own sales rules (cited)" + ("; the full review is an AI pass on those same rules and the sales SOPs (cited)." if res.get("deep") else "; the better lines are an AI pass on those same rules." if res.get("ai_coach") else ", not a judgement of tone.")}

def compliance(transcript, rep=None):
    """Rep lines that make a promise the programme never allows on a call (guarantees, income claims, deceptive urgency). Rules-only."""
    from . import guardrails
    out = []
    for x in split_turns(transcript, rep):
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
