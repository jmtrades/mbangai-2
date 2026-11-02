"""The member computer's agent loop: plan -> run a step on the computer -> look at the result -> next step, live in the chat.

With AI on, the model drives a JSON tool loop (tools.DOC). With AI off/stubbed/unavailable (or a model hiccup), a deterministic recipe
for the request type does the same work with real code, real files and real pages; it never pretends a model wrote anything.
Hard limits from the owner's settings: steps per task, wall-clock minutes per task, daily tasks and compute minutes per member."""
from __future__ import annotations
import json, re, time, traceback
from . import sandbox as sb, tools as T

URL = re.compile(r"https?://[^\s)>\]\"']+")

class Ctx:
    def __init__(self, turn, sid, user, cfg, text):
        from .. import tenancy
        self.turn, self.sid, self.user, self.cfg, self.text = turn, sid, user, cfg, text
        self.tenant = (tenancy.current() or {}).get("id") or "owner"; self.username = user.get("username") or "owner"
        self.key = sb.member_key(self.tenant, self.username)
        self.n = 0; self.files: list[str] = []; self.sources: list[dict] = []; self.links: list[str] = []; self.approvals: list[str] = []
        self.web_failures: list[str] = []; self.blocked: list[str] = []; self.queued = 0; self.compute = 0.0; self.n_pages = 0
        self.t0 = time.time(); self.t_end = self.t0 + cfg["agentpc_task_minutes"] * 60; self.task_id = 0; self.log: list[dict] = []
    def touched(self, p):
        if p and not p.startswith(".") and p not in self.files and not re.search(r"(?:^|/)(?:venv|\.venv|node_modules|__pycache__|\.pytest_cache)/", p): self.files.append(p)
    def untouch(self, p):
        if p in self.files: self.files.remove(p)
    def source(self, url, title):
        if url and not any(s["url"] == url for s in self.sources): self.sources.append({"url": url, "title": str(title or url)[:140]})
    def web_fail(self, s): self.web_failures.append(s[:240])
    def note(self, s): self.turn.step(f"{self.sid}.q", label=s, tool="computer", status="running"); self.waiting = True
    def note_done(self):
        if getattr(self, "waiting", False): self.turn.step(f"{self.sid}.q", label="Got a free computer slot", tool="computer", status="done"); self.waiting = False

    def run(self, tool, args, label=None):
        """One visible step on the computer."""
        if self.n >= self.cfg["agentpc_task_steps"]: raise T.ToolError(f"Step limit for one task reached ({self.cfg['agentpc_task_steps']}).")
        if time.time() > self.t_end: raise T.ToolError("Time limit for one task reached.")
        self.n += 1; sid = f"{self.sid}.{self.n}"
        lab = label or T.LABEL.get(tool, tool)
        self.turn.step(sid, label=lab, tool="computer", status="running", detail=_detail(tool, args))
        t = time.time()
        try:
            obs = T.TOOLS[tool](self, args or {})
            ok = not re.match(r"^(?:Web search failed|Couldn't open|Refused|The browser didn't finish)", obs) and not re.search(r"^exit (?!0 )", obs)
            self.turn.step(sid, status="done" if ok else "error", detail=_first(obs))
        except T.ToolError as e:
            obs = f"ERROR: {e}"; self.turn.step(sid, status="error", detail=str(e)[:200])
        except sb.ComputerError as e:
            obs = f"ERROR: {e}"; self.turn.step(sid, status="error", detail=str(e)[:200])
        self.log.append({"n": self.n, "tool": tool, "label": lab, "secs": round(time.time() - t, 2), "obs": obs[:600]})
        return obs

def _detail(tool, a):
    if tool == "run_python": return (str(a.get("save_as") or "") + " " + str(a.get("code") or "").strip().splitlines()[0][:100]).strip() if a.get("code") else ""
    if tool in ("web_search",): return str(a.get("query"))[:140]
    if tool in ("fetch_url", "browse"): return str(a.get("url"))[:160]
    if tool in ("write_file", "read_file"): return str(a.get("path"))[:140]
    if tool == "mbang": return str(a.get("request"))[:160]
    if tool == "shell": return str(a.get("cmd"))[:140]
    return ""

def _first(obs):
    lines = [l for l in str(obs).splitlines() if l.strip()]
    return (lines[0] if lines else "")[:200]

