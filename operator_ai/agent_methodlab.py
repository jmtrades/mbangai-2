"""methodgap-v1: chat tools for the method lab (done-for-you, in-house).

ad_check      - ad policy/compliance check: score, issues with quotes, a compliant rewrite (re-checked), checklist.
hooks         - 50 spoken video-ad hooks, 10 angles x 5, quality-controlled and compliance-screened.
headlines     - headlines generated and scored, or the member's own headline graded.
market_stage  - awareness + sophistication stage and the message to lead with; mass desire; majority pain.
persona       - two-step buyer persona (psyche analysis -> persona).
convo_audit   - DM / setter / WhatsApp conversation audit with fixes and the next message.
sop           - SOP from a walkthrough transcript or notes; or update an existing SOP.
copy_check / ad_script / angles / creative_plan / media_check - the ad playbook (ad_playbook.py).
prompts       - the versioned prompt library and the 90-day 'what to ask' guide; export any prompt or playbook as a skill file.
insights      - (owner) what members ask, where there was no lesson to cite, content ideas.
Every output is saved as a deliverable. Nothing is sent, posted or changed on any ad account."""
import json, re, traceback
from . import agent, db

VERSION = "agent_methodlab@1"
TOOL_DOC = ("- ad_check: check an ad or caption against ad-platform policy (income claims, guarantees, personal attributes, before/after, trademarks, hype) "
            "and give a 0-100 score, the issues and a compliant rewrite. args: text\n"
            "- hooks: write 50 video-ad hooks across 10 angles for their offer, quality-checked. args: topic, audience, outcome, problem, mechanism, common_advice\n"
            "- headlines: write and score headlines for a page or ad, or grade the headline they give. args: topic, audience, outcome, headline, ad_promise\n"
            "- market_stage: work out the market's awareness and sophistication stage and what message to lead with. args: offer, audience, pain\n"
            "- persona: build a buyer persona in two steps (psyche analysis, then persona). args: offer, audience, pains, desires, objections\n"
            "- convo_audit: audit a pasted DM, setter or WhatsApp conversation: qualification, early pitch, objections, follow-ups, next message. args: text, rep\n"
            "- sop: turn a walkthrough transcript or notes into an SOP, or update an existing SOP. args: title, text\n"
            "- prompts: show the prompt library, the 90-day what-to-ask guide, or export a prompt or playbook as a skill file. args: export\n"
            "- insights: (owner) what members ask most, unanswered knowledge gaps and content ideas. args: days\n"
            "- copy_check: review pasted ad, page or email copy against the direct-response checklist (offer, ask, tracking, urgency, first line, specificity, scan test, policy). args: text, kind, temperature\n"
            "- ad_script: write a timed video-ad script (cold_60, cold_120, expert, contrarian, scenario, story) with filming and format rules. args: topic, audience, outcome, problem, mechanism, proof, cta, kind\n"
            "- angles: message angles to diversify ads (buying fears, identity, risk scenario, applied psychology), each with an opener. args: topic, audience, problem, proof, authority\n"
            "- creative_plan: creative and placement plan across cold, warm and retargeting with a CSV tracker. args: topic, audience, problem, platforms\n"
            "- media_check: read-only media rules review from pasted numbers (budget split, channel risk, ad-set structure, tracking events, fatigue). Recommends only. args: text")

