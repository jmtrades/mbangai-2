"""Voice gate (Junior, 29 Oct 03:13: "it has to sound like him, everything does").

Scores generated text against HELD-OUT transcript passages of the owner (the same blind RUBRIC judge as scripts/voice_eval.py,
never the passages used to build the voice profile). Below the bar, one rewrite pass in his voice that must keep every [S#]
citation, number, [placeholder] and heading; a rewrite that drops a citation is thrown away. The rewrite is re-scored and the
better of the two is kept. Needs AI; without it the text passes through unscored (meta says so). Owner tenant only."""
import glob, json, os, random, re, threading
from . import config, llm, voice_style as vs

# Calibrated 29 Oct 03:21: the judge scores his OWN held-out transcript passages 4-6/10 (mean 5.0), so the bar is the bottom of
# his own range: an output at 4+ is indistinguishable, to this judge, from a passage he actually said.
BAR = float(os.environ.get("OPERATOR_VOICE_BAR", "4"))
PROFILE_SOURCES = {"TPbkBOoBsTE", "d4A_MHDVk7w", "6nyuJhw5zCU", "-VyAGkrza2s", "HDV7B9VYjAs", "JMVM8nO5h5k", "LPuruXsXesE", "IAt8iBnQNx4"}
RUBRIC = """You are a blind style judge. REFERENCE passages are spoken transcripts of one business coach (filler words and missing punctuation are
from speech; ignore that). Score how much the CANDIDATE written answer sounds like the SAME coach talking: directness, energy, rhythm,
second-person address, his vocabulary and framing habits, how he pushes to action. Do NOT reward profanity, do NOT judge factual quality,
and do not penalise the candidate for being written text with citations. JSON: {"voice": 1-10, "why": "<20 words"}"""
REWRITE = """Rewrite the CANDIDATE so it sounds like the coach in the REFERENCE transcripts: short punchy lines, talks straight to "you",
his rhythm and push to action, plain words. Written text, not a transcript: no filler words, no profanity.
HARD RULES: keep EVERY citation marker like [S1] or [SOP2] attached to the same claim; keep every number and price; keep every square-bracket
placeholder like [your offer] EXACTLY, brackets included; keep markdown headings and list structure; keep the meaning and length roughly the
same; add NO new advice, facts, results, quotes or personal stories; never say "I" about the coach's life;
use at most ONE of his signature phrases per 150 words (no catchphrase stuffing, it must not read like a parody);
no em dashes, no "Great question", no fake scarcity or deadlines, no income promises. Return JSON {"text": "..."} with the full rewrite."""
_P, _lock = None, threading.Lock()

def _root():
    """His public transcripts, read from the knowledge store view (datacenter-v1); a sandbox KB_DIR (tests) is used when it has them."""
    from . import kb_sources
    p = kb_sources.read_root() / "owner_public"
    return str(p if p.is_dir() else config.STORE_VIEW / "kb" / "owner_public")

def passages(n_words=130):
    global _P
    with _lock:
        if _P is not None: return _P
        fs = sorted(f for f in glob.glob(f"{_root()}/*.txt") if not f.endswith(".times.txt"))
        fs = [f for f in fs if os.path.basename(f)[:-4] not in PROFILE_SOURCES and ">>" not in open(f, errors="ignore").read()[:20000]][1::3]
        out = []
        for f in fs:
            buf = []
            for l in (l.strip() for l in open(f, errors="ignore")):
                if not l or ">>" in l: continue
                buf.append(re.sub(r"\[\s*_+\s*\]", "", l))
                if sum(len(x.split()) for x in buf) >= n_words:
                    p = " ".join(buf); buf = []
                    if not vs.profanity(p) and "subscribe" not in p.lower(): out.append(p)
        _P = out; return out

def refs(seed, k=3):
    P = passages()
    if not P: return ""
    return "\n\n".join(f"REFERENCE {n+1}: {p}" for n, p in enumerate(random.Random(seed).sample(P, min(k, len(P)))))

def score(text, seed=0):
    """Blind judge score 1-10 vs held-out passages, or None without AI."""
    if not text.strip() or not llm.available(): return None
    try:
        j, _ = llm.chat(RUBRIC, f"{refs(seed)}\n\nCANDIDATE:\n{vs.clean(text)[:2500]}", json_mode=True, max_tokens=120, temperature=0)
        return float(j.get("voice", 0)) or None
    except Exception:
        return None