# ---------------- AI loop
def _sys():
    from .. import agent
    return (agent._ident() + f"""
You are {agent.brand()} working on the member's own computer: a private sandboxed Linux machine with their files, Python, a read-only web browser and the programme tools.
Today is {time.strftime("%A %d %B %Y")}: any plan or schedule starts from today, never from a past date.
Speak as {agent.brand()} in the first person: confident, direct, operator-to-operator, British spelling, no hedging, no filler, no emoji. Never quote or invent anything said by a real person.
Do the task for real with the tools, one step at a time, checking each result. Make real files the member can download (documents .docx, slides .pptx, data .csv/.xlsx with live formulas, charts .png, edited images, code projects as a folder + .zip).
Writing content (a proposal, slides, an email) is part of the job: write it yourself in full, properly, then build the file. Code: write it, RUN it, fix errors, show the real output.
A codebase: one run_python step can write several files at once; run the tests with shell; zip the folder; a web front end goes in one folder with index.html and gets publish_preview.
Never say a file, edit, test run or link exists unless a step above actually made it; if something failed, say so.
Never invent data, results, testimonials, prices or quotes: only use what pages, files or the member gave you, and cite source URLs in reports.
Mark any placeholder or sample data as SAMPLE. Nothing goes out: outgoing messages only via queue_for_approval; spending, posting and deploying are never done here.
If the web is unreachable, say so plainly and do what you can offline.
TOOLS:
{T.DOC}
Reply with JSON only: {{"say": "one short line about this step (optional)", "tool": "<name>", "args": {{...}}}}. End with tool "finish" and args {{"summary": "what you did, what's in which file, next move"}}.""")

def _auto_finish(ctx):
    made = [f for f in ctx.files if not f.startswith(("uploads/", "browser/"))]
    return (f"Done. Saved: {', '.join(made[:6])}{' and more' if len(made) > 6 else ''}. The files are below." if made else "Done.")

def ai_loop(ctx):
    from .. import llm
    hist = []
    for _ in range(ctx.cfg["agentpc_task_steps"]):
        prompt = (f"TASK: {ctx.text[:6000]}\n\nFILES ON THE COMPUTER:\n{T.list_files(ctx)[:2000]}\n\nSTEPS SO FAR:\n" +
                  ("\n".join(f"[{h['n']}] {h['tool']} {json.dumps(h['args'])[:400]}\n-> {h['obs'][:1800]}" for h in hist[-8:]) or "(none yet)") +
                  f"\n\nSteps left: {ctx.cfg['agentpc_task_steps'] - ctx.n}. Minutes left: {max(0, (ctx.t_end - time.time()) / 60):.1f}. Next step as JSON.")
        out = None
        for _try in range(3):   # grokparity: a truncated / non-JSON step is retried (with a nudge) instead of ending the task
            try: out, _ = llm.chat(_sys(), prompt if not _try else prompt + "\n\nYour last reply was not one valid JSON step. Reply with ONE JSON object only; "
                                   "keep each step small (write big files in several steps).", json_mode=True, max_tokens=6000, temperature=0.2)
            except llm.LLMError:
                if _try == 2: raise
                continue
            if isinstance(out, dict) and out.get("tool"): break
        if not isinstance(out, dict) or not out.get("tool"): raise llm.LLMError("no step")
        tool, args = str(out["tool"]), out.get("args") if isinstance(out.get("args"), dict) else {}
        if out.get("say") and ctx.n == 0: ctx.turn.say(str(out["say"])[:300])
        if tool == "finish": return str(args.get("summary") or out.get("say") or "Done.")
        if tool not in T.TOOLS: hist.append({"n": ctx.n, "tool": tool, "args": args, "obs": f"ERROR: unknown tool {tool}"}); continue
        sig = tool + json.dumps(args, sort_keys=True)[:4000]
        if hist and hist[-1].get("sig") == sig:   # grokparity: the model repeating the exact same step is not re-run (it burned TTS / steps)
            reps = sum(1 for h in hist[-3:] if h.get("sig") == sig)
            if reps >= 2: return _auto_finish(ctx)
            hist.append({"n": ctx.n, "tool": tool, "args": args, "sig": sig, "obs": "ALREADY DONE: you just ran this exact step and it worked (see the step above). "
                         "Do the next thing the task needs, or call finish now with a summary."}); continue
        obs = ctx.run(tool, args)
        same = [h for h in hist[-2:] if h["tool"] == tool and h["obs"][:160] == obs[:160]]
        if len(same) == 2 and not obs.startswith("ERROR"):   # the same result three times running: the work is done, stop polishing
            obs += "\n\nNOTE: that is the same result as your last two steps. The work is done: call finish now with your summary."
        left = ctx.cfg["agentpc_task_steps"] - ctx.n
        if 0 < left <= 3:
            obs += f"\n\nNOTE: only {left} step(s) left. Call finish now with a summary of what's done and anything still left to do."
        hist.append({"n": ctx.n, "tool": tool, "args": args, "sig": sig, "obs": obs})
        if "limit for one task reached" in obs: break
    print(f"[agentpc] ai_loop ran out of steps ({ctx.n}): " + " ".join(f"{h['tool']}:{h['obs'][:60]!r}" for h in hist[-6:]), flush=True)
    return None

