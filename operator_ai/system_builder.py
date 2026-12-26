"""system-builder (2 Dec 2026): "build me X" from the one chat gives real files on ANY host.

The member computer (agentpc: bubblewrap + cgroups, operator_ai/agentpc) does this where it is installed. On a host without it (Render
today: no bubblewrap, no sudo), the same asks used to dead-end in "What do you want me to build or fix first?". This path takes exactly
the asks the computer would have taken (agentpc.chat OFFICE / CODEJOB / WEBAPP patterns) when the computer is not available:

  plan      the kind of file from the ask: spreadsheet (.xlsx + .csv), document (.docx + .pdf), slide deck (.pptx), or a calculation
            (Python run in build_runner: no network, CPU/memory/time limits, files written to ./out come back)
  ground    the method frameworks that match the ask (mbang_method), with lesson citations for programme members and the owner; neutral
            and uncited for buyer / white-label workspaces (no course provenance shown to them)
  write     with AI writing on, the model fills a JSON spec (validated, capped); with it off, a labelled outline built from the method
  return    a "files" card: private download links (and a preview for documents) in this workspace only

What it never does: publish, send, post or spend. A "working web app with a database" goes to the web app builder (/api/mbang/webapps/studio):
the chat answer points there; building, preview and download work; publishing is Beta."""
from __future__ import annotations
from . import plurals as _pl
import html, io, json, re, secrets, time, traceback
from pathlib import Path
from fastapi import APIRouter, Depends, HTTPException
from fastapi.responses import HTMLResponse, Response
from . import config, tenancy
from .auth import require as R

router = APIRouter()
BID_RX = re.compile(r"^[a-f0-9]{16}$")
NAME_RX = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]{0,79}$")
MIME = {"xlsx": "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet", "docx": "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
        "pptx": "application/vnd.openxmlformats-officedocument.presentationml.presentation", "pdf": "application/pdf", "csv": "text/csv",
        "json": "application/json", "md": "text/markdown", "txt": "text/plain", "py": "text/x-python", "tsv": "text/tab-separated-values", "html": "text/html", "svg": "image/svg+xml", "ics": "text/calendar"}
CODE_RX = re.compile(r"```(?:python|py)?\s*\n(.*?)```", re.S)
DECK = re.compile(r"\b(?:power ?point|\.?pptx|slide ?deck|slides?\b|deck\b|presentation)", re.I)
SHEET = re.compile(r"\b(?:excel|\.?xlsx|spreadsheet|workbook|google sheet|\.?csv)\b", re.I)
WORD = re.compile(r"\b(?:word (?:doc|document|file)|\.?docx|document|doc)\b", re.I)
# live-fixes-2: every file noun a member uses for "give me a file" (the computer's OFFICE pattern has no PDF / CSV / "doc")
FILE_NOUN = (r"(?:word (?:doc|document|file)|\.?docx|google doc|\bdoc\b|power ?point|\.?pptx|slide ?deck|(?:\d+|five|six|seven|eight|ten)[- ]slides?|"
             r"excel(?: (?:spreadsheet|sheet|file|workbook))?|\.?xlsx|spreadsheet|workbook|google sheet|\.?csv(?: file)?|\.?pdf)")
FILE_ASK = re.compile(r"\b(?:make|create|build|generate|give|draft|write|put together|prepare|produce|turn|send|need|want)\b(?:\s+(?:me|us))?\b.{0,40}?\b" + FILE_NOUN + r"(?![\w-])"
                      # t976u: "make me a proposal document for a corporate wellness client as a PDF" got copy in chat and no file
                      r"|\b(?:make|create|build|generate|draft|write|put together|prepare|produce)\b(?:\s+(?:me|us))?\s+(?:an?\s+|the\s+|my\s+)?(?:\w+\s+){0,2}"
                      r"(?:proposal|offer|onboarding|welcome|client|project|strategy|business|marketing|training|brand|sales)\s+(?:document|doc|pack)\b"
                      r"|\b(?:make|create|build|generate|draft|write|put together|prepare|produce)\b[^.?!\n]{0,120}?\bas\s+an?\s+(?:pdf|word\s+doc(?:ument)?|docx)\s*[.!]?\s*$", re.I | re.S)
REFERS_BACK = re.compile(r"\b(?:this|that|it|these|those|the above|the last one|what you (?:made|wrote))\b\s*(?:as|into|in)?\s*(?:an?\s+)?" + FILE_NOUN + r"|"
                         r"\b(?:turn|convert|export|save|download)\b\s+(?:this|that|it|these|those)\b", re.I)
# exports of the member's own data and webinar decks have their own flows (office exports, webinar_system)
# A bare "webinar" word is not enough to skip the file builder: "a spreadsheet to track webinar registrations" is a file.
# Webinar *decks* and "build/run a webinar" still stay with webinar_system.
# 14 Dec (live): "Build my webinar, including the slide deck." matched none of these ("my", and the deck named after a comma), so the
# file builder made a generic deck titled after the sentence in 7 seconds and the webinar questions never ran.
DATA_NOT = re.compile(r"\bexport\b|\bwebinar (?:slide )?deck\b|\b(?:make|create|build|run|start|write|plan|do)\b(?:\s+(?:me|us))?(?:\s+(?:a|an|the|my|our))?(?:\s+(?:whole|full|entire|new|next|first|live))?\s+webinar\b|"
                      r"\bwebinar\b[^.?!\n]{0,60}?\b(?:slide ?deck|slides|deck|presentation)\b|\b(?:slide ?deck|slides|deck|presentation)\b[^.?!\n]{0,40}?\b(?:for|of)\s+(?:my|our|the|a)\s+(?:\w+\s+)?webinar\b|"
                      r"\b(?:my|the|that|this) (?:ad )?(?:audit|analysis|report|pipeline|deals|finance)\b|"
                      r"\b(?:of|from|with) (?:my|our|the) (?:leads?|pipeline|deals|crm|contacts|clients|followers?|ads? (?:data|stats|results))\b", re.I)
WEBAPP_STUDIO = "/api/mbang/webapps/studio"
# launch-push (3 Dec 2026): web apps with their own database are built by the web app builder (webapp_*.py), not the member computer.
# Describe it, edit the draft, try it in a private preview on its own temporary database, download the code. Publishing to a live address
# and connecting a domain stay Beta until hosting is approved. Nothing here publishes, sends or spends.
WEBAPP_BETA = ("I can build that as a **web app with its own database** (sign-up and sign-in included). Open the [web app builder](" + WEBAPP_STUDIO + "): "
               "I've started you off with a first draft of the tables and fields, which you can rename and add to. Then try it in a private preview, "
               "or download the code. You can also just say **build me a web app to track ...** here in chat: I'll host it on your own mbangai.com link, change it when you ask "
               "(\"add a phone field to clients\") and put it live when you say **publish my app**. Connecting your own domain is still Beta.")
