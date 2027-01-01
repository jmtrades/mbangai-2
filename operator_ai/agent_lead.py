"""Chat routes that do the work end to end (agentic-v1 audit, 1 Nov):
  * 'qualify this lead …' runs the sales agent (agents/sales.run): the lead is saved to the pipeline (leads table), scored hot/warm/cold,
    and the reply, the proposed call booking and the follow-ups are queued as DRAFTS in the approval queue. Nothing is sent.
  * 'review my funnel / VSL script / ad: <pasted copy>' goes straight to the reviewer (it used to be caught by 'launch' or 'call review').
  * a message that only tells the agent about the member ('my niche is…, my goal is…') is saved to memory and acknowledged, instead of
    kicking off three builds."""
from .profile_fields import clip_words
import re
from . import db

LEAD_Q = re.compile(r"\b(?:qualify|score|assess)\b[^.\n]{0,40}\b(?:lead|prospect|applicant)\b|\b(?:new|inbound|hot) lead\b[^.\n]{0,60}\b(?:book|qualify|score)\b|\bbook (?:them|him|her) in\b[^.\n]{0,80}\blead\b"
                    r"|\b(?:lead|prospect|enquiry|inquiry)\b[\s\S]{0,600}?\b(?:qualify|score|assess)\s+(?:them|him|her|this (?:lead|person|prospect))\b"
                    r"|\b(?:draft|write|prepare)\b[^.\n]{0,50}\bfollow[- ]?up\b[^.\n]{0,80}\blead\b", re.I)   # fix5: 'new lead messaged me: … Qualify them and draft my reply'
REVIEW_PASTE = re.compile(r"^\s*(?:please\s+|can you\s+|could you\s+)?(?:review|critique|rate|score|audit|check|give me feedback on)\s+(?:my|this|our)\s+"
                          r"(?P<what>vsl(?: script)?|video sales letter|funnel(?: page)?|landing page|sales page|opt-?in(?: page)?|webinar(?: script)?|ad(?: copy)?|ads|email|script)\b", re.I)
KIND = {"vsl": "vsl", "video": "vsl", "funnel": "landing", "landing": "landing", "sales": "landing", "opt": "landing", "optin": "landing", "webinar": "webinar", "ad": "ad", "ads": "ad", "email": "email", "script": "vsl"}
# Sweep 15 Dec: "How do I qualify a lead quickly?" was scored as a lead called "How" (cold, 0/100) with a reply drafted to "Hi How,".
# A short how / what / should question with no lead details in it is a question for the coach, not a lead to score.
_HOWTO_Q = re.compile(r"^\s*(?:(?:so|ok(?:ay)?|hey|hi|quick(?:\s+(?:one|question))?)[,:]?\s+)*(?:how|what|what's|whats|why|when|which|should|is|are|do|does|can\s+i|could\s+i|any\s+tips)\b", re.I)
def howto_question(text):
    t = str(text or "").strip()
    return bool(t.endswith("?") and len(t) <= 200 and "\n" not in t and ":" not in t and "@" not in t and not re.search(r"\d{5,}|https?://", t) and _HOWTO_Q.search(t))

EMAIL = re.compile(r"[\w.+-]+@[\w-]+\.[\w.-]+")

def review_kind(text):
    m = REVIEW_PASTE.match(text or "")
    if not m: return None
    body = (text or "")[m.end():]
    if len(body.split()) < 20 and not re.search(r"https?://", body): return None   # nothing pasted: let the normal planner ask / open their page
    w = m.group("what").lower().replace("-", "")
    return KIND.get(w.split()[0], "auto")

# fix5q: a lead who says 'we're a 12-person agency' / 'I run a curry house' / 'my receipts...' speaks as the owner
OWNER_RX = re.compile(r"\b(?:i run|i own|we run|we own|i'?m a (?:self-employed|sole trader|freelance)|self-employed|my (?:own )?(?:agency|business|company|firm|clinic|practice|studio|shop|restaurant|salon|gym)\b|we(?:'re| are) an? [\w -]{0,20}?(?:agency|business|company|firm|clinic|practice|studio|shop|restaurant|salon|gym)\b)")
PAIN_RX = re.compile(r"\b(?:i'?m|i am|we'?re|we are)\s+((?:working|stuck|drowning|spending|losing|burning|wasting|chasing|fixing|struggling)\b[^.\n]{4,140})|\b((?:\w+ )?takes? \d{1,2}\s?%[^.\n]{0,100})|\b(my [\w ]{2,20} (?:are|is) (?:in a shoebox|a mess|all over the place|behind)[^.\n]{0,80})", re.I)

