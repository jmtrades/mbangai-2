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
# grokparity-v1: real files and real code. "Make me a Word doc / PowerPoint / Excel sheet", "run some Python", "scaffold a FastAPI
# project" go to the computer, which builds the actual .docx/.pptx/.xlsx or codebase (tests run, zip + preview link). Exports of
# existing analyses ("export my ad audit as Excel") and webinar decks stay with their own flows.
OFFICE = re.compile(r"\b(?:make|create|build|generate|give|draft|write|put together|prepare|produce)\b(?:\s+me)?\b.{0,30}?\b(?:word (?:doc|document|file)|\.?docx|"
                    r"power ?point|\.?pptx|(?:\d+|five|six|seven|eight|ten)[- ]slides?\b|slide ?deck|excel|\.?xlsx|spreadsheet|workbook|google sheet)", re.I | re.S)
OFFICE_NOT = re.compile(r"\bexport\b|\bwebinar\b|\b(?:my|the|that|this) (?:ad )?(?:audit|analysis|report|pipeline|deals|finance)\b|"
                        r"\b(?:of|from|for|with) (?:my|our|the) (?:leads?|offer|pipeline|deals|crm|contacts|clients|funnel|vsl|ads?|followers?)\b", re.I)
CODEJOB = re.compile(r"\brun (?:some |a |this |my |the )?(?:python|code|script|simulation|program)\b|\b(?:write|use) (?:some |a )?(?:python|code|script) (?:to|that)\b.{0,80}\b(?:run|tell me|show|calculate|simulate|compute)|"
                     r"\bscaffold\b|\b(?:build|create|make|write|generate|set up)\b(?:\s+me)?\s+(?:an? |the )?(?:\w+ ){0,3}(?:python|fastapi|flask|django|node|express|react|typescript|cli|command[- ]line) "
                     r"(?:\w+ ){0,3}(?:project|app|api|tool|script|codebase|repo|service|package|backend)\b|\b(?:codebase|code ?base|git repo)\b.{0,40}\b(?:zip|tests?)\b", re.I | re.S)
# grokparity2-v1: "build me a working X app" builds a REAL codebase on the computer and puts it live (publish_app: /p/<token>/ link + zip).
# Quick calculators / quizzes / checklists without "working/real" keep the instant no-code tool builder; funnels and pages keep theirs.
_BUILD = r"\b(?:build|create|make|code|develop|write|ship|spin up|set up|put together)\b(?:\s+(?:me|us))?\s+(?:an? |the |my |our )?"
_APPN = r"(?:web ?app|app|application|website|web ?site|dashboard|system|platform|crm|portal|tracker|api|backend|site|tool|game)\b"
WEBAPP = re.compile(_BUILD + r"(?:[\w'-]+ ){0,3}?(?:fully |actually )?(?:working|real|functional|full[- ]?stack|live|actual|deployable|hosted)\b.{0,60}?\b" + _APPN
                    + r"|" + _BUILD + r"(?:[\w'-]+ ){0,5}?" + _APPN + r".{0,80}?\b(?:with|that has|backed by|using|plus)\b.{0,20}\b(?:database|db|sqlite|backend|server|rest api|crud|log ?ins?|accounts?)\b"
                    + r"|\b(?:deploy|host|put)\b.{0,30}\b(?:it|this|the|my)\b.{0,20}\b(?:app|code|codebase|project)\b.{0,20}\b(?:live|online|a link|a url)\b", re.I | re.S)
WEBAPP_NOT = re.compile(r"\b(?:funnel|landing page|sales page|vsl|webinar|opt-?in page|ads?|ad creative|email sequence|thank[- ]you page)\b", re.I)
VIDEOGEN = re.compile(r"\b(?:generate|make|create|render|produce|give)\b(?:\s+me)?\s+(?:an? |the )?(?:\d+[- ]?(?:s|sec|second)s?\b[- ]?)?(?:short |quick |little )?(?:ai[- ])?"
                      r"(?:video|clip|animation|b-?roll)\b.{0,15}\b(?:of|showing|where|with|about)\b|\banimate (?:this|my|the) (?:image|photo|picture)\b", re.I | re.S)