COMING_SOON_WEBAPP = WEBAPP_BETA   # old name kept for importers
# launch-push (security A11): running code is OFF by default. build_runner is an audit hook + rlimits inside the web container, not a VM,
# so neither member-pasted nor AI-written code runs unless the owner opts in (OPERATOR_CODE_RUN=1) AND this host gives the run its own
# network namespace. Off means the member is told it's Coming soon; nothing is executed and nothing is charged for the run.
COMING_SOON_CODE = ("Running code for you is **Coming soon**: it needs a fully isolated computer, which isn't switched on for this server yet, "
                    "so nothing was run. I can still work the numbers out with you in chat, or build a spreadsheet that does the calculation. "
                    "Say which you'd like.")

def code_run_on() -> bool:
    import os
    if os.environ.get("OPERATOR_CODE_RUN", "0").strip().lower() not in ("1", "true", "yes", "on"): return False
    from . import build_runner
    return build_runner.netns_ok()

# ------------------------------------------------------------------ routing
_COVER = re.compile(r"\b(?:e-?book|book|workbook|guide|lead\s+magnet)\s+cover\b|\bcover\s+(?:for|of)\s+(?:my|the|an?)\s+(?:e-?book|book|workbook|guide)\b", re.I)
def kind_of(text: str):
    """'webapp' | 'code' | 'pptx' | 'xlsx' | 'docx' | None, using the member computer's own detectors so both engines claim the same asks."""
    from .agentpc import chat as A
    t = (text or "").strip()
    if not t or len(t) > 8000: return None
    if _COVER.search(t):   # upgrade round C: "a workbook cover" / "an ebook cover mockup" is a picture (creative_sets), not a spreadsheet or a PDF to write
        try:
            from . import creative_sets as _cs
            if _cs.enabled(): return None
        except Exception: pass
    if A.WEBAPP.search(t) and not A.WEBAPP_NOT.search(t): return "webapp"
    if A.CODEJOB.search(t) or CODE_RX.search(t): return "code"
    if (A.OFFICE.search(t) or FILE_ASK.search(t)) and not DATA_NOT.search(t):   # wider than the computer's OFFICE_NOT: "a deck for my offer" is a build
        if DECK.search(t): return "pptx"
        if SHEET.search(t) and not re.search(r"\bpdf\b|word doc|docx", t, re.I): return "xlsx"
        return "docx"
    return None

GDRIVE = re.compile(r"\bgoogle\s+(?:docs?|documents?|drive)\b|\bdrive\s+folders?\b", re.I)

def early_plan(text, tid, user):
    """The turn's first look (agent.run_turn, before the webinar / VSL-funnel / growth-system / office shortcuts): a clear file ask goes to
    the file builder, or to the member computer where it is installed. "Turn this into a PDF" about a piece this chat made is left to the
    normal edit/export path."""
    body = (text or "").split("\n\n[Attached ")[0].strip()
    if not body or len(body) > 2000 or not FILE_ASK.search(body) or REFERS_BACK.search(body): return None
    if GDRIVE.search(body): return None   # t945: "create a Google Doc …" is the member's own Drive (sheets area chat), not a file built here
    k = kind_of(body)
    if k not in ("xlsx", "docx", "pptx"): return None
    try:
        from .agentpc import chat as A
        if A.enabled_for(user): return {"action": "tools", "say": "", "calls": [{"tool": "computer", "request": body}]}
    except Exception: pass
    return {"action": "tools", "say": "", "calls": [{"tool": "system_build", "request": body, "kind": k}]}

def from_chat(user, text):
    """If this chat message is a file-build ask (spreadsheet, Word/PDF, slides), build the files and return a coach-shaped
    payload (answer + files). None means the normal chat path should run. Quote and charge stay with the caller."""
    fp = early_plan(text, None, user)
    if not fp: return None
    c0 = (fp.get("calls") or [{}])[0]
    if c0.get("tool") != "system_build": return None
    kind = c0.get("kind") or kind_of(text) or "docx"
    try:
        from . import usage
        usage.relabel("File build: " + {"xlsx": "spreadsheet", "docx": "document", "pptx": "slide deck"}.get(kind, "files"))
    except Exception:
        pass
    res = build(user, text, kind)
    note = ""
    if res.get("files"):
        links = " · ".join(f"[{f['fmt']}]({f['url']})" for f in res["files"])
        note = f"\n\nDownload: {links}\n\nThese files are private to your workspace. Nothing was published, sent or spent."
    return {"answer": (res.get("text") or "") + note, "files": res.get("files") or [], "title": res.get("title"),
            "file_build": kind, "status": res.get("status"), "citations": [], "covered": "yes"}


def route(text, tid, user):
    """Only when the member computer can't take the job (not installed / switched off) and the ask is one it would have taken."""
    from .agentpc import chat as A, tools as T
    if T.INNER.get(): return None
    try:
        if A.enabled_for(user): return None
    except Exception: pass
    body = (text or "").split("\n\n[Attached ")[0]
    if GDRIVE.search(body): return None   # t945: the member's own Google Drive (sheets area chat)
    k = kind_of(body)
    if not k: return None
    return {"action": "tools", "say": "", "calls": [{"tool": "system_build", "request": body, "kind": k}]}, "system_build"

# ------------------------------------------------------------------ grounding
def grounding(text: str, k=2) -> list[dict]:
    """Matched method frameworks: name, summary, first move, steps, rules, metrics, and lesson citations (programme audience only)."""
    try:
        from . import mbang_method as MM, member_method
        buyer = MM.audience() == "buyer"
        show = not buyer and not tenancy.is_client()   # live-fixes-4: members never see lesson names; the owner does (QA)
        out = []
        for fw in MM.match(text or "", None, k):
            cites = []
            if show:
                for c in fw.get("cites") or []:
                    if c.get("kind") != "lesson": continue
                    t = member_method.neutral_title(c.get("title")) if tenancy.is_client() else c.get("title")
                    if t and t not in cites: cites.append(t)
            item = {"id": fw["id"], "name": fw["neutral"] if buyer else fw["name"], "summary": fw.get("summary", ""), "first_move": fw.get("first_move", ""),
                    "sequence": list(fw.get("sequence") or [])[:6], "rules": list(fw.get("decision_rules") or [])[:4], "metrics": list(fw.get("metrics") or [])[:5], "cites": cites[:3]}
            if buyer: item = json.loads(MM._neutral(json.dumps(item)))
            out.append(item)
        return out
    except Exception as ex:
        print("system_builder grounding failed:", type(ex).__name__)
        return []

def _business(user) -> str:
    try:
        from . import mbang
        s = mbang._context((user or {}).get("username") or "owner") or ""
        m = re.search(r"(?:business|business name|name)\s*:\s*([^;\n]{2,60})", s, re.I)
        if m: return m.group(1).strip()
    except Exception: pass
    return ""

def _llm_on():
    try:
        from . import llm
        return bool(llm.available())
    except Exception: return False