MARK = re.compile(r"\[(?:S|SOP|L|R)?\d+\]|\[[A-Z]{1,4}\d+\]")
def _keeps(a, b):
    return sorted(MARK.findall(a)) == sorted(MARK.findall(b)) and set(re.findall(r"\d[\d,.]*", a)) <= set(re.findall(r"\d[\d,.]*", b)) | {""} \
        and set(re.findall(r"\[[a-z][^\]]{0,40}\]", a, re.I)) - set(MARK.findall(a)) <= set(re.findall(r"\[[a-z][^\]]{0,40}\]", b, re.I))

def rewrite(text, seed=0):
    if not llm.available(): return None
    try:
        v = vs.defaults()
        prof = f"VOICE PROFILE:\n{v['speaking_style']}\n{v['instructions']}\nHis real lines (style only, do not paste unless they fit):\n" + "\n".join(f"- {x}" for x in list(v["examples"])[:8])
        j, _ = llm.chat(REWRITE + "\n\n" + prof, f"{refs(seed + 1)}\n\nCANDIDATE:\n{text[:6000]}", json_mode=True, max_tokens=2600, temperature=0.5)
        t = str(j.get("text") or "").strip()
        return t if t and _keeps(text, t) else None
    except Exception:
        return None

def gate(text, seed=0, bar=None):
    """(text, meta). meta = {score, rewritten, final, passed} — final is the kept text's score."""
    bar = BAR if bar is None else bar
    s = score(text, seed)
    if s is None: return text, {"score": None, "passed": None, "note": "no AI: unscored"}
    if s >= bar: return text, {"score": s, "final": s, "rewritten": False, "passed": True}
    t2 = rewrite(text, seed)
    if not t2: return text, {"score": s, "final": s, "rewritten": False, "passed": False, "note": "rewrite rejected (lost a citation/number) or failed"}
    t2 = vs.human(t2) or t2
    s2 = score(t2, seed + 2) or 0
    if s2 >= s: return t2, {"score": s, "final": s2, "rewritten": True, "passed": s2 >= bar}
    return text, {"score": s, "final": s, "rewritten": False, "passed": False, "note": "rewrite scored lower; kept original"}

def gate_doc(d, seed=0):
    """Gate a deliverable dict (summary + sections + outbound bodies) in ONE judge call over the joined text, rewriting fields only if below the bar."""
    parts = [("summary", None, d.get("summary"))] + [("section", i, s.get("body")) for i, s in enumerate(d.get("sections") or []) if isinstance(s, dict)] \
          + [("outbound", i, o.get("body")) for i, o in enumerate(d.get("outbound") or []) if isinstance(o, dict)]
    parts = [p for p in parts if str(p[2] or "").strip()]
    joined = "\n\n".join(str(p[2]) for p in parts)
    s = score(joined, seed)
    if s is None: return d, {"score": None, "passed": None, "note": "no AI: unscored"}
    if s >= BAR: return d, {"score": s, "final": s, "rewritten": False, "passed": True}
    from concurrent.futures import ThreadPoolExecutor
    def attempt(base, sd):
        new = json.loads(json.dumps(base)); changed = 0
        def fix(i_p):
            kind, i, t = i_p; t2 = rewrite(str(t), sd + (i or 0))
            return kind, i, (vs.human(t2) if t2 else None)
        cur = [("summary", None, new.get("summary"))] + [("section", i, x.get("body")) for i, x in enumerate(new.get("sections") or []) if isinstance(x, dict)] \
              + [("outbound", i, o.get("body")) for i, o in enumerate(new.get("outbound") or []) if isinstance(o, dict)]
        cur = [p for p in cur if str(p[2] or "").strip()]
        with ThreadPoolExecutor(3) as ex:
            for kind, i, t2 in ex.map(fix, cur[:6]):
                if not t2: continue
                changed += 1
                if kind == "summary": new["summary"] = t2
                elif kind == "section": new["sections"][i]["body"] = t2
                else: new["outbound"][i]["body"] = t2
        if not changed: return None, 0, 0
        sc = score("\n\n".join(str(x) for x in [new.get("summary")] + [x.get("body") for x in new.get("sections") or [] if isinstance(x, dict)]
                                 + [o.get("body") for o in new.get("outbound") or [] if isinstance(o, dict)] if x), sd + 2) or 0
        return new, sc, changed
    best, best_s, fields, tries = d, s, 0, 0
    for k in range(2):                       # up to two passes (29 Oct): the second rewrites the better draft against different reference passages
        tries += 1
        new, s2, ch = attempt(best, seed + 7 * k)
        if new is not None and s2 > best_s: best, best_s, fields = new, s2, ch
        if best_s >= BAR: break
    if best is d: return d, {"score": s, "final": s, "rewritten": False, "passed": False, "tries": tries, "note": "rewrites did not beat the original; kept it"}
    return best, {"score": s, "final": best_s, "rewritten": True, "fields": fields, "tries": tries, "passed": best_s >= BAR}
