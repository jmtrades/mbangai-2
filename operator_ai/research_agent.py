"""Upgrade round, phase E: a research run that plans, reads several sites, recovers when one fails, checks itself, and can be left and come back to.

What was there (research.py, deep_research.py) runs one fixed script inside the chat turn. This adds, behind the code flag
"agent.research", a RUN the member can watch:

  plan      the question becomes a short list of steps (one per thing to compare, or one per part of the ask), then "check" and "answer"
  read      each step searches, reads pages from different sites through the existing safe reader (browser_service: public pages only,
            private addresses blocked, robots honoured, read-only: nothing is ever submitted, posted, bought or signed into)
  recover   a page that fails is noted and the next result is tried; when a step has nothing, the search is re-worded; the same page
            is never tried twice, so it cannot go round in circles; a step that still finds nothing says so and the run goes on
  check     every sentence of the answer must be supported by the page it cites (its words and every number in it); one that is not is removed
  finish    the answer, its numbered sources, what could not be read, and the next step (build a brand kit, a deck, ad creatives)
  survive   the run is saved to the member's own folder after every step; a run interrupted by a restart or left mid-way picks up
            from the first unfinished step the next time it is looked at

Private to the member: another member's run id is "not found". Zero AI is needed (the built-in writer quotes the pages); when a
writer is passed in (synth) its answer goes through the same check."""
import contextvars, hashlib, json, re, secrets, threading, time, traceback
from urllib.parse import urlparse

FLAG = "agent.research"
MAX_STEPS, PER_STEP, MAX_TRIES, REWORDS, MAX_READS, BUDGET_S, STALE_S = 5, 2, 5, 2, 14, 240, 45
SEARCH = FETCH = SYNTH = None          # swapped in by tests; None = the real safe reader / no AI writer
_LIVE, _LOCK = set(), threading.Lock()
_STOP = set("a an the and or of for to in on at by with from about is are was were be been do does did how what which who why when where can could should would i me my we our you your "
            "it its this that these those than then as vs versus compare comparison between best top find research look into across several sites sources please give tell".split())
_ID = re.compile(r"^[a-f0-9]{16}$")


class ResearchError(Exception): pass

def enabled():
    try:
        from . import member_features as MF
        return bool((MF.FEATURES.get(FLAG) or {}).get("visible"))
    except Exception: return False


# ------------------------------------------------------------------ plan
_CMP = re.compile(r"\bcompare\s+(.+?)(?:\s+(?:on|for|in terms of|by)\s+(.+))?$", re.I)
_VS = re.compile(r"(.+?)\s+(?:vs\.?|versus)\s+(.+)", re.I)
def _words(t): return [w for w in re.findall(r"[a-z0-9][a-z0-9'.-]*", str(t or "").lower()) if w not in _STOP and len(w) > 1]
def _tidy(t): return re.sub(r"\s+", " ", str(t or "")).strip(" .?!,;:")

def subjects(q):
    """The things to compare, when the ask is a comparison: ['Kajabi', 'Teachable', 'Podia'] and the angle ('pricing')."""
    q = _tidy(re.sub(r"^(?:please\s+|can you\s+|could you\s+)?(?:research|look into|find out|investigate)\s+(?:and\s+)?", "", _tidy(q), flags=re.I))
    m = _CMP.search(q); angle = ""
    if m: body, angle = m.group(1), _tidy(m.group(2) or "")
    else:
        m = _VS.search(q)
        if not m: return [], ""
        body = q
        a = re.search(r"\s+(?:on|for|in terms of)\s+(.+)$", body, re.I)
        if a: angle, body = _tidy(a.group(1)), body[:a.start()]
    body = re.sub(r"^(?:the\s+)?(?:pricing|prices?|costs?|features?|plans?)\s+of\s+", lambda x: "", body, flags=re.I)
    parts = [_tidy(p) for p in re.split(r"\s*,\s*(?:and\s+)?|\s+(?:and|vs\.?|versus|with|against|to)\s+", body) if _tidy(p)]
    parts = [p for p in parts if 1 < len(p) <= 60][:MAX_STEPS - 1]
    return (parts, angle) if len(parts) >= 2 else ([], "")