def _ai(system, prompt, max_tokens=3000):
    from . import llm
    try:
        out, _ = llm.chat(system, prompt, json_mode=True, max_tokens=max_tokens, temperature=0.3)
        return out if isinstance(out, dict) else None
    except Exception as ex:
        print("system_builder model step failed:", type(ex).__name__)
        return None

def _clip(s, n=400): return re.sub(r"\s+", " ", str(s or "")).strip()[:n]
_LEAD = re.compile(r"^\W*(?:(?:please|can you|could you|i need|i want)\s+)*(?:make|create|build|generate|give|draft|write|put together|prepare|produce|run|use)\b(?:\s+(?:me|us))?\s+"
                   r"(?:an?\s+|the\s+|my\s+|some\s+)?(?:(?:simple|quick|short|basic|clean|one[- ]page|single[- ]page|printable|editable)\s+)*(?:(?:\d+|five|six|seven|eight|ten)[- ]slides?\s+)?(?:word (?:doc|document|file)|\.?docx|power ?point|\.?pptx|slide ?deck|deck|"
                   r"excel(?: spreadsheet| sheet| workbook)?|\.?xlsx|spreadsheet|workbook|google sheet|python|code|script)?\s*(?:(?:of|for|with|to|that|on|about)\b(?!-)\s*)?", re.I)   # sweep 15 Dec: whole words only ("offer document" was titled "Fer document")
def _title_from(text, kind):
    t = re.sub(r"```.*?(?:```|$)", " ", text or "", flags=re.S).strip()
    base = {"xlsx": "Tracker", "docx": "Document", "pptx": "Slide deck", "code": "Calculation"}[kind]
    rest = re.split(r"[.?!\n]", _LEAD.sub("", t, count=1))[0].strip(" ,:-")
    rest = re.sub(r"^(?:track(?:ing)?|calculate|columns? (?:for|of))\s+", "", rest, flags=re.I)
    rest = re.sub(r"\s+(?:with|using|that has)\b.*$", "", rest, flags=re.I)
    rest = re.sub(r"^(?:outlining|listing|covering|showing|explaining|containing|for|of|on|about)\s+", "", rest, flags=re.I)
    rest = re.sub(r"^(?:an?|my|our|the|your)\s+", "", rest, flags=re.I)
    if not rest or len(rest) < 3 or rest.count(",") >= 2: return base
    rest = rest[:60].rsplit(" ", 1)[0] if len(rest) > 60 else rest
    rest = rest[0].upper() + rest[1:]
    return rest if kind != "xlsx" or re.search(r"tracker|sheet|log|plan|budget|list|calendar|schedule|checklist|planner|calculator", rest, re.I) else f"{rest} tracker"

# Outlines for common business documents when no method framework matches the ask (AI off): a structure to fill in, labelled as such
DOC_OUTLINES = [
    (re.compile(r"welcome|onboard", re.I), ["Welcome and what happens next", "Your first week", "How we work together", "What we need from you", "Contact and support", "Checklist"]),
    (re.compile(r"\boffer\b|programme|program|package", re.I), ["Who it's for", "The problem it solves", "What's included", "How it works, step by step", "Price and terms", "Next step"]),
    (re.compile(r"\bsop\b|process|procedure|how[- ]to", re.I), ["Purpose", "When to use it", "Who owns it", "Steps", "Quality check", "What to do if it goes wrong"]),
    (re.compile(r"proposal|quote|pitch", re.I), ["Where you are now", "What you want", "The plan", "Timeline", "Investment", "Next step"]),
    (re.compile(r"\bplan\b|strategy|roadmap", re.I), ["Goal", "Where we are now", "The plan, week by week", "Numbers to track", "Risks", "Next step"]),
]

# ------------------------------------------------------------------ specs (AI first, labelled method outline when AI is off)
PRESETS = [
    (re.compile(r"\bleads?\b|enquir|prospect", re.I), ["Date", "Name", "Source", "Phone or email", "Status", "Next step", "Next step date", "Value (£)", "Notes"]),
    (re.compile(r"\bclients?\b|customers?|patients?|members?", re.I), ["Name", "Start date", "Package", "Goal", "Status", "Last check-in", "Next check-in", "Paid (£)", "Notes"]),
    (re.compile(r"content|posts?|social", re.I), ["Date", "Platform", "Topic", "Hook", "Status", "Views", "Leads", "Notes"]),
    (re.compile(r"expens|financ|budget|cash|invoice|revenue", re.I), ["Date", "Item", "Category", "In (£)", "Out (£)", "Paid?", "Notes"]),
    (re.compile(r"sales|calls?|pipeline|deals?", re.I), ["Date", "Name", "Call type", "Showed?", "Outcome", "Value (£)", "Follow-up date", "Notes"]),
    (re.compile(r"habit|daily|routine", re.I), ["Date", "Habit", "Done?", "Notes"]),
]

def _cols_from_text(text):
    m = re.search(r"\bcolumns?\s*(?:for|of|:|-)?\s*([^.?!\n]{3,300})", text, re.I) or re.search(r"\b(?:track(?:ing)?|with)\s+([\w £$()/?-]+(?:,\s*[\w £$()/?-]+){1,}\s*(?:,?\s*and\s+[\w £$()/?-]+)?)", text, re.I)
    if not m: return []
    parts = [p.strip(" .'\"") for p in re.split(r",(?!\d{3}(?!\d))|\band\b", m.group(1)) if p.strip(" .'\"")]
    return [p[:40].capitalize() for p in parts if 1 <= len(p.split()) <= 5][:15]

