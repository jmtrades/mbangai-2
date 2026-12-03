"""deep-research chat wiring (t877u-t880u): the web is built in, like Grok's.

- Any chat: when an answer depends on something current, named or outside the training (news, prices, a person, a brand, a site, a
  handle, "who/what is", reviews, competitors, market numbers), the turn goes to the research tool on its own (needs_web); no mode, no
  button. The research tool asks the model's own live web first (grok_web: it decides how many searches to run and which pages to open)
  and falls back to the search engine + headless reader with a follow-up hop (research.run). Sources show inline as [n] with the list.
- "research @handle / brand.com before my call", "deep dive on <brand>": the deep_research job (deep_research.run): cost shown first,
  one "yes" to start, charged once as the deep_research action, progress streamed as steps, cited brief through the course lens.
Read-only and public-only throughout; nothing is posted, sent or logged into."""
from __future__ import annotations
import re

from . import deep_research as DR

DEEP_VERB = re.compile(r"\b(?:research|deep[\s-]?dive|dig\s+into|look\s+into|investigate|background\s+(?:check\s+)?on|find\s+(?:out\s+)?everything\s+(?:about|on)|"
                       r"full\s+(?:breakdown|audit|report)\s+(?:of|on)|analy[sz]e|audit|break\s*down|scope\s+out|check\s+out|prep\s+(?:me\s+)?for\s+(?:my\s+)?(?:call|meeting))\b", re.I)
DEEP_CUE = re.compile(r"\b(?:client|prospect|brand|company|business|competitor|before\s+(?:my|the|our)\s+(?:call|meeting)|sales\s+call|discovery\s+call|deep|intensive|full)\b", re.I)
NOT_DEEP = re.compile(r"\b(?:my\s+(?:own\s+)?(?:offer|funnel|ads?|webinar|vsl|script|copy)|this\s+(?:call|transcript|recording))\b", re.I)


def wants_deep(text):
    t = EMAIL_RX.sub(" ", (text or "")).strip()
    if not t or len(t) > 1500 or "[Attached " in t: return False
    if not DEEP_VERB.search(t) or NOT_DEEP.search(t): return False
    if DR.has_target(t): return True
    return bool(DEEP_CUE.search(t)) and bool(re.search(r"\b[A-Z][\w&'.-]{2,}", t[1:]))


# ---------------------------------------------------------------- automatic web in any chat
RECENT = re.compile(r"\b(?:latest|newest|recent(?:ly)?|current(?:ly)?|right\s+now|today|tonight|yesterday|this\s+(?:week|month|year)|last\s+(?:week|month|night)|"
                    r"news|headlines|breaking|update[sd]?\s+on|price\s+of|how\s+much\s+(?:is|does|are)|stock|share\s+price|exchange\s+rate|weather|forecast|score|"
                    r"who\s+won|release\s+date|launched|announced|20(?:2[5-9]|3\d))\b", re.I)
LOOKUP = re.compile(r"^\s*(?:please\s+|can\s+you\s+|could\s+you\s+)?(?:search|google|look\s+up|find\s+(?:me\s+)?(?:info|information|details|articles|sources|stats|statistics|data)|"
                    r"browse|check\s+(?:the\s+)?(?:web|internet|online))\b|\b(?:search\s+(?:the\s+)?(?:web|internet|online)|on\s+the\s+(?:web|internet)|online\s+for|with\s+sources)\b", re.I)
WORLD_Q = re.compile(r"^\s*(?:who|what|when|where|which|how\s+(?:many|much|big|old))\s+(?:is|are|was|were|did|does|do|has|have)\b", re.I)
MARKET = re.compile(r"\b(?:market\s+size|statistics|stats\s+on|industry\s+(?:trends|data|report)|trends?\s+in|reviews?\s+(?:of|for)|competitors?\s+(?:of|for|to)|"
                    r"alternatives\s+to|compare\s+\w+\s+(?:vs|versus|and|with)|\bvs\.?\b|versus)\b", re.I)
OWN = re.compile(r"\b(?:my|our)\s+(?:offer|funnel|ads?|webinar|vsl|script|copy|emails?|leads?|clients?|business|course|programme|students?|launch|content|pipeline|numbers)\b|"
                 r"\b(?:write|draft|build|make|create|rewrite|edit)\b", re.I)
URLISH = re.compile(r"https?://")


EMAIL_RX = re.compile(r"\b[\w.+-]+@[\w-]+(?:\.[\w-]+)+\b")
ACT_RX = re.compile(r"^\s*(?:please\s+)?(?:send|email|e-mail|text|dm|message|reply|post|publish|launch|schedule|book|draft|write|create|make|build|set\s+up|add|update|delete|remove|cancel|follow\s+up|remind)\b", re.I)


def needs_web(text):
    """True when the answer depends on facts outside the training: the model's built-in web runs on its own."""
    t = EMAIL_RX.sub(" ", (text or "")).strip()
    if not t or len(t) > 1200 or "[Attached " in t or URLISH.search(t): return False
    if LOOKUP.search(t): return True
    if ACT_RX.match(t): return False   # "send an email to sam@example.com…", "publish my funnel…": a task, not a lookup
    if OWN.search(t) and not re.search(r"\b(?:competitors?|market|industry|news|trends?)\b", t, re.I): return False
    personal = re.search(r"\b(?:my|our|me|i|i'm|i've|we|we're|us)\b", t, re.I) and not re.search(r"\b(?:news|headlines|price\s+of|weather|who\s+won)\b", t, re.I)
    if MARKET.search(t): return True
    if personal: return bool(DR.HANDLE_RX.search(t) or DR.DOMAIN_RX.search(t))
    asks = t.rstrip().endswith("?") or re.match(r"^\s*(?:who|what|what's|whats|when|where|which|why|how|is|are|was|were|do|does|did|can|could|has|have|tell\s+me|any)\b", t, re.I)
    if RECENT.search(t) and (asks or re.search(r"\b(?:news|headlines|price\s+of|weather|forecast|exchange\s+rate|who\s+won)\b", t, re.I)): return True
    if DR.HANDLE_RX.search(t) or DR.DOMAIN_RX.search(t): return True
    if WORLD_Q.match(t) and re.search(r"\b[A-Z][a-zA-Z&'.-]{1,}", t.split(None, 2)[-1] if len(t.split()) > 2 else ""): return True
    return False