R = {
    "ad_check": re.compile(r"\b(?:complian\w*|ad polic\w*|polic(?:y|ies) (?:checks?|issues?|problems?|violations?)|(?:get|got|be) (?:rejected|disapproved|banned|flagged)|disapprov\w*|ad review(?:ed)?|break (?:any )?(?:ad )?rules|allowed (?:on|by) (?:meta|facebook|instagram|tiktok|google))\b", re.I),
    "hooks": re.compile(r"\b(?:write|give|generate|make|create|need|want|come up with|brainstorm|draft)\b[^.?!\n]{0,40}\b(?:\d+\s+)?(?:video\s+|ad\s+|scroll[- ]stopping\s+)?hooks?\b|\bhooks? (?:for|about) (?:my|our|an?|the)\b|\b(?:50|fifty|20|ten|10) hooks\b", re.I),
    "headlines": re.compile(r"\b(?:(?:write|give|generate|make|create|need|draft|score|rate|grade|review|improve|test)\b[^.?!\n]{0,40}\bheadlines?\b|\b(?:is|how good is) (?:this|my) headline\b)", re.I),
    "market_stage": re.compile(r"\b(?:awareness (?:stage|level)|market sophistication|sophistication (?:stage|level)|stage of awareness|how aware (?:is|are) my (?:market|audience|buyers)|mass desire|majority (?:hook|pain))\b", re.I),
    "persona": re.compile(r"\b(?:buyer|customer|client|audience|ideal)[- ](?:persona|avatar|psyche)\b|\bideal (?:customer|client|buyer) (?:avatar|persona)\b|\bpsyche analysis\b|\bbuild (?:me )?(?:a|my) persona\b", re.I),
    "convo_audit": re.compile(r"\b(?:audit|review|grade|score|check|analy[sz]e|critique|look at)\b[^.?!\n]{0,40}\b(?:dms?|direct messages?|setter(?:'s)? (?:chats?|convos?|conversations?|messages?)|whatsapp|sms (?:thread|chat)|sales (?:chat|conversation)|conversations? with (?:a|the|my) (?:lead|prospect))\b", re.I),
    "sop": re.compile(r"\b(?:sop|standard operating procedure)s?\b[^.?!\n]{0,50}\b(?:from|out of|based on)\b|\b(?:turn|make|convert)\b[^.?!\n]{0,40}\binto (?:an? )?(?:sop|standard operating procedure|process doc)\b|\bupdate (?:my|our|the|this) sop\b", re.I),
    "prompts": re.compile(r"\b(?:prompt library|your prompts|best prompts|prompt (?:templates?|pack)|what (?:should|do) i ask (?:you|the ai)|90[- ]day (?:prompt|ai|question) guide|export\b[^?!\n]{0,50}\bas an? (?:agent |claude |ai )?skill|as an? (?:agent|claude|ai) skill)\b", re.I),
    "copy_check": re.compile(r"\b(?:review|check|grade|score|critique|audit|improve|tighten|look at)\b[^.?!\n]{0,30}\b(?:my|this|our|the)\s+(?:(?:ad|facebook ad|sales page|landing page|page|email|video|vsl|webinar|opt-?in page)\s+)?copy\b|\bdirect[- ]response (?:copy )?checklist\b|\bscan test\b", re.I),
    "ad_script": re.compile(r"\b(?:cold[- ]traffic (?:video |ad )*script|(?:video |ad )*script\b[^.?!\n]{0,25}\bfor cold[- ]traffic|(?:2|two)[- ]minute (?:video |ad )*script|expert (?:gap )?ad script|contrarian (?:video |ad )?script|(?:risk )?scenario (?:ad )?script|(?:ad|video) script (?:template|framework|structure)s?)\b", re.I),
    "angles": re.compile(r"\b(?:message|messaging|ad|marketing|creative|emotional) angles?\b|\bangles? (?:to|should i|i should|we should|for my)\b|\bbuying fears\b", re.I),
    "creative_plan": re.compile(r"\bcreative (?:and|&) placement\b|\b(?:creative|ad) (?:testing |production )?(?:plan|tracker|matrix|calendar)\b|\bplacement plan\b", re.I),
    "media_check": re.compile(r"\bmedia(?:[- ]buying)? rules?\b|\bad[- ]set structure\b|\bbrand (?:vs\.?|versus) direct[- ]response\b|\b(?:priority|aggregated) events?\b|\bone event per domain\b|\bcreative fatigue\b", re.I),
    "insights": re.compile(r"\b(?:what (?:are|do) (?:my )?members? (?:ask|asking)|most asked questions|knowledge gaps?|questions? (?:the )?(?:assistant|ai|bot) couldn't answer|assistant insights)\b", re.I),
}
ORDER = ["insights", "prompts", "convo_audit", "sop", "ad_check", "copy_check", "ad_script", "creative_plan", "media_check", "angles", "hooks", "headlines", "market_stage", "persona"]

def fast(text, tid, user):
    try:
        t = (text or "")[:600]
        for k in ORDER:
            if R[k].search(t):
                if k == "insights" and user.get("role") not in ("owner", "coach"): continue
                return {"action": "tools", "say": "", "calls": [{"tool": k}]}, "methodlab"
    except Exception: traceback.print_exc()
    return None

STRONG = {"hooks": re.compile(r"\b(?:\d+|fifty|twenty|ten)\s+(?:video\s+|ad\s+|scroll[- ]stopping\s+)?hooks\b|\bhooks? (?:for|about) (?:my|our)\b", re.I),
          "ad_check": R["ad_check"], "persona": R["persona"], "convo_audit": R["convo_audit"], "copy_check": R["copy_check"], "ad_script": R["ad_script"],
          "creative_plan": R["creative_plan"], "angles": R["angles"], "media_check": R["media_check"]}

def strong(text, tid, user):
    """Named method requests that should reach the method tool even when a broader role route would also match."""
    try:
        t = (text or "")[:600]
        if "[Attached " in t[:200] and not R["convo_audit"].search(t): return None
        for k in ("convo_audit", "ad_check", "copy_check", "ad_script", "creative_plan", "media_check", "angles", "hooks", "persona"):
            if STRONG[k].search(t): return {"action": "tools", "say": "", "calls": [{"tool": k}]}, "methodlab"
    except Exception: traceback.print_exc()
    return None

