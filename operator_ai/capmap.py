"""capmap-v1: the COURSE PLAYBOOK layer. Every growth-op capability taught in the course (inventory built from the transcripts + SOPs by
scripts/capmap_seed.py) is a playbook record in the permanent store DATA_DIR/capmap.db (table course_playbooks). A member request that names one
of them is routed to it (embedding match, lexical fallback) and the build follows that playbook:

- executor build:<skill>: the normal builder (mbang.ask) runs with the playbook attached (agent.t_build), so pages, practice campaigns and
  approval drafts keep working; executor tool:<x>: run() below writes the artifact (plan with dated tasks, sequence drafts, tracker sheet, system).
- the deliverable records meta.playbook = {id, title, category, kind, score}.
- licence rule (tenancy.py: the course is not for resale): the OWNER workspace sees the playbook steps with citations; a CLIENT/member workspace
  gets the method the member_method way only: steps go into the prompt as private guidance (names scrubbed, own words, copied() checked),
  the visible text names the capability in a scrubbed short form, never a lesson, file, quote or person.
- capabilities that need outside keys (Meta, Stripe, email/SMS sends, CRM, Zoom, Google, domains) run in PRACTICE: the build is real, the
  outside step is queued as a practice action in the approval queue (channel 'practice', never executed by the app)."""
from . import mbang_method as _mm
import json, os, re, sqlite3, threading, time
from . import config

DB = lambda: config.DATA_DIR / "capmap.db"
SCHEMA = """CREATE TABLE IF NOT EXISTS course_playbooks(id TEXT PRIMARY KEY, category TEXT, kind TEXT, title TEXT, name TEXT, description TEXT,
steps TEXT, cites TEXT, lesson TEXT, deliverable TEXT, executor TEXT, skill TEXT, artifact TEXT, needs_keys TEXT, emb BLOB, version INTEGER, created REAL);
CREATE TABLE IF NOT EXISTS capmap_meta(k TEXT PRIMARY KEY, v TEXT);"""
STRONG = float(os.environ.get("OPERATOR_CAPMAP_STRONG", "0.86"))   # route straight to the playbook
WEAK = float(os.environ.get("OPERATOR_CAPMAP_WEAK", "0.78"))       # replaces the 'what do you want me to build?' dead end
ATTACH = float(os.environ.get("OPERATOR_CAPMAP_ATTACH", "0.84"))   # a normal build of the same skill gets the playbook attached
TOOL_EXEC = {"tool:plan_goal": "plan", "tool:scaling_plan": "plan", "tool:accountability": "plan", "tool:email_sequence": "sequence", "tool:crm": "sequence",
             "tool:growth_task": "system"}
KEY_LABEL = {"meta": "Meta ad account", "stripe": "Stripe", "email_send": "email/SMS sending", "crm": "CRM", "zoom": "Zoom", "google": "Google", "domain": "a domain"}
_lock = threading.Lock(); _cache = {"m": None, "rows": None, "mat": None, "tok": None}

def on(): return os.environ.get("OPERATOR_CAPMAP", "1") != "0"
def _con():
    c = sqlite3.connect(str(DB()), timeout=30); c.row_factory = sqlite3.Row; c.executescript(SCHEMA); return c

# ---------------------------------------------------------------- seed (scripts/capmap_seed.py)
def artifact_of(it):
    ex = it.get("executor") or ""
    if it.get("kind") == "metric" and not ex.startswith("build:"): return "tracker"
    if ex.startswith("build:"): return "build"
    return TOOL_EXEC.get(ex, "doc")

