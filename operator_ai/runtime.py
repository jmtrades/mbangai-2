"""Agent runtime: every agent run has a visible plan, tool-call steps (input/output/timing) and a result, persisted live to SQLite."""
import json, re, threading, time, traceback
from . import db, config, llm

NAME_SCRUB = re.compile(r"\b(?:david\s+)?(?:joël\s+|joel\s+)?m\s?bang(?:'s)?\b", re.I)
def scrub(s):
    """Keep the course provider's personal name out of client-facing output (white-label)."""
    return NAME_SCRUB.sub("[course author]", s) if isinstance(s, str) else s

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
        except Exception:
            traceback.print_exc()
            if "id" in box:
                db.x("UPDATE runs SET status='error', finished=? WHERE id=?", (time.time(), box["id"]))
        finally:
            ev.set()
    threading.Thread(target=target, daemon=True).start()
    ev.wait(10)
    return box.get("id")