_WORDN = {"one": 1, "two": 2, "three": 3, "four": 4, "five": 5, "six": 6, "eight": 8, "twelve": 12}
def _calendar_rows(text, ground):
    """AI off: a real dated calendar (N weeks x 3 posting days from next Monday) with themes from the matched method, labelled to edit."""
    import datetime as _dt
    m = re.search(r"\b(\d{1,2}|one|two|three|four|five|six|eight|twelve)[- ]?(?:week|wk)", text, re.I)
    n = m.group(1) if m else "4"
    weeks = max(1, min(12, int(n) if n.isdigit() else _WORDN.get(n.lower(), 4)))
    # live-fixes-2 (#4): real post ideas and hooks (a content-pillar rotation), not "(write the post in your words)" placeholders
    plan = [("Problem", "The one mistake that keeps your ideal client stuck, and what it costs them", "Most people get this wrong, and it costs them every week."),
            ("Myth", "A common belief in your market you disagree with, and why", "Unpopular opinion: the advice you keep hearing is backwards."),
            ("Method", "Your process in 3 steps, one line each", "Here's exactly how we do it, in 3 steps."),
            ("Proof", "A real client result (your own, with permission): before, what changed, after", "Here's what changed for one client."),
            ("Behind the scenes", "What a normal working day looks like for you", "What nobody sees about running this business."),
            ("Offer", "Who your offer is for, what they get and the next step", "If this sounds like you, read this."),
            ("FAQ", "Answer the question prospects ask most before buying", "The question I get asked every single week."),
            ("Quick win", "One tip your client can use today", "Try this today. It takes 5 minutes."),
            ("Story", "Why you started doing this work", "I didn't plan to do this. Here's what happened."),
            ("Objection", "The main reason people hesitate, answered honestly", "\"I don't have time\" is the reason I hear most."),
            ("Comparison", "Your way versus the usual way, side by side", "Two ways to do this. Only one works long-term."),
            ("Call to action", "Invite people to book a call or ask for the free guide", "I'm opening a few spots this week.")]
    themes = [x for f in ground if re.search(r"content|brand|post|social", str(f.get("name") or f.get("id") or ""), re.I) for x in (f.get("sequence") or [])][:3]
    ctas = ["Comment for the free guide", "Book a call (link in bio)", "Reply with a question", "Save this for later"]
    d0 = _dt.date.today() + _dt.timedelta(days=(7 - _dt.date.today().weekday()) % 7 or 7)
    rows, i = [], 0
    for w in range(weeks):
        for off, day in ((0, "Mon"), (2, "Wed"), (4, "Fri")):
            d = d0 + _dt.timedelta(days=7 * w + off)
            th, idea, hook = plan[i % len(plan)]
            if themes and i < len(themes): idea = f"{idea} (method: {_clip(themes[i], 60)})"
            rows.append([f"Week {w + 1}", d.isoformat(), day, "Instagram" if off != 2 else "Instagram + Facebook", th,
                         idea, hook, ctas[i % len(ctas)], "Planned"]); i += 1
    return rows

def sheet_spec(text, ground):
    spec = None
    if _llm_on():
        g = "; ".join(f"{f['name']}: track {', '.join(f['metrics'])}" for f in ground if f.get("metrics"))
        spec = _ai("You design practical business spreadsheets. Return JSON only: {\"title\": str, \"sheets\": [{\"name\": str (<=28 chars), \"columns\": [str], "
                   "\"rows\": [[cell]] (up to 12 example rows, clearly example data), \"totals\": [column names to total]}], \"notes\": [str]}. "
                   "No real people's names (use 'Example client 1'), no income claims, no brand names.",
                   f"REQUEST: {text[:1500]}\nMETHOD METRICS WORTH TRACKING: {g[:800]}")
    sheets = []
    for sh in ((spec or {}).get("sheets") or [])[:5]:
        cols = [_clip(c, 40) for c in (sh.get("columns") or []) if _clip(c, 40)][:20]
        if not cols: continue
        rows = [[_clip(v, 200) if not isinstance(v, (int, float)) else v for v in (r if isinstance(r, list) else [])][:len(cols)] for r in (sh.get("rows") or [])[:50]]
        sheets.append({"name": re.sub(r"[\[\]:*?/\\]", " ", _clip(sh.get("name") or "Sheet", 28)) or "Sheet", "columns": cols, "rows": rows,
                       "totals": [c for c in (sh.get("totals") or []) if c in cols][:6]})
    ai = bool(sheets)
    if not sheets:
        cal = re.search(r"\bcalendar|schedule|planner\b", text, re.I)
        cols = _cols_from_text(text) or (["Week", "Date", "Day", "Platform", "Theme", "Post idea", "Hook", "Call to action", "Status"] if cal else None) \
            or next((c for rx, c in PRESETS if rx.search(text)), None) or ["Date", "Item", "Status", "Owner", "Next step", "Notes"]
        if cal and cols[0] == "Week":
            rows = _calendar_rows(text, ground)
        else:
            rows = [["Example (delete me)"] + [""] * (len(cols) - 1)]
        sheets = [{"name": "Calendar" if cal else "Tracker", "columns": cols, "rows": rows, "totals": [c for c in cols if "£" in c]}]
        mets = [m for f in ground for m in f.get("metrics") or []][:8]
        if mets: sheets.append({"name": "Weekly numbers", "columns": ["Week starting"] + [m[:40].capitalize() for m in mets], "rows": [["Example (delete me)"] + [""] * len(mets)], "totals": []})
    return {"title": _clip((spec or {}).get("title") or _title_from(text, "xlsx"), 80), "sheets": sheets, "notes": [_clip(n, 300) for n in ((spec or {}).get("notes") or [])[:6]], "ai": ai}

ONBOARD_CHECK = ["Payment received and receipt sent", "Welcome message sent the same day", "Intake form sent and completed", "Kickoff call booked",
                 "Access to the programme / portal given", "Goals and starting numbers recorded", "First check-in date set", "Who to contact for help shared"]

