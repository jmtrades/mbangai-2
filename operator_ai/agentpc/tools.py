"""What the member computer can do, one function per tool. Each takes the task context and its args, does ONE thing, and returns
a short observation (what the agent sees next). Code always runs inside the member's sandbox (sandbox.run_job); web search and
page fetches run host-side through the guarded browser_service (public sites only); the browser runs inside the sandbox behind
the guarded egress proxy; MBang AI tools run through the normal agent tool table, so their approval rules apply unchanged.
Nothing here sends, posts, spends or deploys: outgoing items only ever land in the approval queue."""
from __future__ import annotations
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
    with sb.member_lock(ctx.key):
        p = sb.safe_path(ctx.key, path); p.parent.mkdir(parents=True, exist_ok=True)
        tmp = p.with_name(p.name + ".tmp"); tmp.write_bytes(data); os.replace(tmp, p)
    ctx.touched(path)
    return f"Saved {path} ({len(data):,} bytes)."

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
    if res.get("stdout"): out += "\nSTDOUT:\n" + _clip(res["stdout"], 2500)
    if res.get("stderr"): out += "\nSTDERR:\n" + _clip(res["stderr"], 1500)
    return out

def run_python(ctx, a):
    code = str(a.get("code") or "")
    if not code.strip(): raise ToolError("run_python needs code")
    name = re.sub(r"[^A-Za-z0-9_-]", "_", str(a.get("save_as") or ""))[:40]
    rel = f"scripts/{name}.py" if name else f".apc/step_{ctx.n}.py"
    write_file(ctx, {"path": rel, "content": code})
    if not name: ctx.untouch(rel)
    return _report(_job(ctx, ["python3", rel]))

def shell(ctx, a):
    cmd = str(a.get("cmd") or "")
    if not cmd.strip(): raise ToolError("shell needs cmd")
    return _report(_job(ctx, ["/bin/bash", "-c", cmd]))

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
    try: r = bs.fetch(url)
    except Exception as e: ctx.web_fail(f"fetch {url[:80]}: {e}"); return f"Couldn't open {url}: {str(e)[:200]}"
    ctx.source(r.get("final_url") or url, r.get("title"))
    if a.get("save_as"):
        write_file(ctx, {"path": a["save_as"], "content": json.dumps({k: r.get(k) for k in ("url", "final_url", "status", "title", "text", "meta", "links")}, indent=1, default=str)})
    return f"{r.get('status')} {r.get('title')}\n{r.get('final_url')}\n" + _clip(r.get("text"), int(a.get("max_chars") or 3500))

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
        for i, c in enumerate(p["calls"][:4]):
            if c.get("tool") == "computer": continue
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

def queue_for_approval(ctx, a):
    """Outgoing message drafts go to the approval queue. Nothing is sent from the computer, ever."""
    from .. import db
    items = a.get("items") or [a]
    n = 0
    for it in items[:25]:
        ch = str(it.get("channel") or "email")[:20]; rcp = str(it.get("recipient") or "").strip()[:200]
        if not rcp: continue
        db.enqueue(f"agentpc-{ctx.task_id}", "computer", str(it.get("kind") or "follow-up")[:40], ch, rcp, str(it.get("subject") or "")[:200],
                   str(it.get("body") or "")[:8000], meta={"source": "member computer", "task": ctx.task_id, "demo": bool(it.get("demo"))}, demo=bool(it.get("demo")))
        n += 1
    ctx.queued += n
    return f"{n} draft(s) put in the approval queue. Nothing was sent."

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
    return f"Published {len(files)} files ({total:,} bytes) from {d}/ as a preview: {url} (sandboxed: no cookies, no network calls, no localStorage)."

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

