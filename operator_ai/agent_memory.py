"""Business memory for the chat agent: short facts the user asks it to remember ("remember my close rate is 22%"), shared across all
their chats and fed into every build through the profile context. Private to the user; plain JSON under the data dir; the user can
list and forget them. Never stores secrets (anything key/password-like is refused)."""
import json, re, threading
from pathlib import Path
from . import config

_L = threading.Lock()
MAX = 40
SECRETY = re.compile(
    r"\b(?:(?:xai|sk|hf|pk|rk|ghp|gho)[-_][\w-]{8,}|AKIA[A-Z0-9]{12,}|Bearer\s+\S{6,})"
    r"|\b(?:password|passcode|api[ _-]?key|secret|token|(?:payment |credit |debit )?card number|payment card|credit card|debit card|cvv|pin)\b"
    r"(?:\s*[:=]\s*\S+|\s+is\s+(?!a\b|an\b|the\b|to\b|not\b)\S+|\s+(?=\S*(?:\d|[!@#$%_-]))\S{3,})", re.I)


def scope_dir(name):
    """Per-workspace folder: a client tenant's files live beside its own database, never in the owner's; the DEMO db gets its own too."""
    from . import db
    p = Path(db.path()); root = Path(config.DATA_DIR)
    base = p.parent if p.parent.resolve() != root.resolve() else root
    d = base / (name + ("_demo" if db.is_demo_db() else "")); d.mkdir(parents=True, exist_ok=True); return d
def _p(user): return scope_dir("agent_memory") / (re.sub(r"[^a-zA-Z0-9_.-]", "_", user)[:60] + ".json")
def _json_items(user):
    try: return json.loads(_p(user).read_text())
    except Exception: return []
def items(user):
    """rows(), with only the latest line where two say the same thing (lines saved before facts had keys: 22%, then "now 31%")."""
    from . import memory_facts
    return memory_facts.newest(rows(user))
def rows(user):
    """The member's 'about my business' memory (facts, preferences, goals, progress), oldest first. Durable rows in their own workspace
    database since 1 Nov (member_memory); the old JSON notes are imported once. Falls back to the JSON if the database can't be read."""
    try:
        from . import member_memory
        return list(reversed(member_memory.list_(user, member_memory.ABOUT, MAX * 10)))
    except Exception: return _json_items(user)
def add(user, fact):
    return save(user, fact).text
def save(user, fact):
    """The fact without what was asked of the assistant, saved by what it is about (items 7, 14): memory_facts.Saved."""
    fact = re.sub(r"\s+", " ", fact or "").strip().rstrip(".")
    fact = re.sub(r"^(?:this|the following|these)\s*(?:about\s+|:\s*)(?=\S)", "", fact, flags=re.I)   # "remember this about my client X: ..."
    if len(fact) < 3: raise ValueError("Nothing to remember.")
    from . import member_memory, memory_facts
    # Personal credential-management requests also stay out of explicit memory.
    if member_memory._secret(fact) or re.search(r"\b(?:change|reset|rotate|store|save)\s+(?:my|our)\s+(?:password|passcode|pin|api[_ -]?key)\b", fact, re.I):
        member_memory._audit(user, "refused_secret", "fact", '{"source": "remembered"}')
        raise ValueError("I don't store passwords, keys, card numbers or codes. Keep those in your password manager.")
    return memory_facts.save(user, fact)
def forget(user, what=None):
    from . import member_memory
    with _L:
        cur = rows(user)
        w = re.sub(r"^(?:everything|all|anything)\s+(?:you\s+know\s+)?(?:about\s+)?", "", (what or "").strip(), flags=re.I).strip(" .!?:,") if what else ""
        if what and not w: keep = []   # "forget everything"
        elif not what: keep = []
        else:
            words = [x for x in re.findall(r"[\w']+", w.lower()) if x not in _STOP]
            hit = lambda f: w.lower() in f.lower() or (words and all(x in re.findall(r"[\w']+", f.lower()) for x in words))
            from . import memory_facts as _mf
            gone = {k for x in cur if hit(x["fact"]) for k in [x.get("key") or _mf.own_key(x["fact"])] if k}   # an older line about the same thing never comes back
            keep = [x for x in cur if not hit(x["fact"]) and (x.get("key") or _mf.own_key(x["fact"])) not in gone]
        ids = {x.get("id") for x in keep}
        for x in cur:
            if x.get("id") not in ids: member_memory.delete(user, x["id"])
    return len(cur) - len(keep)