def doc_spec(text, ground, kind):
    spec = None
    if _llm_on():
        g = json.dumps([{k: f[k] for k in ("name", "summary", "first_move", "sequence", "rules")} for f in ground])[:2500]
        shape = ("{\"title\": str, \"slides\": [{\"title\": str, \"bullets\": [str] (3-5, short)}] (5-12 slides)}" if kind == "pptx" else
                 "{\"title\": str, \"intro\": str, \"sections\": [{\"heading\": str, \"paragraphs\": [str], \"bullets\": [str], \"checklist\": [str]}]}")
        spec = _ai("You write practical business documents grounded in the method notes given. Use the method's steps in your own words; never copy a "
                   "note word for word, never name a person or brand, no income claims, no testimonials, no invented numbers. Return JSON only: " + shape,
                   f"REQUEST: {text[:1500]}\nMETHOD NOTES (use these steps): {g}")
    ai = bool(spec and (spec.get("slides") if kind == "pptx" else spec.get("sections")))
    title = _clip((spec or {}).get("title") or _title_from(text, kind), 90)
    if kind == "pptx":
        slides = [{"title": _clip(s.get("title"), 90), "bullets": [_clip(b, 160) for b in (s.get("bullets") or [])[:6] if _clip(b)]} for s in ((spec or {}).get("slides") or [])[:15] if isinstance(s, dict) and s.get("title")] if ai else []
        if not slides:
            slides = [{"title": title, "bullets": ["Outline built from a standard structure (AI writing is off on this server): edit it in your own words."]}]
            for f in ground[:2]:
                slides.append({"title": f["name"], "bullets": [f["summary"][:160]] if f["summary"] else []})
                slides.append({"title": "Do this first", "bullets": [f["first_move"][:160]]} if f["first_move"] else {"title": "Steps", "bullets": []})
                if f["sequence"]: slides.append({"title": "Then, in order", "bullets": [s[:160] for s in f["sequence"][:5]]})
            slides.append({"title": "Next step", "bullets": ["Pick one action from this deck and do it this week."]})
        return {"title": title, "slides": slides, "ai": ai}
    secs = []
    for s in ((spec or {}).get("sections") or [])[:15] if ai else []:
        if not isinstance(s, dict): continue
        secs.append({"heading": _clip(s.get("heading"), 120), "paragraphs": [_clip(p, 1500) for p in (s.get("paragraphs") or [])[:6]],
                     "bullets": [_clip(b, 300) for b in (s.get("bullets") or [])[:12]], "checklist": [_clip(b, 300) for b in (s.get("checklist") or [])[:12]]})
    intro = _clip((spec or {}).get("intro"), 1500) if ai else "Outline built from a standard structure (AI writing is off on this server). It is a starting structure, not a finished draft: fill it in your own words."
    if not secs:
        # live-fixes-2 (#5): "a one-page Word doc outlining a client onboarding checklist" is a checklist first; a one-page / checklist ask
        # gets one framework (the best match), and a second framework only when it is about the same thing as the title
        _chk = re.search(r"\bcheck\s?lists?\b|\bto-?do\b", text, re.I)
        if _chk:
            items = ONBOARD_CHECK if re.search(r"welcome|onboard", text, re.I) else ([x for x in (ground[0]["sequence"] if ground else [])][:10] or ["(add yours)"])
            secs.append({"heading": "Checklist", "paragraphs": [], "bullets": [], "checklist": items})
        _tw = set(re.findall(r"[a-z]{5,}", (title or "").lower()))
        _g = ground[:1] if (_chk or re.search(r"\b(?:one|single)[- ]page\b", text, re.I)) else [f for i, f in enumerate(ground[:2])
                                                                                                if i == 0 or _tw & set(re.findall(r"[a-z]{5,}", (f["name"] + " " + f["summary"]).lower()))]
        for f in _g:
            secs.append({"heading": f["name"], "paragraphs": [f["summary"]] if f["summary"] else [], "bullets": [], "checklist": []})
            if f["first_move"]: secs.append({"heading": "Do this first", "paragraphs": [f["first_move"]], "bullets": [], "checklist": []})
            if f["sequence"]: secs.append({"heading": "Then, in order", "paragraphs": [], "bullets": f["sequence"], "checklist": []})
            if f["rules"]: secs.append({"heading": "Rules that decide it", "paragraphs": [], "bullets": f["rules"], "checklist": []})
        if (not ground or len(secs) < 2) and not _chk:
            heads = next((h for rx, h in DOC_OUTLINES if rx.search(text)), ["Purpose", "Key points", "Steps", "Next step"])
            secs += [{"heading": h, "paragraphs": [], "bullets": [], "checklist": (ONBOARD_CHECK if re.search(r"welcome|onboard", text, re.I) else ["(add yours)"]) if h == "Checklist" else []} for h in heads]
        secs.append({"heading": "Your details", "paragraphs": ["Add your offer, who it is for, and the numbers you track."], "bullets": [], "checklist": ["Reviewed and written in my own words"]})
    return {"title": title, "intro": intro, "sections": secs, "ai": ai}

def _bad(t: str) -> bool:
    try:
        from . import guardrails
        return any(f.get("group") not in ("style", "pricing") for f in guardrails.scan(t))
    except Exception: return False

def _clean_text(t: str) -> str:
    """Drop only the sentences that make an income claim, fake proof or a named-person claim (the same rule the chat answers use)."""
    if not _bad(t): return t
    return " ".join(x for x in re.split(r"(?<=[.!?])\s+", t) if not _bad(x)).strip()

def _guard(spec):
    """The member wording checks every builder uses, on AI-written specs: claim sentences dropped, list items with one removed, people's
    names scrubbed in client workspaces. Method outlines (AI off) are the method's own reviewed text and pass through unchanged."""
    def walk(v):
        if isinstance(v, str): return _clean_text(v)
        if isinstance(v, list): return [w for w in (walk(x) for x in v) if w not in ("", None)]
        if isinstance(v, dict): return {k: (x if k == "ai" else [[_clean_text(c) if isinstance(c, str) else c for c in r] for r in x] if k == "rows" and isinstance(x, list)
                                            else [_clean_text(c) for c in x] if k == "columns" and isinstance(x, list) else walk(x)) for k, x in v.items()}
        return v
    if spec.get("ai"): spec = walk(spec)
    if tenancy.is_client():
        try:
            from . import app as _app
            s = json.dumps(spec, ensure_ascii=False); s2 = _app.client_scrub_text(s)
            if s2 != s: spec = json.loads(s2)
        except Exception: pass
    return spec

# ------------------------------------------------------------------ file writers
def xlsx_bytes(spec):
    import xlsxwriter
    buf = io.BytesIO(); wb = xlsxwriter.Workbook(buf, {"in_memory": True, "strings_to_formulas": False})   # security-audit S-02: AI/web text is never a live formula
    hdr = wb.add_format({"bold": True, "bg_color": "#EEF2F7", "border": 1}); num = wb.add_format({"num_format": "#,##0.00"})
    for sh in spec["sheets"]:
        ws = wb.add_worksheet(re.sub(r"[\[\]:*?/\\]", "", sh["name"])[:31] or "Sheet"); cols = sh["columns"]
        for j, c in enumerate(cols): ws.write(0, j, c, hdr); ws.set_column(j, j, max(12, min(40, len(c) + 4)))
        for i, r in enumerate(sh["rows"], 1):
            for j, v in enumerate(r): ws.write(i, j, v)
        last = max(len(sh["rows"]) + 1, 200)
        if sh["totals"]:
            ws.write(last + 1, 0, "Total", hdr)
            for c in sh["totals"]:
                j = cols.index(c); col = xlsxwriter.utility.xl_col_to_name(j)
                ws.write_formula(last + 1, j, f"=SUM({col}2:{col}{last})", num)
        ws.freeze_panes(1, 0); ws.autofilter(0, 0, last, len(cols) - 1)
        if "Status" in cols:
            j = cols.index("Status"); ws.data_validation(1, j, last, j, {"validate": "list", "source": ["New", "Contacted", "Booked", "Won", "Lost", "On hold"]})
    if spec.get("notes"):
        ws = wb.add_worksheet("Notes")
        for i, n in enumerate(spec["notes"]): ws.write(i, 0, n)
    wb.close(); return buf.getvalue()

def _cell_safe(v):
    """security-audit S-02: a CSV cell that a spreadsheet would run as a formula (=, +, -, @, tab, CR) gets a leading apostrophe."""
    return ("'" + v) if isinstance(v, str) and v[:1] in ("=", "+", "-", "@", "\t", "\r") else v

def csv_bytes(sheet):
    import csv
    s = io.StringIO(); w = csv.writer(s); w.writerow([_cell_safe(c) for c in sheet["columns"]]); [w.writerow([_cell_safe(c) for c in r]) for r in sheet["rows"]]
    return s.getvalue().encode("utf-8")

def blocks_for(spec, ground):
    B = [("h1", spec["title"])]
    if spec.get("intro"): B.append(("note" if not spec.get("ai") else "p", spec["intro"]))
    for s in spec["sections"]:
        B.append(("h2", s["heading"]))
        B += [("p", p) for p in s["paragraphs"] if p] + [("li", b) for b in s["bullets"] if b] + [("check", c) for c in s["checklist"] if c]
    return B   # no 'Built on these lessons' list in a member's file (rule 6); the cites are in the build meta

