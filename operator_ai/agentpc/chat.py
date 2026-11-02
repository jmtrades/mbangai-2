"""Hooks the member computer into the normal chat: route() picks the jobs that need a real computer, t_computer runs them live."""
from __future__ import annotations
import re
from . import sandbox as sb, tools as T

EXPLICIT = re.compile(r"\b(?:on|use|with|open)\s+(?:your|my|the)\s+computer\b|^\s*computer\s*[:,-]|\bin (?:my|your) sandbox\b", re.I)
# Narrow on purpose: plain "make a spreadsheet / doc" stays with the existing office flows; the computer takes the jobs that need
# real code or a real browser (scraping into a file, running code), plus anything the member explicitly sends to their computer.
FILEY = re.compile(r"\b(?:scrape|extract|crawl)\b.{0,80}\b(?:csv|spreadsheet|table|sheet|xlsx|excel)\b|\bscrape\s+https?://"
                   r"|\brun (?:this|my|the) (?:code|script|python)\b|```(?:python|py)\b", re.I | re.S)
COMPETE = re.compile(r"\bcompetitor (?:research|analysis|report)|\bresearch (?:my )?competitors?\b", re.I)
SUMMARISE_URL = re.compile(r"\b(?:browse|go to|visit|open)\b.{0,40}https?://\S+.{0,80}\bsummar", re.I | re.S)
ANALYSE = re.compile(r"\b(?:analy[sz]e|crunch|break down|go through|review|look at|what do|which)\b", re.I)

def enabled_for(user):
    try: return bool(sb.settings().get("agentpc_enabled")) and sb.available()
    except Exception: return False

def wants(text, user, has_csv=False):
    t = (text or "").strip()
    if not t or len(t) > 8000: return False
    if T.INNER.get(): return False
    if EXPLICIT.search(t): return True
    if FILEY.search(t) or COMPETE.search(t) or SUMMARISE_URL.search(t): return True
    if has_csv and ANALYSE.search(t): return True
    return False

def route(text, tid, user):
    if T.INNER.get() or not enabled_for(user): return None
    body = (text or "").split("\n\n[Attached ")[0]
    if not wants(body, user): return None
    return {"action": "tools", "say": "", "calls": [{"tool": "computer", "request": body}]}, "computer"

def attachment_route(turn):
    user = getattr(turn, "user", None)
    if T.INNER.get() or not user or not enabled_for(user): return None
    atts = getattr(turn, "atts", None) or []
    csv = any(str(a.get("ext") or "").lower() in ("csv", "tsv") for a in atts)
    if csv and wants(getattr(turn, "raw_text", "") or "", user, has_csv=True):
        return {"action": "tools", "say": "", "calls": [{"tool": "computer", "request": getattr(turn, "raw_text", "")}]}, "computer"
    return None

def t_computer(turn, sid, c, user):
    from . import runner
    cfg = sb.settings()
    if not cfg.get("agentpc_enabled"):
        turn.step(sid, label="Your computer", tool="computer", status="error", detail="switched off by the owner")
        turn.say("The member computer is switched off right now."); return {"tool": "computer", "final": True, "status": "off"}
    text = str(c.get("request") or getattr(turn, "raw_text", "") or "")
    turn.step(sid, label="Your computer", tool="computer", status="running", detail="starting a private sandbox")
    atts = [a for a in (getattr(turn, "atts", None) or []) if str(a.get("ext") or "").lower() in ("csv", "tsv", "txt", "md", "json")]
    tok = T.INNER.set(True)
    try: res = runner.run(turn, sid, user, text, atts, cfg)
    finally: T.INNER.reset(tok)
    turn.step(sid, status="done" if res.get("status") in ("done", "partial") else "error",
              detail=f"{res.get('steps')} steps, {len(res.get('files') or [])} files" + (f", {res.get('status')}" if res.get("status") not in ("done",) else ""))
    return res

def register():
    from .. import agent
    agent.TOOLS["computer"] = t_computer
    agent.LABELS["computer"] = "Your computer"
