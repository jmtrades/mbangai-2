"""Deck design in chat (upgrade round, phase B). The engine is deck_design.py.

What reaches this tool, and only when the member already has a designed deck:
  - "customise this" / "customise the deck" with nothing else to change: the same slides in a clearly different design;
  - "give me a different design / look / style / layout", "make the slides look different", "try another design";
  - "use the Poster design" (a design named by its name);
  - "show me design options" / "what styles can I pick": the three previews, to pick from;
  - "go back to version 1" / "undo the design change".
An instruction about the WORDS ("customise this: make the offer more direct", "rewrite slide 3") is not caught here; it goes to
the existing Customise with AI path. No AI and no credits are used: the words are redrawn, never rewritten."""
from __future__ import annotations
import re

from . import deck_design as DD

THING = r"(?:deck|slides?|slide\s+deck|presentation|power\s?point|pptx|webinar\s+(?:deck|slides))"
LOOK = r"(?:design|look|style|styling|layout|theme|template|visuals?)"
BARE = re.compile(rf"^\s*(?:please\s+)?(?:customi[sz]e|restyle|redesign)\s+(?:this|it|that|the\s+{THING}|my\s+{THING}|this\s+{THING})(?:\s+please)?\s*[.!]?\s*$", re.I)
CHANGE = re.compile(rf"\b(?:different|another|new|other|change|switch|swap|try|fresh|redo|refresh|customi[sz]e|restyle|redesign)\b[^.?!\n]{{0,40}}\b{LOOK}\b"
                    rf"|\b{LOOK}\b[^.?!\n]{{0,25}}\b(?:different|another|change|switch)\b|\bmake\s+(?:it|this|the\s+{THING}|my\s+{THING})\s+look\s+(?:different|better|nicer|fresh)\b|\bre(?:style|design)\b[^.?!\n]{{0,20}}\b{THING}\b", re.I)
OPTIONS = re.compile(rf"\b(?:show|see|give|what|which|pick|choose)\b[^.?!\n]{{0,40}}\b(?:{LOOK}s?\s+(?:options?|choices?)|options?\s+for\s+the\s+{LOOK}|{LOOK}s\b)", re.I)
BACK = re.compile(rf"\b(?:go\s+back\s+to|restore|revert\s+to|bring\s+back|use)\s+(?:version|v)\s*(\d{{1,2}})\b|\bundo\b[^.?!\n]{{0,20}}\b(?:{LOOK}|restyle|redesign)\b|\b(?:previous|last|old|earlier)\s+{LOOK}\b", re.I)
WORDS = re.compile(r"\b(?:rewrite|reword|shorten|longer|shorter|add\s+a\s+slide|remove\s+slide|delete\s+slide|headline|bullet|wording|copy|tone|offer|price|slide\s+\d+)\b", re.I)
OTHER = re.compile(r"\b(?:website|site|landing\s+page|funnel|page|ad|ads|creative|logo|email|brand\s+kit)\b", re.I)


NO_DECK = ("You don't have a slide deck here yet, so there's nothing to restyle. Want me to make one? I can build your webinar deck "
           "(browser slides, PowerPoint and PDF): tap below or tell me what the deck is for. Once it's built, say \"customise the deck\" "
           "and pick from three designs.")
NO_DECK_OPTIONS = ("Build my webinar deck",)   # a chip is sent as the member's own words: only asks the builders take by rule belong here


def _uname(user): return (user or {}).get("username") if isinstance(user, dict) else str(user or "")

def _latest(user):
    """(deliverable id, title, files folder) of the member's newest designed deck, or None."""
    from . import mbang, full_build
    owner = None if (user or {}).get("role") in ("owner", "coach") else _uname(user)
    try: rows = mbang.deliverables(owner, limit=12)
    except Exception: return None
    for r in rows:
        try:
            d = mbang.deliverable(r["id"], owner); m = d.get("meta") or {}; dk = m.get("deck") if isinstance(m.get("deck"), dict) else {}
            if not dk.get("design"): continue
            p = full_build.file_path(m.get("key") or dk.get("dir"), "design.json")
            return d["id"], d["title"], p.parent
        except Exception: continue
    return None

def _named(text):
    t = text.lower()
    return next((k for k, (name, _) in DD.STYLES.items() if re.search(rf"\b{re.escape(name.lower())}\b", t) or re.search(rf"\b{k}\s+(?:design|style|look)\b", t)), None)