# ---------------------------------------------------------------- helpers
KV = re.compile(r"^\s*(cta|kind|temperature|platforms|topic|offer|audience|who|outcome|result|goal|problem|pain|pains|mechanism|method|common_advice|advice|objection|objections|desires|authority|proof|stat|headline|ad_promise|title|rep|situation|words|where|triggers|fears|beliefs|failed_solutions)\s*[:=-]\s*(.+)$", re.I | re.M)
ALIAS = {"who": "audience", "result": "outcome", "pain": "problem", "method": "mechanism", "advice": "common_advice"}

def _owner(user): return user.get("role") in ("owner", "coach")

def _kv(text):
    d = {}
    for k, v in KV.findall(text or ""):
        k = ALIAS.get(k.lower(), k.lower()); d.setdefault(k, v.strip())
    return d

def _profile(user):
    try:
        from . import profile
        p = profile.get(user["username"]) if hasattr(profile, "get") else {}
        return p or {}
    except Exception: return {}

def _brief(turn, c, user):
    t = turn.user_text or ""
    b = {k: v for k, v in (c or {}).items() if isinstance(v, str) and v.strip() and k not in ("tool",)}
    for k, v in _kv(t).items(): b.setdefault(k, v)
    m = re.search(r"\bhooks?\b[^.?!\n]{0,10}\b(?:for|about)\s+(?:my\s+|our\s+)?(.+?)(?:\s+(?:for|aimed at|targeting|to)\s+([^.?!\n,]{3,60}))?(?:[.?!\n,]|$)", t, re.I) or \
        re.search(r"\bheadlines?\b[^.?!\n]{0,10}\b(?:for|about)\s+(?:my\s+|our\s+)?(.+?)(?:\s+(?:for|aimed at|targeting)\s+([^.?!\n,]{3,60}))?(?:[.?!\n,]|$)", t, re.I)
    if m:
        b.setdefault("topic", m.group(1).strip()[:80])
        if m.group(2): b.setdefault("audience", m.group(2).strip())
    p = _profile(user)
    for src, dst in (("offer", "topic"), ("niche", "topic"), ("audience", "audience"), ("ideal_client", "audience"), ("outcome", "outcome"), ("problem", "problem")):
        if p.get(src) and not b.get(dst): b[dst] = str(p[src])[:80]
    return b

def _body(turn, c):
    """The pasted thing to work on: args.text, else what follows the first colon/newline, else the attachment text."""
    if c.get("text"): return str(c["text"])
    t = turn.user_text or ""
    m = re.search(r"^[^\n]{0,160}?(?::|\n)\s*(.+)$", t, re.S)
    body = m.group(1).strip() if m else ""
    q = re.findall(r"[\"“](.{12,}?)[\"”]", t, re.S)
    if q and len(" ".join(q)) > len(body) * 0.6: body = "\n".join(q)
    return body

def _save(turn, user, title, md, meta, request=None):
    from . import mbang
    try:
        did = mbang.save(user["username"], "method_lab", title, request or (turn.user_text or "")[:2000], md, [], dict(meta, method_lab=True), None, bool(db.is_demo_db()))
        x = agent._dl(did, agent._ownf(user)); turn.deliverables.append(x); turn.emit({"t": "deliverable", **x}); return did
    except Exception: traceback.print_exc(); return None

def _ask(turn, sid, tool, msg):
    turn.step(sid, status="blocked", detail="Needs one detail"); turn.say(msg); return {"tool": tool, "final": True, "needs": True}

def _ai_variants(pid, slots, key):
    """Optional AI extras through the prompt library; returns [] when the AI is off."""
    try:
        from . import llm, prompt_library
        if not (llm.available() or llm._proxied()): return []
        r = prompt_library.run(pid, **slots)
        if r["flags"].get("blocked"): return []
        out = r["out"].get(key) if isinstance(r["out"], dict) else None
        return out if isinstance(out, list) else []
    except Exception: return []

# ---------------------------------------------------------------- tools
def t_ad_check(turn, sid, c, user):
    from . import ad_compliance as AC
    turn.step(sid, label="Checking the ad against platform policy", tool="ad_check", status="running")
    body = _body(turn, c)
    if len(body.split()) < 3: return _ask(turn, sid, "ad_check", "Paste the ad copy (headline and primary text) and I'll check it line by line and give you a compliant version.")
    r = AC.check(body)
    md = AC.markdown(r)
    did = _save(turn, user, f"Ad compliance check ({r['score']}/100)", md, {"ad_check": {k: r[k] for k in ("score", "verdict", "version")}})
    turn.emit({"t": "card", "kind": "ad_check", **agent.safe_obj({k: r[k] for k in ("score", "verdict", "summary", "passed", "of", "rewrite")}),
               "issues": agent.safe_obj([{k: i[k] for k in ("area", "severity", "fix")} for i in r["issues"]])})
    turn.step(sid, status="done", detail=f"{r['score']}/100, {r['verdict'].replace('_', ' ')}")
    turn.say(md)
    turn.emit({"t": "suggest", "items": ["Write 50 hooks for this offer", "Write 5 headlines for this ad", "Plan my first creative test"]})
    return {"tool": "ad_check", "final": True, "score": r["score"], "id": did}