def fast(text, tid, user):
    t = (text or "").strip()
    if wants_deep(t):
        return {"action": "tools", "say": "", "calls": [{"tool": "deep_research", "target": t}]}, "fast"
    if needs_web(t):
        return {"action": "tools", "say": "", "calls": [{"tool": "research", "query": t}]}, "fast"
    return None


# ---------------------------------------------------------------- the deep research tool
def _agent():
    from . import agent
    return agent


def t_deep_research(turn, sid, c, user):
    A = _agent()
    text = str(c.get("target") or turn.user_text or "")
    tgt = DR.parse_target(text)
    lab = DR.label(tgt)
    if not (tgt["domain"] or tgt["handles"] or tgt["socials"] or tgt["name"]):
        turn.question("Who should I research? Give me their website, an @handle or a profile link (or the brand name).", [])
        return {"tool": "deep_research", "needs": "target", "final": True}
    est = DR.estimate()
    if not c.get("confirmed"):
        cost = f"{est['credits']:,} credits" if est.get("credits") else "a few credits"
        say = (f"I'll research {lab} across the open web: their site, offer and pricing, funnel and lead magnets, tech stack, Instagram, TikTok, "
               f"YouTube, X, LinkedIn and Facebook, Meta's ad library, podcasts, press, reviews, Reddit, company records and competitors. Then I'll turn "
               f"it into a cited brief with a diagnosis, gaps, angles and call questions from the training. It takes {est['secs']} and costs {cost}. "
               "Public information only: no logins, nothing sent. Start?")
        turn.emit({"t": "offer_build", "calls": [{"tool": "deep_research", "target": text, "confirmed": True}], "say": f"Researching {lab} now.", "ask": say})
        turn.question(say, ["Yes, start the research", "No thanks"])
        return {"tool": "deep_research", "needs": "confirm", "credits": est.get("credits"), "final": True}
    from . import usage, grok_web, browser_service as bs
    live = None
    if grok_web.enabled():
        live = lambda q: grok_web.ask(q, max_tokens=1800)
    def step(label, detail=""):
        turn.step(sid, label=label, status="running", detail=A.safe(str(detail))[:180])
    turn.step(sid, label=f"Deep research: {lab}", status="running", detail="public sources only")
    try:
        with usage.billed(DR.ACTION, detail=f"Deep research: {lab}"[:120]):
            r = bs.run_in_thread(DR.run, text, step, None, None, None, live)
    except usage.OutOfCredits:
        turn.step(sid, label="Not enough credits", status="blocked")
        turn.say(f"That research costs {est.get('credits')} credits and you don't have enough left. Top up and ask again; nothing was charged.")
        return {"tool": "deep_research", "blocked": "credits", "final": True}
    except Exception as e:
        turn.step(sid, label="Research stopped", status="blocked", detail=A.safe(str(e))[:160])
        turn.say("The research hit a problem and stopped, so nothing was charged. Try again in a minute, or give me a link to start from.")
        return {"tool": "deep_research", "error": True, "final": True}
    srcs = r["sources"]
    from . import whitelabel as WL, agent_web as AW
    turn.emit({"t": "card", "kind": "web", "query": f"Research: {lab}", "items": [{"title": f"[{s['n']}] " + WL.cited(A.safe(s["title"])[:150]), "url": s["url"], "snippet": WL.cited(A.safe(s.get("snippet") or "")[:200])} for s in srcs[:40]]})
    k = r["counts"]
    turn.step(sid, label=f"Brief ready: {k['sources']} sources, {len(r['profiles'])} social profiles, {len(r['lessons'])} lessons", status="done",
              detail=f"{r['secs']}s · " + ("live web + page reads" if k.get("live") else "search engine + page reads"))
    refs = AW.source_lines(srcs, A.safe)
    les = "\n".join(f"[{e['ref']}] {A.safe(e.get('title') or '')[:100]}" for e in r["lessons"][:8])
    extra = f"\n\nMeta Ad Library (open to see their live ads): {AW.md_link('Meta Ad Library', r['facts'].get('ad_library_link'))}" if r["facts"].get("ad_library_link") else ""
    turn.say(f"{WL.cited(A.safe(r['brief']))}{extra}\n\nSources:\n{refs}" + (f"\n\nTraining used:\n{les}" if les else ""))
    return {"tool": "deep_research", "target": lab, "sources": len(srcs), "mode": r["mode"], "final": True}


TOOL_DOC = ("- deep_research: a full cited research brief on a client/prospect/brand/competitor (site, offer, pricing, funnel, tech, all socials, ads, "
            "podcasts, press, reviews, Reddit, registry, competitors) through the course lens; cost shown first. args: target\n")


def register():
    A = _agent()
    A.TOOLS["deep_research"] = t_deep_research
    A.LABELS["deep_research"] = "Deep research"
    try: A.NET_TOOLS.add("deep_research")
    except Exception: pass


try: register()
except Exception: pass