def context(user, limit=600, subject=None):
    from . import memory_facts
    from .client_memory import active_facts
    scoped = active_facts(user)
    if scoped is not None:
        return "; ".join(scoped.values())[:limit]
    out, n = [], 0
    rows = items(user)
    if subject:
        key = memory_facts.canon(subject)
        rows = [x for x in rows if memory_facts.canon(memory_facts.client_of(x)) == key]
    else:
        rows = memory_facts.own(rows)
    for x in reversed(rows):   # a client's figures are never the member's own (items 14, 15)
        if n + len(x["fact"]) > limit: break
        f = memory_facts.cut(x["fact"])[0] or x["fact"]   # lines saved with an instruction in them (item 7) are read without it
        out.append(f); n += len(f) + 2
    return "; ".join(reversed(out))

# ---- recall: saved facts are used in ANY chat when they're relevant (31 Oct) ----
_STOP = set("a an the and or but of to in on at for with by from is are was were be been am do does did my our your me we i you it its this that these those "
            "what whats which who how much many where when why can could would should will shall about around roughly approx approximately just really "
            "tell know give show remind us there their them they he she his her have has had not no yes so if then than also".split())
_SYN = {"leads": "lead", "closing": "close", "closes": "close", "closed": "close", "conversion": "convert", "converts": "convert", "converting": "convert",
        "clients": "client", "customers": "client", "customer": "client", "students": "client", "prices": "price", "pricing": "price", "costs": "price", "cost": "price",
        "sources": "source", "channels": "source", "channel": "source", "ads": "ad", "calls": "call", "booked": "book", "booking": "book", "bookings": "book",
        "revenue": "revenue", "sales": "sale", "offers": "offer", "rates": "rate", "percentage": "rate", "audiences": "audience", "niches": "niche"}

def _toks(s):
    out = []
    for w in re.findall(r"[a-z0-9%£$€]+", (s or "").lower().replace("what's", "what")):
        w = _SYN.get(w, w)
        if len(w) > 4 and w.endswith("s") and not w.endswith("ss"): w = w[:-1]
        if w not in _STOP and len(w) > 1: out.append(w)
    return out

def _clauses(fact):
    parts = [p.strip(" ,;.") for p in re.split(r";|,\s+(?=my |our |i |we )|\s+and\s+(?=my |our |i |we |the )", fact, flags=re.I)]
    return [p for p in parts if len(p) > 3] or [fact]

def relevant(user, text, k=4, min_hits=1):
    """Saved facts that share real words with the message, best first. Each item: {'fact', 'hits', 'clauses': [best matching clause(s)]}."""
    from . import member_context, member_memory
    if member_context.FOR_CLIENT.get() or member_memory.scenario(text): return []
    q = set(_toks(text))
    if not q: return []
    out = []
    from . import memory_facts
    for x in memory_facts.own(items(user)):
        f = x["fact"]; hits = len(q & set(_toks(f)))
        if hits < min_hits: continue
        cl = sorted(((len(q & set(_toks(c))), c) for c in _clauses(f)), key=lambda t: -t[0])
        best = [c for h, c in cl if h and h == cl[0][0]] or [f]
        out.append({"fact": f, "hits": hits, "clauses": best, "at": x.get("at", 0), "id": x.get("id"), "provenance": x.get("provenance")})
    out.sort(key=lambda r: (-r["hits"], -r["at"]))
    return out[:k]

_YOU = [(r"\bmy\b", "your"), (r"\bMy\b", "Your"), (r"\bour\b", "your"), (r"\bOur\b", "Your"), (r"\bI'm\b", "you're"), (r"\bI am\b", "you are"),
        (r"\bI've\b", "you've"), (r"\bI\b", "you"), (r"\bme\b", "you"), (r"\bwe're\b", "you're"), (r"\bwe\b", "you"), (r"\bWe\b", "You"), (r"\bmine\b", "yours")]