def t_hooks(turn, sid, c, user):
    from . import hook_lab as H
    turn.step(sid, label="Writing hooks across 10 angles", tool="hooks", status="running")
    b = _brief(turn, c, user)
    try: r = H.hooks(b)
    except ValueError as e: return _ask(turn, sid, "hooks", str(e) + " Also tell me who it's for and the result they want, and I'll write 50 hooks.")
    extra = _ai_variants("hooks.generate", {"brief": r["brief"]}, "hooks")
    have = {h["hook"].lower() for h in r["hooks"]}; added = 0
    for h in extra[:60]:
        line = (h.get("hook") if isinstance(h, dict) else str(h) or "").strip()
        ok, _ = H.qc(line, r["brief"]["topic"], H._anchors(H.brief_from(b))) if line else (False, [])
        if ok and line.lower() not in have and sum(1 for x in r["hooks"] if x["angle"] == (h.get("angle") if isinstance(h, dict) else "")) < 5 and isinstance(h, dict) and h.get("angle") in dict(H.ANGLES):
            r["hooks"].append({"angle": h["angle"], "angle_label": dict(H.ANGLES)[h["angle"]], "framework": "ai", "structure": "AI variant (checked)", "hook": line}); have.add(line.lower()); added += 1
    r["count"] = len(r["hooks"])
    L = [f"## {r['count']} hooks for {r['brief']['topic']}", "", f"Who it's for: {r['brief']['audience']}. Every hook names the topic, is 8-14 words and passed the ad compliance check.", ""]
    for aid, label in H.ANGLES:
        hs = [h for h in r["hooks"] if h["angle"] == aid]
        if hs: L += [f"### {label}"] + [f"{i}. {h['hook']}" for i, h in enumerate(hs, 1)] + [""]
    if r["skipped_note"]: L += [f"_{r['skipped_note']}_", ""]
    L += [f"**How to use them:** {r['how_to_use']}"]
    md = "\n".join(L) + "\n"
    did = _save(turn, user, f"{r['count']} hooks: {r['brief']['topic'][:60]}", md, {"hooks": {"count": r["count"], "angles": r["angles"], "ai_added": added, "version": r["version"]}})
    turn.step(sid, status="done", detail=f"{r['count']} hooks, {r['angles']} angles")
    turn.say(md)
    turn.emit({"t": "suggest", "items": ["Write headlines to match", "Check my best hook for ad policy", "Plan a creative test with these"]})
    return {"tool": "hooks", "final": True, "count": r["count"], "id": did}

def t_headlines(turn, sid, c, user):
    from . import hook_lab as H
    turn.step(sid, label="Writing and scoring headlines", tool="headlines", status="running")
    b = _brief(turn, c, user)
    own = c.get("headline") or b.get("headline")
    if not own:
        m = re.search(r"(?:headline|score|rate|grade)[^:\n]{0,30}[:\n]\s*[\"“]?(.{6,140}?)[\"”]?\s*$", turn.user_text or "", re.I | re.S)
        if m and re.search(r"\b(?:score|rate|grade|review|is this|how good)\b", turn.user_text or "", re.I): own = m.group(1).strip()
    if own:
        try: bb = H.brief_from(dict(b, topic=b.get("topic") or own))
        except ValueError: bb = {}
        s = H.score_headline(own, bb, b.get("ad_promise", ""))
        md = f"## Headline score: {s['score']}/100\n\n> {own}\n\n" + ("**What to change**\n" + "\n".join(f"- {f}" for f in s["fixes"]) if s["fixes"] else "It covers every check.") + "\n\n**Checked for:** " + "; ".join(H.RUBRIC) + "\n"
        did = _save(turn, user, f"Headline score ({s['score']}/100)", md, {"headline_score": s["score"]})
        turn.step(sid, status="done", detail=f"{s['score']}/100"); turn.say(md)
        return {"tool": "headlines", "final": True, "score": s["score"], "id": did}
    try: r = H.headlines(b, ad_promise=b.get("ad_promise", ""))
    except ValueError as e: return _ask(turn, sid, "headlines", str(e) + " Tell me who it's for and the result they want too.")
    md = "## Headlines to test\n\n" + "\n".join(f"{i}. {h['headline']}  _(score {h['score']})_" for i, h in enumerate(r["headlines"], 1)) + f"\n\n**How to use them:** {r['how_to_use']}\n"
    did = _save(turn, user, "Headlines to test", md, {"headlines": len(r["headlines"])})
    turn.step(sid, status="done", detail=f"{len(r['headlines'])} headlines"); turn.say(md)
    return {"tool": "headlines", "final": True, "count": len(r["headlines"]), "id": did}