def pptx_bytes(spec):
    from pptx import Presentation
    from pptx.util import Pt
    from .clean_text import decode
    prs = Presentation()
    for i, s in enumerate(spec["slides"]):
        sl = prs.slides.add_slide(prs.slide_layouts[0 if i == 0 else 1])
        sl.shapes.title.text = decode(s["title"])[:120]
        if len(sl.placeholders) > 1:
            tf = sl.placeholders[1].text_frame; tf.clear()
            for j, b in enumerate(s["bullets"][:6]):
                p = tf.paragraphs[0] if j == 0 else tf.add_paragraph(); p.text = decode(b); p.font.size = Pt(20 if i else 18)
    buf = io.BytesIO(); prs.save(buf); return buf.getvalue()

def deck_blocks(spec):
    """t976u: a slide deck's outline as document blocks (one heading per slide, its bullets, its notes) so the deck has a PDF too."""
    B = [("h1", spec["title"])]
    for i, s in enumerate(spec.get("slides") or []):
        B.append(("h2", f"Slide {i + 1}: {s.get('title') or ''}".strip()))
        B += [("li", b) for b in (s.get("bullets") or [])[:6] if b]
        if s.get("notes"): B.append(("note", str(s["notes"])))
    return B

def deck_preview_html(spec):
    """t976u: a slide deck came back as a PPTX download only, with nothing to look at in the chat. This is a viewable 16:9 slide preview."""
    out = []
    for i, s in enumerate(spec.get("slides") or []):
        lis = "".join(f"<li>{html.escape(str(b))}</li>" for b in (s.get("bullets") or [])[:6] if b)
        out.append(f"<section class='{'s t' if i == 0 else 's'}'><span class=k>{i + 1}</span><h2>{html.escape(str(s.get('title') or ''))}</h2>"
                   + (f"<ul>{lis}</ul>" if lis else "") + "</section>")
    return ("<!doctype html><html><head><meta charset=utf-8><meta name=robots content=noindex><meta name=viewport content='width=device-width'>"
            f"<title>{html.escape(spec['title'])}</title><style>body{{font:16px/1.5 system-ui;background:#eef0f3;margin:0;padding:24px;color:#111}}"
            "h1{font-size:22px;max-width:960px;margin:0 auto 18px}.s{position:relative;max-width:960px;aspect-ratio:16/9;margin:0 auto 22px;background:#fff;"
            "border-radius:10px;box-shadow:0 2px 10px rgba(0,0,0,.12);padding:6% 7%;box-sizing:border-box;overflow:hidden}.s h2{font-size:clamp(18px,3vw,34px);margin:0 0 .6em}"
            ".s ul{font-size:clamp(13px,1.9vw,22px);padding-left:1.2em}.s li{margin:.35em 0}.t{background:#111;color:#fff;display:flex;flex-direction:column;justify-content:center}"
            ".t h2{font-size:clamp(22px,4vw,46px)}.k{position:absolute;right:16px;bottom:10px;font-size:12px;color:#888}.n{max-width:960px;margin:0 auto;color:#555;font-style:italic}</style></head>"
            f"<body><h1>{html.escape(spec['title'])}</h1>{''.join(out)}<p class=n>Private preview: only you can open this link.</p></body></html>").encode("utf-8")

def preview_html(spec, blocks):
    from . import cta_dest
    tag = {"h1": "h1", "h2": "h2", "p": "p", "note": "p", "li": "li", "check": "li"}
    def one(k, t):
        if k == "table":
            row = lambda r, c: "<tr>" + "".join(f"<{c}>{html.escape(str(x))}</{c}>" for x in r) + "</tr>"
            return "<div class=tw><table>" + row(t[0], "th") + "".join(row(r, "td") for r in t[1]) + "</table></div>"
        if k == "code": return f"<pre>{html.escape(t)}</pre>"
        if k in ("li", "check", "checked"):
            marker = html.escape(getattr(t, "number", "")) or {"checked": "&#9745;", "check": "&#9744;"}.get(k)
            margin = getattr(t, "indent", 0)
            if marker:
                return f'<p style="margin-left:{margin}ch">{marker} {html.escape(t)}</p>'
            if margin:
                return f'<li style="margin-left:{margin}ch">{html.escape(t)}</li>'
        return f"<{tag[k]}{' class=n' if k == 'note' else ''}>{'&#9744; ' if k == 'check' else ''}{html.escape(t)}</{tag[k]}>"
    body = "".join(one(k, t) for k, t in blocks)
    href = cta_dest.html_href()
    if not re.search(r"\b(?:lead magnet|landing page|funnel|booking|registration)\b", str(spec.get("kind",""))+" "+spec["title"], re.I):
        cta = ""
    elif href and href != "#cta-form":
        cta = f'<p><a class="btn" href="{html.escape(href, quote=True)}">Book a call</a></p>'
    else:
        cta = cta_dest.lead_form("Book a call", heading="Next step")
    return ("<!doctype html><html><head><meta charset=utf-8><meta name=robots content=noindex><meta name=viewport content='width=device-width'>"
            f"<title>{html.escape(spec['title'])}</title><style>body{{font:16px/1.55 system-ui;max-width:760px;margin:40px auto;padding:0 20px;color:#111}}"
            "h1{font-size:26px}h2{font-size:19px;margin-top:28px}.n{color:#555;font-style:italic}li{margin:4px 0}"
            ".tw{overflow-x:auto}table{border-collapse:collapse;width:100%;font-size:14px}th,td{border:1px solid #ddd;padding:6px 8px;text-align:left;vertical-align:top}th{background:#f3f3f3}pre{background:#f5f5f5;padding:12px;border-radius:8px;white-space:pre-wrap;font-size:13px}"
            ".btn{display:inline-block;margin-top:20px;padding:12px 18px;border-radius:10px;background:#111;color:#fff;text-decoration:none;font-weight:700;border:0}"
            ".cta-form{margin-top:28px;display:grid;gap:10px}.cta-form label{display:grid;gap:4px}.cta-form input{padding:10px;border:1px solid #ccc;border-radius:8px}</style></head>"
            f"<body>{body}{cta}<p class=n>Private preview: only you can open this link.</p></body></html>").encode("utf-8")

# ------------------------------------------------------------------ storage + download routes
def _tid(): return (tenancy.current() or {}).get("id") or "main"
def _root(): return Path(config.DATA_DIR) / "builds" / _tid()
def save(user, kind, title, files: dict, meta=None) -> dict:
    bid = secrets.token_hex(8); d = _root() / bid; d.mkdir(parents=True, exist_ok=True)
    names = []
    for n, b in files.items():
        n = re.sub(r"[^A-Za-z0-9._-]+", "-", n).strip("-.")[:80] or "file"
        (d / n).write_bytes(b); names.append(n)
    m = {"id": bid, "kind": kind, "title": title, "files": names, "username": (user or {}).get("username"), "tenant": _tid(), "created": time.time(), **(meta or {})}
    (d / "build.json").write_text(json.dumps(m)); return m