def voice_note(ctx, a):
    """grokparity-v1: text -> a spoken .mp3 in the member's files (xAI stock voice, the server's daily voice cap applies)."""
    from .. import voice as V
    text = str(a.get("text") or "").strip()
    if not text: raise ToolError("voice_note needs text")
    if len(text) > V.TTS_MAX_CHARS: raise ToolError(f"Keep a voice note under {V.TTS_MAX_CHARS} characters (about 90 seconds).")
    try: data, ctype = V.tts(text)
    except V.VoiceError as e: raise ToolError({"cap": "Today's voice limit is reached.", "offline": "Voice is offline on this server."}.get(str(e), "The voice service had a snag; try again."))
    ext = {"audio/mpeg": "mp3", "audio/mp3": "mp3", "audio/wav": "wav", "audio/ogg": "ogg"}.get(ctype, "mp3")
    rel = re.sub(r"\.[A-Za-z0-9]{2,5}$", "", str(a.get("save_as") or f"audio/voice_note_{ctx.n}")).strip("/") + "." + ext
    _store_room(ctx, len(data))
    with sb.member_lock(ctx.key):
        p = sb.safe_path(ctx.key, rel); p.parent.mkdir(parents=True, exist_ok=True); p.write_bytes(data)
    ctx.touched(rel)
    return f"Saved {rel} ({len(data):,} bytes of speech, {len(text)} characters read out)."

INNER = __import__("contextvars").ContextVar("agentpc_inner", default=False)

TOOLS = {"run_python": run_python, "shell": shell, "write_file": write_file, "read_file": read_file, "list_files": list_files,
         "web_search": web_search, "fetch_url": fetch_url, "browse": browse, "mbang": mbang, "queue_for_approval": queue_for_approval,
         "publish_preview": publish_preview, "ai_image": ai_image, "voice_note": voice_note}
LABEL = {"run_python": "Running code", "shell": "Running a command", "write_file": "Writing a file", "read_file": "Reading a file", "list_files": "Checking files",
         "web_search": "Searching the web", "fetch_url": "Reading a page", "browse": "Browsing", "mbang": "Using my tools", "queue_for_approval": "Queueing for approval",
         "publish_preview": "Publishing a preview link", "ai_image": "Generating an AI image", "voice_note": "Recording a voice note"}
DOC = """run_python {code, save_as?}  run Python 3 on the computer (pandas, numpy, openpyxl, xlsxwriter, matplotlib, python-docx, python-pptx, reportlab, PIL/Pillow, bs4, lxml,
  fastapi, pydantic, flask, jinja2, httpx, pytest). Working dir = the member's files. NO internet from code (no pip install, no npm install). Never create a venv: everything listed is already installed.
shell {cmd}  run a bash command on the computer (no internet, no sudo). e.g. "cd booking_api && python3 -m pytest -q".
  Word file: python-docx -> .docx. Slides: python-pptx -> .pptx (real slides with titles + bullets + speaker notes). Excel: openpyxl with real formulas (=SUM...).
  Image edits: Pillow on uploads/<file> (recolour, crop, resize, text, background fill) -> save a NEW file and say exactly what changed.
  Codebase: write every file (write_file), run its tests (shell), then zip it: run_python shutil.make_archive("<name>", "zip", "<dir>"). Finish as soon as the files exist and tests pass. Pick one layout up front and keep it (no rewriting files you already wrote just to re-read them; use read_file if needed). Budget: about 1 step per file plus 2-4 to test, fix and zip.
publish_preview {dir}  give a static web build in <dir> (index.html + css/js) a shareable preview link. Runs sandboxed: keep state in memory (localStorage is blocked), no fetch() calls.
ai_image {prompt, edit?, aspect?, save_as?}  a real AI picture, or an AI edit of an image in the files (edit="uploads/x.png"); max 4 per task.
  Only works when the owner has AI images switched on; if it says it's off, use Pillow for edits and say a generated picture isn't available.
voice_note {text, save_as?}  read text out loud into an .mp3 (max 1500 characters). Write the full script yourself first.
write_file {path, content}  save a text file.   read_file {path}  read a text file.   list_files {}  list files.
web_search {query, n?}  search the public web.   fetch_url {url, save_as?}  read one public page (save_as stores its text/links as JSON).
browse {url, actions?:[{do:"click",text}|{do:"scroll"}|{do:"goto",url}]}  real headless browser, read-only; saves page text, links, tables and screenshots under browser/.
mbang {request}  use the programme tools (offer, funnel + live link, webinar, email sequence, CRM, content) with a plain request.
queue_for_approval {items:[{channel, recipient, subject, body}]}  put outgoing drafts in the approval queue (never sends).
finish {summary}  end the task: say what you did and which files to open."""
