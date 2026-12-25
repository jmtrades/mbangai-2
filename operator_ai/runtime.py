"""Agent runtime: every agent run has a visible plan, tool-call steps (input/output/timing) and a result, persisted live to SQLite."""
import contextlib
import contextvars, json, re, threading, time, traceback
from . import db, llm

# Bylines use several orders ("Joël Daniel Mbang", "Daniel Joël Mbang", "Daniël Joël Mbang"): take every given name with it.
NAME_SCRUB = re.compile(r"\b(?:(?:david|dani[eë]l|jo[eë]l|juel)\s+){0,3}(?:ambang|m\s?-?\s?bang)(?:'s)?\b(?!\s+AI\b)(?![\s_-]*TEST\b)", re.I)
# S2 (sandbox wiring run): the test label "MBANG-TEST" / "MBang TEST ..." (R7) is a label on records, never the person: it passes, like "MBang AI".
URL_KEEP = re.compile(r"\bhttps?://[^\s<>\"')\]]+", re.I)   # S2: the name filter never rewrites a link (a rewritten URL is a broken URL)
# ^ addendum s.1: the product name "MBang AI" is platform branding and passes; the person ("MBang", "MBang's", full bylines) is still scrubbed.
# Third-party method sources: never shown to students (SPEC_MBANG_v2.md section 5). Owner view keeps the real name in method_internal.
SOURCE_SCRUB = re.compile(r"\b(?:jeremy\s+haynes|haynes|jeremy\s+ai|jason\s+fladlien|fladlien|rapid\s+crush|devin)(?:'s)?\b"
                          r"|\bmegalodon(?:\s+marketing)?\b|\bjeremyhaynes\.com\b"
                          # top-names enrichment layer (27 Oct) + the usual speech-to-text spellings of the same names
                          r"|\b(?:jordan\s+)?bel+-?for[td]s?\b|\b(?:tai|ty)\s+lopez\b|\b(?:iman\s+)?gad[sz]h?(?:i|ee|y)\b|\b(?:alex\s+)?h[oe]rmo[sz][iy]\b"
                          r"|\b(?:russell\s+)?brunson\b|\brussell\s+bronson\b|\bdan\s+kennedy\b", re.I)
# Brands that identify the people behind the enrichment layer (client-facing copy never names them).
BRAND_SCRUB = re.compile(r"\b(?:the\s+)?wolf\s+of\s+wall\s+street\b|\bthe\s+wolf'?s\s+den\b|\bstraight[\s-]+line\s+(?:persuasion|system|selling\s+system)\b"
                         r"|\bclick\s?funnels?(?:\.com)?\b|\bacquisition\.com\b|\bmagnetic\s+marketing\b|\bmagneticmarketing\.com\b"
                         r"|\bjb\.online\b|\bjordanbelfort\.com\b|\btailopez\.com\b|\bimangadzhi\.com\b|\bagency\s+navigator\b"
                         r"|\b(?:dotcom|expert|traffic)\s+secrets\b|\$100m\s+(?:offers|leads|money\s+models)\b|\bway\s+of\s+the\s+wolf\b", re.I)
# Extra first-name scrub for third-party transcripts only (speakers introduce themselves: "I'm Jeremy", "Jason here").
FIRSTNAME_SCRUB = re.compile(r"\b(?:jeremy|jason|jordan|tai|iman|alex|russell|kennedy)(?:'s)?\b", re.I)
def scrub_ref(s, licence_status="owner"):
    s = scrub(s)
    return FIRSTNAME_SCRUB.sub("[source author]", s) if isinstance(s, str) and licence_status != "owner" else s
PERSONA = (("MBang AI", "\u0001PA\u0001"), ("MBang's method", "\u0001PM\u0001"), ("MBang's programme", "\u0001PP\u0001"), ("Not MBang.", "\u0001PN\u0001"))
def scrub_persona(s):
    """Owner instance: the assistant's own byline ('MBang AI, an AI assistant built on MBang's method. Not MBang.') survives the name scrub.
    Buyer tenants scrub every mention of the person; the product name "MBang AI" passes NAME_SCRUB in every workspace."""
    try:
        from . import tenancy
        client = tenancy.is_neutral()   # t216u: programme members keep the MBang AI byline and name; buyers scrub everything
    except Exception: client = True
    if client: return scrub(s)
    for a, b in PERSONA: s = s.replace(a, b)
    s = scrub(s)
    for a, b in PERSONA: s = s.replace(b, a)
    return s
