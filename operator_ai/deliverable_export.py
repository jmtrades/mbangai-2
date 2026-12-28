"""t976u (live, 6 Dec): "download my VSL script as a word doc" got "I can't generate downloadable Word docs", and "export my 5 email
sequence as a PDF" wrote a NEW sequence with no file. An ask to download / export something already written is now that file:
the member's latest matching saved piece as DOCX + PDF + a private preview, on a files card. Nothing is rewritten, sent or charged.
No model call."""
import html
import re

ASK = re.compile(r"^\s*(?:(?:can|could|will)\s+you\s+|please\s+|i\s+(?:want|need)\s+)?(?:download|export|save|convert|turn|put|get|give\s+me|send\s+me|i\s+want)\b"
                 r"[^.?!\n]{0,80}?\b(?:as|in|into|to)\s+(?:an?\s+)?(?P<fmt>word(?:\s+doc(?:ument)?)?|docx|\.docx|pdf|\.pdf|doc|google\s+doc|document|file)\b", re.I)
NEW = re.compile(r"\b(?:new|fresh|another|different)\b", re.I)
NOT = re.compile(r"\b(?:spreadsheet|excel|xlsx|csv|slides?|deck|pptx|powerpoint|leads?|contacts?|pipeline|invoice|usage|board pack|chat|conversation|transcript)\b", re.I)
KINDS = (   # (words in the ask, skill ids, words in the saved title)
    (r"vsl|video sales", ("copywriter", "vsl", "funnel"), r"vsl|video sales"),
    (r"emails?|sequence|nurture|newsletter", ("email_sequence", "email", "followup"), r"email|sequence"),
    (r"dms?|setter|openers?", ("copywriter", "growth_setter", "outreach"), r"\bdm|setter|opener"),
    (r"sales\s+call|closer|call\s+script|closing", ("growth_setter", "sales", "call_script"), r"closer|call|sales"),
    (r"proposal", ("offer", "onboarding", "proposal"), r"proposal"),
    (r"offer", ("offer", "offer_doc"), r"offer"),
    (r"ads?|creatives?|hooks?", ("ads", "hooks", "creative_brief"), r"\bad|hook|creative"),
    (r"report", ("report",), r"report"),
    (r"onboarding", ("onboarding",), r"onboarding"),
    (r"icp|ideal\s+client|research|avatar", ("icp", "research"), r"icp|ideal|research|profile"),
    (r"webinar", ("webinar",), r"webinar"),
    (r"script", ("copywriter", "growth_setter", "vsl"), r"script"),
    (r"copy|page", ("copy", "copywriter", "funnel"), r"copy|page"),
)


def wants(text):
    t = (text or "").strip()
    if not t or len(t) > 300 or "[Attached " in t: return None
    m = ASK.search(t)
    if not m or NEW.search(t) or NOT.search(t): return None
    return m


def pick(text, user):
    """The member's latest saved piece the ask points at (by kind words), else their latest piece when the ask says it/this/that."""
    from . import mbang, agent
    owner = agent._ownf(user) or user.get("username")
    items = mbang.deliverables(owner, None, limit=40)
    if not items: return None
    t = text or ""
    request = re.search(r"(?i)\b(?:export|download|save|convert|get|give me|send me)\s+(?:(?:my|the|our|last|latest|recent)\s+)*(.+?)\s+(?:as|in|into|to)\s+", t)
    def tokens(value):
        return re.findall(r"\w+", value.casefold())
    wanted = tokens(request[1]) if request else []
    if wanted:
        exact = [d for d in items if tokens(d.get("title", "")) == wanted]
        if len(exact) == 1: return exact[0]
        if len(exact) > 1 and not re.search(r"\b(?:latest|last)\b", t, re.I): return None
    for words, skills, title in KINDS:
        if re.search(rf"\b(?:{words})\b", t, re.I):
            hit = [d for d in items if re.search(title, str(d.get("title") or ""), re.I)] or [d for d in items if d.get("skill") in skills]
            if wanted:
                extra = [w for w in wanted if not re.fullmatch(words, w, re.I)
                         and w not in ("script", "sequence", "my", "the", "for", "it", "this", "that", "doc", "document", "latest", "last")]
                if any(not w.isdigit() for w in extra):
                    matches = [d for d in hit if set(extra) <= set(tokens(d.get("title", "")))]
                    return matches[0] if len(matches) == 1 else None
            return hit[0] if hit else None
    if re.search(r"\b(?:it|this|that|the\s+(?:last|latest)\s+one|the\s+above)\b", t, re.I): return items[0]
    return None


