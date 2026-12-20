"""What the member computer can do, one function per tool. Each takes the task context and its args, does ONE thing, and returns
a short observation (what the agent sees next). Code always runs inside the member's sandbox (sandbox.run_job); web search and
page fetches run host-side through the guarded browser_service (public sites only); the browser runs inside the sandbox behind
the guarded egress proxy; MBang AI tools run through the normal agent tool table, so their approval rules apply unchanged.
Nothing here sends, posts, spends or deploys: outgoing items only ever land in the approval queue."""
from __future__ import annotations
from .. import plurals as _pl
import json, os, re, time
from pathlib import Path
from . import sandbox as sb

MAX_FILE = 2 * 1024 * 1024
TEXT_OK = re.compile(r"\.(?:md|txt|csv|json|py|html|htm|tsv|yaml|yml|xml|js|css|sql|log)$", re.I)

class ToolError(Exception): pass

def _clip(s, n=3000):
    s = str(s or "")
    return s if len(s) <= n else s[:n // 2] + f"\n…[{len(s) - n} chars cut]…\n" + s[-n // 2:]

def _store_room(ctx, add):
    used = sb.usage_bytes(ctx.key)
    if used + add > ctx.cfg["agentpc_disk_mb"] * 1024 * 1024: raise ToolError(f"Your computer's disk is full ({used // 1048576} MB used of {ctx.cfg['agentpc_disk_mb']} MB). Delete files or wipe it.")

def write_file(ctx, a):
    path, content = str(a.get("path") or ""), a.get("content")
    if content is None: raise ToolError("write_file needs content")
    data = content if isinstance(content, bytes) else content.encode() if isinstance(content, str) else json.dumps(content, indent=1).encode()
    if len(data) > (MAX_FILE * 3 if isinstance(content, bytes) else MAX_FILE): raise ToolError("That file is over 2 MB; write it from code instead.")
    _store_room(ctx, len(data))
    kept = False
    with sb.member_lock(ctx.key):
        p = sb.safe_path(ctx.key, path); p.parent.mkdir(parents=True, exist_ok=True)
        kept = _keep_version(ctx.key, p)   # agentichard E6: overwriting never loses the old file (restore_file undoes it)
        tmp = p.with_name(p.name + ".tmp"); tmp.write_bytes(data); os.replace(tmp, p)
    ctx.touched(path)
    return f"Saved {path} ({len(data):,} bytes)." + (f" The previous version is kept: restore_file {path} undoes this." if kept else "")

KEEP_VERSIONS, VERSION_MAX = 5, 2 * 1024 * 1024
def _versions_dir(key, p):
    """Old copies live next to (not inside) the member's files store, so they never count as files or leak into downloads."""
    root = sb.store(key).resolve(); rel = p.resolve().relative_to(root)
    return root.parent / "versions" / rel

def _keep_version(key, p):
    if not p.is_file() or p.is_symlink() or p.stat().st_size > VERSION_MAX: return False
    vd = _versions_dir(key, p); vd.mkdir(parents=True, exist_ok=True)
    olds = sorted(vd.glob("*.bak"))
    if olds and olds[-1].read_bytes() == p.read_bytes(): return True
    import shutil as _sh, time as _t
    _sh.copy2(p, vd / f"{_t.time_ns()}.bak")
    for x in sorted(vd.glob("*.bak"))[:-KEEP_VERSIONS]: x.unlink()
    return True

def restore_file(ctx, a):
    """Undo the last overwrite of a file (the current content is kept as a version too, so a restore can itself be undone)."""
    path = str(a.get("path") or "")
    with sb.member_lock(ctx.key):
        p = sb.safe_path(ctx.key, path)
        vd = _versions_dir(ctx.key, p); olds = sorted(vd.glob("*.bak")) if vd.is_dir() else []
        if not olds: raise ToolError(f"There is no earlier version of {path} to restore.")
        last = olds[-1]; data = last.read_bytes()
        if p.is_file() and p.read_bytes() == data and len(olds) > 1: last = olds[-2]; data = last.read_bytes()
        _keep_version(ctx.key, p)
        p.parent.mkdir(parents=True, exist_ok=True); tmp = p.with_name(p.name + ".tmp"); tmp.write_bytes(data); os.replace(tmp, p)
    ctx.touched(path)
    return f"Restored the earlier version of {path} ({len(data):,} bytes). Your newer version is kept too."

def read_file(ctx, a):
    p = sb.safe_path(ctx.key, a.get("path"))
    if not p.is_file(): raise ToolError(f"No file called {a.get('path')} on your computer.")
    if not TEXT_OK.search(p.name): return f"{a.get('path')} is a binary file ({p.stat().st_size:,} bytes); read it from code."
    return _clip(p.read_text(errors="replace"), int(a.get("max_chars") or 6000))

def list_files(ctx, a=None):
    fs = sb.list_files(ctx.key)
    return "\n".join(f"{f['path']}  ({f['bytes']:,} bytes)" for f in fs[:200]) or "(no files yet)"

def _job(ctx, argv, kind="code", **kw):
    left = ctx.t_end - time.time()
    if left < 5: raise ToolError("This task is out of time.")
    before = _sig(ctx.key)
    res = sb.run_job(ctx.key, argv, kind=kind, timeout_s=min(int(left), kw.pop("timeout_s", None) or 10 ** 6), tenant=ctx.tenant, username=ctx.username,
                     task=str(ctx.task_id), on_wait=lambda: ctx.note("Queued: every computer slot on this server is busy, waiting for one."), cfg=ctx.cfg, **kw)
    ctx.note_done()
    if res.get("cancelled"): raise sb.Cancelled("Stopped: you cancelled this task.")
    if not res.get("ok", True) and res.get("error"): raise ToolError(f"The computer couldn't start that step ({res['error']}).")
    ctx.compute += float(res.get("secs") or 0)
    for path, sig in _sig(ctx.key).items():   # the store is copied in and back, so mtimes all move: compare size + content hash
        if before.get(path) != sig: ctx.touched(path)
    return res

def _sig(key):
    import hashlib
    out = {}
    for f in sb.list_files(key, 2000):
        try: h = hashlib.blake2b(sb.safe_path(key, f["path"]).read_bytes(), digest_size=12).hexdigest() if f["bytes"] <= 64 * 1048576 else f["mtime"]
        except Exception: h = f["mtime"]
        out[f["path"]] = (f["bytes"], h)
    return out

def _report(res):
    bits = []
    if res.get("timed_out"): bits.append("STOPPED: hit the time limit")
    if res.get("oom_killed"): bits.append("STOPPED: ran out of memory")
    if res.get("pids_limited"): bits.append("hit the process limit")
    out = f"exit {res.get('exit')} in {res.get('secs')}s" + (f" [{'; '.join(bits)}]" if bits else "")
    # polish2: the HINT goes right under the exit line; at the end it was clipped out of the model's view (it sees ~1800 chars of a step)
    hint = _hint(f"{res.get('stdout') or ''}\n{res.get('stderr') or ''}")
    if hint: out += "\nHINT: " + hint
    if res.get("stdout"): out += "\nSTDOUT:\n" + _clip(res["stdout"], 2500)
    if res.get("stderr"): out += "\nSTDERR:\n" + _clip(res["stderr"], 1500)
    return out

# polish1: well-known test pitfalls the model loops on; the key line is often clipped out of a long traceback
_HINTS = (
    (re.compile(r"no such table", re.I),
     "'no such table' under pytest usually means the tables are created in a lifespan/startup hook, which TestClient(app) only runs "
     "inside `with TestClient(app) as client:`. Create the tables at import time (call init_db() at module level) or use the `with` form, "
     "and give tests their own temporary database file."),
    (re.compile(r"assert 422 == 20[01]\b"),
     "422 means FastAPI rejected the request before your route ran: the JSON the test sent doesn't match the route's Pydantic model "
     "(typically a PUT/PATCH sending only some fields, e.g. {'status': ...}, to a model whose other fields are required). Print response.json() "
     "to see the missing field, then give updates their own model with every field Optional (e.g. BookingUpdate) or send the full body."),
    (re.compile(r"assert 4(?!22)\d\d == 20[01]\b"),
     "your route answered 4xx: if it wraps the work in `except Exception as e: raise HTTPException(400, str(e))`, the real error is hidden "
     "in response.json()['detail'] - print it in the test (or drop the blanket except) and fix that error."),
    (re.compile(r"ModuleNotFoundError: No module named '(?:app|main)'"),
     "the test cannot import your app module: run pytest from the project folder (cd into it first) or add a conftest.py that puts the project folder on sys.path."),
)

def _hint(text):
    return " ".join(h for rx, h in _HINTS if rx.search(text or ""))[:600]

def run_python(ctx, a):
    code = str(a.get("code") or "")
    if not code.strip(): raise ToolError("run_python needs code")
    name = re.sub(r"[^A-Za-z0-9_-]", "_", str(a.get("save_as") or ""))[:40]
    rel = f"scripts/{name}.py" if name else f".apc/step_{ctx.n}.py"
    write_file(ctx, {"path": rel, "content": code})
    if not name: ctx.untouch(rel)
    res = _job(ctx, ["python3", rel])
    out = _report(res); extra = _stale_db_hint(ctx, res)
    if extra:
        head, _, rest = out.partition("\n")
        out = head + "\n" + extra + ("\n" + rest if rest else "")
    return out

_DB_FAIL = re.compile(r"assert (?:4(?!22)\d\d|500) == 20[01]\b|OperationalError|has no column named|no such column|NOT NULL constraint failed", re.I)
def _stale_db_hint(ctx, res):
    """polish3: a SQLite file left by an earlier version of the app keeps its OLD schema (CREATE TABLE IF NOT EXISTS never changes it),
    so every rewrite of the app still fails the same way. Name the leftover file(s) so the model deletes them instead of looping."""
    if res.get("exit") in (0, None) or not _DB_FAIL.search(f"{res.get('stdout') or ''}\n{res.get('stderr') or ''}"): return ""
    try: dbs = [f["path"] for f in sb.list_files(ctx.key, 2000) if re.search(r"\.(?:db|sqlite3?)$", f["path"], re.I)]
    except Exception: return ""
    if not dbs: return ""
    return ("HINT: these database files are left over from earlier runs: " + ", ".join(dbs[:5]) + ". If you changed the table columns since they "
            "were made, they still have the OLD schema (CREATE TABLE IF NOT EXISTS won't update them): delete them (rm) before re-running the tests, "
            "and point the tests at a fresh temporary database so a stale file can't break them again.")

def shell(ctx, a):
    cmd = str(a.get("cmd") or "")
    if not cmd.strip(): raise ToolError("shell needs cmd")
    res = _job(ctx, ["/bin/bash", "-c", cmd])
    out = _report(res); extra = _stale_db_hint(ctx, res)
    if extra:
        head, _, rest = out.partition("\n")
        out = head + "\n" + extra + ("\n" + rest if rest else "")
    return out

def web_search(ctx, a):
    from .. import browser_service as bs
    q = str(a.get("query") or "").strip()[:200]
    if not q: raise ToolError("web_search needs a query")
    try: hits = bs.search(q, int(a.get("n") or 6))
    except Exception as e: ctx.web_fail(f"search '{q[:60]}': {e}"); return f"Web search failed: {str(e)[:200]}"
    for h in hits: ctx.source(h.get("url"), h.get("title"))
    return "\n".join(f"{i + 1}. {h.get('title')}\n   {h.get('url')}\n   {str(h.get('snippet') or '')[:220]}" for i, h in enumerate(hits)) or "No results."

def fetch_url(ctx, a):
    from .. import browser_service as bs
    url = str(a.get("url") or "")
    try: r = bs.fetch_readable(url, tenant=getattr(ctx, "tenant", None))
    except Exception as e: ctx.web_fail(f"fetch {url[:80]}: {e}"); return f"Couldn't open {url}: {str(e)[:200]}"
    if r.get("wall"):
        ctx.web_fail(f"fetch {url[:80]}: {r.get('wall')}")
    ctx.source(r.get("final_url") or url, r.get("title"))
    if a.get("save_as"):
        write_file(ctx, {"path": a["save_as"], "content": json.dumps({k: r.get(k) for k in ("url", "final_url", "status", "title", "text", "meta", "links", "wall", "via")}, indent=1, default=str)})
    note = f" [{r['wall']}]" if r.get("wall") else ""
    return f"{r.get('status')} {r.get('title')}{note}\n{r.get('final_url')}\n" + _clip(r.get("text"), int(a.get("max_chars") or 3500))

def browse(ctx, a):
    url = str(a.get("url") or "")
    acts = [{"do": "goto", "url": url}] if url else []
    for x in (a.get("actions") or [])[:8]:
        if isinstance(x, dict) and x.get("do") in ("goto", "click", "scroll"): acts.append({k: str(v)[:400] for k, v in x.items()})
    if not acts: raise ToolError("browse needs a url")
    from .. import browser_service as bs
    for x in acts:
        if x["do"] == "goto":
            try: bs.guard_url(x["url"])
            except Exception as e: ctx.web_fail(f"browse {x['url'][:80]}: {e}"); return f"Refused {x['url']}: {e}"
    res = _job(ctx, ["python3", "-I", "/opt/apc/browse_job.py", json.dumps({"actions": acts})], kind="browser", net="proxy", mode="fresh", outdir="browser")
    try: data = json.loads((res.get("stdout") or "").strip().splitlines()[-1])
    except Exception: return "The browser didn't finish: " + _report(res)
    eg = res.get("egress") or {}
    for b in eg.get("blocked") or []:
        if not re.search(r"googleapis|clients2\.google|dl\.google", b): ctx.blocked.append(b)
    ctx.n_pages += 1
    rel = f"browser/pages_{ctx.n}.json"
    write_file(ctx, {"path": rel, "content": json.dumps(data, indent=1)})
    out = []
    for p in data.get("pages") or []:
        if p.get("error"): ctx.web_fail(f"browse {p.get('url')}: {p['error'][:120]}"); out.append(f"ERROR {p.get('url')}: {p['error'][:200]}"); continue
        ctx.source(p.get("url"), p.get("title"))
        if p.get("shot"): ctx.touched("browser/" + p["shot"].split("/", 1)[-1])
        out.append(f"PAGE {p.get('status')} {p.get('title')} — {p.get('url')}\nHEADINGS: {' | '.join(p.get('heads') or [])[:600]}\n"
                   f"TABLES: {len(p.get('tables') or [])} (rows: {[len(t) for t in p.get('tables') or []]})  LINKS: {len(p.get('links') or [])}\n"
                   f"TEXT: {_clip(p.get('text'), 2000)}")
    if data.get("blocked"): out.append(f"Blocked (read-only browser): {data['blocked'][:5]}")
    return f"Saved the full page data to {rel}.\n" + "\n\n".join(out)

def member_browser(ctx, a):
    """Package 39: the member's own supervised browser (shown beside the chat). The agent runs the plan; a password / one-time code /
    CAPTCHA / 2-step prompt pauses it and notifies the member, who takes control and hands back; the task then resumes from the
    current page. The agent never types into those fields and never sees their values."""
    from . import browser_session as BS
    from . import guard as G
    m = BS.MANAGER
    cur = m.current(ctx.tenant, ctx.username)
    if cur is not None and cur.state not in BS.TERMINAL and not a.get("url"):
        return f"Your browser task is {cur.state} (step {cur.cursor} of {len(cur.plan)})." + (" The member needs to sign in in the browser pane, then press Hand back." if cur.state == "login_required" else "")
    url = str(a.get("url") or "")
    steps = a.get("steps") if isinstance(a.get("steps"), list) else [{"do": "goto", "url": url}]
    try:
        s = m.start(ctx.user, ctx.tenant, start_url=url, plan=steps[:BS.MAX_STEPS], goal=str(a.get("goal") or ctx.text or "")[:300], run=False)
        state = m.run_agent(s)
    except BS.BrowserError as e:
        ctx.web_fail(f"member_browser {url[:80]}: {e.msg}"); return f"Browser refused: {e.msg}"
    if state == "login_required":
        kinds = ", ".join((s.needs or {}).get("kinds") or [])
        return (f"Paused for the member: {(s.needs or {}).get('host') or 'the site'} asks for {kinds}. I've notified them in the app; they take control in "
                "the browser pane, do it themselves and press Hand back. I never type passwords or codes. Don't retry until they hand back.")
    page = m.agent_context(s).get("page") if s.driver is not None else (s.result or {})
    return f"Browser task {state}." + (chr(10) + G.fence("member_browser", json.dumps(page, default=str)[:3000]) if page else "")

def mbang(ctx, a):
    """One request handed to the regular MBang AI tools (build, funnel, email sequence, CRM, webinar...), in this same chat turn."""
    from .. import agent
    req = str(a.get("request") or "").strip()
    if not req: raise ToolError("mbang needs a request")
    turn, user = ctx.turn, ctx.user
    tok = INNER.set(True)
    try:
        p, how = agent.plan(req, turn.tid, user)
    finally: INNER.reset(tok)
    if p.get("action") != "tools" or not p.get("calls"):
        return "The tools answered without running anything: " + str(p.get("reply") or p.get("question") or "")[:600]
    ev0, dl0 = len(turn.events), len(turn.deliverables)
    said = []
    tok = INNER.set(True)
    ut = getattr(turn, "user_text", None); turn.user_text = req   # the tools title things from the request I hand them, not the whole chat line
    try:
        from . import guard as _G
        for i, c in enumerate(p["calls"][:4]):
            if c.get("tool") == "computer": continue
            _cls = _G.call_blocked_class(c)   # agentichard: a planned call that pauses/resumes/changes ad spend is refused
            if _cls:
                _G.refused(ctx, "mbang", _G.Refused(f"ads_{_cls}", _G._ADS_MSG[_cls])); said.append(f"{c['tool']}: refused ({_G._ADS_MSG[_cls]})"); continue
            sid = f"{ctx.sid}.{ctx.n}.{i + 1}"
            turn.step(sid, label=agent._lab(c["tool"]), tool=c["tool"], status="running")
            try: r = agent.TOOLS[c["tool"]](turn, sid, c, user) or {}
            except Exception as e:
                turn.step(sid, status="error", label=f"{agent._lab(c['tool'])} didn't finish", detail=str(e)[:160]); said.append(f"{c['tool']}: failed ({str(e)[:120]})"); continue
            said.append(f"{c['tool']}: " + ", ".join(f"{k}={str(v)[:80]}" for k, v in r.items() if k in ("status", "ids", "url", "queued", "score", "title")))
    finally: INNER.reset(tok); turn.user_text = ut
    links, cards = [], []
    for ev in turn.events[ev0:]:
        if ev.get("t") != "card": continue
        cards.append(ev.get("kind"))
        site = ev.get("site") or {}
        # published (own domain) beats the hosted page; the hosted /s/<slug>/... page is live on this app either way
        u = ((site.get("published") or {}).get("url") or site.get("url") or ev.get("url")) if ev.get("kind") in ("site", "page") else None
        if u and u not in links: links.append(u)
        if ev.get("kind") == "queue": ctx.approvals.append(str(ev.get("text") or "Drafts are waiting in your approval queue.")[:160])
        if ev.get("kind") == "ex_action": ctx.approvals.append((ev.get("action") or {}).get("summary", {}).get("text", "an action")[:160])
    from .. import mbang as mb
    saved = []
    for d in turn.deliverables[dl0:]:
        try:
            md = (mb.deliverable(d.get("id")) or {}).get("markdown") or ""
            if md:
                rel = "mbang/" + re.sub(r"[^A-Za-z0-9_-]+", "_", str(d.get("title") or "deliverable"))[:50] + f"_{d.get('id')}.md"
                write_file(ctx, {"path": rel, "content": md}); saved.append(rel)
        except Exception: pass
    for u in links: ctx.links.append(u)
    return (f"Ran: {'; '.join(said)}\nLinks: {links or 'none'}\nSaved: {saved or 'nothing'}\nCards shown: {cards}\n"
            f"Approvals waiting: {ctx.approvals or 'none'}")

def remember(ctx, a):
    """Per-member memory: a short lasting note kept in this member's own sandbox folder."""
    from . import guard as _G
    return _G.remember(ctx, a.get("note"))

def queue_for_approval(ctx, a):
    """Outgoing message drafts go to the approval queue. Nothing is sent from the computer, ever."""
    from .. import db
    items = a.get("items") or [a]
    n = 0
    from .. import action_safety as _AS
    skipped = 0
    for it in items[:25]:
        ch = str(it.get("channel") or "email")[:20]; rcp = str(it.get("recipient") or "").strip()[:200]
        if not rcp: continue
        if _AS.never_contact(rcp): skipped += 1; continue   # agentichard: never-contact addresses are not even drafted
        db.enqueue(f"agentpc-{ctx.task_id}", "computer", str(it.get("kind") or "follow-up")[:40], ch, rcp, str(it.get("subject") or "")[:200],
                   str(it.get("body") or "")[:8000], meta={"source": "member computer", "task": ctx.task_id, "member": ctx.key, "demo": bool(it.get("demo")), "from_web": bool(getattr(ctx, "tainted", False))}, demo=bool(it.get("demo")))
        n += 1
    ctx.queued += n
    return f"{_pl.n(n, 'draft')} put in the approval queue. Nothing was sent." + (f" {skipped} skipped: on the never-contact list." if skipped else "")

PREVIEW_EXT = re.compile(r"\.(?:html?|css|js|mjs|json|svg|png|jpe?g|gif|webp|ico|txt|md|woff2?|map)$", re.I)
PREVIEW_MAX = 10 * 1048576

def publish_preview(ctx, a):
    """grokparity-v1: a static web build (index.html + css/js/assets) from the member's files gets a shareable preview link.
    The files are COPIED out of the sandbox store (the sandbox never sees or serves them) and served sandboxed under /p/<token>/
    (opaque origin, no cookies, no app API, no network calls), so nothing in the preview can touch the app, other members or the host."""
    import secrets, shutil
    d = str(a.get("dir") or "").strip().strip("/") or "."
    root = sb.store(ctx.key).resolve()
    src = root if d == "." else sb.safe_path(ctx.key, d)
    if not src.is_dir() or not (src / "index.html").is_file(): raise ToolError(f"{d}/index.html not found: put the web build (index.html + assets) in one folder first.")
    files, total = [], 0
    for p in sorted(src.rglob("*")):
        if p.is_symlink(): raise ToolError("symlinks can't be published")
        if not p.is_file(): continue
        rel = p.relative_to(src)
        if any(x.startswith(".") or x in ("node_modules", "__pycache__", ".venv", "venv") for x in rel.parts): continue
        if not PREVIEW_EXT.search(p.name): continue
        total += p.stat().st_size; files.append((rel, p))
        if len(files) > 300 or total > PREVIEW_MAX: raise ToolError("That build is too big to preview (max 300 files / 10 MB).")
    tok = secrets.token_urlsafe(12).replace("-", "x").replace("_", "y")
    dst = sb.store(ctx.key).parent / "published" / tok
    for rel, p in files:
        q = dst / rel; q.parent.mkdir(parents=True, exist_ok=True, mode=0o700); shutil.copyfile(p, q)
    url = f"/p/{tok}/"
    ctx.links.append(url)
    ctx.links.append(url + "_download.zip")
    return f"Published {len(files)} files ({total:,} bytes) from {d}/ as a preview: {url} (sandboxed: no cookies, no network calls, no localStorage). Download zip of the same files: {url}_download.zip"

def _missing_form_routes(tok, html):
    """POST-form actions on the app's front page the server can't take. Probed with OPTIONS (Flask answers it per route, FastAPI 404s an
    unknown path), so the check never runs an action."""
    from . import apps as A
    acts = []
    for f in re.finditer(r"<form\b([^>]*)>", html or "", re.I):
        at = f.group(1)
        if not re.search(r"""method\s*=\s*["']?post""", at, re.I): continue
        mm = re.search(r"""action\s*=\s*["']([^"'#?]*)""", at, re.I)
        act = (mm.group(1) if mm else "").strip()
        if not act or re.match(r"^(?:[a-z]+:)?//", act, re.I) or act in acts: continue
        acts.append(act)
    miss = []
    for act in acts[:6]:
        try:
            r = A.request(tok, "OPTIONS", act if act.startswith("/") else "/" + act, timeout=10)
            allow = (r.headers.get("allow") or "").upper()
            if r.status_code == 404 or (allow and "POST" not in allow): miss.append(act)
        except Exception: pass
    return miss

def _app_sources(root, limit=40):
    """pass8: the app's own source (templates + python), read host-side from the member store, capped."""
    html, py = [], []
    try:
        for f in sorted(Path(root).rglob("*"))[:400]:
            if f.is_symlink() or not f.is_file() or any(x.startswith(".") or x in ("node_modules", "__pycache__", "venv", ".venv") for x in f.relative_to(root).parts): continue
            if f.stat().st_size > 200_000: continue
            if f.suffix.lower() in (".html", ".htm", ".jinja", ".j2") and len(html) < limit: html.append(f.read_text(errors="replace"))
            elif f.suffix == ".py" and len(py) < limit: py.append(f.read_text(errors="replace"))
    except Exception: pass
    return html, py

def _template_forms(html_list):
    """pass8: POST form actions written in the templates, including forms inside {% for %} loops that an empty front page never renders."""
    out = []
    for h in html_list:
        for f in re.finditer(r"<form\b([^>]*)>", h, re.I):
            at = f.group(1)
            if not re.search(r"""method\s*=\s*["']?post""", at, re.I): continue
            mm = re.search(r"""action\s*=\s*"([^"#?]*)"|action\s*=\s*'([^'#?]*)'""", at, re.I)
            act = ((mm.group(1) if mm and mm.group(1) is not None else (mm.group(2) if mm else "")) or "").strip()
            if not act or "url_for" in act or "{%" in act or re.match(r"^(?:[a-z]+:)?//", act, re.I): continue
            act = re.sub(r"\{\{[^}]*\}\}", "1", act)
            if "{" in act or act in out: continue
            out.append(act)
    return out

def _tuple_rows_bug(html_list, py_list):
    """pass8 (bake-schedule app): sqlite rows are plain tuples unless row_factory is set, so {{ bake.loaf }} renders blank and
    {% if bake.done %} is always false. Returns the first offending 'var.attr' or ''."""
    src = "\n".join(py_list)
    if "sqlite3" not in src or "row_factory" in src or not re.search(r"\.fetch(?:all|one)\(", src) or re.search(r"\bsqlalchemy\b|\bdict\(zip\(", src, re.I): return ""
    for h in html_list:
        for v in set(re.findall(r"\{%-?\s*for\s+(\w+)\s+in\b", h)):
            m = re.search(r"\{\{-?\s*" + v + r"\.(?!items\b|keys\b|values\b)(\w+)|\{%-?\s*if\s+(?:not\s+)?" + v + r"\.(\w+)", h)
            if m: return f"{v}.{m.group(1) or m.group(2)}"
    return ""

def publish_app(ctx, a):
    """grokparity2-v1: a working web app (Python server: Flask / FastAPI / http.server + its HTML/JS) gets a LIVE shareable link /p/<token>/
    that serves the running app from its own locked-down sandbox (agentpc/apps.py). Test-starts it now and reports errors back."""
    from . import apps as A
    if not A.available(): raise ToolError("Live app links aren't available on this server (" + ("unsupported platform: " + sb.platform_name() if not sb.platform_supported() else "launcher not installed") + "); give the member the zip instead.")
    try: m = A.publish(ctx.key, a.get("dir"), a.get("start"), a.get("title") or "")
    except (A.AppError, sb.ComputerError) as e: raise ToolError(str(e))
    A.prune_member(ctx.key, keep=m["tok"])
    try:
        r = A.request(m["tok"], "GET", "/", timeout=20)
        code, body = r.status_code, r.text[:300]
    except A.AppError as e:
        A.stop(m["tok"]); time.sleep(1)
        raise ToolError(f"The app didn't start ({e}). Its log:\n{A.log_tail(m['tok'], 2500) or '(empty)'}\nFix it and call publish_app again.")
    except Exception as e:
        raise ToolError(f"The app started but GET / failed: {type(e).__name__}. Log:\n{A.log_tail(m['tok'], 2500)}")
    if code >= 500:
        raise ToolError(f"The app is running but GET / returned {code}. Log:\n{A.log_tail(m['tok'], 2500)}\nFix it and call publish_app again.")
    miss = _missing_form_routes(m["tok"], r.text)
    try: srcs = _app_sources(sb.safe_path(ctx.key, m["dir"]))
    except Exception: srcs = ([], [])
    try:
        more = [x for x in _template_forms(srcs[0]) if x not in miss]
        if more: miss += _missing_form_routes(m["tok"], "".join(f'<form method="post" action="{x}">' for x in more[:6]))
    except Exception: pass
    bug = _tuple_rows_bug(*srcs)
    if bug and not miss:
        return (f"NOT DONE: {m['url']} is up, but the page reads {{{{ {bug} }}}} from sqlite rows that are plain tuples, so every saved item shows blank "
                "and ticks never show. Set conn.row_factory = sqlite3.Row on every connection (or pass dicts), test add -> list -> tick -> delete "
                "with the Flask test client, and call publish_app again.")
    if miss:   # the page posts to routes the server doesn't have (the model wrote the template and server out of step)
        return (f"NOT DONE: {m['url']} is up, but its page posts to {', '.join(miss)} and the server has no POST route for it. "
                "Make the HTML forms and the server routes match, re-check, and call publish_app again.")
    ctx.links.append(m["url"]); ctx.app_pub = {"dir": m["dir"], "t": time.time(), "url": m["url"]}
    z = f" Source zip: {m['zip']}." if m.get("zip") else ""
    return (f"LIVE: {m['url']} is serving the running app (GET / -> {code}; start: {' '.join(m['start'])}). {m['files']} files.{z} "
            f"It sleeps after {A.idle_s() // 60} idle minutes and wakes on the next visit; its saved data persists. Page starts: {body[:160]!r}")

def preview_file(tok, rel):
    """Host side for GET /p/<token>/<path>: the published copy only, never the live member store."""
    import glob
    if not re.fullmatch(r"[A-Za-z0-9]{12,24}", tok or ""): return None
    hits = glob.glob(os.path.join(sb.base(), "members", "*", "published", tok))
    if len(hits) != 1: return None
    root = Path(hits[0]).resolve(); rel = (rel or "").strip("/") or "index.html"
    if "\x00" in rel or any(x in ("..",) or x.startswith(".") for x in Path(rel).parts): return None
    p = (root / rel)
    if p.is_dir(): p = p / "index.html"
    if p.is_symlink() or not p.is_file() or not str(p.resolve()).startswith(str(root) + os.sep) or not PREVIEW_EXT.search(p.name): return None
    return p

def preview_zip(tok):
    """build1: the published static preview as a zip (exactly the copied files), or None."""
    import glob, io, zipfile
    if not re.fullmatch(r"[A-Za-z0-9]{12,24}", tok or ""): return None
    hits = glob.glob(os.path.join(sb.base(), "members", "*", "published", tok))
    if len(hits) != 1: return None
    root = Path(hits[0]).resolve(); buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as z:
        for p in sorted(root.rglob("*")):
            if p.is_file() and not p.is_symlink() and str(p.resolve()).startswith(str(root) + os.sep): z.write(p, "site/" + str(p.relative_to(root)))
    return buf.getvalue()

def ai_image(ctx, a):
    """grokparity-v1: a real AI image (or an AI edit of an uploaded image) through the owner-enabled image provider. Off -> says so."""
    from .. import media_providers as M
    if not M.xai_image_on(): return "AI image generation is switched off on this server. Use Pillow for edits, or tell the member it needs switching on."
    ctx.ai_images = getattr(ctx, "ai_images", 0) + 1
    if ctx.ai_images > 4: raise ToolError("Max 4 AI images per task.")
    prompt = str(a.get("prompt") or "").strip()
    if not prompt: raise ToolError("ai_image needs a prompt")
    save = re.sub(r"\.[A-Za-z0-9]{2,5}$", "", str(a.get("save_as") or f"images/ai_{ctx.n}")).strip("/") or f"images/ai_{ctx.n}"
    src = None
    if a.get("edit"):
        sp = sb.safe_path(ctx.key, a["edit"])
        if not sp.is_file(): raise ToolError(f"No such file: {a['edit']}")
        if sp.stat().st_size > 8 * 1024 * 1024: raise ToolError("That image is over 8 MB.")
        src = sp.read_bytes()
        mime = "image/jpeg" if src[:3] == b"\xff\xd8\xff" else "image/webp" if src[8:12] == b"WEBP" else "image/png"
    _store_room(ctx, 4 * 1024 * 1024)
    import tempfile, pathlib
    with tempfile.TemporaryDirectory() as td:
        try: out = M.xai_image(prompt, pathlib.Path(td) / "img.png", aspect=str(a.get("aspect") or "1:1"), image_bytes=src, image_mime=mime if src else "image/png", member=getattr(ctx, "tenant", None))
        except Exception as e: raise ToolError(f"AI image failed: {str(e)[:160]}")
        res = pathlib.Path(out["path"]); rel = save + res.suffix
        with sb.member_lock(ctx.key):
            p = sb.safe_path(ctx.key, rel); p.parent.mkdir(parents=True, exist_ok=True); p.write_bytes(res.read_bytes())
    ctx.touched(rel)
    return f"Saved {rel} ({'AI edit of ' + str(a['edit']) if src else 'AI image'}, {out['model']}, ~${out['usd']:.3f})."

def ai_video(ctx, a):
    """grokparity2-v1: a real AI video clip (.mp4) through the owner-enabled video provider (media_video.py). Off -> says so."""
    from .. import media_video as V
    if not V.on(): return "AI video generation is switched off on this server. Tell the member plainly; offer a storyboard, script or slides instead."
    ctx.ai_videos = getattr(ctx, "ai_videos", 0) + 1
    if ctx.ai_videos > 2: raise ToolError("Max 2 AI videos per task.")
    prompt = str(a.get("prompt") or "").strip()
    if not prompt: raise ToolError("ai_video needs a prompt")
    try: secs = int(a.get("seconds") or 6)
    except (TypeError, ValueError): secs = 6
    save = re.sub(r"\.[A-Za-z0-9]{2,5}$", "", str(a.get("save_as") or f"videos/ai_{ctx.n}")).strip("/") or f"videos/ai_{ctx.n}"
    img = None
    if a.get("image"):
        import base64
        sp = sb.safe_path(ctx.key, a["image"])
        if not sp.is_file() or sp.stat().st_size > 8 * 1024 * 1024: raise ToolError(f"No usable image at {a['image']} (max 8 MB).")
        b = sp.read_bytes(); mime = "image/jpeg" if b[:3] == b"\xff\xd8\xff" else "image/webp" if b[8:12] == b"WEBP" else "image/png"
        img = f"data:{mime};base64," + base64.b64encode(b).decode()
    _store_room(ctx, 40 * 1024 * 1024)
    import tempfile, pathlib
    with tempfile.TemporaryDirectory() as td:
        try: out = V.generate(prompt, pathlib.Path(td) / "clip.mp4", seconds=secs, aspect=str(a.get("aspect") or "16:9"), image_data_url=img, wait_s=420, member=getattr(ctx, "tenant", None))
        except V.VideoCap as e: raise ToolError(f"{str(e)[:160]}. Tell the member plainly, and that asking in the main chat makes the free in-house motion ad instead.")
        except Exception as e: raise ToolError(f"AI video failed: {str(e)[:160]}")
        rel = save + ".mp4"
        with sb.member_lock(ctx.key):
            p = sb.safe_path(ctx.key, rel); p.parent.mkdir(parents=True, exist_ok=True); p.write_bytes(pathlib.Path(out["path"]).read_bytes())
    ctx.touched(rel)
    return f"Saved {rel} ({out['seconds']} s AI video, {out['model']} {out['resolution']}, ~${out['usd']:.2f})."

VOICE_PER_TASK = 4
def voice_note(ctx, a):
    """grokparity-v1: text -> a spoken .mp3 in the member's files (xAI stock voice, the server's daily voice cap applies)."""
    from .. import voice as V
    text = str(a.get("text") or "").strip()
    if not text: raise ToolError("voice_note needs text")
    if len(text) > V.TTS_MAX_CHARS: raise ToolError(f"Keep a voice note under {V.TTS_MAX_CHARS} characters (about 90 seconds).")
    # polish2: live smoke recorded the same 43-character line 28 times in one task (28 TTS calls). Same words again -> not re-recorded;
    # and a hard cap per task.
    voiced = ctx.__dict__.setdefault("voiced", {})
    key = re.sub(r"[^a-z0-9]+", " ", text.lower()).strip()
    if key in voiced:
        return (f"ALREADY RECORDED: {voiced[key]} already reads out exactly this text (made earlier in this task). "
                "Don't record it again: call finish now and point the member to that file.")
    if len(voiced) >= VOICE_PER_TASK: raise ToolError(f"Max {VOICE_PER_TASK} voice notes per task.")
    try: data, ctype = V.tts(text)
    except V.VoiceError as e: raise ToolError({"cap": "Today's voice limit is reached.", "offline": "Voice is offline on this server."}.get(str(e), "The voice service had a snag; try again."))
    ext = {"audio/mpeg": "mp3", "audio/mp3": "mp3", "audio/wav": "wav", "audio/ogg": "ogg"}.get(ctype, "mp3")
    rel = re.sub(r"\.[A-Za-z0-9]{2,5}$", "", str(a.get("save_as") or f"audio/voice_note_{ctx.n}")).strip("/") + "." + ext
    _store_room(ctx, len(data))
    with sb.member_lock(ctx.key):
        p = sb.safe_path(ctx.key, rel); p.parent.mkdir(parents=True, exist_ok=True); p.write_bytes(data)
    ctx.touched(rel); voiced[key] = rel
    return f"Saved {rel} ({len(data):,} bytes of speech, {len(text)} characters read out)."

INNER = __import__("contextvars").ContextVar("agentpc_inner", default=False)

TOOLS = {"run_python": run_python, "shell": shell, "write_file": write_file, "read_file": read_file, "list_files": list_files,
         "web_search": web_search, "fetch_url": fetch_url, "browse": browse, "mbang": mbang, "queue_for_approval": queue_for_approval,
         "publish_preview": publish_preview, "publish_app": publish_app, "ai_image": ai_image, "ai_video": ai_video, "voice_note": voice_note, "remember": remember, "restore_file": restore_file,
         "member_browser": member_browser}
LABEL = {"run_python": "Running code", "shell": "Running a command", "write_file": "Writing a file", "read_file": "Reading a file", "list_files": "Checking files",
         "web_search": "Searching the web", "fetch_url": "Reading a page", "browse": "Browsing", "mbang": "Using my tools", "queue_for_approval": "Queueing for approval",
         "publish_preview": "Publishing a preview link", "publish_app": "Putting the app live", "ai_image": "Generating an AI image", "ai_video": "Generating an AI video", "voice_note": "Recording a voice note", "restore_file": "Restoring the earlier version", "remember": "Noting that for next time",
         "member_browser": "Using your browser"}
# gp4: the Python packages really installed in the computer's venv (/opt/mbang-agentpc/venv). The agent is told to use only these.
PACKAGES = ("pandas, numpy, openpyxl, xlsxwriter, matplotlib, python-docx, python-pptx, reportlab, PIL/Pillow, bs4, lxml, requests (no internet though), "
            "fastapi, starlette, uvicorn, pydantic, email-validator, python-multipart, sqlalchemy (2.x), sqlite3, flask, werkzeug, jinja2, python-dotenv, pyyaml, "
            "python-dateutil, httpx, pytest")
DOC = """run_python {code, save_as?}  run Python 3 on the computer. Installed packages (use ONLY these; anything else is NOT installed): """ + PACKAGES + """.
  Working dir = the member's files. NO internet from code: pip install / npm install always fail, so never try them and never create a venv.
  FastAPI tests: fastapi.testclient.TestClient (httpx is installed). Databases: sqlite3 or SQLAlchemy on a local SQLite file (no Postgres/MySQL server, no alembic).
shell {cmd}  run a bash command on the computer (no internet, no sudo). e.g. "cd booking_api && python3 -m pytest -q".
  Word file: python-docx -> .docx. Slides: python-pptx -> .pptx (real slides with titles + bullets + speaker notes). Excel: openpyxl with real formulas (=SUM...).
  Image edits: Pillow on uploads/<file> (recolour, crop, resize, text, background fill) -> save a NEW file and say exactly what changed.
  Codebase: write every file (write_file), run its tests (shell), fix until they pass, write the README if asked, then zip it: run_python shutil.make_archive("<name>", "zip", "<dir>"). Finish as soon as the files exist and tests pass. Pick one layout up front and keep it (no rewriting files you already wrote just to re-read them; use read_file if needed). Budget: about 1 step per file plus 2-4 to test, fix and zip.
publish_app {dir, start?, title?}  put a WORKING web app in <dir> live at a shareable link (it really runs: forms, API, database).
  Build it as a Python server (Flask, FastAPI + uvicorn, or http.server) that listens on 127.0.0.1 port 8000 (os.environ["PORT"]), e.g.
  start="python3 app.py" or "uvicorn main:app --host 127.0.0.1 --port 8000". It lives under /p/<token>/, so in HTML/JS use RELATIVE urls only
  (href="add", fetch("api/items"), action="save"; never a leading "/"); redirects to "/" are fixed up automatically. Keep data in SQLite or JSON
  files inside <dir> (they persist). No cookies/sessions/logins (visitors' cookies are stripped), no internet, no pip. Test it first (pytest or
  Flask test client), then publish_app; if it reports an error, fix the code and call it again. publish_app also saves <dir>.zip for download.
publish_preview {dir}  give a static web build in <dir> (index.html + css/js) a shareable preview link. Runs sandboxed: keep state in memory (localStorage is blocked), no fetch() calls.
ai_image {prompt, edit?, aspect?, save_as?}  a real AI picture, or an AI edit of an image in the files (edit="uploads/x.png"); max 4 per task.
  Use ai_image edit= for restyles and creative changes (watercolour, cartoon, new scene, photoreal fixes); use Pillow only for exact pixel jobs
  (crop, resize, recolour a flat background, add text). If the member says "AI", use ai_image.
  Only works when the owner has AI images switched on; if it says it's off, use Pillow for edits and say a generated picture isn't available.
ai_video {prompt, seconds?, aspect?, image?, save_as?}  a real AI video clip (.mp4, 1-8 s, default 6; image="uploads/x.png" animates that still);
  max 2 per task, takes a minute or two. Only works when the owner has AI video switched on; if it says off, say so plainly (no fake video).
voice_note {text, save_as?}  read text out loud into an .mp3 (max 1500 characters). Write the full script yourself first.
write_file {path, content}  save a text file (overwriting keeps the old version).   restore_file {path}  undo the last overwrite.   read_file {path}  read a text file.   list_files {}  list files.
web_search {query, n?}  search the public web.   fetch_url {url, save_as?}  read one public page (save_as stores its text/links as JSON).
browse {url, actions?:[{do:"click",text}|{do:"scroll"}|{do:"goto",url}]}  real headless browser, read-only; saves page text, links, tables and screenshots under browser/.
member_browser {url, steps?:[{do:goto,url}|{do:fill,selector,value}|{do:click,selector}|{do:wait_url,contains}|{do:expect_text,text}], goal?}  the member's own
  interactive browser (beside the chat, their saved logins). A sign-in / code / CAPTCHA pauses you and notifies them; they hand back and the task
  continues from the current page. Never put passwords or codes in steps (refused).
mbang {request}  use the programme tools (offer, funnel + live link, webinar, email sequence, CRM, content) with a plain request.
queue_for_approval {items:[{channel, recipient, subject, body}]}  put outgoing drafts in the approval queue (never sends).
remember {note}  keep a short lasting note about this member (a preference, their niche, a decision) for future tasks. Never secrets.
finish {summary}  end the task: say what you did and which files to open."""