def public_name(title):
    """Short, scrubbed capability name a member may see: no quotes, no names, no lesson labels."""
    from . import name_scrub
    t = re.sub(r"^(?:Use the framework|Apply|Run the rule|Track)\s*:\s*", "", title or "", flags=re.I)
    # a short quoted term ("state of release") is the play's name: keep the words, drop the marks. A longer quote is someone's words: drop it.
    t = re.sub(r"[\"“]([^\"”]{0,200})[\"”]?", lambda m: m.group(1) if len(m.group(1).split()) <= 4 and m.group(0)[-1] in "\"”" else "", t)
    t1 = t
    t = re.sub(r"\s*\([^)]*\)\s*$", "", t)
    t = re.sub(r"\s+—\s+.*$", "", t)   # inventory v2 appends the source SOP's name ("— Hammer Them Ad Strategy"): course labels stay owner-only
    t = re.sub(r"\s*[:–—-]\s*$", "", re.sub(r"\s+", " ", t)).strip(" .,;:…")
    t = name_scrub.scrub(re.sub(r"\bM[\s-]?Bang(?:'s)?\b", "the", t))
    if len(t) > 90: t = t[:89].rsplit(" ", 1)[0] + "…"
    try:   # Package 03: the short name never cuts a negation / opt-out / condition / number out of the play's own words
        from . import meaning_guard as _mg
        g = _mg.title_guard(t1, t)
        if g != t: t = name_scrub.scrub(re.sub(r"\bM[\s-]?Bang(?:'s)?\b", "the", g)).strip(" .,;:…")
    except Exception: pass
    return (t[:1].upper() + t[1:]) or "This play"

def seed(items, emb=None, version=1):
    """items: the inventory rows (id, category, kind, title, desc, steps, cites, lesson, deliverable, executor, needs_keys). emb: optional
    float32 matrix aligned with items (title + description). Replaces the table in one transaction."""
    import numpy as np
    with _lock, _con() as c:
        c.execute("DELETE FROM course_playbooks")
        for i, it in enumerate(items):
            ex = it.get("executor") or ""
            e = None if emb is None else np.asarray(emb[i], dtype=np.float16).tobytes()
            c.execute("INSERT INTO course_playbooks VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
                      (it["id"], it.get("category"), it.get("kind"), it["title"], public_name(it["title"]), it.get("desc") or "", json.dumps(it.get("steps") or [])[:20000],
                       json.dumps(it.get("cites") or []), it.get("lesson") or "", it.get("deliverable") or "", ex, ex.split(":", 1)[1] if ex.startswith("build:") else "",
                       artifact_of(it), it.get("needs_keys") or "", e, version, time.time()))
        c.execute("INSERT OR REPLACE INTO capmap_meta VALUES('version',?)", (str(version),)); c.execute("INSERT OR REPLACE INTO capmap_meta VALUES('seeded',?)", (str(time.time()),))
    _cache["m"] = None
    return len(items)

# ---------------------------------------------------------------- load + match
def _row(r):
    d = dict(r); d.pop("emb", None); d["steps"] = json.loads(d.get("steps") or "[]"); d["cites"] = json.loads(d.get("cites") or "[]"); return d

def _load():
    import numpy as np
    p = DB()
    if not p.exists(): return [], None, []
    m = p.stat().st_mtime
    if _cache["m"] == m: return _cache["rows"], _cache["mat"], _cache["tok"]
    with _lock, _con() as c: rs = c.execute("SELECT * FROM course_playbooks ORDER BY id").fetchall()
    rows = [_row(r) for r in rs]
    embs = [r["emb"] for r in rs]
    mat = np.stack([np.frombuffer(e, dtype=np.float16).astype(np.float32) for e in embs]) if embs and all(embs) else None
    tok = [set(_toks(r["title"] + " " + r["description"])) for r in rows]
    _cache.update(m=m, rows=rows, mat=mat, tok=tok)
    return rows, mat, tok

STOP = set("a an the and or of to for in on my me i you your it is be with this that by at as from use apply build help make give get set up what how can do "
           "business finished piece need want so we our they them their run rule track framework approach".split())
def _toks(t): return [w for w in re.findall(r"[a-z0-9]+", (t or "").lower()) if w not in STOP and len(w) > 2]

RERANK = 8
TITLE_BONUS = float(os.environ.get("OPERATOR_CAPMAP_TITLE_BONUS", "0.03"))

def _qvec(text):
    if os.environ.get("OPERATOR_CAPMAP_EMB", "1") == "0": return None
    try:
        import numpy as np
        from . import embeddings
        v = np.asarray(next(iter(embeddings.model().embed([text[:600]]))), dtype=np.float32); return v / (np.linalg.norm(v) or 1)
    except Exception: return None

ASK_FRAME = re.compile(r"^\s*(?:please\s+)?(?:help me(?: with this for my business:)?|use the '?|set me up to|can you|could you)\s*|"
                       r"\s*(?:'? approach)?\s*(?:for my business)?\.?\s*(?:build me what i need|and give me the finished piece i can use)\.?\s*$", re.I)