def plan(question, about=""):
    """The steps for a question. `about` is one short line on the member's business, used to keep searches on their market."""
    q = _tidy(question)
    if len(_words(q)) < 2: raise ResearchError("Tell me a bit more about what to research.")
    subs, angle = subjects(q); steps = []
    if subs:
        for s in subs: steps.append({"label": f"Read up on {s}", "query": _tidy(f"{s} {angle}"), "subject": s})
        kind = "compare"
    else:
        parts = [_tidy(p) for p in re.split(r"\s*;\s*|\s+and then\s+|\s+then\s+|\?\s+|\s+(?:and|plus)\s+(?=(?:what|how|who|which|why|where|when|find|check|list)\b)", q, flags=re.I) if len(_words(p)) >= 2][:MAX_STEPS - 1]
        if len(parts) >= 2:
            parts = [_tidy(re.sub(r"^(?:and\s+)?(?:then|also|next)\s+", "", p, flags=re.I)) for p in parts]
            for p in parts: steps.append({"label": p[0].upper() + p[1:90], "query": " ".join(_words(p))[:120], "subject": ""})
            kind = "parts"
        else:
            core = " ".join(_words(q))[:120]
            steps = [{"label": "Find what the main sources say", "query": core, "subject": ""}, {"label": "Look for a second view", "query": core + " guide", "subject": ""}]
            kind = "question"
    hint = " ".join(_words(about)[:3])
    for i, s in enumerate(steps):
        s.update(id=f"s{i + 1}", status="pending", tries=[], sources=[], note="", reworded=0)
        if hint and kind == "question" and not set(_words(about)[:3]) & set(_words(s["query"])): s["query_alt"] = f"{s['query']} {hint}"   # their market, as a second wording only
    steps.append({"id": "check", "label": "Check the answer against what I read", "status": "pending", "note": ""})
    steps.append({"id": "answer", "label": "Write the answer with sources", "status": "pending", "note": ""})
    return {"kind": kind, "steps": steps, "subjects": subs, "angle": angle}


# ------------------------------------------------------------------ storage (the member's own folder)
def _home(username):
    from .agent_memory import scope_dir
    d = scope_dir("research_runs") / hashlib.sha256(str(username).encode()).hexdigest()[:24]; d.mkdir(parents=True, exist_ok=True); return d

def _path(username, rid, texts=False):
    if not username or not _ID.match(str(rid or "")): return None
    return _home(username) / (f"{rid}.texts.json" if texts else f"{rid}.json")

def _write(p, obj):
    tmp = p.with_suffix(p.suffix + f".{threading.get_ident()}.tmp"); tmp.write_text(json.dumps(obj, ensure_ascii=False), encoding="utf-8")
    for i in range(40):          # a reader may hold the file for a moment (Windows refuses the swap while it does)
        try: tmp.replace(p); return
        except PermissionError: time.sleep(0.025)
    tmp.replace(p)

def _read(p):
    for i in range(40):          # ...and a read may land in the middle of a swap
        try: return json.loads(p.read_text(encoding="utf-8"))
        except (PermissionError, json.JSONDecodeError): time.sleep(0.025)
        except FileNotFoundError: return None
    return None

def _load(username, rid):
    p = _path(username, rid)
    return _read(p) if p and p.is_file() else None

def _texts(username, rid):
    p = _path(username, rid, True)
    return (_read(p) or {}) if p and p.is_file() else {}

def _save(username, run, texts=None):
    run["updated"] = run["beat"] = time.time()
    _write(_path(username, run["id"]), run)
    if texts is not None: _write(_path(username, run["id"], True), texts)

def view(run):
    """What the member's screen gets: no page text, only what to show."""
    keep = ("id", "question", "kind", "status", "steps", "sources", "answer", "removed", "couldnt", "next", "created", "updated", "error")
    v = {k: run.get(k) for k in keep}
    v["steps"] = [{k: s.get(k) for k in ("id", "label", "status", "note")} | {"read": len(s.get("sources") or []), "failed": len([t for t in s.get("tries") or [] if not t.get("ok")])} for s in run["steps"]]
    done = sum(1 for s in run["steps"] if s["status"] in ("done", "blocked")); v["progress"] = {"done": done, "of": len(run["steps"])}
    return v

