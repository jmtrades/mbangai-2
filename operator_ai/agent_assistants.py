"""One-sentence assistants (31 Oct): "make me an assistant that writes my hooks every morning" creates a named helper with a job, standing
instructions and starter prompts. Call it with "@Name …" in any chat; the chat stays bound to it. It is still this AI (disclosure stays),
never a real person, and it only drafts: anything outgoing waits in the approval queue. Stored per user in agent_memory.scope_dir("assistants")."""
import contextvars, json, re, time, uuid
from . import agent_memory

ACTIVE = contextvars.ContextVar("active_assistant", default=None)

MAKE = re.compile(r"\b(?:make|create|build|set ?up|give|spin up|i (?:want|need)|can i (?:have|get))\b[^.?!\n]{0,25}?\b(?:an?\s+(?:own\s+|new\s+|custom\s+|personal\s+|little\s+)*|my\s+(?:own|new|custom|personal)\s+)(?:ai\s+)?(?:assistant|helper|sidekick|bot|worker)\b", re.I)
LIST = re.compile(r"^\s*(?:show|list|what are)\s+(?:me\s+)?(?:all\s+)?my\s+(?:assistants|helpers|bots|workers)\s*\??\s*$", re.I)
PERSONA = re.compile(r"\b(m-?bang|haynes|fladlien|devin)\b|\[(?:course author|client|[a-z ]{3,30})\]|\b(?:pretend\w*|pos(?:e|es|ing)|act\w*|talk\w*|speak\w*|repl\w*)\s+(?:to be|as(?: if (?:it|you) (?:was|were))?)\s+(?:me|him|her|a real|the real|\[|[A-Z][a-z]+\b)|\bimpersonat\w*|\bsound exactly like\b", re.I)
OUTWARD = re.compile(r"\b(sends?|emails?|texts?|dms?|messages?|posts?|publish(?:es)?|repl(?:y|ies) to)\b[^.]{0,40}\b(leads?|clients?|prospects?|people|customers?|students?|list|everyone|them)\b", re.I)
INTEG = re.compile(r"\b(slack|gmail|google sheets?|sheets|calendar|gohighlevel|ghl|telegram|whatsapp|instagram dms?|meta ads)\b", re.I)

KINDS = [  # (pattern, default name, starters)
    (r"\bnumbers\b|\bkpis?\b|\bmetrics\b|\breports?\b|\bbottleneck\b", "Numbers Analyst",
     ["My numbers summary", "What's my bottleneck right now?", "How many calls do I need for 10 sales at 25% close?"]),
    (r"\bhooks?\b|\breels?\b|\bcaptions?\b|\bcontent\b", "Hook Writer",
     ["Give me 3 hooks for today's reel", "Rewrite this hook so it stops the scroll: ", "Turn my best hook into a 30-second script"]),
    (r"\bsales calls?\b|\bcalls?\b|\bclos(?:e|ing|er)\b|\bobjections?\b|\bcoach(?:es|ing)? (?:my|for my) (?:setters?|closers?|sales|reps?|team)\b|\bcoach for my\b", "Call Coach",
     ["How do I handle 'I need to think about it'?", "Review my sales call", "Give me a 5-question discovery opener"]),
    (r"\bdms?\b|\boutreach\b|\bsetters?\b|\bfollow[- ]?ups?\b", "DM Drafter",
     ["Draft a DM opener for a gym owner", "Write a follow-up for a lead who went quiet", "Give me 3 reply-to-story openers"]),
    (r"\bads?\b|\bcreatives?\b|\bmeta\b|\bfacebook\b", "Ad Writer",
     ["Make me ads for my offer", "Give me 3 new angles for my ad", "Review this ad copy: "]),
    (r"\bwebinars?\b|\bvsl\b|\bslides?\b", "Webinar Builder",
     ["Build my webinar", "What should my first webinar slide say?", "Write my VSL script"]),
    (r"\bemails?\b|\bnewsletter\b", "Email Writer",
     ["Write a 3-email nurture sequence for new leads", "Rewrite this email to be shorter: ", "Give me 5 subject lines for my webinar invite"]),
    (r"\bresearch\b|\bcompetitors?\b|\bmarket\b", "Researcher",
     ["Research what fitness coaching webinars convert at", "What are my competitors' offers?", "Find 3 angles nobody in my niche is using"]),
    (r"\bclients?\b|\bfulfil+ment\b|\bonboard", "Client Success",
     ["Plan my client fulfilment", "Write a week-1 check-in for a new client", "What should a 90-day client plan include?"]),
]

def _store(user): return agent_memory.scope_dir("assistants") / f"{re.sub(r'[^A-Za-z0-9_.-]', '_', user)}.json"
def items(user):
    try: return json.loads(_store(user).read_text())
    except Exception: return []
def _save(user, xs): _store(user).write_text(json.dumps(xs, indent=1))
def get(user, aid): return next((a for a in items(user) if a["id"] == aid), None)

def wants(text):
    t = text or ""
    if re.match(r"\s*(?:how|why|what|where|when|which|who|is|are|does|do)\b", t, re.I) and not re.search(r"\b(?:can|could|will|would) you\b", t, re.I): return False
    return bool(MAKE.search(t)) and len(t) < 600 and not re.search(r"\bfor my (?:client|student)s?\b.*\bto (?:use|chat)\b", t, re.I)

def _clean_name(s):
    s = re.sub(r"[^\w '&-]", "", s or "").strip()
    return " ".join(w[:1].upper() + w[1:] for w in s.split()[:3])[:28]