_NAMED_LEAD = re.compile(
    r"\b(?:lead|prospect)\s*:\s*((?:DEMO\s+)?(?:Dr\.?\s+)?[A-Z][\w'’-]*(?:\s+[A-Z][\w'’-]*){0,2})", re.I)

def parse_lead(text):
    t = text or ""
    body = t.split(":", 1)[1] if ":" in t[:80] else t
    nm = re.match(r"\s*((?:DEMO\s+)?[A-Z][\w'’-]*(?:\s+[A-Z][\w'’-]*){0,2})\s*:", body)   # fix5: 'DEMO Sam: "Hi, saw your ad…"' -> DEMO Sam
    named = _NAMED_LEAD.search(t)   # t928u: "… Lead: Alex Rivera" later in the message, not the instruction "Qualify this enquiry"
    if named:
        name = named.group(1).strip()
    else:
        name = nm.group(1) if nm else (re.split(r",|\.|\bowner\b|\bfrom\b", body.strip(), maxsplit=1)[0].strip()[:60] or "New lead")
    from .recipients import invalid_name
    if invalid_name(name): name = "New lead"
    em = EMAIL.search(t)
    low = t.lower()
    from .agents.sales import money
    rev = None
    m = re.search(r"(?:revenue|turnover|making|makes|doing)\D{0,20}([£$€]?\s?[\d,.]+\s?k?)\s*(?:/|per|a)?\s*(month|mo|year|yr)?", low)
    if m: rev = m.group(0)
    spend = re.search(r"(?:spend|spends|spending|budget)\D{0,15}([£$€]?\s?[\d,.]+\s?k?)\s*(?:/|per|a)?\s*(month|mo)?", low)
    capital = "yes" if spend and money(spend.group(0)) >= 1000 else "some" if spend else ("yes" if re.search(r"\b(?:has|got) (?:the )?(?:budget|money|capital)\b", low) else "")
    timeline = "now" if re.search(r"\b(?:now|asap|this week|next week|in (?:1|2|one|two|a couple of) weeks?|immediately|ready to start)\b", low) else \
               "1-3 months" if re.search(r"\b(?:next month|in (?:1|2|3|one|two|three) months?|this quarter)\b", low) else ""
    decision = "yes" if re.search(r"\b(?:owner|founder|ceo|director|decision[- ]maker|runs the|sole)\b", low) or OWNER_RX.search(low) else "shared" if re.search(r"\b(?:partner|board|wife|husband)\b", low) else ""
    want = re.search(r"\b(?:wants?|needs?|looking for|struggl\w+ with|problem is|bottleneck is)\s+([^.\n]{4,140})", t, re.I)
    want = want or PAIN_RX.search(t)   # fix5q: 'I'm working 60-hour weeks fixing client issues' is a stated bottleneck
    answers = {"revenue": rev or (spend.group(0) if spend else ""), "capital": capital, "timeline": timeline, "decision": decision,
               "bottleneck": (next((g for g in want.groups() if g), "").strip() if want else "")}
    return {"name": name, "needs_recipient": name == "New lead" and not em, "email": em.group(0) if em else "", "source": "chat", "message": t[:1500], "answers": answers}

# ---------------------------------------------------------------- P9 addendum L4: "draft outreach to <lead>" in a member workspace
# used to fall through to the generic builders (two template documents, no draft for that lead, nothing queued). Now: one opener for
# that lead from the member's own profile (outreach_loop.draft_opener, P9 #8), held in the approval queue. Nothing is sent: the
# approval queue is the only way out, and STOP / opt-out rules still apply at approval.
OUTREACH_TO = re.compile(r"\b(?:draft|write|prepare|create)\s+(?:me\s+)?(?:an?\s+|the\s+|my\s+)?(?:first\s+|cold\s+|short\s+)?"
                         r"(?:outreach|opener|opening message|dm|message|email|cold email|intro(?:duction)?)(?:\s+(?:message|email|dm))?\s+(?:to|for)\s+(?P<who>[^\n.?!]{2,120})", re.I)

# "a UK dental implant clinic", "dentists", "gym owners": who the message is written for, not one lead's name (PR 61, section D)
_KIND = re.compile(r"(?:an?|one)\s+(?!.*\b(?:called|named)\b)|(?:[a-z0-9&/-]+\s+){0,4}(?:owners|coaches|consultants|trainers|therapists|founders|freelancers|creators|agents|realtors|lawyers|doctors|dentists|"
                   r"physios|surgeons|accountants|contractors|roofers|plumbers|builders|agencies|clinics|practices|gyms|studios|salons|shops|stores|restaurants|firms|brands|businesses|companies|startups|"
                   r"teams|leads|prospects|clients|customers|people)\b")