def recent(username, n=12):
    out = []
    for p in sorted(_home(username).glob("*.json"), key=lambda p: -p.stat().st_mtime):
        if p.name.endswith(".texts.json") or p.name.endswith(".tmp"): continue
        try: r = _read(p) or {}; r["id"]; out.append({k: r.get(k) for k in ("id", "question", "status", "created", "updated")})
        except Exception: continue
        if len(out) >= n: break
    return out

def delete(username, rid):
    p = _path(username, rid)
    if not p or not p.is_file(): return False
    for x in (p, _path(username, rid, True)):
        try: x.unlink()
        except OSError: pass
    return True


# ------------------------------------------------------------------ read (with recovery)
def _host(u):
    try: return (urlparse(u).hostname or "").lower().removeprefix("www.")
    except Exception: return ""

def _search(q, n):
    if SEARCH: return SEARCH(q, n)
    from . import browser_service as bs
    return bs.search(q, n)

def _fetch(url):
    if FETCH: return FETCH(url)
    from . import browser_service as bs
    return bs.fetch(url, main_only=True)

def _why(e):
    m = re.sub(r"\s+", " ", str(e) or e.__class__.__name__)[:120]
    return m if not re.search(r"Traceback|Error\(|0x[0-9a-f]{6}", m) else "the page could not be read"

def sentences(text):
    return [s.strip() for s in re.split(r"(?<=[.!?])\s+|\n+", re.sub(r"[ \t]+", " ", str(text or ""))) if 30 <= len(s.strip()) <= 320]

def evidence(text, query, k=3):
    """The k sentences of a page that best answer the step, in page order."""
    want = set(_words(query))
    if not want: return []
    scored, seen = [], set()
    for i, s in enumerate(sentences(text)):
        w = set(_words(s)); hit = len(want & w); key = " ".join(sorted(w))
        if key in seen: continue                      # the same sentence repeated on the page counts once
        seen.add(key)
        if hit and not re.search(r"cookie|subscribe|sign up|log in|all rights reserved|privacy policy|javascript", s, re.I):
            scored.append((hit + (0.5 if re.search(r"\d", s) else 0) + min(len(w), 30) / 100.0, i, s))
    top = sorted(sorted(scored, reverse=True)[:k], key=lambda x: x[1])
    return [s for _, _, s in top]

def _step(run, texts, step, deadline):
    """Read up to PER_STEP pages from different sites for one step. Failures are recorded and another result is tried."""
    tried = {t["url"] for s in run["steps"] for t in s.get("tries") or []}
    used_hosts = {_host(run["sources"][n - 1]["url"]) for n in step["sources"]}
    queries = [step["query"]] + ([step["query_alt"]] if step.get("query_alt") else []) + [" ".join(_words(step["query"])[:4]) + x for x in (" review", " explained")]
    seen_q = set()
    for qi, q in enumerate(queries):
        if len(step["sources"]) >= PER_STEP or qi > REWORDS or time.time() > deadline: break
        if q in seen_q: continue
        seen_q.add(q)
        if qi: step["reworded"] = qi; step["note"] = "The first search did not give me enough, so I re-worded it."
        try: hits = list(_search(q, 8) or [])
        except Exception as e:
            step["tries"].append({"url": "search:" + q, "ok": False, "why": "the search did not answer (" + _why(e) + ")"}); continue
        for h in hits:
            if len(step["sources"]) >= PER_STEP or len([t for t in step["tries"] if not t["url"].startswith("search:")]) >= MAX_TRIES or time.time() > deadline: break
            url = str((h or {}).get("url") or "")
            if not url.startswith(("http://", "https://")) or url in tried or _host(url) in used_hosts: continue
            if sum(1 for s in run["steps"] for t in s.get("tries") or [] if not t["url"].startswith("search:")) >= MAX_READS: break
            tried.add(url)
            try:
                pg = _fetch(url); text = str(pg.get("text") or "")
                ev = evidence(text, step["query"])
                if len(text) < 200 or not ev: raise ResearchError("nothing on that page answered the question")
            except Exception as e:
                step["tries"].append({"url": url, "ok": False, "why": _why(e)}); continue
            n = len(run["sources"]) + 1
            run["sources"].append({"n": n, "url": str(pg.get("final_url") or url), "title": _tidy(pg.get("title") or (h or {}).get("title") or _host(url))[:110], "host": _host(url), "step": step["id"]})
            texts[str(n)] = {"text": text[:20000], "ev": ev}
            step["sources"].append(n); step["tries"].append({"url": url, "ok": True}); used_hosts.add(_host(url))
    bad = [t for t in step["tries"] if not t["ok"]]
    if step["sources"]:
        step["status"] = "done"
        if bad: step["note"] = f"{len(bad)} page{'s' if len(bad) != 1 else ''} could not be read, so I used {'another site' if len(bad) == 1 else 'other sites'}."
    else:
        step["status"] = "blocked"; step["note"] = "I could not read anything useful for this part" + (f" ({bad[-1]['why']})" if bad else "") + ". The rest carries on without it."