def _own(bid, u):
    if not BID_RX.match(bid or ""): raise HTTPException(404, "not found")
    p = _root() / bid / "build.json"
    if not p.is_file(): raise HTTPException(404, "not found")
    m = json.loads(p.read_text())
    if m.get("tenant") != _tid() or (u.get("role") not in ("owner", "coach") and m.get("username") != u.get("username")): raise HTTPException(404, "not found")
    return m

def url(bid, name, view=False): return f"/api/assistant/agent/builds/{bid}/{'view/' if view else ''}{name}"   # the neutral alias of /api/mbang

@router.get("/api/mbang/agent/builds/{bid}/view/{name}")
def build_view(bid: str, name: str, u=Depends(R("mbang"))):
    m = _own(bid, u)
    if name not in m["files"] or not name.endswith(".html"): raise HTTPException(404, "not found")
    return HTMLResponse((_root() / bid / name).read_bytes(), headers={"Content-Security-Policy": "sandbox; default-src 'none'; style-src 'unsafe-inline'; img-src data:",
                                                                    "X-Robots-Tag": "noindex", "Cache-Control": "no-store", "X-Content-Type-Options": "nosniff"})

@router.get("/api/mbang/agent/builds/{bid}/{name}")
def build_file(bid: str, name: str, u=Depends(R("mbang"))):
    m = _own(bid, u)
    if not NAME_RX.match(name or "") or name not in m["files"]: raise HTTPException(404, "not found")
    ext = name.rsplit(".", 1)[-1].lower()
    return Response((_root() / bid / name).read_bytes(), media_type=MIME.get(ext, "application/octet-stream"),
                    headers={"Content-Disposition": f'attachment; filename="{name}"', "Cache-Control": "no-store", "X-Content-Type-Options": "nosniff"})

# ------------------------------------------------------------------ the chat tool
def _slug(s): return re.sub(r"[^a-z0-9]+", "-", (s or "build").lower()).strip("-")[:40] or "build"

def _cite_line(ground):
    """Master prompt 3 Dec rule 6: members never see lesson names or citations, in the reply or in the file. The lessons a build drew on
    stay in the build's saved meta ("cites") for the owner. Kept as a function so every return path stays the same shape."""
    return ""

CODE_SYS = ("You write short, safe Python 3 (standard library only: no network, no subprocess, no files outside ./out) that answers the request. "
            "Print a clear plain-text result. If a table helps, also write it to out/result.csv. Return JSON only: {\"code\": str, \"explain\": str (one sentence)}.")

def webapp_reply(text):
    """The chat answer for a web app ask: where to build it, and the tables a first draft would have (never fails the turn)."""
    try:
        from . import webapp_spec as WS
        d = WS.draft_from_text(text or "")
        names = ", ".join(e.get("label") or e.get("name") for e in d.get("entities") or [] if isinstance(e, dict))[:200]
    except Exception:
        names = ""
    return WEBAPP_BETA + (f"\n\nFirst draft has: {names}." if names else "")

def build(user, text, kind, turn=None, sid=None) -> dict:
    """-> {status, title, files: [{fmt,url,name}], text}. Pure enough to test without a chat turn."""
    step = (lambda d: turn.step(sid, detail=d)) if turn is not None and sid is not None else (lambda d: None)
    if kind == "webapp": return {"status": "beta", "title": "Web app (Beta)", "files": [], "text": webapp_reply(text), "link": WEBAPP_STUDIO}
    if kind == "code" and not code_run_on(): return {"status": "coming_soon", "title": "Calculation", "files": [], "text": COMING_SOON_CODE}
    ground = grounding(text)
    step("planned: " + {"xlsx": "spreadsheet", "docx": "document", "pptx": "slide deck", "code": "calculation"}[kind])
    if kind == "code": return _build_code(user, text, ground, step)
    if kind == "xlsx":
        spec = _guard(sheet_spec(text, ground)); step(f"{_pl.n(len(spec['sheets']), 'sheet')}")
        fn = _slug(spec["title"])
        files = {f"{fn}.xlsx": xlsx_bytes(spec), f"{fn}.csv": csv_bytes(spec["sheets"][0])}
        m = save(user, kind, spec["title"], files, {"ai": spec["ai"], "cites": [c for f in ground for c in f["cites"]]})
        cards = [{"fmt": "XLSX", "url": url(m["id"], f"{fn}.xlsx"), "name": f"{fn}.xlsx"}, {"fmt": "CSV", "url": url(m["id"], f"{fn}.csv"), "name": f"{fn}.csv"}]
        cols = ", ".join(spec["sheets"][0]["columns"][:8])
        lead = "Here's your spreadsheet" if spec["ai"] else "Here's your spreadsheet, set up from your request (AI writing is off on this server, so the columns come from what you asked and the method's numbers)"
        txt = f"{lead}: **{spec['title']}**. Columns: {cols}. It has a header row, filters, a status dropdown and totals where they make sense."
        return {"status": "done", "title": spec["title"], "files": cards, "text": txt + _cite_line(ground), "build": m["id"]}
    if kind == "docx":   # t978u: an invoice / receipt is its own document (today's date, the amount, fill-ins), never a method write-up
        from . import invoice_doc
        if invoice_doc.wants(text): return invoice_doc.build(user, text)
    spec = _guard(doc_spec(text, ground, kind))
    spec["title"] = re.sub(r"[*_`#]+", "", str(spec.get("title") or "")).strip()
    if not re.search(r"[A-Za-z0-9]", spec["title"]): spec["title"] = _title_from(text, kind)   # 14 Dec (live): a deck was titled "****"
    fn = _slug(spec["title"])
    if kind == "pptx":
        files = {f"{fn}.pptx": pptx_bytes(spec)}
        try:   # t976u: the deck also gets a viewable slide preview and a PDF, like every other document (was PPTX only)
            from . import pdfout   # 14 Dec: one page per slide, the same slides as the PPTX and the preview (was a 2-page outline)
            from . import cta_dest
            files[f"{fn}.pdf"] = pdfout.slides_pdf(spec["slides"], spec["title"], cta_url=cta_dest.pdf_uri())
        except Exception: traceback.print_exc()
        files[f"{fn}.html"] = deck_preview_html(spec)
        try:   # upgrade round B: drawn by the design engine in the member's own look when the deck passes its check; else the plain files above stay
            from . import deck_design as _dd
            if _dd.enabled():
                _uname = user.get("username") if isinstance(user, dict) else str(user or "")
                _deck = _dd.build(spec["slides"], spec["title"], _uname or None, avoid=[x["sig"]["style"] for x in _dd.recent(_uname)[-5:] if isinstance(x.get("sig"), dict)])
                if not _deck["issues"]:
                    files = {f"{fn}.pptx": _dd.to_pptx(_deck), f"{fn}.pdf": _dd.to_pdf(_deck), f"{fn}.html": _dd.to_html(_deck).encode("utf-8")}
                    _dd._remember(_uname, f"doc-{fn}-{int(time.time())}", _dd.signature(_deck))
        except Exception: traceback.print_exc()
        m = save(user, kind, spec["title"], files, {"ai": spec["ai"], "cites": [c for f in ground for c in f["cites"]]})
        lead = "Here's your slide deck" if spec["ai"] else "Here's a slide deck outline built from a standard structure (AI writing is off on this server, so edit it in your own words)"
        dfiles = [{"fmt": "PPTX", "url": url(m["id"], f"{fn}.pptx"), "name": f"{fn}.pptx"}]
        if f"{fn}.pdf" in files: dfiles.append({"fmt": "PDF", "url": url(m["id"], f"{fn}.pdf"), "name": f"{fn}.pdf"})
        dfiles.append({"fmt": "Preview", "url": url(m["id"], f"{fn}.html", view=True), "name": "preview"})
        return {"status": "done", "title": spec["title"], "files": dfiles,
                "text": f"{lead}: **{spec['title']}**, {len(spec['slides'])} slides." + _cite_line(ground), "build": m["id"]}
    from . import build_kit
    B = blocks_for(spec, ground)
    files = {f"{fn}.docx": build_kit.docx_bytes(B, spec["title"]), f"{fn}.pdf": build_kit.pdf_bytes(B, spec["title"]), f"{fn}.html": preview_html(spec, B)}
    m = save(user, kind, spec["title"], files, {"ai": spec["ai"], "cites": [c for f in ground for c in f["cites"]]})
    lead = "Here's your document" if spec["ai"] else "Here's a document outline built from a standard structure (AI writing is off on this server, so it's a structure to fill in, not a finished draft)"
    return {"status": "done", "title": spec["title"], "files": [{"fmt": "DOCX", "url": url(m["id"], f"{fn}.docx"), "name": f"{fn}.docx"}, {"fmt": "PDF", "url": url(m["id"], f"{fn}.pdf"), "name": f"{fn}.pdf"},
            {"fmt": "Preview", "url": url(m["id"], f"{fn}.html", view=True), "name": "preview"}],
            "text": f"{lead}: **{spec['title']}**, {len(spec['sections'])} sections." + _cite_line(ground), "build": m["id"]}