# Our own tunnel hostnames (the published member links) can contain the owner brand; scrubbing them breaks every link.
OWN_HOST = re.compile(r"\b[a-z0-9-]+(?:\.[a-z0-9-]+)*\.(?:ts\.net|ngrok(?:-free)?\.(?:app|dev|io))\b", re.I)
def scrub(s):
    """White-label: keep named people/companies behind the source material out of client-facing output."""
    if not isinstance(s, str): return s
    from .provenance import neutralise   # no "MBang's method" claims on unconfirmed material (provenance.py)
    hosts = []
    def _keep(m): hosts.append(m.group(0)); return f"\x00H{len(hosts) - 1}\x00"
    s = OWN_HOST.sub(_keep, s)
    urls = []
    def _keep_url(m): urls.append(m.group(0)); return f"\x00U{len(urls) - 1}\x00"
    s = NAME_SCRUB.sub("[course author]", URL_KEEP.sub(_keep_url, neutralise(s)))
    if urls: s = re.sub(r"\x00U(\d+)\x00", lambda m: urls[int(m.group(1))], s)
    s = BRAND_SCRUB.sub("[source brand]", SOURCE_SCRUB.sub("[source author]", s))
    return re.sub(r"\x00H(\d+)\x00", lambda m: hosts[int(m.group(1))], s) if hosts else s

# Income / result claims in third-party enrichment material never reach an answer (no income claims; no borrowed proof).
_MONEY = r"(?:[$£€]\s?\d[\d,.]*\s?(?:k|m|mm|b|bn|million|billion|thousand|grand)?|\d[\d,.]*\s?(?:million|billion|thousand|grand)\s+(?:dollars|pounds|bucks|a\s+(?:year|month))|\d+\s?(?:k|m)\s+(?:a|per)\s+(?:month|year|day))"
INCOME_CLAIM = re.compile(r"[^.!?\n]*(?:" + _MONEY + r"|\b(?:made|make|making|earned|earn|generated|did|doing|net\s+worth|revenue|profit|sold)\b[^.!?\n]{0,40}\b\d+\s?(?:k|m|million|billion|figures?)\b|\b(?:closed|closing|landed|signed|won)\b[^.!?\n]{0,30}\b\d[\d,.]*\s?(?:k|m)?\s+(?:deals?|contracts?|retainers?|clients?)\b|\b\d{1,3}(?:,\d{3})+\s+(?:a|per)\s+(?:month|year|week)\b|\b(?:six|seven|eight|nine)[\s-]figures?\b|\bmillionaire|billionaire\b)[^.!?\n]*[.!?]?", re.I)
def strip_income_claims(s):
    """Replace every sentence that states money made / revenue / net worth / income figures with nothing."""
    if not isinstance(s, str): return s
    out = INCOME_CLAIM.sub(" ", s)   # v6 P0-4: the sentence goes; no bracketed marker is left for a reader (or the writer) to repeat
    return re.sub(r"[ \t]{2,}", " ", out).strip()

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

# t988u live: progress steps are member copy. No rubric / course passage / citation / adapter jargon on screen.
_STEP_COPY = [
    (r"(?i)^load (?:the )?course rubric.*$", "Checking it against what works"),
    (r"(?i)^(?:retrieve|pull|find) (?:the )?course(?:'s)? (?:passages?|lessons?|method|guidance|webinar playbook)\b.*$", "Pulling the right guidance"),
    (r"(?i)^check structure \+ metrics against course rules$", "Checking structure and numbers against what works"),
    (r"(?i)^score each criterion with exact fixes \+ citations$", "Scoring each part with exact fixes"),
    (r"(?i)^verify citations and compute the score$", "Double-checking and working out the score"),
    (r"(?i)^run rule checks \(length, hook, cta, ai words, compliance\)$", "Checking length, hook, call to action and claims"),
    (r"(?i)^identify asset type$", "Working out what this is"),
    (r"(?i)^check claims and citations$", "Checking the claims"),
    (r"(?i)^choose a course-grounded intervention per signal$", "Choosing the right next step for each signal"),
    (r"(?i).*: pull the playbook \(SOPs \+ lessons\)$", "Gathering what this needs"),
    (r"(?i)^Check citations, claims and voice$", "Checking claims and voice"),
]