def get(pid):
    rows, _, _ = _load()
    return next((r for r in rows if r["id"] == pid), None)

PHRASE = float(os.environ.get("OPERATOR_CAPMAP_PHRASE", "0.9"))
_NORM = re.compile(r"[^a-z0-9]+")
def _norm(t): return " " + _NORM.sub(" ", (t or "").lower()).strip() + " "
_PH = {}
def _phrase_hit(rows, idx, q):
    """The play whose full title (or member-facing name) the ask quotes word for word: the longest such title wins."""
    key = id(rows)
    if key not in _PH:
        _PH.clear()
        _PH[key] = [[n for n in {_norm(r["title"]), _norm(r.get("name")), _norm(re.sub(r"^(?:Use the framework|Run the rule)\s*:\s*", "", r["title"])), _norm(r["title"].split(" — ")[0]), _norm(re.sub(r"^(?:apply|use|run)\s+", "", r["title"], flags=re.I))} if len(n.split()) >= 3 and len(n) >= 16] for r in rows]
    nq, best = _norm(q), None
    for i in idx:
        for n in _PH[key][i]:
            if n in nq and (best is None or len(n) > best[0]): best = (len(n), i)
    return best[1] if best else None

def named_words(text):
    """How many words of a course play's title the ask quotes word for word (0 when none). Long quotes are unambiguous."""
    t = (text or "").strip()
    if not on() or not t or NOT_FOR.search(t) or len(t.split()) > 120: return 0
    rows, _m, _t = _load()
    if not rows: return 0
    q = (ASK_FRAME.sub("", t).strip() or t) + " || " + t   # a title can end in a framing word ("...approach"): match the raw ask too
    i = _phrase_hit(rows, range(len(rows)), q)
    if i is None: return 0
    nq = _norm(q)
    return max((len(n.split()) for n in _PH[id(rows)][i] if n in nq), default=0)

def match(text, skill=None, k=1):
    """Best playbook(s) for a request: [(row, score)]. Cosine over bge-small (title + description) when the model is there, else token overlap."""
    if not on(): return []
    rows, mat, tok = _load()
    if not rows: return []
    q = ASK_FRAME.sub("", (text or "").strip()).strip() or text or ""
    idx = [i for i, r in enumerate(rows) if not skill or r["skill"] == skill]
    if not idx: return []
    v = _qvec(q) if mat is not None else None
    if v is not None:
        s = mat[idx] @ v
        order = s.argsort()[::-1][:max(k, RERANK)]
        qt = set(_toks(q))
        def tb(j):   # near-identical plays (one SOP section per audience) differ by a few title words: the one whose title the ask names wins
            tt = set(_toks(rows[idx[j]]["title"])) - {"challenge", "funnel", "mastery", "sop", "strategy"}
            return TITLE_BONUS * (len(tt & qt) / len(tt)) if tt and qt else 0.0
        sc = sorted(((float(s[j]) + tb(j), j) for j in order), reverse=True)
        out = [(rows[idx[j]], min(x, 0.999)) for x, j in sc]
        return _with_phrase(out, rows, idx, q, lambda i: float(mat[i] @ v))[:k]
    qt = set(_toks(q))
    if not qt: return []
    sc = []
    for i in idx:
        n = len(qt & tok[i])
        if n >= min(2, len(qt)): sc.append((n / len(qt), n / len(qt | tok[i]), i))
    sc.sort(reverse=True)
    out = [(rows[i], 0.5 + 0.45 * cov) for cov, _j, i in sc[:max(k, RERANK)]]
    return _with_phrase(out, rows, idx, q, lambda i: 0.5)[:k]

def _with_phrase(out, rows, idx, q, base):
    i = _phrase_hit(rows, idx, q)
    if i is None: return out
    rest = [(r, x) for r, x in out if r["id"] != rows[i]["id"]]
    return [(rows[i], min(max(base(i) + TITLE_BONUS, PHRASE), 0.999))] + rest   # share of the ask's words the playbook covers, on the embedding scale (0.5..0.95)

