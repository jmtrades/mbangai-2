"""Agent runtime: every agent run has a visible plan, tool-call steps (input/output/timing) and a result, persisted live to SQLite."""
import contextvars, json, re, threading, time, traceback
from . import db, config, llm

# Bylines use several orders ("Joël Daniel Mbang", "Daniel Joël Mbang", "Daniël Joël Mbang"): take every given name with it.
NAME_SCRUB = re.compile(r"\b(?:(?:david|dani[eë]l|jo[eë]l|juel)\s+){0,3}(?:ambang|m\s?-?\s?bang)(?:'s)?\b", re.I)
# Third-party method sources: never shown to students (SPEC_MBANG_v2.md section 5). Owner view keeps the real name in method_internal.
SOURCE_SCRUB = re.compile(r"\b(?:jeremy\s+haynes|haynes|jeremy\s+ai|jason\s+fladlien|fladlien|rapid\s+crush|devin)(?:'s)?\b"
                          r"|\bmegalodon(?:\s+marketing)?\b|\bjeremyhaynes\.com\b", re.I)
# Extra first-name scrub for third-party transcripts only (speakers introduce themselves: "I'm Jeremy", "Jason here").
FIRSTNAME_SCRUB = re.compile(r"\b(?:jeremy|jason)(?:'s)?\b", re.I)
def scrub_ref(s, licence_status="owner"):
    s = scrub(s)
    return FIRSTNAME_SCRUB.sub("[source author]", s) if isinstance(s, str) and licence_status != "owner" else s
def scrub(s):
    """White-label: keep named people/companies behind the source material out of client-facing output."""
    if not isinstance(s, str): return s
    from .provenance import neutralise   # no "MBang's method" claims on unconfirmed material (provenance.py)
    return SOURCE_SCRUB.sub("[source author]", NAME_SCRUB.sub("[course author]", neutralise(s)))

def _norm(q): return re.sub(r"[^a-z0-9 ]+", "", (q or "").lower()).strip()
def replay(agent, need, match):
    """Most recent finished run of `agent` whose AI step `need` really ran and whose input satisfies match(input).
    Used only when the AI is unavailable, and always labelled as a replay in the UI. Returns (run_id, finished_ts, output) or None.
    Disabled with OPERATOR_NO_REPLAY=1 (evals must measure fresh answers only)."""
    import os
    if os.environ.get("OPERATOR_NO_REPLAY") == "1": return None
    for r in db.q("SELECT id, input, output, llm, finished FROM runs WHERE agent=? AND status='done' ORDER BY id DESC LIMIT 3000", (agent,)):
        try:
            if need not in json.loads(r["llm"] or "[]"): continue
            out = json.loads(r["output"] or "{}")
            if out.get("replayed") or not match(json.loads(r["input"] or "{}")): continue
            return r["id"], r["finished"], out
        except Exception:
            continue
    return None

class Run:
    def __init__(self, agent, title, inp, subject=""):
        self.agent, self.title = agent, title
        self.trace = {"plan": [], "steps": [], "notes": []}
        self.llm_used = []
        self.id = db.x("INSERT INTO runs(agent,title,status,input,trace,started,subject) VALUES(?,?,?,?,?,?,?)",
                       (agent, title, "running", json.dumps(inp)[:20000], json.dumps(self.trace), time.time(), subject))
        db.audit(agent, "run_started", f"run:{self.id}", title)

    def _save(self):
        db.x("UPDATE runs SET trace=? WHERE id=?", (json.dumps(self.trace, default=str), self.id))

    def plan(self, steps):
        self.trace["plan"] = [{"step": s, "status": "todo"} for s in steps]; self._save()

    def mark(self, i, status="done"):
        if i < len(self.trace["plan"]): self.trace["plan"][i]["status"] = status; self._save()

    def note(self, msg):
        self.trace["notes"].append(scrub(msg)); self._save()

    def tool(self, name, inp, fn, plan_idx=None, summarize=None):
        """Execute one tool call, record it in the trace."""
        if plan_idx is not None: self.mark(plan_idx, "doing")
        st = {"tool": name, "input": inp, "status": "running", "t0": time.time()}
        self.trace["steps"].append(st); self._save()
        try:
            out = fn()
            st["status"] = "ok"
            st["output"] = summarize(out) if summarize else out
            return out
        except llm.LLMError as e:
            st["status"] = "fallback"; st["output"] = llm.friendly(e); self.note(llm.friendly(e)); raise
        except Exception as e:
            st["status"] = "error"; st["output"] = f"{type(e).__name__}: {e}"; raise
        finally:
            st["ms"] = int((time.time() - st.pop("t0")) * 1000)
            if plan_idx is not None: self.mark(plan_idx, "done" if st["status"] == "ok" else st["status"])
            self._save()

    def finish(self, output, status="done"):
        output = json.loads(scrub(json.dumps(output, default=str))); output["_run_id"] = self.id
        db.x("UPDATE runs SET status=?, output=?, finished=?, llm=? WHERE id=?",
             (status, json.dumps(output, default=str), time.time(), json.dumps(self.llm_used), self.id))
        db.audit(self.agent, "run_finished", f"run:{self.id}", status)
        return output

def launch(fn, *args, **kw):
    """Run an agent in a background thread so the UI can poll its live trace. Returns run id."""
    box = {}
    ev = threading.Event()
    def target():
        try:
            fn(*args, _started=lambda rid: (box.__setitem__("id", rid), ev.set()), **kw)
        except Exception as e:
            if "id" in box:
                traceback.print_exc()
                db.x("UPDATE runs SET status='error', finished=? WHERE id=?", (time.time(), box["id"]))
            else: box["error"] = e          # failed before the run row existed: report it to the caller instead of a null run id
        finally:
            ev.set()
    ctx = contextvars.copy_context()   # the run keeps the request's database binding (real owner vs demo)
    threading.Thread(target=ctx.run, args=(target,), daemon=True).start()
    ev.wait(10)
    if "id" not in box and "error" in box:
        from fastapi import HTTPException
        e = box["error"]
        if isinstance(e, HTTPException): raise e
        if isinstance(e, (ValueError, AssertionError, KeyError, TypeError, AttributeError)):
            raise HTTPException(400, str(e) if isinstance(e, ValueError) and str(e) else "The request is missing or has a wrongly typed field")
        traceback.print_exception(e); raise HTTPException(500, "The run could not start")
    return box.get("id")