IMG_EDIT = re.compile(r"\b(?:edit|change|make|turn|recolou?r|crop|resize|rotate|flip|remove|add|put|blur|brighten|darken|sharpen|convert|watermark|swap|replace|"
                      r"restyle|re-?style|styli[sz]e|redraw|repaint|retouch|transform|reimagine|re-?imagine|cartoon(?:ise|ize)?)\b.{0,60}"
                      r"\b(?:image|photo|picture|background|colou?rs?|text|logo|size|square|black and white|grayscale|greyscale|png|jpe?g|it|"
                      r"illustration|watercolou?r|painting|drawing|sketch|cartoon|anime|style|version)\b"
                      r"|\b(?:ai|grok) (?:image )?edit(?:or|ing)?\b|\bin the style of\b", re.I | re.S)
VOICEJOB = re.compile(r"\b(?:voice ?note|voice memo|audio (?:file|version|recording|clip)|\.?mp3\b|record (?:me )?(?:an? )?(?:audio|voice)|read (?:it|this|that) (?:out|aloud) (?:as|into) (?:an? )?(?:audio|mp3|file))", re.I)
IMG_REVIEW = re.compile(r"\b(?:review|critique|score|rate|feedback|what does (?:this|it) say|better ad|improve)\b", re.I)
IMG_EXT = ("png", "jpg", "jpeg", "webp", "gif")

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
    if OFFICE.search(t) and not OFFICE_NOT.search(t): return True
    if VOICEJOB.search(t) and not OFFICE_NOT.search(t): return True
    if CODEJOB.search(t): return True
    if WEBAPP.search(t) and not WEBAPP_NOT.search(t): return True
    if VIDEOGEN.search(t) and _video_on(): return True   # grokparity2-v1: only when the owner switched AI video on; else the existing flows answer
    return False

def _video_on():
    try:
        from .. import media_video
        return media_video.on()
    except Exception: return False

def _video_room():
    try:
        from .. import media_video, tenancy
        return media_video.room((tenancy.current() or {}).get("id") or "owner")
    except Exception: return False

def wants_image_edit(text, atts):
    """An attached image plus an edit verb: the computer edits the real pixels (PIL). Reviews of the image stay with review_work."""
    t = (text or "").strip()
    if not t or not any(str(a.get("ext") or "").lower() in IMG_EXT for a in atts or []): return False
    return bool(IMG_EDIT.search(t)) and not IMG_REVIEW.search(t)

CARRY = re.compile(r"^\W*(?:(?:ok(?:ay)?|yes|yep|sure|great|thanks|please|go on then)\W+)*(?:please\s+)?(?:carry on|continue|keep going|go on|resume|finish (?:it|that|this|the rest|off|up)"
                   r"|fix (?:it|that|those|them|what'?s left|the rest|the tests?)|do the rest|get (?:it|the tests?) (?:working|passing|green))\b", re.I)
PARTIAL_MARK = re.compile(r"\bask me to carry on\b|\bNot finished yet:", re.I)

def carry_on(text, tid):
    """gp5: 'carry on' right after a computer task stopped short goes back to the computer with the original task (it went to plain chat,
    which made up a download link). -> the request text, or None."""
    t = (text or "").strip()
    if not tid or not CARRY.search(t) or len(t.split()) > 40: return None
    try:
        from .. import agent
        hist = agent._hist(tid, 14)
    except Exception: return None
    while hist and hist[-1]["role"] == "assistant" and not (hist[-1]["text"] or "").strip(): hist = hist[:-1]   # gp6: this turn's empty reply row is saved first
    if hist and hist[-1]["role"] == "user" and hist[-1]["text"].strip() == t: hist = hist[:-1]
    if not hist or hist[-1]["role"] != "assistant" or not PARTIAL_MARK.search(hist[-1]["text"] or ""): return None
    for h in reversed(hist[:-1]):
        if h["role"] == "user" and not CARRY.search(h["text"] or ""):
            orig = (h["text"] or "").split("\n\n[Attached ")[0].strip()
            return f"{orig[:5000]}\n\nCarry on from where you stopped (the files so far are on the computer): {t}" if orig else None
    return None