def outreach_target(text):
    """The lead named in a 'draft outreach to <lead>' ask, in a member workspace; None otherwise (owner workspace keeps its own route)."""
    from . import tenancy as _tn
    if not _tn.is_client() or len(text or "") > 2000: return None
    m = OUTREACH_TO.search(text or "")
    if not m: return None
    who = m.group("who").strip()
    em = EMAIL.search(who) or EMAIL.search(text or "")
    if re.match(r"(?:my|our|the|all|every|each|some|these|those|new|cold|warm)\b", who, re.I) and not em: return None   # "to my list" / "for cold leads": a system, not one lead
    if _KIND.match(who) and not em: return None
    name = re.split(r"\s+(?:about|re|regarding|who|that|at|from|on|offering|asking|saying|,)\b|[,(]", EMAIL.sub("", who), maxsplit=1)[0].strip(" -:'\"")
    name = " ".join(name.split()[:5])
    if not name and em: name = em.group(0).split("@")[0].replace(".", " ").title()
    if not name: return None
    return {"name": name[:80], "email": em.group(0) if em else "", "note": (text or "")[m.end():m.end() + 400].strip()}

def t_outreach_to(turn, sid, c, user):
    from . import outreach_loop
    tg = outreach_target(turn.user_text) or {}
    prof = outreach_loop.member_profile(user.get("username")) or {}
    # B13: the lead's stored facts (if they are already a lead) and Q4: a STOP / unsubscribed / do-not-contact person gets no draft at all
    lead = None
    if tg.get("email"): lead = db.q("SELECT * FROM leads WHERE lower(email)=lower(?) ORDER BY id DESC LIMIT 1", (tg["email"],), one=True)
    if not lead and tg.get("name"): lead = db.q("SELECT * FROM leads WHERE lower(name)=lower(?) ORDER BY id DESC LIMIT 1", (tg["name"],), one=True)
    from .api_member_areas import _blocked
    from . import optout as _oo
    why = _blocked(lead, tg.get("email") or "") if (lead or tg.get("email")) else None
    if why or _oo.mentions_optout(turn.user_text):
        turn.step(sid, label="No draft: they asked not to be contacted", status="done")
        turn.say(f"I haven't drafted anything for {tg.get('name') or tg.get('email') or 'them'}: "
                 f"{'they are marked ' + why if why else 'they asked not to be contacted'}, so nothing goes to them from here, on any channel.")
        return
    d = outreach_loop.lead_drafts(lead or {"name": tg.get("name"), "email": tg.get("email")}, prof, observation=tg.get("note") or "", days=(),
                                  label=f"Outreach draft: {tg.get('name') or tg.get('email') or 'lead'}")
    body = (d.get("opener") or "").strip()
    demo = bool(db.is_demo_db() or "/demo-" in str(db.path()))
    recipient = tg.get("email") or (lead or {}).get("email") or tg.get("name") or ""
    if not body or d.get("missing"):   # the profile lacks the offer / who it's for: ask the one question instead of queueing a generic draft
        turn.step(sid, label="Need one detail first", status="done")
        turn.say(d.get("ask") or "Before I draft this, what do you offer and who is it for? Add it in Business profile and ask again.")
        return
    channel = "email (approval needed)" if "@" in recipient else "dm (approval needed)"
    qid = db.enqueue(None, "outreach", "opener", channel, recipient, clip_words(f"First message to {tg.get('name') or recipient}", 160), body,
                     meta={"prospect_facing": True, "opener": True, "transport": "none until approved", "lead": tg, "member_profile": bool(prof),
                           "lead_id": (lead or {}).get("id"), "ai": bool(d.get("ai")), "template": bool(d.get("template")), "label": d.get("label")}, demo=demo)
    if not qid:   # c87 E-15: nothing left after the claim check
        turn.step(sid, label="Not queued", status="blocked", detail=db.NOT_QUEUED)
        turn.say(db.NOT_QUEUED + " Add a real detail about your offer or this lead and ask again.")
        return
    row = db.q("SELECT status FROM queue WHERE id=?", (qid,), one=True) or {}
    held = row.get("status") == "blocked_guardrail"
    turn.step(sid, label=f"Drafted the first message to {tg.get('name') or recipient}", status="done")
    turn.emit({"t": "card", "kind": "queue", "queued": [{"id": qid, "kind": "opener", "subject": f"First message to {tg.get('name') or recipient}"}],
               "label": "In your approval queue. Nothing is sent until you approve it." + (" A safety check is holding it until you edit it." if held else "")})
    how = ("written with AI from your own offer" + (" and what's on file for them" if lead else "") if d.get("ai")
           else f"from the built-in template, not AI ({d.get('reason') or 'AI is paused'})")
    turn.say(f"Here's a first message for {tg.get('name') or recipient}, {how}:\n\n> {body}\n\n"
             f"It's waiting in your approval queue{' (held by a safety check: edit it there first)' if held else ''}. Nothing is sent until you approve it.")