def fast(text, tid, user):
    """The plan for a deck-design ask, or None. Called from agent.plan."""
    if not DD.enabled(): return None
    t = (text or "").strip()
    if not t or len(t) > 240 or "[Attached " in t or not _uname(user): return None
    call = lambda mode, **kw: ({"action": "tools", "say": "", "calls": [{"tool": "deck_design", "mode": mode, "target": t, **kw}]}, "fast")
    bare = bool(BARE.match(t))
    if not bare:
        if WORDS.search(t): return None
        if OTHER.search(t) and not re.search(THING, t, re.I): return None       # "a different design for my landing page" is not a deck
        m = BACK.search(t)
        if not (m or OPTIONS.search(t) or CHANGE.search(t) or (_named(t) and re.search(rf"\b(?:use|try|switch|change|make|want|go\s+with|pick)\b", t, re.I))): return None
    if not _latest(user):
        # Evening 15 Dec, item 6: "Customise the deck" with no deck went to the general planner and got an unrelated question.
        # When the message names a deck, say there is none yet and offer to make one. "customise this" (no deck named) may be
        # about a page or an ad, so the old paths still answer it.
        if not re.search(rf"\b{THING}\b", t, re.I): return None
        return {"action": "clarify", "question": NO_DECK, "options": list(NO_DECK_OPTIONS), "exact": True}, "fast"   # exact: a true answer, said again if asked again
    if not bare:
        m = BACK.search(t)
        if m: return call("back", version=int(m.group(1)) if m.group(1) else 0)
        if OPTIONS.search(t) and not _named(t): return call("options")
    return call("restyle", style=_named(t))


def t_deck_design(turn, sid, c, user):
    A = _agent(); got = _latest(user)
    if not got:
        turn.say("I can't find a slide deck of yours to restyle yet. Ask me to build one (for example: build my webinar deck) and then say \"customise the design\".")
        return {"tool": "deck_design", "final": True}
    did, title, folder = got; mode = c.get("mode") or "restyle"
    card = lambda: turn.emit({"t": "card", "kind": "deck_design", "id": did, "title": title})
    def again():
        try:
            x = A._dl(did, A._ownf(user)); turn.deliverables.append(x); turn.emit({"t": "deliverable", **x})
        except Exception: pass
    if mode == "options":
        card(); turn.say(f"Here are three other designs for **{A.safe(title)}**. Pick one on the card and your PowerPoint, PDF and browser slides are redrawn in it. Same words, no credits used.")
        return {"tool": "deck_design", "options": True, "final": True}
    if mode == "back":
        st = DD._state(folder) or {}; vs = st.get("versions") or []
        n = int(c.get("version") or 0) or next((v["n"] for v in reversed(vs) if v["n"] != st.get("current")), 0)
        try: r = DD.restore(folder, n)
        except Exception:
            card(); turn.say("I couldn't find that version. The versions I have kept are on the card: pick the one you want.")
            return {"tool": "deck_design", "final": True}
        again(); turn.say(f"Done. **{A.safe(title)}** is back to version {r['version']} ({r['name']}). The downloads on the card are that version now.")
        return {"tool": "deck_design", "restored": r["version"], "final": True}
    turn.step(sid, label="Redrawing your slides", status="running", detail="same words, new design")
    try: r = DD.restyle(folder, c.get("style") if c.get("style") in DD.STYLES else None)
    except Exception:
        turn.step(sid, label="That design didn't fit", status="done")
        card(); turn.say("That design doesn't fit this deck's longest slides. Pick one of the designs on the card instead.")
        return {"tool": "deck_design", "final": True}
    turn.step(sid, label=f"New design: {r['name']}", status="done")
    again(); card()
    turn.say(f"Done. **{A.safe(title)}** is now in the **{r['name']}** design: {DD.STYLES[r['style']][1].lower()}. The words are unchanged, and the PowerPoint, PDF and browser slides on the card all match. "
             f"The earlier design is kept as a version, so say \"go back to version {r['version'] - 1}\" to undo. Want a different one? Pick from the options on the card."
             + ("" if (c.get("target") or "").strip().lower().rstrip(".! ") not in ("customise this", "customize this", "customise it", "customize it") else
                " If you meant the wording rather than the look, tell me what to change, for example \"make the offer slide more direct\"."))
    return {"tool": "deck_design", "style": r["style"], "version": r["version"], "difference": r["difference"], "final": True}


def _agent():
    from . import agent
    return agent


def register():
    A = _agent()
    A.TOOLS["deck_design"] = t_deck_design
    A.LABELS["deck_design"] = "Slide design"


try: register()
except Exception: pass