# ---------------------------------------------------------------- routing
NOT_FOR = re.compile(r"https?://|\[Attached |\b(?:review|critique|audit|grade|score|feedback on|look at|check)\s+(?:my|this|our)\b(?!\s+out\b)|^\s*(?:please\s+|can you\s+|could you\s+)?(?:review|critique|audit|grade|score|look at|check)\s+the\b|\b(?:change|edit|rewrite|shorten|tweak|fix)\s+(?:it|this|that)\b(?!\s+(?:works?|will|can|helps?|gets?|actually)\b)", re.I)
def route_named(text):
    """The ask quotes a course play by its full title or member-facing name: build that play, ahead of the specialist fast paths
    (an email-sequence tool or a media-buyer plan would otherwise answer without the play's steps)."""
    t = (text or "").strip()
    if not on() or not t or NOT_FOR.search(t) or len(t.split()) > 120: return None
    rows, _m, _t = _load()
    if not rows: return None
    q = (ASK_FRAME.sub("", t).strip() or t) + " || " + t   # a title can end in a framing word ("...approach"): match the raw ask too
    i = _phrase_hit(rows, range(len(rows)), q)
    if i is None: return None
    pb = rows[i]; name = name_for(pb); say = f"On it. Building this the way the method does it: {name}."
    if pb["skill"]: return {"action": "tools", "say": say, "calls": [{"tool": "build", "skill": pb["skill"], "request": t, "playbook": pb["id"], "pb_score": PHRASE}]}
    return {"action": "tools", "say": say, "calls": [{"tool": "run_playbook", "playbook": pb["id"], "request": t, "pb_score": PHRASE}]}

# "review the data after the first webinar" inside a capability ask is a step of the play; "check the copy" as the whole ask is a review
def route(text, skills=None, fallback=False):
    """A plan for agent.plan when the request clearly names a course capability. skills: what route_rules picked (a different builder
    keeps its own route unless the match is very strong). fallback=True: the rules planner was about to ask 'what do you want me to build?'."""
    t = (text or "").strip()
    if not on() or not t or NOT_FOR.search(t) or len(t.split()) > 120: return None
    m = match(t)
    if not m: return None
    pb, s = m[0]
    if s < (WEAK if fallback else STRONG): return None
    if skills and pb["skill"] and pb["skill"] not in skills and s < 0.92: return None
    if skills and not pb["skill"] and s < 0.92: return None
    name = name_for(pb)
    if pb["skill"]:
        return {"action": "tools", "say": f"On it. Building this the way the method does it: {name}.", "calls": [{"tool": "build", "skill": pb["skill"], "request": t, "playbook": pb["id"], "pb_score": round(s, 3)}]}
    return {"action": "tools", "say": f"On it. Building this the way the method does it: {name}.", "calls": [{"tool": "run_playbook", "playbook": pb["id"], "request": t, "pb_score": round(s, 3)}]}

# ---------------------------------------------------------------- what the builders see
def _client():
    from . import tenancy
    try: return tenancy.is_client()
    except Exception: return True

def name_for(pb): return pb["name"] if _client() else re.sub(r"^(?:Use the framework|Run the rule)\s*:\s*", "", pb["title"])

def _scrubbed_steps(pb, n=12):
    from . import member_method
    return [x for x in (member_method._clean(s)[:400] for s in (pb.get("steps") or [])[:n]) if len(x) > 20]

def guidance(pb):
    """Prompt block for the writer. Owner: the steps with their citations. Member: private method notes (member_method rules)."""
    if _client():
        from . import member_method
        ns = _scrubbed_steps(pb) or [member_method._clean(pb.get("description") or "")]
        return (f"\n\nCAPABILITY TO DELIVER: {pb['name']} (deliverable: {pb['deliverable']}). Build exactly this, finished and specific to their business."
                + member_method.PROMPT + member_method.fmt(ns))
    st = "\n".join(f"{i}. {s[:500]}" for i, s in enumerate(pb.get("steps") or [], 1))
    return (f"\n\nPLAYBOOK TO FOLLOW ({pb['id']}: {pb['title']}; from {', '.join(pb.get('cites') or [])[:300]}). Deliverable: {pb['deliverable']}. Follow these steps in "
            f"order and make every part concrete for their business:\n{st}\n")

def notes_for(pb):
    """The private notes a member build was given (for the copied() check)."""
    return _scrubbed_steps(pb) if _client() else []