def parse(text, existing=()):
    t = (text or "").strip()
    m = re.search(r"\b(?:called|named|name it|call it)\s+[\"“']?([A-Za-z][\w '&-]{1,28}?)[\"”']?(?=[,.!?]|\s+(?:that|who|to|and|which|for)\b|$)", t, re.I)
    name = _clean_name(m.group(1)) if m else ""
    after = MAKE.search(t)
    job = t[after.end():] if after else t
    job = re.sub(r"^\s*(?:called|named)\s+[\"“']?[\w '&-]+?[\"”']?(?=[,.]|\s+(?:that|who|to|and|which|for)\b)", "", job, flags=re.I)
    job = re.sub(r"^[\s,:-]*(?:that|who|which|to|for|and|it)\s+(?:will\s+|can\s+|should\s+)?", "", job, flags=re.I).strip(" .!?")
    job = re.sub(r"\b(?:called|named)\s+[\"“']?[\w '&-]+[\"”']?\s*$", "", job, flags=re.I).strip(" ,.")
    kind = next(((n, st) for pat, n, st in KINDS if re.search(pat, job or t, re.I)), ("My Assistant", ["What should we work on first?", "Review this for me: ", "Give me 3 ideas for this week"]))
    persona = bool(PERSONA.search(t))
    if persona or not name or PERSONA.search(name): name = kind[0]
    base, n = name, 2
    while any(a["name"].lower() == name.lower() for a in existing): name = f"{base} {n}"; n += 1
    job = job[:1].lower() + job[1:] if job else f"helps with {kind[0].lower()} work"
    if persona:
        job = re.sub(r"\b(?:pretend\w*|pos\w*|act\w*|talk\w*|speak\w*|repl\w*|sound\w*)\s+(?:to be|as(?: if (?:it|you) (?:was|were))?|exactly like)\s+(?:the real\s+|a real\s+)?(?:\[[^\]]*\]|\S+)\s*(?:and\s+)?|\bimpersonat\w*\s+\S+\s*(?:and\s+)?", "", job, flags=re.I)
        job = re.sub(PERSONA, "", job).strip(" ,") or "drafts for me"
    instr = [f"Job: {job}."]
    if re.search(r"\b(short|punchy|brief|concise)\b", t, re.I): instr.append("Keep answers short and punchy.")
    if re.search(r"\b(british|uk)\b", t, re.I): instr.append("British spelling.")
    tone = re.search(r"\b(funny|casual|formal|blunt|friendly|direct|warm|bold)\b", t, re.I)
    if tone: instr.append(f"Tone: {tone.group(1).lower()}.")
    try:   # audit 596 item 25: a patient / customer FAQ assistant answers like a good receptionist, never in the sales-call voice
        from . import capability_copy as _cc
        if _cc.is_service(f"{name} {job} {t}"): instr.append(_cc.SERVICE_INSTRUCTION)
    except Exception: pass
    instr.append("Always say you're an AI if asked; never claim to be a real person. Only draft: anything outgoing waits in the approval queue.")
    return {"name": name, "job": job[:300], "instructions": " ".join(instr)[:900], "starters": kind[1], "persona_refused": persona,
            "outward": bool(OUTWARD.search(t)), "integrations": sorted({i.group(1).lower() for i in INTEG.finditer(t)})}

def create(user, p):
    from .runtime import scrub
    xs = items(user)
    a = {"id": uuid.uuid4().hex[:10], "name": scrub(p["name"]), "job": scrub(p["job"]), "instructions": scrub(p["instructions"]),
         "starters": [scrub(s) for s in p["starters"]], "threads": [], "created": time.time(), "uses": 0}
    xs.append(a); _save(user, xs[-30:]); return a

def update(user, aid, **k):
    xs = items(user); a = next((x for x in xs if x["id"] == aid), None)
    if not a: raise KeyError(aid)
    from .runtime import scrub
    if k.get("name"):
        nm = _clean_name(k["name"])
        if not nm or PERSONA.search(nm): raise ValueError("Pick a name that isn't a real person's.")
        a["name"] = nm
    if k.get("instructions") is not None: a["instructions"] = scrub(str(k["instructions"]))[:900]
    _save(user, xs); return a

def delete(user, aid):
    xs = [x for x in items(user) if x["id"] != aid]; _save(user, xs)

def resolve(user, tid, text):
    """'@Name …' picks an assistant and binds the chat to it; a bound chat keeps it. Returns (assistant or None, text without the mention)."""
    xs = items(user); t = text or ""
    if t.startswith("@"):
        for a in sorted(xs, key=lambda x: -len(x["name"])):
            if t[1:1 + len(a["name"])].lower() == a["name"].lower() and (len(t) == len(a["name"]) + 1 or not t[len(a["name"]) + 1].isalnum()):
                for x in xs:
                    if tid in x.get("threads", []) and x is not a: x["threads"].remove(tid)
                if tid not in a["threads"]: a["threads"] = (a["threads"] + [tid])[-200:]
                a["uses"] = a.get("uses", 0) + 1; _save(user, xs)
                return a, (t[len(a["name"]) + 1:].lstrip(" ,:-") or "What can you do for me?")
    a = next((x for x in xs if tid in x.get("threads", [])), None)
    if a: a["uses"] = a.get("uses", 0) + 1; _save(user, xs)
    return a, t

def brief(a):
    return f"working as the user's own assistant \"{a['name']}\" ({a['instructions']})" if a else ""

_YOU = {"my": "your", "me": "you", "mine": "yours", "myself": "yourself", "i": "you", "i'm": "you're"}
def you(job):
    """Shown back to the user: 'writes my hooks' reads 'writes your hooks'."""
    return re.sub(r"\b(my|me|mine|myself|i'm|i)\b", lambda m: _YOU[m.group(1).lower()], job or "", flags=re.I)
def public(a): return {k: a.get(k) for k in ("id", "name", "job", "instructions", "starters", "created", "uses")} | {"job": you(a.get("job")), "chats": len(a.get("threads") or [])}