def _build_code(user, text, ground, step):
    from . import build_runner
    m = CODE_RX.search(text or ""); code = m.group(1) if m else None; explain = "Your code, run as written."
    if not code:
        if not _llm_on():
            return {"status": "needs", "title": "Calculation", "files": [], "text": "Writing new code needs AI writing, which is switched off on this server. "
                    "Paste your Python in a ```python block and I'll run it in a safe sandbox (no network, time and memory limits). If you manage this workspace, switch AI writing on under Settings."}
        spec = _ai(CODE_SYS, (text or "")[:2000], max_tokens=1800) or {}
        code = str(spec.get("code") or ""); explain = _clip(spec.get("explain") or "I wrote and ran this code.", 300)
        if not code.strip(): return {"status": "error", "title": "Calculation", "files": [], "text": "I couldn't write that calculation just now. Nothing was run; ask again."}
    step("running in a safe sandbox (no network, time and memory limits)")
    r = build_runner.run(code)
    if not r["ok"] and not m and _llm_on():   # one fix-up round for code the model wrote, never for the member's own code
        fix = _ai(CODE_SYS, f"REQUEST: {text[:1500]}\nYOUR CODE:\n{code[:6000]}\nIT FAILED WITH: {r.get('error')}\n{r.get('stderr', '')[-1500:]}\nFix it.", max_tokens=1800) or {}
        if fix.get("code"): code = str(fix["code"]); r = build_runner.run(code)
    title = _title_from(text, "code"); fn = _slug(title)
    files = {"main.py": code.encode("utf-8"), "output.txt": (r.get("stdout") or "").encode("utf-8")}
    for f in r["files"]: files[f["name"]] = f["data"]
    saved = save(user, "code", title, files, {"ok": r["ok"], "mode": r.get("mode")})
    cards = [{"fmt": n.rsplit(".", 1)[-1].upper(), "url": url(saved["id"], n), "name": n} for n in saved["files"]]
    out = (r.get("stdout") or "").strip()
    if r["ok"]:
        txt = f"{explain} It ran in a safe sandbox in {r.get('seconds')}s (no network, time and memory limits)." + (f"\n\n```\n{out[:1500]}\n```" if out else "")
    else:
        txt = f"The code ran in a safe sandbox but stopped: {r.get('error') or 'an error'}. Nothing outside the sandbox was touched." + (f"\n\n```\n{out[:800]}\n```" if out else "")
    return {"status": "done" if r["ok"] else "partial", "title": title, "files": cards, "text": txt, "build": saved["id"], "fn": fn}

KINDS = ("xlsx", "docx", "pptx", "code", "webapp")
def t_system_build(turn, sid, c, user):
    kind = c.get("kind") or kind_of(str(c.get("request") or "")) or "docx"
    if kind not in KINDS:   # 14 Dec real-user round: the planner sent kind "website" / "auto"; the build crashed on the unknown kind instead of making the file
        kind = kind_of(str(c.get("request") or "")) or "docx"
        if kind not in KINDS: kind = "docx"
    text = str(c.get("request") or getattr(turn, "raw_text", "") or "")
    turn.step(sid, label="Building your files", tool="system_build", status="running", detail="planning")
    try:   # the credits history names what the turn's one chat charge paid for (AI writing tokens; the sandbox run itself is not billed)
        from . import usage
        usage.relabel("File build: " + {"xlsx": "spreadsheet", "docx": "document", "pptx": "slide deck", "code": "calculation", "webapp": "web app"}.get(kind, "files"))
    except Exception: pass
    try: res = build(user, text, kind, turn, sid)
    except Exception:
        import traceback; traceback.print_exc()
        turn.step(sid, status="error", detail="didn't finish")   # 14 Dec real-user round: the step showed the member "KeyError"
        turn.say("That build didn't finish. Nothing was sent or published; ask again and I'll retry.")
        return {"tool": "system_build", "final": True, "status": "error"}
    if res["files"]:
        turn.emit({"t": "card", "kind": "files", "title": res["title"], "files": [{"fmt": f["fmt"], "url": f["url"]} for f in res["files"]]})
    turn.step(sid, status="done" if res["status"] in ("done", "coming_soon", "needs", "beta") else "error", detail=f"{len(res['files'])} files" if res["files"] else res["status"])
    turn.say(res["text"] + ("\n\nThese files are private to your workspace. Nothing was published, sent or spent." if res["files"] else ""))
    return {"tool": "system_build", "final": True, "status": res["status"], "files": [f["url"] for f in res["files"]]}

def register():
    from . import agent
    agent.TOOLS["system_build"] = t_system_build
    agent.LABELS["system_build"] = "Building your files"
