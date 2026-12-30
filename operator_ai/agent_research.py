"""Upgrade round, phase E: the chat side of research runs (research_agent.py).

Only asks that need several steps come here: a comparison ("compare A and B on pricing", "A vs B") or an ask that says to research
across sites. Every other web question keeps the path it had (agent_deep_research / agent_web). If a run cannot even be started,
the old research tool answers instead."""
import re

from . import research_agent as RA

WAIT_S = 110.0     # how long the chat turn follows the run before handing over to the card (the run itself carries on)
_VERB = r"(?:research|look\s+into|investigate|find\s+out|dig\s+into|check)"
ASK = re.compile(rf"^\s*(?:please\s+|can\s+you\s+|could\s+you\s+)?(?:{_VERB}\s+(?:and\s+)?)?compare\s+\S.{{3,}}"
                 rf"|^\s*(?:please\s+|can\s+you\s+|could\s+you\s+)?{_VERB}\b.{{3,}}\b(?:vs\.?|versus)\b.{{2,}}"
                 rf"|^\s*(?:please\s+|can\s+you\s+|could\s+you\s+)?{_VERB}\b.{{3,}}\b(?:across|on|from|using)\s+(?:several|multiple|a\s+few|different|\d+)\s+(?:sites?|sources?|websites?|pages?)\b"
                 rf"|^\s*(?:please\s+|can\s+you\s+|could\s+you\s+)?(?:do\s+|run\s+)?(?:a\s+)?(?:multi[- ]?step|step[- ]by[- ]step)\s+research\b.{{3,}}", re.I)
# Things that are the member's own (the app answers those from their data) or are not research at all.
NOT = re.compile(r"\bmy\s+(?:(?:two|three|four|\d+|own|last|new|old|current)\s+)?(?:ads?|campaigns?|numbers|results|leads|clients?|funnels?|offers?|prices?|pricing|plans?|decks?|pages?|emails?|posts?|scripts?|headlines?|hooks?|versions?|options?|designs?|drafts?)\b"
                 r"|\b(?:these|those|the)\s+(?:two|three|\d+)\s+(?:versions?|options?|headlines?|hooks?|drafts?|designs?|subject\s+lines?)\b|\[Attached |https?://|\bwww\.", re.I)


def _agent():
    from . import agent as A
    return A

def _uname(user): return (user or {}).get("username") if isinstance(user, dict) else str(user or "")

def fast(text, tid, user):
    """The plan for a multi-step research ask, or None. Called from agent.plan."""
    from . import intent_gate
    if intent_gate.inline(text): return None
    if not RA.enabled(): return None
    t = (text or "").strip()
    if not t or len(t) > 400 or not _uname(user) or not ASK.search(t) or NOT.search(t): return None
    try:
        if len(RA.plan(t)["steps"]) < 4: return None
    except RA.ResearchError: return None
    return {"action": "tools", "say": "", "calls": [{"tool": "research_run", "prompt": t}]}, "fast"


def _about(username):
    """One line on the member's business from their own profile (never invented): keeps searches and next steps on their market."""
    try:
        from . import member_context
        p = member_context.profile(username, settings_fallback=True) or {}
        return re.sub(r"\s+", " ", " ".join(str(p.get(k) or "") for k in ("niche", "offer")))[:200].strip()
    except Exception: return ""

def summary(run):
    """The finished run as a chat reply: the answer, its sources, what could not be read, the next step."""
    out = []
    if run.get("answer"):
        from . import member_face, untrusted
        answer = untrusted.strip_directives(run["answer"])
        out.append(member_face.presentation(re.sub(r"\s*\[\d+(?:,\s*\d+)*\]", "", answer), reply=True))
        n = len(run["sources"]); sites = len({s["host"] for s in run["sources"]})
        out.append(f"Done. I worked through {len([s for s in run['steps'] if s['id'] not in ('check', 'answer')])} steps and read {n} page{'s' if n != 1 else ''} on {sites} different site{'s' if sites != 1 else ''}. "
                   "The answer is in the card above, each sentence with the number of the source it came from, and every source is listed there with its link.")
        chk = next((s for s in run["steps"] if s["id"] == "check"), {})
        if chk.get("note"): out.append("Checked: " + chk["note"])
    else:
        out.append(run.get("error") or "I could not finish this research.")
    bad = run.get("couldnt") or []
    if bad: out.append(f"I could not read {len(bad)} page{'s' if len(bad) != 1 else ''} ({', '.join(sorted({RA._host(b['url']) for b in bad})[:4])}), so I used other sites where I could.")
    blocked = [s["label"] for s in run["steps"] if s["status"] == "blocked" and s["id"] not in ("check", "answer")]
    if blocked and run.get("answer"): out.append("Not covered, because nothing readable came back: " + "; ".join(blocked) + ".")
    if run.get("next"): out.append("**Next step:** " + run["next"][0]["label"].lower().capitalize() + f". Say \"{run['next'][0]['ask']}\" and I'll do it.")
    out.append("I only read public pages. Nothing was submitted, posted, bought or signed into.")
    return "\n\n".join(out)


def t_research_run(turn, sid, c, user):
    A = _agent(); un = _uname(user); ask = str(c.get("prompt") or "")
    try:
        run = RA.start(un, ask, tid=getattr(turn, "tid", None), about=_about(un))
    except RA.ResearchError as e:
        turn.say(str(e)); return {"tool": "research_run", "final": True}
    except Exception:   # the new path could not start: the research that worked before answers instead
        import traceback; traceback.print_exc()
        return A.TOOLS["research"](turn, sid, dict(c, tool="research", q=ask, prompt=ask), user)
    turn.emit({"t": "card", "kind": "research_run", "id": run["id"], "title": run["question"][:120]})
    seen = {}
    def tick(r):
        for s in r["steps"]:
            key = (s["status"], s.get("note") or "")
            if seen.get(s["id"]) == key or s["status"] == "pending": continue
            seen[s["id"]] = key
            try: turn.step(sid + "-" + s["id"], label=s["label"], status="running" if s["status"] == "running" else "done", detail=(s.get("note") or "")[:160])
            except Exception: pass
    run = RA.wait(un, run["id"], WAIT_S, tick) or run
    if run["status"] == "running":
        turn.say("This one is taking a while, so I'm carrying on in the background. The card above shows each step as it finishes, and the answer with its sources will be there when you come back. "
                 "I only read public pages; nothing is submitted, posted, bought or signed into.")
        return {"tool": "research_run", "id": run["id"], "final": True}
    from . import turn_evidence
    if run.get("sources"):
        turn_evidence.record("research", "ok", run["sources"])
    elif A._member_facing(user):
        turn.step(sid, label="No usable sources", status="blocked")
        turn.say("I couldn't verify that search. Share a public link or paste the information you want checked.")
        return {"tool": "research_run", "blocked": True, "final": True}
    text = summary(run)
    try:   # the figures and names in a sourced answer come from the pages read, not from us: the claim checks treat them as sourced (as the older research replies do)
        from . import agent_web
        agent_web.say_sourced(turn, text, (run.get("answer") or "") + "\n" + text)
    except Exception: turn.say(text)
    return {"tool": "research_run", "id": run["id"], "sources": len(run["sources"]), "final": True}


def register():
    A = _agent()
    A.TOOLS["research_run"] = t_research_run
    A.LABELS["research_run"] = "Researching step by step"
    try: A.NET_TOOLS.add("research_run")
    except Exception: pass