# ------------------------------------------------------------------ write + check
_MARK = re.compile(r"\[(\d{1,2})\]")
def _nums(s): return set(re.findall(r"\d+(?:[.,]\d+)*", _MARK.sub("", s)))

def supported(sentence, text):
    """True when the page really says this: every number in the sentence is on the page and most of its words are."""
    page = str(text or "").lower(); pn = set(re.findall(r"\d+(?:[.,]\d+)*", page))
    if not _nums(sentence) <= pn: return False
    w = [x for x in _words(_MARK.sub("", sentence)) if len(x) > 2]
    if not w: return False
    pw = set(_words(page))
    return sum(1 for x in w if x in pw) / len(w) >= 0.6

def check(answer, texts):
    """The answer with every unsupported sentence removed. -> (text, removed count). Headings (lines without a claim) are kept."""
    out, removed = [], 0
    for line in str(answer or "").split("\n"):
        if not line.strip(): out.append(line); continue
        head = re.match(r"^\s*(?:#{1,4}\s+.*|\*\*[^*]+\*\*:?\s*)$", line)
        if head: out.append(line); continue
        lead = re.match(r"^(\s*(?:[-*]\s+|\*\*[^*]+\*\*:?\s*)?)", line).group(1); body = line[len(lead):]
        keep = []
        for s in re.findall(r"[^.!?]+(?:[.!?]+(?:\s*\[\d{1,2}\])*|$)", body):
            if not s.strip(): continue
            ns = [m for m in _MARK.findall(s)]
            if ns and all(supported(s, (texts.get(n) or {}).get("text")) for n in ns): keep.append(s.strip())
            else: removed += 1
        if keep: out.append(lead + " ".join(keep))
    text = re.sub(r"\n{3,}", "\n\n", "\n".join(out)).strip()
    text = re.sub(r"(?m)^\s*(?:#{1,4}\s+.*|\*\*[^*]+\*\*:?)\s*\n(?=\s*(?:#{1,4}\s|\*\*[^*]+\*\*:?\s*$|\Z))", "", text + "\n").strip()   # a heading left with nothing under it goes too
    return text, removed

def write(run, texts):
    """The built-in writer: for each step, what the pages say, in their own words, each sentence with its source number."""
    lines = []
    for s in run["steps"]:
        if s["id"] in ("check", "answer"): continue
        title = s.get("subject") or s["label"]
        got = [f"{ev.rstrip('.!? ')}. [{n}]" for n in s.get("sources") or [] for ev in (texts.get(str(n)) or {}).get("ev", [])[:2]]
        if got: lines += [f"**{title}**", " ".join(got), ""]
    return "\n".join(lines).strip()

def next_steps(run, about=""):
    q = _tidy(run["question"]); out = []
    handle = re.search(r"@[A-Za-z0-9_.]{2,30}", q)
    if handle: out.append({"label": f"Build a brand kit from {handle.group(0)}", "ask": f"build my brand kit from {handle.group(0)}"})
    out.append({"label": "Turn this into a slide deck", "ask": f"make a slide deck about {q[:140]}"})
    out.append({"label": "Make ad creatives from it", "ask": "make me ad creatives"})
    return out[:3]