def already_done(text, tid):
    """polish1: 'carry on' right after a computer task that FINISHED (tests passed, nothing left) -> a plain, true reply built from that
    task's own card (no model call, so nothing gets invented: no new frameworks, files or commands). -> reply text or None."""
    t = (text or "").strip()
    if not tid or not CARRY.search(t) or len(t.split()) > 40: return None
    try:
        from .. import agent
        hist = agent._hist(tid, 14)
    except Exception: return None
    while hist and hist[-1]["role"] == "assistant" and not (hist[-1]["text"] or "").strip(): hist = hist[:-1]
    if hist and hist[-1]["role"] == "user" and hist[-1]["text"].strip() == t: hist = hist[:-1]
    if not hist or hist[-1]["role"] != "assistant" or PARTIAL_MARK.search(hist[-1]["text"] or ""): return None
    card = next((e for e in reversed((hist[-1].get("meta") or {}).get("events") or []) if e.get("t") == "card" and e.get("kind") == "computer"), None)
    if not card or card.get("status") != "done": return None
    files = [f.get("path") for f in card.get("files") or [] if f.get("path")]
    zips = [f for f in files if f.endswith(".zip")]
    head = "That one's already finished, so there's nothing left to carry on with."
    body = (f" The files are in your files: {', '.join(files[:8])}{' and more' if len(files) > 8 else ''}." if files else " Everything it made is in your files.")
    tail = (f" Download {zips[0]} for the whole project." if zips else "") + " Tell me what to change or add and I'll do that next."
    return head + body + tail

def route(text, tid, user):
    if T.INNER.get() or not enabled_for(user): return None
    body = (text or "").split("\n\n[Attached ")[0]
    co = carry_on(body, tid)
    if co: return {"action": "tools", "say": "", "calls": [{"tool": "computer", "request": co}]}, "computer"
    done = already_done(body, tid)
    if done: return {"action": "reply", "reply": done}, "computer"
    if not wants(body, user): return None
    if VIDEOGEN.search(body) and not _video_room():   # gp2: today's AI video cap reached -> the main chat makes the free in-house motion ad, and says why
        if not (FILEY.search(body) or CODEJOB.search(body) or WEBAPP.search(body)): return None
    return {"action": "tools", "say": "", "calls": [{"tool": "computer", "request": body}]}, "computer"

def attachment_route(turn):
    user = getattr(turn, "user", None)
    if T.INNER.get() or not user or not enabled_for(user): return None
    atts = getattr(turn, "atts", None) or []
    csv = any(str(a.get("ext") or "").lower() in ("csv", "tsv") for a in atts)
    raw = getattr(turn, "raw_text", "") or ""
    if csv and wants(raw, user, has_csv=True):
        return {"action": "tools", "say": "", "calls": [{"tool": "computer", "request": raw}]}, "computer"
    if wants_image_edit(raw, atts) or (atts and wants(raw, user)):
        return {"action": "tools", "say": "", "calls": [{"tool": "computer", "request": raw}]}, "computer"
    return None

def t_computer(turn, sid, c, user):
    from . import runner
    cfg = sb.settings()
    if not cfg.get("agentpc_enabled"):
        turn.step(sid, label="Your computer", tool="computer", status="error", detail="switched off by the owner")
        turn.say("The member computer is switched off right now."); return {"tool": "computer", "final": True, "status": "off"}
    text = str(c.get("request") or getattr(turn, "raw_text", "") or "")
    turn.step(sid, label="Your computer", tool="computer", status="running", detail="starting a private sandbox")
    atts = [a for a in (getattr(turn, "atts", None) or []) if str(a.get("ext") or "").lower() in ("csv", "tsv", "txt", "md", "json", "xlsx", "docx", "pptx", "pdf") + IMG_EXT]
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