def t_market_stage(turn, sid, c, user):
    from . import market_psych as M
    turn.step(sid, label="Working out your market's stage", tool="market_stage", status="running")
    b = _brief(turn, c, user); t = (turn.user_text or "").lower()
    a = dict(b)
    a.setdefault("knows_problem", "no" if re.search(r"don't (?:know|realise|realize) they have", t) else "yes")
    a.setdefault("knows_solutions", "no" if re.search(r"don't know (?:there'?s|any) (?:a )?solution|never heard of (?:solutions|this)", t) else "yes")
    a.setdefault("knows_you", "yes" if re.search(r"\b(?:know (?:us|me|my brand)|already follow|warm audience|retarget)", t) else "no")
    a.setdefault("wants_it", "yes" if re.search(r"\b(?:ready to buy|already want)", t) else "no")
    mc = re.search(r"(\d+)\s+(?:competitors|others|companies|agencies)", t); a.setdefault("competitors", mc.group(1) if mc else "")
    a.setdefault("tired_of_claims", "yes" if re.search(r"heard it all|sceptical|skeptical|tired of|crowded|saturated", t) else "no")
    a["offer"] = b.get("topic") or b.get("offer") or "your offer"; a["pain"] = b.get("problem") or "the problem"
    r = M.stages(a); d = M.desire(" ".join(str(v) for v in b.values()))
    md = M.markdown_stages(r) + f"\n**Mass desire:** {d['primary']}. {d['message_note']}\n\n_I assumed the stage answers you didn't give; tell me if your buyers already know you or have heard every claim and I'll redo it._\n"
    did = _save(turn, user, "Market stage and message", md, {"market_stage": {"awareness": r["awareness"]["stage"], "sophistication": r["sophistication"]["stage"]}})
    turn.step(sid, status="done", detail=f"Awareness {r['awareness']['stage']}, sophistication {r['sophistication']['stage']}"); turn.say(md)
    return {"tool": "market_stage", "final": True, "id": did}

def t_persona(turn, sid, c, user):
    from . import market_psych as M
    turn.step(sid, label="Building your buyer persona", tool="persona", status="running")
    b = _brief(turn, c, user); b.setdefault("offer", b.get("topic", ""))
    try: r = M.persona(b)
    except ValueError as e: return _ask(turn, sid, "persona", str(e) + " If you can, add their main pains, what they want, and what stops them buying.")
    ai = {}
    try:
        from . import llm, prompt_library
        if r["missing"] and (llm.available() or llm._proxied()):
            out = prompt_library.run("persona.psyche", offer=b.get("offer"), audience=b.get("audience"), research_notes=json.dumps(r["step1_psyche"]))
            if not out["flags"].get("blocked") and isinstance(out["out"], dict): ai = out["out"]
    except Exception: ai = {}
    ps = r["step1_psyche"]
    for k in r["missing"]:
        if ai.get(k): ps[k] = [f"{x} (assumption)" for x in ai[k][:5] if isinstance(x, str)]
    pr = r["step2_persona"]
    L = ["## Buyer persona", "", "### Step 1: what they feel and want"] + [f"- **{k.replace('_', ' ').title()}:** " + ("; ".join(v) if v else "[add]") for k, v in ps.items()]
    L += ["", "### Step 2: the persona", f"- **Who:** {pr['who']}", f"- **Situation:** {pr['situation']}", f"- **Goals:** {'; '.join(pr['goals'])}", f"- **Pains:** {'; '.join(pr['pains'])}",
          f"- **Objections:** {'; '.join(pr['objections'])}", f"- **What makes them act:** {'; '.join(pr['buy_triggers'])}", f"- **Where their attention is:** {'; '.join(pr['attention'])}",
          f"- **Core desire:** {pr['desire']}", f"- **Core message:** {pr['core_message']}", "", r["next"]]
    md = "\n".join(L) + "\n"
    did = _save(turn, user, "Buyer persona", md, {"persona": True, "assumed": bool(ai)})
    turn.step(sid, status="done", detail="Persona ready"); turn.say(md)
    turn.emit({"t": "suggest", "items": ["Write 50 hooks for this persona", "What's my market's awareness stage?"]})
    return {"tool": "persona", "final": True, "id": did}

def t_convo_audit(turn, sid, c, user):
    from . import convo_audit as CA
    turn.step(sid, label="Auditing the conversation", tool="convo_audit", status="running")
    body = _body(turn, c) or ""
    if len(CA.parse(body)) < 2: body = turn.user_text or ""
    try: a = CA.audit(body, c.get("rep") or _kv(turn.user_text).get("rep"))
    except ValueError as e: return _ask(turn, sid, "convo_audit", str(e))
    md = CA.markdown(a)
    did = _save(turn, user, f"Conversation audit ({a['score']}/100)", md, {"convo_audit": {k: a[k] for k in ("score", "stage", "messages", "early_pitch")}})
    turn.step(sid, status="done", detail=f"{a['score']}/100 ({a['stage']})"); turn.say(md)
    return {"tool": "convo_audit", "final": True, "score": a["score"], "id": did}