def as_you(fact):
    for a, b in _YOU: fact = re.sub(a, b, fact)
    return fact

ASK_MINE = re.compile(r"^\s*(?:(?:(?:whats|what|which|where|who|whens|when)(?:'s|’s| is| are| was| were| does| do| did)?|how (?:much|many|big|long))\b.{0,40}?\b(?:my|our)\b|(?:do|did) (?:you|u) (?:know|remember)\b.{0,40}?\b(?:my|our)\b|(?:remind me|tell me)\b.{0,30}?\b(?:my|our)\b)", re.I)
def direct(user, text):
    """A short 'what's my X?' question that a saved fact answers outright. Returns (answer_sentence, facts) or None."""
    t = (text or "").strip()
    if len(t) > 140 or not ASK_MINE.search(t): return None
    from . import chat_capture
    if chat_capture.compound_recall(t) or len(chat_capture._asked_fields(t)) > 1:
        return None
    q = set(_toks(t))
    rel = relevant(user, t, k=3, min_hits=1)
    if not rel or not q: return None
    top = rel[0]
    # most of the question's content words must be covered (so 'what's my best ad angle?' doesn't get answered with the close rate)
    if top["hits"] < max(1, round(len(q) * 0.6)): return None
    lines = []
    for r in rel:
        if r["hits"] < top["hits"]: break
        for c in r["clauses"]:
            c = as_you(c)
            if c not in lines: lines.append(c)
    return "; ".join(lines[:3]), [r["fact"] for r in rel]

# QA batch 1 (8 Dec): the saved profile bled into unrelated answers ("how do i cancel" got show-rate coaching; a LinkedIn post "about my
# barbershop" was written about coaches and webinars). Saved info is background: it is left out when the message is about the app or
# the account, or names a business the saved info does not mention, and otherwise carries a line saying how it may be used.
_ACCOUNT_Q = re.compile(r"\b(?:cancel\w*|refund\w*|subscription|billing|invoice|credits?|top[\s-]?up|password|log\s*in|sign\s*in|2fa|two[\s-]factor|"
                        r"(?:dis)?connect\w*|export\w*|delete\s+my|my\s+account|my\s+plan|this\s+app|the\s+app)\b", re.I)
_OTHER_BIZ = re.compile(r"\b(?:my|our|a|an)\s+((?:[a-z&'-]+\s+){0,3}?)(business|agency|clinic|studio|shop|company|firm|practice|team|gym|spa|salon|store|"
                        r"brand|school|academy|installer|barbershop|restaurant|cafe|bakery)\b", re.I)
_BIZ_STOP = {"own", "new", "small", "little", "local", "online", "first", "main", "whole", "entire", "current", "old", "other", "next", "coaching"}
SCOPE_NOTE = (" (HOW TO USE THIS: background only. Answer the question that was asked. Use a saved fact only where it directly helps answer it; "
              "never steer the answer to a saved problem the question did not raise, and if the question is about a different business, offer or "
              "price, answer for that one.)")