# ------------------------------------------------------------------ run
def advance(username, rid, about=""):
    """Carry a run on from its first unfinished step until it is finished. Safe to call again after a restart: finished steps are not redone."""
    run = _load(username, rid)
    if not run or run["status"] != "running": return run
    texts = _texts(username, rid); deadline = time.time() + BUDGET_S
    try:
        for s in run["steps"]:
            if s["id"] in ("check", "answer") or s["status"] in ("done", "blocked"): continue
            s["status"] = "running"; _save(username, run, texts)
            _step(run, texts, s, deadline); _save(username, run, texts)
        chk = next(s for s in run["steps"] if s["id"] == "check"); ans = next(s for s in run["steps"] if s["id"] == "answer")
        if not run["sources"]:
            for s in (chk, ans): s["status"] = "blocked"
            run.update(status="done", answer="", couldnt=_couldnt(run), next=[],
                       error="I could not read any page for this, so there is no answer I can stand behind. Nothing was made up. Try again in a little while, or give me a page to start from.")
            _save(username, run, texts); return run
        chk["status"] = "running"; _save(username, run, texts)
        draft = ""
        if SYNTH:
            try: draft = str(SYNTH(run, texts) or "")
            except Exception: traceback.print_exc()
        text, removed = check(draft, texts) if draft else ("", 0)
        if len(text) < 80: text, r2 = check(write(run, texts), texts); removed += r2 if not draft else 0     # the writer's answer did not survive the check: quote the pages instead
        chk["status"] = "done"; chk["note"] = (f"Removed {removed} sentence{'s' if removed != 1 else ''} the sources did not back up." if removed else "Every sentence is backed by the page it came from.")
        ans["status"] = "done"
        run.update(status="done", answer=text, removed=removed, couldnt=_couldnt(run), next=next_steps(run, about))
        _save(username, run, texts)
    except Exception as e:
        traceback.print_exc()
        run.update(status="failed", error="Something went wrong part-way through. What I had read so far is kept below."); run["detail"] = _why(e)
        try: _save(username, run, texts)
        except Exception: pass
    return run

def _couldnt(run):
    return [{"url": t["url"], "why": t["why"]} for s in run["steps"] for t in s.get("tries") or [] if not t.get("ok") and not t["url"].startswith("search:")][:8]

def _spawn(username, rid, about=""):
    key = (str(_home(username)), rid)
    with _LOCK:
        if key in _LIVE: return False
        _LIVE.add(key)
    def work():
        try: advance(username, rid, about)
        finally:
            with _LOCK: _LIVE.discard(key)
    threading.Thread(target=contextvars.copy_context().run, args=(work,), daemon=True, name=f"research-{rid}").start()
    return True

def start(username, question, tid=None, about="", background=True):
    """Plan a run and start it. Returns the run (status 'running'); the work carries on in the background."""
    if not enabled(): raise ResearchError("Research runs are switched off.")
    p = plan(question, about)
    run = {"id": secrets.token_hex(8), "question": _tidy(question)[:400], "kind": p["kind"], "status": "running", "steps": p["steps"], "sources": [], "answer": "", "removed": 0,
           "couldnt": [], "next": [], "created": time.time(), "tid": tid, "about": about[:200], "error": ""}
    _save(username, run, {})
    if background: _spawn(username, run["id"], about)
    else: run = advance(username, run["id"], about)
    return run

def get(username, rid, resume=True):
    """The member's own run, or None. A run left unfinished (a restart, a crash) is picked up again from where it stopped."""
    run = _load(username, rid)
    if not run: return None
    if resume and run["status"] == "running" and time.time() - float(run.get("beat") or 0) > STALE_S:
        if _spawn(username, rid, run.get("about") or ""): run["resumed"] = True
    return run

def wait(username, rid, seconds=120.0, tick=None):
    """Block until the run finishes or the time is up. tick(run) is called on each change (live progress in chat)."""
    end = time.time() + seconds; last = None
    while True:
        run = get(username, rid)
        if not run: return None
        sig = json.dumps([(s["status"], s.get("note")) for s in run["steps"]])
        if tick and sig != last: last = sig; tick(run)
        if run["status"] != "running" or time.time() > end: return run
        time.sleep(0.15)