# ---------------- recipes (AI off / stub / model failure): real work, deterministic
from . import recipes as R

def run(turn, sid, user, text, atts=None, cfg=None):
    from .. import llm, agent
    cfg = cfg or sb.settings()
    ctx = Ctx(turn, sid, user, cfg, text)
    sb.check_quota(ctx.key, cfg)
    ctx.task_id = sb.task_open(ctx.key, ctx.tenant, ctx.username, text)
    status, summary = "done", ""
    try:
        for a in atts or []:
            aa = R.attachment_args(ctx, a)
            if aa: ctx.run("write_file", aa, label=f"Putting {a.get('name')} on your computer")
        recipe = R.pick(text, ctx)
        how = "recipe"
        # A task that matches a proven recipe (competitor report, scrape to CSV, ad stats, calendar, CRM, funnel, browse) runs the recipe
        # even with AI on: it finishes in a few steps every time. The model's tool loop drives everything free-form.
        if not recipe and (llm.available() or llm._proxied()) and not llm._stub_on():
            n0 = ctx.n
            try:
                summary = ai_loop(ctx) or ""; how = "ai"
            except llm.LLMError as e:
                summary = ""
                print(f"[agentpc] ai_loop model stop after {ctx.n} steps: {str(e)[:160]}", flush=True)
                if ctx.n > n0:   # the model dropped out mid-task: keep its work, don't bolt an unrelated recipe on top
                    how = "ai"
        if not summary and how != "ai":
            name, fn = recipe or ("fallback", R.fallback)   # fix7: a no-match job is never turned into a competitor report
            summary = fn(ctx) or ""
        elif not summary:
            made = [f for f in ctx.files if not f.startswith(("uploads/", "browser/"))]
            summary = (f"Saved so far: {', '.join(made[:6])}{' and more' if len(made) > 6 else ''}. I ran out of steps before a final check, so ask me to carry on if anything's missing or broken."
                       if made else "I ran out of steps before finishing. Everything done so far is saved below; ask me to carry on."); status = "partial"
    except sb.QuotaHit as e:
        status, summary = "quota", str(e)
    except sb.Busy as e:
        status, summary = "busy", str(e)
    except sb.ComputerError as e:
        status, summary = "error", str(e)
    except T.ToolError as e:
        status, summary = "partial", f"I stopped early: {e} What's done so far is saved."
    except Exception as e:
        if type(e).__name__ == "Stopped": raise
        traceback.print_exc(); status, summary = "error", "A step on your computer failed on my side. Your files are safe; ask again and I'll pick it up."
    finally:
        files = [f for f in sb.list_files(ctx.key) if f["path"] in ctx.files]
        sb.task_close(ctx.task_id, status, ctx.n, [f["path"] for f in files], summary)
    turn.emit({"t": "card", "kind": "computer", "task": ctx.task_id, "status": status, "steps": ctx.n, "secs": round(time.time() - ctx.t0, 1),
               "files": [{**f, "url": f"/api/agentpc/files/download?path={_q(f['path'])}"} for f in files][:40],
               "links": ctx.links[:10], "sources": ctx.sources[:12], "web_failures": ctx.web_failures[:6], "queued": ctx.queued,
               "approvals": ctx.approvals[:6], "blocked": ctx.blocked[:6]})
    tail = []
    if ctx.links: tail.append("Live link: " + ", ".join(ctx.links[:3]))
    if ctx.queued: tail.append(f"{ctx.queued} draft(s) are in your approval queue. Nothing was sent.")
    if ctx.web_failures and not ctx.sources: tail.append("I couldn't reach the web from here just now, so anything that needed live pages is marked as missing.")
    turn.say(agent.safe("\n\n".join([summary] + tail)))
    return {"tool": "computer", "final": True, "status": status, "files": [f["path"] for f in files], "links": ctx.links, "task": ctx.task_id,
            "steps": ctx.n, "web_failures": ctx.web_failures, "queued": ctx.queued}

def _q(p):
    import urllib.parse
    return urllib.parse.quote(p, safe="")