def _plain(line):
    """One line of markdown as plain words: bold, italics, inline code and link syntax gone."""
    clean = re.sub(r"!?\[([^\]\n]+)\]\((https?://[^)\s]+)\)", lambda m: m.group(1) if m.group(1) == m.group(2) else f"{m.group(1)} ({m.group(2)})", line)
    clean = re.sub(r"\*\*(.+?)\*\*|__(.+?)__", lambda m: m.group(1) or m.group(2), clean)
    clean = re.sub(r"(?<!\w)[_*](\S[^_*]*?)[_*](?!\w)", r"\1", clean)
    return re.sub(r"`([^`\n]+)`", r"\1", clean)


def _cells(line):
    return [_plain(c.replace("\x00", "|").strip()) for c in line.strip().strip("|").replace("\\|", "\x00").split("|")]


class ListText(str):
    """Retain numbering and leading spaces without changing plain-text consumers."""
    def __new__(cls, value, indent=0, number=""):
        item = super().__new__(cls, value)
        item.indent = indent
        item.number = number
        return item


def md_blocks(md, title):
    """Markdown -> [(kind, content)]: h1, h2, p, li, check, note hold text; a table holds (head, rows) and a code block its lines (v6 P2-1)."""
    B, lines, i = [], (md or "").splitlines(), 0
    while i < len(lines):
        raw = lines[i]; line = raw.strip(); i += 1
        fence = re.match(r"(`{3,}|~{3,})", line)
        if fence:
            code = []
            while i < len(lines) and not lines[i].strip().startswith(fence.group(1)): code.append(lines[i].rstrip()); i += 1
            i += 1
            if any(c.strip() for c in code): B.append(("code", "\n".join(code).strip("\n")))
            continue
        if line.startswith("|") and i < len(lines) and re.fullmatch(r"\|?[\s:|-]*-[\s:|-]*\|?", lines[i].strip()):
            head, rows = _cells(line), []; i += 1
            while i < len(lines) and lines[i].strip().startswith("|"): rows.append(_cells(lines[i])); i += 1
            B.append(("table", (head, [(r + [""] * len(head))[:len(head)] for r in rows])))
            continue
        if not line or re.fullmatch(r"[-*_]{3,}", line): continue
        clean = _plain(line)
        if clean.startswith("# "): B.append(("h1", clean[2:].strip()))
        elif re.match(r"#{2,6}\s", clean): B.append(("h2", clean.lstrip("#").strip()))
        elif m := re.match(r"(?P<marker>[-*•]|\d+[.)])\s+(?:\[(?P<tick>[ xX])\]\s+)?(?P<value>.+)", clean):
            kind = "li" if m["tick"] is None else "check" if m["tick"] == " " else "checked"
            indent = len(raw.expandtabs(4)) - len(raw.expandtabs(4).lstrip())
            number = m["marker"] if m["marker"][0].isdigit() else ""
            B.append((kind, ListText(m["value"], indent, number)))
        elif clean.startswith(">"): B.append(("note", clean.lstrip("> ").strip()))
        else: B.append(("p", clean))
    if not B or B[0][0] != "h1": B.insert(0, ("h1", title))
    return B


def _pdf_pictures(text):
    """Represent pictographs only in the PDF copy. Preserve the original in Word."""
    import unicodedata
    return re.sub("[\U0001F300-\U0001FAFF]", lambda m: "[" + unicodedata.name(m[0], "symbol").lower() + "]"
                  if unicodedata.category(m[0]) == "So" else m[0], text)