def t_sop(turn, sid, c, user):
    from . import sop_builder as S
    turn.step(sid, label="Writing the SOP", tool="sop", status="running")
    t = turn.user_text or ""; body = c.get("text") or _body(turn, c) or t
    title = c.get("title") or _kv(t).get("title") or (re.search(r"\bsop (?:for|on)\s+([^.:\n]{3,60})", t, re.I).group(1).strip() if re.search(r"\bsop (?:for|on)\s+([^.:\n]{3,60})", t, re.I) else "Procedure")
    try:
        if re.search(r"\bupdate (?:my|our|the|this) sop\b", t, re.I) and "## Steps" in t:
            old = t[t.index("#"):] if "#" in t else t
            parts = re.split(r"\n\s*(?:new notes?|changes?|update)\s*:\s*\n?", old, maxsplit=1, flags=re.I)
            if len(parts) < 2: return _ask(turn, sid, "sop", "Paste the current SOP, then a line 'New notes:' followed by what changed, and I'll merge them.")
            s = S.update(parts[0], parts[1], c.get("title")); note = f"\n_Updated: {s['changes']['steps_added']} new step(s), {s['changes']['rules_added']} new rule(s); {s['changes']['kept']} existing steps kept._\n"
        else:
            s = S.build(title, body); note = ""
            if title == "Procedure" and s.get("purpose"):
                nt = re.sub(r"^(?:how (?:we|to|you)\s+)", "", s["purpose"].rstrip(". "), flags=re.I)[:70]
                if len(nt.split()) >= 2: s["title"] = nt[:1].upper() + nt[1:]
    except ValueError as e: return _ask(turn, sid, "sop", str(e))
    md = S.markdown(s) + note
    did = _save(turn, user, f"SOP: {s['title'][:80]}", md, {"sop": {"steps": len(s["steps"]), "gaps": len(s["gaps"])}})
    turn.step(sid, status="done", detail=f"{len(s['steps'])} steps, {len(s['gaps'])} to confirm"); turn.say(md)
    return {"tool": "sop", "final": True, "steps": len(s["steps"]), "id": did}

def t_prompts(turn, sid, c, user):
    from . import prompt_library as P, skill_export as K
    turn.step(sid, label="Opening the prompt library", tool="prompts", status="running")
    t = turn.user_text or ""
    if re.search(r"\bas an? (?:agent |claude |ai )?skill\b|\bexport\b", t, re.I):
        ref = c.get("export") or (re.search(r"\b([a-z]+\.[a-z_]+(?:@\d+)?)\b", t) or [None, None])[1]
        pid = (re.search(r"\b(pb[_-]?\w+|cap[_-]?\w+)\b", t) or [None, None])[1]
        try: x = K.prompt_skill(ref) if ref else (K.playbook_skill(pid, owner=_owner(user)) if pid else None)
        except KeyError as e: x = None; turn.say(f"I couldn't find {e}. ")
        if not x: return _ask(turn, sid, "prompts", "Tell me which prompt (for example hooks.generate) or playbook to export, and I'll give you a ready skill file.")
        md = f"## Skill file: {x['filename']}\n\n```markdown\n{x['markdown']}```\n"
        did = _save(turn, user, f"Skill file: {x['filename']}", md, {"skill_export": x.get("prompt") or x.get("playbook")})
        turn.step(sid, status="done", detail=x["filename"]); turn.say(md); return {"tool": "prompts", "final": True, "id": did}
    L = ["## Your prompt library", "", "Each prompt is versioned, so results stay repeatable. Ask for any of these and I'll run it for your business."]
    for p in P.all_prompts(): L.append(f"- **{p['title']}** (`{p['ref']}`): {p['purpose']}")
    L += ["", "## What to ask in your first 90 days"]
    for ph in P.guide_90(): L += [f"**{ph['phase']}**"] + [f"- {q}" for q in ph["ask"]]
    md = "\n".join(L) + "\n"
    did = _save(turn, user, "Prompt library and 90-day guide", md, {"prompts": len(P.all_prompts())})
    turn.step(sid, status="done", detail=f"{len(P.all_prompts())} prompts"); turn.say(md)
    return {"tool": "prompts", "final": True, "id": did}

def t_insights(turn, sid, c, user):
    turn.step(sid, label="Reading what members ask", tool="insights", status="running")
    if not _owner(user): return _ask(turn, sid, "insights", "That view is for the workspace owner.")
    from . import assistant_insights as AI
    try: days = int(c.get("days") or (re.search(r"(\d+)\s*days?", turn.user_text or "") or [0, 30])[1])
    except (TypeError, ValueError): days = 30
    r = AI.report(days); md = AI.markdown(r)
    did = _save(turn, user, f"Assistant insights ({days} days)", md, {"insights": {"questions": r["questions"], "gaps": len(r["knowledge_gaps"])}})
    turn.step(sid, status="done", detail=f"{r['questions']} questions"); turn.say(md)
    return {"tool": "insights", "final": True, "id": did}