def t_qualify_lead(turn, sid, c, user):
    from .agents import sales
    from .agent import _tail, safe
    if (re.search(r"(?i)\b(?:critique|rewrite|review|rate|draft|write|improve|audit)\b", turn.user_text)
            and re.search(r"""(?i)\b(?:ads?|copy|hooks?|headlines?|scripts?|openers?)\b|["“'](?:are|do|would|have) you""", turn.user_text)):
        from . import request_scope
        return request_scope.answer(turn, "copy review", user)
    lead = parse_lead(turn.user_text)
    if (re.match(r"""[ '"“‘]*(?:are|would|do|have|can|will|could) you\b""", lead["name"], re.I)
            or not (LEAD_Q.search(turn.user_text) or lead.get("email")
                    or re.search(r"(?i)\b(?:lead|prospect|enquir\w*|inquir\w*|messaged|contacted|reached out|asked about|wrote in|interested in)\b", turn.user_text))):
        turn.say("Is this a lead you want me to save? Please share their enquiry first.")
        return {"tool": "qualify_lead", "final": True}
    lead["demo"] = 1 if (db.is_demo_db() or "/demo-" in str(db.path())) else 0
    from . import tenancy as _tn
    if _tn.is_client():   # fix6: a member's lead gets the member's own offer, price and voice, never the owner's agency house style
        from . import member_lead
        lead["_username"] = user.get("username")   # t214: the member's own offer/price from Get started + memory, not only settings
        return member_lead.t_member_lead(turn, sid, lead)
    out, rid = _tail(turn, sid, f"Qualifying {lead['name']}", sales.run, lead)
    sc = out.get("score") or {}
    tier = sc.get("tier") if isinstance(sc, dict) else out.get("tier")
    pts = sc.get("score") if isinstance(sc, dict) else sc
    lid = (db.q("SELECT id FROM leads ORDER BY id DESC LIMIT 1", one=True) or {}).get("id")
    q = db.q("SELECT id, kind, channel, subject FROM queue WHERE run_id=? ORDER BY id", (rid,)) if rid else []
    turn.step(sid, label=f"Qualified {lead['name']}: {tier} ({pts} pts)", status="done", run_id=rid)
    turn.emit({"t": "card", "kind": "lead", "lead_id": lid, "name": lead["name"], "tier": tier, "score": pts,
               "breakdown": (sc.get("breakdown") if isinstance(sc, dict) else []) or [], "queued": [{"id": r["id"], "kind": r["kind"], "subject": r["subject"]} for r in q],
               "label": "Saved to your pipeline. The reply, the call booking and the follow-ups are drafts in your approval queue; nothing is sent until you approve."})
    kinds = ", ".join(r["kind"] for r in q) or "nothing"
    missing = [k for k, v in lead["answers"].items() if not v]
    turn.say(safe(f"**{lead['name']}** is in your pipeline as a **{tier}** lead ({pts} points).\n\n"
                  f"Queued for your approval: {kinds}. " + ("A call booking with proposed slots is in there too. " if any(r['kind'] == 'booking' for r in q) else "Not booking a call yet: they don't qualify for one. ") +
                  "Nothing has been sent; approve them in your approval queue." +
                  (f"\n\nTo score them more accurately, tell me their {', '.join(missing)}." if missing else "")))
    return {"tool": "qualify_lead", "tier": tier, "final": True}

def context_only(text):
    """True when the message only tells us about the member (2+ memory facts, no request in it)."""
    from . import member_memory
    t = text or ""
    if len(t) > 700 or "?" in t or re.match(r"^\s*(?:remember|forget|note|save)\b", t, re.I) or URL_OR_ATT.search(t): return False
    if re.search(r"\b(?:build|make|write|create|draft|plan|review|find|give|show|design|generate|launch|send|book|help me|can you|could you|please)\b", t, re.I): return False
    return len(member_memory.extract(t)) >= 2
URL_OR_ATT = re.compile(r"https?://|\[Attached ", re.I)