def export(user, d):
    """-> {title, files:[{fmt,url,name}], build}. DOCX + PDF + private HTML preview of the saved piece, exactly as saved
    (v6 P0-4: without lesson, book or source names, and without filter tokens)."""
    from . import mbang, build_kit, export_clean, system_builder as SB
    full = mbang.deliverable(d["id"])
    own = str(full.get("request") or "")
    title = export_clean.title(full.get("title") or d.get("title") or "Document", user, own)[:120]
    markdown = export_clean.versioned(full, export_clean.clean(full.get("markdown") or "", user, own))
    B = md_blocks(markdown, title)
    fn = SB._slug(title)
    files = {f"{fn}.docx": build_kit.docx_bytes(B, title), f"{fn}.html": SB.preview_html({"title": title}, B)}
    from . import pdfout
    pdf_title = _pdf_pictures(title)
    pdf_blocks = md_blocks(_pdf_pictures(markdown), pdf_title)
    pdf_ok = all(pdfout.plain(ch) for ch in set(pdf_title + str(pdf_blocks)) if ord(ch) > 127)
    if pdf_ok:
        files[f"{fn}.pdf"] = build_kit.pdf_bytes(pdf_blocks, pdf_title, cta=False)
    m = SB.save(user, "docx", title, files, {"ai": False, "from_deliverable": d["id"]})
    return {"title": title, "build": m["id"], "files": [{"fmt": "DOCX", "url": SB.url(m["id"], f"{fn}.docx"), "name": f"{fn}.docx"},
                                                       *([{"fmt": "PDF", "url": SB.url(m["id"], f"{fn}.pdf"), "name": f"{fn}.pdf"}] if pdf_ok else []),
                                                       {"fmt": "Preview", "url": SB.url(m["id"], f"{fn}.html", view=True), "name": "preview"}]}


def t_export(turn, sid, c, user):
    d = None
    try: d = pick(turn.user_text, user)
    except Exception: d = None
    if not d:
        if re.search(r"(?i)\bproposal\b", turn.user_text):
            turn.step(sid, label="Which proposal?", status="done")
            turn.say("Which proposal do you mean? Please give the exact saved title.")
            return {"tool": "deliverable_export", "final": True, "found": False}
        turn.step(sid, label="Nothing saved to export yet", status="done")
        turn.say("I couldn't find that piece saved in your workspace yet, so there's nothing to export. Ask me to write it and the "
                 "Word and PDF downloads come with it. Nothing was charged.")
        return {"tool": "deliverable_export", "final": True, "found": False}
    res = export(user, d)
    if not any(f["fmt"] == "PDF" for f in res["files"]):
        turn.step(sid, label="Word document and preview ready", status="done")
        turn.emit({"t": "card", "kind": "files", "title": res["title"], "files": res["files"]})
        turn.say("The PDF font cannot display all the characters. Use the Word document or preview to keep the full text.")
        return {"tool": "deliverable_export", "final": True, "found": True, "deliverable": d["id"], "build": res["build"]}
    turn.step(sid, label=f"Exported {res['title']}", status="done", detail="Word, PDF and a preview")
    turn.emit({"t": "card", "kind": "files", "title": res["title"], "files": [{"fmt": f["fmt"], "url": f["url"]} for f in res["files"]]})
    turn.say(f"Here's **{html.unescape(res['title'])}** as a Word doc and a PDF, exactly as it's saved (card above, with a preview). "
             f"Want changes first? Tell me what to change and I'll update it. These files are private to your workspace; nothing was sent or charged.")
    return {"tool": "deliverable_export", "final": True, "found": True, "deliverable": d["id"], "build": res["build"]}


def router(t, tid, user):
    if not wants(t): return None
    try:
        if not pick(t, user):
            if not re.search(r"(?i)\bproposal\b", t): return None
            return {"action": "tools", "calls": [{"tool": "deliverable_export"}]}, "fast"   # nothing saved that matches: the builders write it (with its files)
    except Exception: return None
    return {"action": "tools", "say": "", "calls": [{"tool": "deliverable_export"}]}, "fast"


def chat(X):
    X.add_area_chat({"deliverable_export": t_export}, "Export", router,
                    "- deliverable_export: the member's saved piece (VSL script, emails, proposal...) as Word + PDF files. \"download my VSL as a word doc\". args: none")
    if router in X.EXTRA_FAST:   # first: "export my email sequence as a PDF" is an export, not the email writer's new sequence
        X.EXTRA_FAST.remove(router); X.EXTRA_FAST.insert(0, router)