# ---------------------------------------------------------------- ad playbook tools (ad_playbook.py)
def t_copy_check(turn, sid, c, user):
    from . import ad_playbook as P
    turn.step(sid, label="Reviewing your copy", tool="copy_check", status="running")
    t = turn.user_text or ""; body = _body(turn, c)
    kind = c.get("kind") or ("page" if re.search(r"\b(?:sales|landing|opt-?in) page\b|\bpage copy\b", t, re.I) else "email" if re.search(r"\bemail\b", t, re.I) else "ad")
    temp = c.get("temperature") or ("retargeting" if re.search(r"\bretarget", t, re.I) else "warm" if re.search(r"\bwarm (?:traffic|audience)\b", t, re.I) else "cold")
    try: r = P.copy_check(body, kind, temp)
    except ValueError as e: return _ask(turn, sid, "copy_check", str(e))
    md = P.copy_markdown(r)
    did = _save(turn, user, f"Copy review ({r['score']}/100)", md, {"copy_check": {"score": r["score"], "kind": kind}})
    turn.step(sid, status="done", detail=f"{r['score']}/100"); turn.say(md)
    turn.emit({"t": "suggest", "items": ["Write 50 hooks for this offer", "Check this ad for policy issues"]})
    return {"tool": "copy_check", "final": True, "score": r["score"], "id": did}

def _kind(t, c):
    k = c.get("kind")
    if k: return k
    for rx, v in ((r"(?:2|two)[- ]minute|120", "cold_120"), (r"\bexpert|high[- ]ticket", "expert"), (r"contrarian", "contrarian"), (r"scenario|risk", "scenario"),
                  (r"stor(?:y|ies)|reel|short|under 60", "story")):
        if re.search(rx, t, re.I): return v
    return "cold_60"

def t_ad_script(turn, sid, c, user):
    from . import ad_playbook as P
    turn.step(sid, label="Writing the video ad script", tool="ad_script", status="running")
    b = _brief(turn, c, user); t = turn.user_text or ""
    m = re.search(r"\bscript\b[^.?!\n]{0,12}\bfor\s+(?:my\s+|our\s+)?([^.?!\n,]{3,60})", t, re.I)
    if m and not b.get("topic"): b["topic"] = m.group(1).strip()
    if not (b.get("problem") or b.get("pain")) or not (b.get("audience") or b.get("who")):
        return _ask(turn, sid, "ad_script", "To make this specific rather than generic, tell me who it's for and the problem they have, e.g.\n"
                    "audience: private dental clinics\nproblem: empty chairs midweek\nmechanism: (your method, optional)\nproof: (real results, optional)")
    try: r = P.script(b, _kind(t, c))
    except ValueError as e: return _ask(turn, sid, "ad_script", str(e) + " Add who it's for, their problem and your method, and I'll fill the script with them.")
    md = P.script_markdown(r)
    did = _save(turn, user, f"Video ad script: {r['title']}", md, {"ad_script": {"kind": r["kind"], "seconds": r["seconds"]}})
    turn.step(sid, status="done", detail=f"{r['title']}, ~{r['seconds']}s"); turn.say(md)
    turn.emit({"t": "suggest", "items": ["Write the 2-minute version", "Give me message angles to test"]})
    return {"tool": "ad_script", "final": True, "id": did}

def t_angles(turn, sid, c, user):
    from . import ad_playbook as P
    turn.step(sid, label="Building message angles", tool="angles", status="running")
    b = _brief(turn, c, user); t = turn.user_text or ""
    m = re.search(r"\bangles?\b[^.?!\n]{0,20}\bfor\s+(?:my\s+|our\s+)?([^.?!\n,]{3,60})", t, re.I)
    if m and not b.get("topic") and not re.match(r"(?:ads?|marketing|creative)$", m.group(1).strip(), re.I): b["topic"] = m.group(1).strip()
    if not (b.get("problem") or b.get("pain")) or not (b.get("audience") or b.get("who")):
        return _ask(turn, sid, "angles", "To make this specific rather than generic, tell me who it's for and the problem they have, e.g.\n"
                    "audience: private dental clinics\nproblem: empty chairs midweek\nmechanism: (your method, optional)\nproof: (real results, optional)")
    try: r = P.angles(b)
    except ValueError as e: return _ask(turn, sid, "angles", str(e))
    md = P.angles_markdown(r)
    did = _save(turn, user, "Message angles to test", md, {"angles": r["count"]})
    turn.step(sid, status="done", detail=f"{r['count']} angles"); turn.say(md)
    turn.emit({"t": "suggest", "items": ["Turn these into a creative and placement plan", "Write a cold traffic script"]})
    return {"tool": "angles", "final": True, "count": r["count"], "id": did}