def meta_for(pb, score=None):
    return {"id": pb["id"], "title": name_for(pb), "category": pb["category"], "kind": pb["kind"], "deliverable": pb["deliverable"],
            **({"score": round(float(score), 3)} if score is not None else {}), **({"needs_keys": pb["needs_keys"], "practice": True} if pb.get("needs_keys") else {})}

def section(pb):
    """Markdown block added to a built piece: how this capability is applied. Owner: cited steps. Member: a worksheet in plain words."""
    nm = name_for(pb)
    if not _client():
        st = "\n".join(f"{i}. {s[:400]}" for i, s in enumerate(pb.get("steps") or [], 1))
        return f"## The play: {nm}\n\n{st}\n\n_From: {'; '.join(pb.get('cites') or [])}_\n"
    return f"## The play: {nm}\n\n" + _worksheet(pb) + "\n"

def _short(nm, n=48):
    """A play name short enough to sit inside a worksheet blank: the part before any colon or bracket, cut at a word."""
    t = re.split(r"\s*[:(\u2014]|\s+-\s+", nm or "", maxsplit=1)[0].strip(" .\u2026") or (nm or "this play")
    if len(t) > n:
        t = t[:n].rsplit(" ", 1)[0]
    return t.rstrip(" ,;.\u2026")

def _worksheet(pb):
    nm = pb["name"]; k = pb.get("kind")
    if k == "metric":
        return ("| Measure | How to work it out | Your target | This week |\n|---|---|---|---|\n"
                f"| {nm} | [count of the step ÷ count of the step before] | [your target] | [this week's number] |\n\n"
                "- Write the number down every week, same day.\n- If it falls below target two weeks running, fix that step before spending more on traffic.")
    if k == "rule":
        return f"- The rule: {nm}.\n- Where it applies in your business: [the step it governs].\n- Check it each time before you [publish / send / launch].\n- If it is broken: stop, fix it, then carry on."
    if k == "framework":
        return (f"| Part of {nm} | What it is for you |\n|---|---|\n| Who it is for | [your buyer] |\n| The problem it solves | [their main problem] |\n"
                "| How you apply it | [the step in your offer or funnel] |\n| What you say | [the exact line you will use] |\n| How you know it worked | [the number you will watch] |")
    return (f"1. Decide the outcome of this step for your business: [the result you want from {_short(nm).lower()}].\n2. Do it once by hand and write down each step you took.\n"
            "3. Turn those steps into a checklist and a template you reuse.\n4. Put a date on it: [the day you will do it this week].\n5. Measure it: [the number that tells you it worked].")

# ---------------------------------------------------------------- tool: run a non-builder playbook (plan / sequence / tracker / system / doc)
SECTIONS = {"plan": ["Where you are and where this gets you", "The steps", "Dated task list", "Check-ins and measures"],
            "sequence": ["Who gets it and when", "The messages", "Follow-up rules", "What to track"],
            "tracker": ["What it measures", "How to calculate it", "Your tracker", "What to do when it is off"],
            "system": ["What the system does", "Set-up steps", "The template", "Checklist"],
            "doc": ["What this is for", "How to do it", "Your version", "Checklist"]}
STAGE = {"plan": "Plan", "sequence": "Follow-up", "tracker": "Numbers", "system": "Systems", "doc": "Playbook"}

def pseudo_skill(pb):
    a = pb["artifact"] if pb["artifact"] in SECTIONS else "doc"
    return {"key": "playbook", "title": pb["deliverable"] or "Playbook", "stage": STAGE[a], "sections": SECTIONS[a], "makes": pb["deliverable"],
            "queries": [pb["name"]], "bp": [], "sops": [], "lessons": [], "outbound": a == "sequence"}

def _dates(n=4):
    import datetime as dt
    d0 = dt.date.today(); return [(d0 + dt.timedelta(days=7 * i)).strftime("%a %d %b") for i in range(n)]

