"""Brand kit in chat (upgrade round, phase A). The kit itself is brand_kit.py.

What reaches this tool (and nothing else does):
  - "build my brand kit from @handle" / "set up my brand kit, site is example.com" / "pull my brand colours from example.com";
  - "brand kit for my client <saved client name> from <site>": that client's own kit;
  - an image attached with "this is my logo" / "add this to my brand kit" / "use this photo for my brand";
  - the reply to the two quick questions the tool asked when no public page could be read (colours, feel, or an account to match);
  - "show my brand kit".
A question about brand kits ("what is a brand kit", "do I need brand colours") is not caught here: it goes to the coach as before.
Public pages only: no login, nothing posted, nothing sent. Off entirely when the brand.kit flag is off."""
from __future__ import annotations
import json, re

from . import brand_kit as BK

KIT = re.compile(r"\bbrand[\s-]?kit\b|\bbrand(?:ing)?\s+(?:colou?rs?|fonts?|style|look|identity|guide(?:lines)?|assets?)\b", re.I)
VERB = re.compile(r"\b(?:build|make|create|set\s*up|start|pull|grab|get|take|match|copy|use|save|update|refresh|fill|do|add)\b", re.I)
QUESTION = re.compile(r"^\s*(?:what|why|how|when|should|do\s+i|does|is|are|can\s+you\s+explain|explain|tell\s+me\s+about|any\s+tips)\b", re.I)
SETS = re.compile(r"\b(?:set|change|make|update|switch|use)\b", re.I)
SHOW = re.compile(r"\b(?:show|see|view|open|what'?s\s+in)\b[^.?!]{0,30}\bbrand[\s-]?kit\b", re.I)
MINE = re.compile(r"\b(?:my|our|the)\s+(logo|head\s?shot|photo|picture|product\s+(?:shot|image|photo|picture)|screenshot|testimonial)\b", re.I)
GIVE = re.compile(r"\b(?:use|add|save|keep|here(?:'s|\s+is)|this\s+is|these\s+are|attached)\b", re.I)
ROLE_OF = (("logo", r"logo"), ("headshot", r"head\s?shot"), ("product", r"product"), ("screenshot", r"screenshot"), ("testimonial", r"testimonial"))


def _uname(user): return (user or {}).get("username") if isinstance(user, dict) else str(user or "")


def fast(text, tid, user):
    """The plan for a brand-kit ask, or None. Called from agent.plan before the research routes."""
    if not BK.enabled(): return None
    t = (text or "").strip(); uname = _uname(user)
    if not t or not uname or len(t) > 1200: return None
    head = t.split("\n\n[Attached ", 1)[0].strip()
    if "[Attached image:" in t and len(head) <= 300 and (KIT.search(head) or (MINE.search(head) and GIVE.search(head))):
        return {"action": "tools", "say": "", "calls": [{"tool": "brand_kit", "mode": "attach", "target": head}]}, "fast"
    if "[Attached " in t: return None
    from . import deep_research as DR
    if len(t) <= 240 and not KIT.search(t) and not QUESTION.search(t):
        try:
            if BK.pending(uname) and (BK.colours_in(t) or BK.vibe_in(t) or DR.has_target(t)):
                return {"action": "tools", "say": "", "calls": [{"tool": "brand_kit", "mode": "answer", "target": t}]}, "fast"
        except Exception: pass
    if not KIT.search(t): return None
    if len(t) <= 240 and SETS.search(t) and not QUESTION.search(t) and not DR.has_target(t) and (BK.colours_in(t) or BK.vibe_in(t)):   # "set my brand colours to navy and gold"
        return {"action": "tools", "say": "", "calls": [{"tool": "brand_kit", "mode": "answer", "target": t}]}, "fast"
    if SHOW.search(t) and not DR.has_target(t):
        return {"action": "tools", "say": "", "calls": [{"tool": "brand_kit", "mode": "show", "target": t}]}, "fast"
    if DR.has_target(t) or (VERB.search(t) and not QUESTION.search(t) and not t.rstrip().endswith("?")):
        return {"action": "tools", "say": "", "calls": [{"tool": "brand_kit", "mode": "build", "target": t}]}, "fast"
    return None


def _subject(user, text):
    """('me', None) or ('client-<slug>', client name) when the message names one of the member's saved clients."""
    try:
        from . import client_memory as CM
        c = CM.match_in_text(user, text)
        if c: return BK.subject_key(c["name"]), c["name"]
    except Exception: pass
    return BK.active_subject(user)


def _card(turn, uname, subject, cname):
    v = BK.public_view(uname, subject)
    turn.emit({"t": "card", "kind": "brand_kit", "client": cname, "kit": v["kit"],
               "assets": [{k: a.get(k) for k in ("id", "name", "role", "role_name", "url", "source")} for a in v["assets"] if a["ext"] != "pdf"][:8]})


def _attached_images(turn):
    from . import db
    r = db.q("SELECT meta FROM messages WHERE thread_id=? AND role='user' ORDER BY id DESC LIMIT 1", (turn.tid,), one=True)
    try: atts = (json.loads((r or {})["meta"] or "{}").get("attachments") or [])
    except Exception: atts = []
    return [a for a in atts if a.get("id")]