def scoped(block, text):
    """The memory block as it may be used for this message: '' when it does not apply, else the block plus the scope note."""
    b = block or ""
    if not b.strip(): return b
    t = str(text or "")
    try:
        protected = []
        standing = False
        for line in b.splitlines():
            if line.startswith("MEMBER RULES"): standing = True
            elif line and not line.startswith("- "): standing = False
            if standing: protected.append(line)
        rules = "\n".join(protected)
        from . import offer_scope, gen_guard
        if offer_scope.unrelated(t):
            return rules
        if offer_scope.specific(t):
            # Independent preferences and goals survive a change of business.
            b = "\n".join(line for line in b.splitlines() if line in protected or not gen_guard.foreign_niches(line, t))
        protected.extend(line for line in b.splitlines() if line not in protected
                         and ("[goal]" in line or "[preference]" in line) and not gen_guard.foreign_niches(line, t))
        rules = "\n".join(protected)
        # A price or isolated funnel rate without an offer does not identify the subject of a title.
        # Keep the full core in context_for and never drop standing constraints.
        if (re.search(r"(?i)\b(?:titles?|headlines?|subject lines?|taglines?)\b", t)
                and not re.search(r"(?i)\b(?:cost|pricing|price|charge|investment|conversion|rates?|opt[- ]?ins?|metrics?)\b|[£$€%]", t)):
            entries = [line for line in b.splitlines() if line.startswith("- ") and line not in protected]
            if entries and all(re.match(r"(?i)- \[fact\] (?:(?:our|my) )?(?:price|(?:close|show|opt[- ]?in) rate)\b", line) for line in entries):
                return rules
        low = b.lower()
        for m in _OTHER_BIZ.finditer(t):
            quals = [w for w in re.findall(r"[a-z]{3,}", m.group(1).lower()) if w not in _BIZ_STOP]
            kind = m.group(2).lower()
            words = quals or ([] if kind in ("business", "company", "team", "brand") else [kind])   # "web design agency": the words that say which one
            if words and not any(re.search(r"\b"+re.escape(w)+r"\b",low) for w in words): return rules   # "my barbershop" when the saved info is about an AI agency
    except Exception: return b
    return b if SCOPE_NOTE in b else b + SCOPE_NOTE

def context_for(user, text, k=4, tid=None, limit=1600):
    """Profile-to-generator interface (pkg20): {'block': <exactly what block() returns>, 'ids': [member_memory row ids + 'client:...' ids used]}
    so a generator can log which memories shaped an answer. Deleted / superseded rows never appear (member_memory.list_ returns live rows only)."""
    cb, ids, cons, prov = "", [], [], []
    try:
        from . import client_memory
        cx = client_memory.context_for(user, text); cb = cx["block"]; ids += cx["ids"]
    except Exception: cb = ""
    try:
        from . import member_memory
        mx = member_memory.context_for(user, text, tid, limit); mb = mx["block"]; ids += mx["ids"]   # rules, past chats, coaching, deliverables, goals, preferences (bounded)
        cons, prov = list(mx.get("constraints") or []), list(mx.get("provenance") or [])
    except Exception: mb = ""
    try:   # item 14: what the member told us about the client this message names, and about no other client
        from . import member_context, memory_facts
        fb = "" if member_context.FOR_CLIENT.get() else memory_facts.block(user, text)
        if fb: cb = (cb + "\n" if cb else "") + fb
    except Exception: pass
    if mb: cb = (cb + "\n" if cb else "") + mb
    rel = [r for r in relevant(user, text, k=k) if r["fact"] not in cons]   # a rule already listed under MEMBER RULES is not repeated
    try:   # live 300: a saved problem ("What feels stuck: ...") is context only for a question about it
        from . import member_memory as _mmb
        rel = [r for r in rel if _mmb.bears_on(r["fact"], text)]
    except Exception: pass
    from . import offer_scope
    if offer_scope.unrelated(text):
        return {"block": mb, "ids": mx["ids"] if mb else [], "constraints": cons, "provenance": prov} if mb else {"block": "", "ids": []}
    if offer_scope.specific(text):
        rel = [r for r in rel if offer_scope.matches_topic(text, r["fact"])]
    if not rel: return {"block": cb, "ids": ids, **({"constraints": cons, "provenance": prov} if (cons or prov) else {})}
    ids += [r["id"] for r in rel if r.get("id") is not None and r["id"] not in ids]
    prov += [{"id": r.get("id"), "kind": "fact", **{x: (r.get("provenance") or {}).get(x) for x in ("source", "timestamp", "version", "thread")}} for r in rel if r.get("id") is not None]
    return {"block": (cb + "\n" if cb else "") + "SAVED BUSINESS INFO (the user told you this earlier; it's true for their business; when you use it, say 'from your saved business info', no [S] ref): " +
            " | ".join(r["fact"] for r in rel), "ids": ids, "constraints": cons, "provenance": prov}

def block(user, text, k=4):
    """Prompt block for LLM calls: the saved facts relevant to this message (empty string if none), plus the profile of any client
    the message mentions (client_memory: per user, per workspace)."""
    return scoped(context_for(user, text, k=k)["block"], text)