def _member_llm_note(e):
    """Owner traces keep the full reason. A member workspace only gets the plain fallback sentence."""
    try:
        from . import tenancy
        if tenancy.is_client(): return llm.member_visible_fallback(e)
    except Exception:
        from . import swallowed as _sw
        _sw.note("runtime.member_llm_note")
    return llm.friendly(e)

def member_step(s):
    t = str(s or "")
    for pat, rep in _STEP_COPY:
        if re.match(pat, t): return rep
    t = re.sub(r"\s*\((?:adapter|internal)[^)]*\)", "", t)
    t = re.sub(r"(?i)\bcourse[- ]grounded\b", "proven", t)
    t = re.sub(r"(?i)\s*(?:\+|and)\s*citations\b", "", t)
    return t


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
        self.trace["plan"] = [{"step": member_step(s), "status": "todo"} for s in steps]; self._save()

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
            from . import usage as _um; _um.record("tool_call", 1, name, enforce=True)
            out = fn()
            st["status"] = "ok"
            st["output"] = summarize(out) if summarize else out
            return out
        except llm.LLMError as e:
            msg = _member_llm_note(e)
            st["status"] = "fallback"; st["output"] = msg; self.note(msg); raise
        except Exception as e:
            st["status"] = "error"; st["output"] = f"{type(e).__name__}: {e}"; raise
        finally:
            st["ms"] = int((time.time() - st.pop("t0")) * 1000)
            if plan_idx is not None: self.mark(plan_idx, "done" if st["status"] == "ok" else st["status"])
            self._save()

    def finish(self, output, status="done"):
        from . import identity_q as _iq; output = _iq.lead(output, self.id)
        try:   # P9 #36: a model step fell back and none succeeded -> the output is the built-in version: ai False, labelled, 0 credits
            if isinstance(output, dict) and not self.llm_used and any(st.get("status") == "fallback" for st in self.trace.get("steps", [])):
                from . import fallback as _fb
                ai_v = output.get("ai")   # P9 addendum: a structured {"used": .., "reason": ..} keeps its shape (builder agents read ai["used"])
                ai_v = {**ai_v, "used": False} if isinstance(ai_v, dict) else False
                output = {**output, "ai": ai_v, "fallback": True, "fallback_label": _fb.LABEL, "cost_credits": 0}
                _fb.void_charge()
        except Exception: pass
        output = json.loads(scrub_persona(json.dumps(output, default=str))); output["_run_id"] = self.id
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
            from . import usage as _us
            mod = getattr(fn, "__module__", "") or ""
            name = mod.rsplit(".", 1)[-1]
            # P9 #36: one ledger row per agent run (uncapped: the price is the tokens used), so a run that ends in the built-in
            # fallback can be voided instead of charging the tokens of a failed attempt. The coach keeps its own capped box.
            boxed = mod.startswith("operator_ai.agents.") and name != "coach"
            with (_us.one_charge(f"agent {name}", cap=1e12) if boxed else contextlib.nullcontext()) as cbox:
                fn(*args, _started=lambda rid: (box.__setitem__("id", rid), cbox is not None and cbox.__setitem__("ref", rid), ev.set()), **kw)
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
        if isinstance(e, OverflowError): raise HTTPException(404, "Not found")   # launch48: an id too big for SQLite is simply not found
        if type(e).__name__ == "NeedsLogin": raise HTTPException(409, str(e) or "That needs a connected account first")   # launch48: a missing connection is the member's next step, not a server fault
        if isinstance(e, (ValueError, AssertionError, KeyError, TypeError, AttributeError)):
            raise HTTPException(400, str(e) if isinstance(e, ValueError) and str(e) else "The request is missing or has a wrongly typed field")
        traceback.print_exception(e); raise HTTPException(400, "The run could not start")
    return box.get("id")