def _offline(pb, request, ctx):
    a = pb["artifact"] if pb["artifact"] in SECTIONS else "doc"; nm = name_for(pb); owner = not _client()
    steps = [s[:300] for s in pb.get("steps") or []][:8] if owner else []
    how = "\n".join(f"{i}. {s}" for i, s in enumerate(steps, 1)) if steps else _worksheet(pb)
    d = _dates()
    task = "| When | Task | Done when |\n|---|---|---|\n" + "\n".join(f"| {d[i]} | {t} | {w} |" for i, (t, w) in enumerate([
        (f"Set up: {nm[:70]}", "the checklist exists"), ("Run it once by hand", "you have notes on each step"), ("Fix what slowed you down", "the template is updated"),
        ("Run it again and measure", "the number is written down")]))
    track = "| Measure | Formula | Target | This week |\n|---|---|---|---|\n" + f"| {nm[:60]} | [this step ÷ the step before] | [your target] | [number] |\n"
    body = {"plan": [f"You want this done for {ctx or 'your business'}: {nm}. Starting point: [where it stands today].", how, task, track],
            "sequence": ["Who: [the people who reached this step]. When: message 1 the same day, then day 2, day 4 and day 7.",
                         "1. [first name], [one line on what they did and the next step].\n2. [first name], quick follow-up on [the next step]. Want me to [the ask]?\n3. Last nudge on [the next step]: reply 'yes' and I'll [the ask].",
                         "- Stop the sequence as soon as they reply or book.\n- One channel at a time; no more than one message a day.", track],
            "tracker": [f"{nm}: the share of people who move from one step to the next.", "[people at this step] ÷ [people at the step before] × 100", track,
                        "- Below target two weeks running: fix this step first.\n- On target: keep the inputs the same and grow the volume."],
            "system": [f"It makes {nm[:80].lower()} run the same way every time.", how, "- Name: [system name]\n- Owner: [who runs it]\n- Trigger: [what starts it]\n- Output: [what it produces]",
                       "- [ ] Written down\n- [ ] Tested once\n- [ ] Handed to [who runs it]\n- [ ] Reviewed weekly"],
            "doc": [f"{nm}, applied to {ctx or 'your business'}.", how, "- [your version of each step, in your words]", "- [ ] Done once\n- [ ] Written into your process\n- [ ] Checked weekly"]}[a]
    secs = [{"heading": h, "body": b} for h, b in zip(SECTIONS[a], body)]
    out = {"title": nm, "summary": f"{nm}: built as {'an' if pb['deliverable'][:1].lower() in 'aeiou' else 'a'} {re.sub(r'\s*\(.*?\)', '', pb['deliverable']).lower()} you can use straight away. Fill the [brackets] with your numbers.", "sections": secs,
           "best_practice": "", "next_steps": ["Fill in the [brackets]", f"Do it once this week ({d[0]})", "Write down the result"]}
    if a == "sequence":
        out["outbound"] = [{"channel": "email", "to": "[first name]", "subject": f"Next step: {nm[:60]}", "body": secs[1]["body"].split("\n")[0][3:]}]
    return out

PROMPT = ("TASK: produce the finished deliverable '{deliv}' for the capability '{name}'. Sections, in order: {secs}. Make it concrete and ready to use for "
          "their business (real lines, real steps, real numbers they can fill in), not advice about advice. Dated items start from TODAY ({today}). "
          "Never invent results, testimonials, income claims, client names, statistics or scarcity; use [placeholders]. British spelling.{extra}"
          "\nReturn JSON: {{\"title\": .., \"summary\": \"2-3 sentences\", \"sections\": [{{\"heading\": .., \"body\": \"markdown\"}}], \"best_practice\": \"markdown or empty\", "
          "\"next_steps\": [3 short steps]{ob}}}")