def t_brand_kit(turn, sid, c, user):
    A = _agent(); uname = _uname(user) or _uname(getattr(turn, "user", None))
    text = str(c.get("target") or ""); mode = c.get("mode") or "build"
    subject, cname = _subject(user, text)
    whose = f"{cname}'s brand kit" if cname else "your brand kit"
    if mode == "attach":
        from . import uploads
        role = next((r for r, rx in ROLE_OF if re.search(rx, text, re.I)), "photo")
        kept, problems = [], []
        for a in _attached_images(turn):
            m = uploads.load(a.get("owner") or uname, a["id"])
            if not m or m.get("kind") != "image" or (a.get("owner") or uname) != uname: continue
            p = uploads.file_path(uname, a["id"])
            if not p: continue
            try: kept.append(BK.add_asset(uname, m.get("name") or "image", p.read_bytes(), role, subject))
            except BK.BrandError as e: problems.append(str(e))
        if not kept:
            turn.say(problems[0] if problems else "I couldn't find an image on that message. Attach a PNG or JPG and tell me what it is (logo, headshot, photo or product image).")
            return {"tool": "brand_kit", "saved": 0, "final": True}
        _card(turn, uname, subject, cname)
        n = len(kept)
        turn.say(f"Saved {'that' if n == 1 else f'those {n}'} to {whose} as {'a ' if n == 1 else ''}{BK.ROLE_NAMES[role].lower()}{'' if n == 1 else 's'}. "
                 f"{'It' if n == 1 else 'They'} will be used in what I design for you from now on. You can change or remove {'it' if n == 1 else 'them'} on the Brand kit page."
                 + (f" One file was skipped: {problems[0]}" if problems else ""))
        return {"tool": "brand_kit", "saved": n, "final": True}
    if mode == "show":
        if not BK.exists(uname, subject):
            turn.question(BK.ASK_NEW, []); BK.ask_pending(uname, subject)
            return {"tool": "brand_kit", "needs": "target", "final": True}
        _card(turn, uname, subject, cname)
        turn.say(f"Here's {whose}: {BK.summary(BK.get(uname, subject))}. Change anything on the Brand kit page.")
        return {"tool": "brand_kit", "shown": True, "final": True}
    if mode == "answer":
        a = BK.answer(uname, text, subject)
        if a and a.get("saved"):
            _card(turn, uname, subject, cname)
            turn.say(f"Saved to {whose}: {BK.summary(a['saved'])}. Everything I design for you will use it. Add a logo or photos on the Brand kit page whenever you like.")
            return {"tool": "brand_kit", "saved": True, "final": True}
        if not (a and a.get("target")):
            turn.question(BK.ASK, []); return {"tool": "brand_kit", "needs": "answer", "final": True}
    from . import deep_research as DR
    if not DR.has_target(text):
        turn.question(BK.ASK_NEW if not BK.exists(uname, subject) else
                      f"{whose[0].upper() + whose[1:]} has {BK.summary(BK.get(uname, subject))}. Give me a handle or website to refresh it from, or tell me what to change.", [])
        BK.ask_pending(uname, subject)
        return {"tool": "brand_kit", "needs": "target", "final": True}
    tgt = DR.parse_target(text); lab = DR.label(tgt)
    turn.step(sid, label=f"Brand kit: {lab}", status="running", detail="public pages only")
    live = None
    try:
        from . import grok_web
        if grok_web.enabled(): live = lambda q: grok_web.ask(q, max_tokens=700, images=False)
    except Exception: live = None
    from . import browser_service as bs
    try:
        r = bs.run_in_thread(BK.from_public, uname, text, subject, None, None, None, lambda label, detail="": turn.step(sid, label=label, status="running"), live)
    except Exception as e:
        import logging
        logging.getLogger(__name__).warning("brand kit read stopped: %s", type(e).__name__)
        r = {"nothing": True, "limits": [], "sources": []}; BK.ask_pending(uname, subject)
    from . import turn_evidence
    turn_evidence.record("browse", "ok" if r.get("sources") and not r.get("nothing") else "empty", r.get("sources"))
    if r.get("nothing"):
        turn.step(sid, label="No public page I could read", status="done")
        why = (" " + A.safe(r["limits"][0])[:200]) if r.get("limits") else ""
        turn.question(BK.ASK + why, [])
        return {"tool": "brand_kit", "needs": "answer", "final": True}
    turn.step(sid, label="Brand kit saved", status="done", detail=", ".join(r["found"])[:160])
    _card(turn, uname, subject, cname)
    srcs = "; ".join(f"{A.safe(s.get('title') or s['url'])[:90]} ({s['url']})" for s in r["sources"][:5] if s.get("url"))
    miss = [m for m in r["missing"] if m in ("colours", "logo", "photo", "niche")]
    turn.say(f"{whose[0].upper() + whose[1:]} is saved from the public pages for {lab}: {A.safe(BK.summary(r['kit']))}."
             + (f"\n\nNot found on those pages: {', '.join(miss)}. Add {'it' if len(miss) == 1 else 'them'} on the Brand kit page, or upload your own." if miss else "")
             + "\n\nEverything I design for you will use this look. Your own uploads always come first; add photos, a logo or product images on the Brand kit page."
             + (f"\n\nPublic pages I read: {srcs}." if srcs else ""))
    return {"tool": "brand_kit", "found": r["found"], "final": True}


def _agent():
    from . import agent
    return agent


def register():
    A = _agent()
    A.TOOLS["brand_kit"] = t_brand_kit
    A.LABELS["brand_kit"] = "Brand kit"
    try: A.NET_TOOLS.add("brand_kit")
    except Exception: pass


try: register()
except Exception: pass
