"""Growth team (roles-v1): shared helpers for the role agents.

Every role turns a plain request into REAL artifacts: a saved deliverable (markdown, sources), files on disk, practice ad-account
objects, or approval cards. Nothing here sends, posts or spends: outward/money steps go through actions.propose / db.enqueue only.
Member-side (client workspaces) output never names the course authors; owner-side output keeps lesson citations."""
from __future__ import annotations
import json, re, time
from .. import db, llm, tenancy

NAMES = re.compile(r"\bM[\s-]?Bang(?:'s)?\b|\bHaynes\b|\bFladlien\b|\bDevin\b", re.I)
# invented social proof / result promises the model likes to add ("47 busy mums", "lose 10kg in 2 weeks")
INVENTED_STAT = re.compile(r"\b\d[\d,]*\+?\s+(?:(?:busy|happy|real|other|local|working|new)\s+)?(?:mums|moms|mothers|dads|parents|clients|students|members|people|women|men|customers|coaches|businesses|owners|families)\b", re.I)
RESULT_CLAIM = re.compile(r"\b(?:lose|drop|shed|make|earn|add|double|triple)\s+(?:up to\s+)?[£$]?\d[\d,.]*\s*(?:kg|kgs|lbs?|pounds|stone|dress sizes?|k|%|x)?\s*(?:in|within)\s+\d+\s*(?:days?|weeks?|months?)\b", re.I)
CLAIMS = re.compile(r"\b(?:guaranteed?|make \$?\d[\d,]*k?\s*(?:/|per|a)\s*(?:month|week|day)|\d+x your (?:income|revenue)|get rich|risk[- ]free income)\b", re.I)
FAKE_PROOF = re.compile(r"[\"\u201c][^\"\u201d]{10,200}[\"\u201d]\s*[-\u2014]\s*[A-Z][a-z]+ [A-Z]\.?", re.M)
DISCLOSURE = "_Drafted by AI from your profile and the course playbook. Review before you use it; nothing has been sent or published._"
DEMO = "PRACTICE / DEMO DATA"

def member(): return tenancy.is_client()

def profile(username):
    try:
        from .. import workers
        return workers.get_profile(username)["data"] or {}
    except Exception: return {}

_OFFER_RX = re.compile(r"\b(?:for|about|promote|selling)\s+(?:my|our|the|a|an)\s+([a-z0-9][\w' -]{2,50}?\b(?:coaching|programme|program|course|offer|membership|agency|service|business|clinic|studio|app|product))\b", re.I)
_AUD_RX = re.compile(r"\b(?:for|to|targeting|aimed at)\s+(?!(?:my|our|get|the|a|an|your)\b)((?:busy |new |working |single |local |small |online |first[- ]time )?[a-z][\w' -]{2,30}?(?:mums|moms|dads|parents|women|men|owners|founders|coaches|consultants|teachers|nurses|professionals|executives|students|retirees|agencies|businesses|clinics|trades(?:people|men)?|landlords|investors|creators))\b", re.I)

def from_request(request):
    """Offer / audience named in the request itself (used only where the profile is empty, so a new member still gets specific output)."""
    t = str(request or ""); o = _OFFER_RX.search(t); a = None
    for m in _AUD_RX.finditer(t):
        if not o or m.group(1).lower() not in o.group(1).lower(): a = m; break
    return {"offer": o.group(1).strip() if o else None, "audience": a.group(1).strip() if a else None}

def facts(username, request=""):
    p = profile(username); r = from_request(request)
    niche = p.get("niche") or p.get("avatar") or r["audience"] or "business owners"
    return {"offer": str(p.get("offer") or p.get("offer_name") or r["offer"] or "your programme"), "niche": str(niche),
            "avatar": str(p.get("avatar") or p.get("niche") or r["audience"] or "your ideal client"), "price": str(p.get("price") or ""), "promise": str(p.get("promise") or p.get("outcome") or "a predictable result"),
            "website": str(p.get("website") or "")}

def memory_lines(username, n=6):
    """Per-member memory (agent_memory) when it exists, so ideas and copy use what the member told us before."""
    try:
        from .. import agent_memory
        for fn in ("recall", "facts", "items", "list_facts"):
            f = getattr(agent_memory, fn, None)
            if f:
                try: xs = f(username)
                except TypeError: continue
                out = [str(x.get("text") if isinstance(x, dict) else x)[:160] for x in (xs or [])][:n]
                if out: return out
    except Exception: pass
    return []

def ground(request, queries, k=6):
    """Retrieval over the course transcripts + SOPs (read-only index). Returns evidence dicts (ref, title, quote, file, lines)."""
    try:
        from .. import tools
        res = tools.search([request[:300]] + list(queries), k=k, per_doc=2)
        return tools.evidence_from(res, query=[request[:300]] + list(queries))
    except Exception: return []

def evidence_md(ev, n=4):
    if not ev: return ""
    if member():   # members get the method, not the names or file paths
        return "\n\n**Built on the course playbook** (" + ", ".join(sorted({scrub(e.get('title') or 'lesson') for e in ev[:n]})) + ")"
    return "\n\n**Sources (owner view)**\n" + "\n".join(f"- [{e.get('ref')}] {e.get('title')} - \"{str(e.get('quote') or '')[:140]}\"" for e in ev[:n])

def scrub(t):
    t = str(t or "")
    if member(): t = NAMES.sub("the programme", t)
    t = CLAIMS.sub("[claim removed: no income or guarantee claims]", t)
    t = FAKE_PROOF.sub("[testimonial placeholder: use a real, consented quote]", t)
    t = RESULT_CLAIM.sub("[claim removed: no promised results]", t)
    return INVENTED_STAT.sub("[PROOF: your real number]", t)

def ai_json(system, prompt, max_tokens=1400):
    """One JSON-mode call; None when AI is off/over budget so callers fall back to the rules template (the stub in staging)."""
    if not (llm.available() or llm._proxied()): return None
    try:
        out, _ = llm.chat(system, prompt, json_mode=True, max_tokens=max_tokens, temperature=0.4)
        if isinstance(out, str): out = json.loads(out)
        return out if isinstance(out, dict) else None
    except Exception: return None

def save(user, skill, title, request, md, ev=None, meta=None, demo=False):
    from .. import mbang
    md = scrub(md).rstrip() + evidence_md(ev or []) + "\n\n" + DISCLOSURE
    did = mbang.save(user["username"], skill, title, request, md, ev or [], {"role": skill, **(meta or {})}, None, demo)
    try: db.audit(user["username"], "role_artifact", f"deliverable:{did}", f"{skill}: {title[:120]}")
    except Exception: pass
    return did

def emit_deliverable(turn, did, user):
    from .. import agent
    try:
        x = agent._dl(did, agent._ownf(user)); turn.deliverables.append(x); turn.emit({"t": "deliverable", **x}); return x
    except Exception: return None

def money(text, default=50.0):
    m = re.search(r"[\$£€]\s?(\d[\d,]*(?:\.\d+)?)\s*(k)?|(\d[\d,]*)\s*(?:dollars|pounds|usd|gbp)", text or "", re.I)
    if not m: return default
    v = float((m.group(1) or m.group(3)).replace(",", "")) * (1000 if m.group(2) else 1)
    return v

def table(rows, head):
    return "| " + " | ".join(head) + " |\n|" + "---|" * len(head) + "\n" + "\n".join("| " + " | ".join(str(c) for c in r) + " |" for r in rows)

def now(): return time.strftime("%d %b %Y %H:%M", time.localtime())