@_mm.applies(kind='coaching', text='request', kind_arg='pid')
def run(pid, request, user, _started=None, score=None):
    """Build a non-builder playbook as a saved deliverable (and practice/approval items where it needs outside keys)."""
    from . import llm, mbang, db
    from .runtime import Run, scrub
    pb = get(pid)
    if not pb: raise KeyError(pid)
    mbang.init()
    sk = pseudo_skill(pb); demo = bool(db.is_demo_db()) if hasattr(db, "is_demo_db") else False
    r = Run("mbang_ai", name_for(pb)[:72], {"request": request[:300], "playbook": pid}, subject=user.get("username", ""))
    if _started: _started(r.id)
    r.plan([f"Open the playbook: {name_for(pb)[:60]}", f"Write the {sk['title'].lower()}", "Check claims and voice", "Save to Deliverables"])
    r.tool("open_playbook", {"id": pid}, lambda: {"steps": len(pb["steps"]), "kind": pb["kind"]}, plan_idx=0)
    ctx = mbang._context(user.get("username", ""))
    def write():
        ai = llm.available() or llm._proxied()
        if ai:
            try:
                from . import tools as T
                sysm = (T.persona("coach") + "\n\n" + mbang.VOICE + "\n\n" + PROMPT.format(deliv=pb["deliverable"], name=name_for(pb), secs="; ".join(sk["sections"]), today=mbang._today(),
                        extra=guidance(pb), ob=(", \"outbound\": [{\"channel\": \"email|sms\", \"to\": \"[first name]\", \"subject\": .., \"body\": ..}] (max 3, DRAFTS for approval)" if sk["outbound"] else "")))
                out, _ = llm.chat(sysm, f"REQUEST: {request}\nTHEIR BUSINESS: {ctx or 'not given: use [placeholders]'}", json_mode=True, max_tokens=2400, temperature=0.4)
                r.llm_used.append(f"playbook:{pid}")
                if isinstance(out, dict) and len(out.get("sections") or []) >= 2: return out, True
            except llm.LLMError as e: r.note(llm.member_visible_fallback(e))
        return _offline(pb, request, ctx), False
    d, ai = r.tool("write_deliverable", {"playbook": pid, "ai": bool(llm.available() or llm._proxied())}, write, plan_idx=1, summarize=lambda o: {"sections": len(o[0].get("sections") or []), "ai": o[1]})
    if ai and _client():
        from . import member_method
        ns = notes_for(pb)
        txt = " ".join(str(s.get("body") or "") for s in d.get("sections") or [] if isinstance(s, dict))
        if ns and member_method.copied(txt, ns): d = _offline(pb, request, ctx); ai = False; r.note("Rewrote it in plain worksheet form (it leaned too close to the source wording).")
    md, used = mbang.render(sk, d, [], ai)
    if not _client(): md = md.replace("\n---\n_AI-generated", "\n" + section(pb) + "\n---\n_AI-generated", 1)
    meta = {"ai": ai, "stage": sk["stage"], "route": "playbook", "playbook": meta_for(pb, score)}
    queued = []
    if sk["outbound"]: queued += mbang._queue_outbound({"key": "playbook", "title": sk["title"]}, d, r.id, demo)
    if pb.get("needs_keys"): queued += practice_actions(pb, r.id, demo)
    if queued: meta["queued"] = queued
    r.mark(2, "done")
    did = mbang.save(user.get("username", ""), "playbook", scrub(str(d.get("title") or name_for(pb))), request, md, used, meta, r.id, demo)
    r.mark(3, "done")
    return r.finish({"request": request, "skills": ["playbook"], "route": "playbook", "playbook": pid, "ai": ai, "queued": len(queued),
                     "deliverables": [{"id": did, "skill": "playbook", "stage": sk["stage"], "title": scrub(str(d.get("title") or name_for(pb)))[:160], "flags": [], "practice_build": bool(pb.get("needs_keys")), "queued": len(queued)}]})

def practice_actions(pb, run_id, demo):
    """Outside steps this capability needs (keys the workspace may not have): one PRACTICE item in the approval queue per key. Channel
    'practice': the app never executes it; approving it only marks it ready for when the real account is connected."""
    from . import db
    ids = []
    for k in [x for x in (pb.get("needs_keys") or "").split(",") if x][:3]:
        ids.append(db.enqueue(run_id, "capmap", "Practice action", "practice", f"[{KEY_LABEL.get(k, k)} - practice account]", f"Practice: {name_for(pb)[:120]}",
                              f"PRACTICE ONLY. When {KEY_LABEL.get(k, k)} is connected, this step runs there: {name_for(pb)}. Nothing was sent, charged or published.",
                              {"practice": True, "needs_keys": k, "playbook": pb["id"], "source": "capmap"}, demo=demo))
    return ids

def stats():
    rows, mat, _ = _load()
    from collections import Counter
    return {"playbooks": len(rows), "embedded": mat is not None, "by_category": dict(Counter(r["category"] for r in rows)), "needs_keys": sum(1 for r in rows if r["needs_keys"])}