def t_creative_plan(turn, sid, c, user):
    from . import ad_playbook as P
    turn.step(sid, label="Planning creatives and placements", tool="creative_plan", status="running")
    b = _brief(turn, c, user); t = (turn.user_text or "").lower()
    plats = c.get("platforms") or [k for k in P.PLAT if re.search(r"\b" + k, t)] or None
    if isinstance(plats, str): plats = [x.strip().lower() for x in plats.split(",")]
    try: r = P.creative_plan(b, plats)
    except ValueError as e: return _ask(turn, sid, "creative_plan", str(e))
    md = P.plan_markdown(r)
    did = _save(turn, user, "Creative & placement plan", md + "\n```csv\n" + r["csv"] + "```\n", {"creative_plan": {"rows": len(r["rows"]), "concepts": r["concepts"]}})
    turn.step(sid, status="done", detail=f"{r['concepts']} concepts, {len(r['rows'])} placements"); turn.say(md)
    return {"tool": "creative_plan", "final": True, "id": did}

def _media_from_text(t):
    p = {"ads": [], "ad_sets": [], "domains": [], "spend_by_channel": {}}
    m = re.search(r"brand[^0-9\n]{0,30}(\d{1,3})\s*%", t, re.I)
    if m: p["brand_share"] = m.group(1)
    for ch, amt in re.findall(r"\b(meta|facebook|google|youtube|tiktok|linkedin)\b[^0-9£$\n]{0,12}[£$]?\s?([\d,]+)", t, re.I): p["spend_by_channel"][ch.lower()] = amt
    fr = re.search(r"frequency\s*(?:is|of|=|:)?\s*([\d.]+)", t, re.I); ct = re.findall(r"\bctr\s*(?:is|of|=|:|was|from)?\s*([\d.]+)\s*%?", t, re.I)
    m2 = re.search(r"\bctr[^0-9\n]{0,20}([\d.]+)\s*%?\s*(?:to|->|→|now)\s*([\d.]+)", t, re.I)
    if fr or ct or m2:
        a = {"name": "your ad"}
        if fr: a["frequency"] = fr.group(1)
        if m2: a["ctr_prev"], a["ctr"] = m2.group(1), m2.group(2)
        elif ct: a["ctr"] = ct[-1]
        p["ads"].append(a)
    secs = [int(x) * (60 if u.lower().startswith("m") else 1) for x, u in re.findall(r"(\d+)\s*(s|sec|secs|seconds|m|min|mins|minutes)\b", t, re.I)]
    if len(secs) >= 2 and re.search(r"same ad ?set|one ad ?set|together", t, re.I): p["ad_sets"].append({"name": "your ad set", "lengths": secs})
    ev = re.findall(r"\b(Lead|Purchase|CompleteRegistration|Schedule|InitiateCheckout|ViewContent|Contact|SubmitApplication)\b", t)
    if len(set(ev)) > 1 and re.search(r"priorit|event", t, re.I): p["domains"].append({"domain": "your domain", "priority_events": sorted(set(ev))})
    return p

def t_media_check(turn, sid, c, user):
    from . import ad_playbook as P
    turn.step(sid, label="Checking your media rules", tool="media_check", status="running")
    p = c.get("plan") if isinstance(c.get("plan"), dict) else _media_from_text(turn.user_text or "")
    if not any(p.get(k) for k in ("ads", "ad_sets", "domains", "spend_by_channel", "brand_share")):
        return _ask(turn, sid, "media_check", "Share a few numbers and I'll check them: spend per channel, % on brand ads, frequency and click-through per ad, "
                    "video lengths in each ad set, and the priority events on your domain.")
    r = P.media_check(p); md = P.media_markdown(r)
    did = _save(turn, user, "Media rules check", md, {"media_check": {"findings": r["count"]}})
    turn.step(sid, status="done", detail=f"{r['count']} to look at"); turn.say(md)
    return {"tool": "media_check", "final": True, "count": r["count"], "id": did}

TOOLS = {"ad_check": (t_ad_check, "Ad compliance"), "hooks": (t_hooks, "Hooks"), "headlines": (t_headlines, "Headlines"), "market_stage": (t_market_stage, "Market stage"),
         "persona": (t_persona, "Buyer persona"), "convo_audit": (t_convo_audit, "Conversation audit"), "sop": (t_sop, "SOP builder"), "prompts": (t_prompts, "Prompt library"),
         "insights": (t_insights, "Insights"), "copy_check": (t_copy_check, "Copy review"), "ad_script": (t_ad_script, "Video ad script"),
         "angles": (t_angles, "Message angles"), "creative_plan": (t_creative_plan, "Creative plan"), "media_check": (t_media_check, "Media rules check")}

def register():
    for k, (f, label) in TOOLS.items(): agent.TOOLS[k] = f; agent.LABELS[k] = label

if "ad_check" not in agent.TOOLS: register()
