"""Web apps by chat (t936u): build, change, publish and take offline a member's hosted app (webapp_hosted) from plain chat.
Deterministic (no AI call, no credits). Runs early in agent.run_turn, before the site and file builders.

  "build me a web app to track clients and bookings"     -> a draft app with its own database, private link /a/<slug>/
  "add a phone field to clients" / "add a status field to leads with options new, won, lost" / "add a payments table with amount, paid"
  "remove the notes field from clients" (hidden; its data is kept) / "rename my app to Client HQ"
  "publish my app" (or "publish it" right after the app) -> public at <base>/a/<slug>/ ; "take my app offline" -> private again
  "where is my app" / "open my app"                       -> its link"""
import re

from . import webapp_hosted as H, webapp_spec as S

_BUILD = r"\b(?:build|create|make|code|develop|set up|spin up|put together|i want|i need)\b(?:\s+(?:me|us))?\s+(?:an? |the |my |our )?"
NEW = re.compile(_BUILD + r"(?:[\w'-]+ ){0,4}?(?:web ?app|webapp|crm|client portal|member portal|portal|tracker|booking system|database app|internal tool)\b"
                 r"|" + _BUILD + r"(?:[\w'-]+ ){0,4}?app\b.{0,80}?\b(?:track|manage|store|database|log ?ins?|sign[- ]?ups?|accounts?|records?|crud|backend|clients?|bookings?|leads?|orders?|invoices?|tasks?)\b", re.I | re.S)
NOT_NEW = re.compile(r"\b(?:funnel|landing page|sales page|vsl|webinar|opt-?in|ads?\b|ad creative|email sequence|thank[- ]you page|calculator|quiz|checklist|"
                     r"mobile app|ios app|android app|app store|game|website\b|web ?site|booking page)\b", re.I)
APP_REF = r"(?:(?:my|the|this|our) (?:web ?)?app|it)"
PUBLISH = re.compile(rf"^\s*(?:please\s+|can you\s+|go ahead and\s+)?(?:publish|go live with|launch|put|make)\s+{APP_REF}(?:\s+(?:live|public|online))?\s*(?:now)?[.!]?\s*$", re.I)
UNPUBLISH = re.compile(rf"^\s*(?:please\s+)?(?:unpublish|take|make|turn)\s+{APP_REF}(?:\s+(?:offline|down|private|off))?\s*(?:now)?[.!]?\s*$", re.I)
WHERE = re.compile(r"^\s*(?:where(?:'s| is)|open|show me|link to|give me the link to|what(?:'s| is) the link (?:to|for))\s+(?:my|the) (?:web ?)?app\??\s*$", re.I)
ADD_FIELD = re.compile(r"^\s*(?:please\s+|can you\s+)?add (?:an? |the |another )?(?:new )?(?P<f>[\w' -]{1,40}?)(?: (?:field|column|box))?"
                       r"(?: \((?P<t1>\w+)\)| as (?:an? )?(?P<t2>\w+)(?: field)?)? (?:to|on|in|for) (?:the |my )?(?P<e>[\w' -]{1,40}?)(?: (?:table|tab|section|list|page))?"
                       r"(?:,? with (?:the )?(?:options|choices) (?P<o>.+?))?(?: in (?:my|the) (?:web ?)?app)?[.!]?\s*$", re.I)
ADD_TABLE = re.compile(r"^\s*(?:please\s+|can you\s+)?add (?:an? |a new |another )?(?P<e>[\w' -]{1,40}?) (?:table|section|tab|list)"
                       r"(?: (?:with|that has|having) (?P<fs>.+?))?(?: (?:to|in) (?:my|the) (?:web ?)?app)?[.!]?\s*$", re.I)
DROP_FIELD = re.compile(r"^\s*(?:please\s+|can you\s+)?(?:remove|delete|drop|hide) (?:the )?(?P<f>[\w' -]{1,40}?)(?: (?:field|column|box))? from (?:the |my )?(?P<e>[\w' -]{1,40}?)"
                        r"(?: (?:table|tab|section|list|page))?(?: in (?:my|the) (?:web ?)?app)?[.!]?\s*$", re.I)
RENAME = re.compile(r"^\s*(?:please\s+)?(?:rename|call) (?:my|the|this) (?:web ?)?app (?:to )?[\"']?(?P<n>[^\"'\n]{2,60}?)[\"']?[.!]?\s*$", re.I)
MENTIONS_APP = re.compile(r"\b(?:web ?app|my app|the app|this app)\b", re.I)
TYPES = {"email": "email", "phone": "phone", "tel": "phone", "number": "number", "integer": "integer", "whole": "integer", "money": "money",
         "price": "money", "currency": "money", "date": "date", "datetime": "datetime", "time": "datetime", "url": "url", "link": "url",
         "yes/no": "boolean", "checkbox": "boolean", "boolean": "boolean", "text": "text", "notes": "longtext", "paragraph": "longtext",
         "choice": "choice", "dropdown": "choice", "select": "choice"}


def guess_type(name):
    n = name.lower()
    if re.search(r"e-?mail", n): return "email"
    if re.search(r"phone|mobile|tel\b|whatsapp", n): return "phone"
    if re.search(r"\b(?:url|website|link|site)\b", n): return "url"
    if re.search(r"price|amount|cost|fee|revenue|budget|total|value|paid amount|deposit", n): return "money"
    if re.search(r"\b(?:paid|done|active|completed|confirmed|attended|archived|vip)\b", n): return "boolean"
    if re.search(r"\b(?:at|time|starts?|ends?)\b", n) and "date" not in n: return "datetime"
    if re.search(r"date|\bon\b|birthday|deadline|due", n): return "date"
    if re.search(r"\b(?:count|qty|quantity|number of|age|sessions|seats)\b", n): return "integer"
    if re.search(r"notes?|description|details|comments?|bio|summary|message", n): return "longtext"
    return "text"


def _base():
    try:
        from . import oauth_connect
        b = (oauth_connect.public_base() or "").rstrip("/")
        return "" if re.search(r"//(?:127\.0\.0\.1|localhost)\b", b) else b   # no public URL configured: a relative link, never a localhost one
    except Exception: return ""


def _tid():
    from . import sites
    return sites._tid()


def _find_entity(spec, raw):
    w = re.sub(r"\s+", " ", (raw or "").strip().lower())
    cands = {w, w.rstrip("s"), (w[:-3] + "y") if w.endswith("ies") else w}
    for e in spec["entities"]:
        names = {e["name"], e["name"].replace("_", " "), e["label"].lower(), e["label"].lower().rstrip("s")}
        if names & cands or any(c and S.ident(c, "x") == e["name"] for c in cands if re.match(r"^[a-z][a-z0-9 _]*$", c or "")): return e
    return None


def _find_field(e, raw):
    w = (raw or "").strip().lower()
    for f in e["fields"]:
        if w in (f["name"], f["name"].replace("_", " "), f["label"].lower()): return f
    try: i = S.ident(w)
    except S.SpecError: return None
    return next((f for f in e["fields"] if f["name"] == i), None)


def _opts(raw):
    return [o.strip(" .\"'") for o in re.split(r",(?!\d{3}(?!\d))|\bor\b|\band\b|/", raw or "") if o.strip(" .\"'")][:25]


def _name_for(text, spec):
    m = re.search(r"\b(?:called|named)\s+[\"']?([A-Za-z0-9][\w &'-]{1,50}?)[\"']?(?:[.,!]|\s+(?:to|for|that|with)\b|$)", text or "")
    if m: return m.group(1).strip()
    labels = [e["label"] for e in spec["entities"]][:3]
    if not labels: return "My app"
    return (", ".join(labels[:-1]) + " & " + labels[-1] if len(labels) > 1 else labels[0]) + " app"


def _link(h): return f"{_base()}{h.url}"


def _say_built(h, edit=None):
    pub = h.meta.get("published")
    head = edit or f"I've built **{h.spec['name']}** as a web app with its own database, sign-up and sign-in."
    where = (f"It's **live** at {_link(h)}" if pub else f"Open your private draft: {_link(h)}\n\nOnly you can open it until you say **publish my app**")
    return (f"{head}\n\n{H.summary(h)}\n\n{where}. Anyone who signs up gets their own account and only sees their own records. "
            "Data you add is kept, and every change backs it up first.\n\n"
            "Change it by chat, for example: \"add a phone field to " + h.spec["entities"][0]["label"].lower() + "\", "
            "\"add a payments table with amount, paid\", or \"remove the notes field from " + h.spec["entities"][0]["label"].lower() + "\". "
            "Web apps are in Beta. This used no credits.")


def _card(turn, h):
    try: turn.emit({"t": "card", "kind": "webapp", "app": H.public(h, _base()), "label": "Web app (Beta)"})
    except Exception: pass


def _reply(turn, text, h=None):
    turn.emit({"t": "plan", "how": "webapp", "tools": []})
    if h is not None: _card(turn, h)
    turn.say(text)
    return True


# t966u: "Set up my CRM pipeline" / "Build me a CRM pipeline for my leads" ask for the sales-pipeline stages (Lead, Contacted, Call booked ...) in the
# member's CRM, not for a new hosted database app; only an explicit "web app" makes a pipeline ask a build.
PIPELINE = re.compile(r"\bpipelines?\b", re.I)
EXPLICIT_APP = re.compile(r"\bweb ?app\b|\bwebapp\b|\bdatabase app\b", re.I)


def is_new(text):
    t = (text or "").strip()
    if PIPELINE.search(t) and not EXPLICIT_APP.search(t): return False
    return bool(t and len(t) <= 2000 and NEW.search(t) and not NOT_NEW.search(t))


def chat_turn(turn, tid, user, text):
    """True when this turn was a web app build / change / publish (the reply is said). Never raises."""
    try: return _chat_turn(turn, tid, user, text)
    except (S.SpecError, H.AppError) as e:
        return _reply(turn, f"I couldn't change the app: {e}")


def _chat_turn(turn, tid, user, text):
    t = (text or "").strip()
    if not t or len(t) > 2000 or getattr(turn, "att_kinds", None): return False
    un = (user or {}).get("username") or ""
    tenant = _tid()
    here = H.for_thread(tenant, un, tid)
    cur = here or ((H.mine(tenant, un) or [None])[0] if MENTIONS_APP.search(t) else None)
    if cur and PUBLISH.match(t) and (here or MENTIONS_APP.search(t)):
        H.set_published(cur, True)
        return _reply(turn, f"**{cur.spec['name']}** is live: {_link(cur)}\n\nAnyone with the link can sign up and use it; each person only sees their own records. "
                            "Say **take my app offline** to make it private again.", cur)
    if cur and UNPUBLISH.match(t) and (here or MENTIONS_APP.search(t)):
        H.set_published(cur, False)
        return _reply(turn, f"**{cur.spec['name']}** is offline. Only you can open it now: {_link(cur)}. Its data is kept.", cur)
    if cur and WHERE.match(t):
        return _reply(turn, f"**{cur.spec['name']}** ({'live' if cur.meta.get('published') else 'private draft'}): {_link(cur)}", cur)
    if cur and (here or MENTIONS_APP.search(t)):
        r = _edit(cur, t)
        if r: return _reply(turn, _say_built(cur, r), cur)
    if is_new(t):
        try:   # 14 Dec real-user round: "do I need a CRM" and "do I need a client portal" each built a web app. A question gets the answer.
            from . import question_gate as _qg
            if _qg.coach_question(t): return False
        except Exception: pass
        try:
            from .agentpc import chat as A
            if A.enabled_for(user): return False   # the member computer builds real codebases where it is installed
        except Exception: pass
        spec = S.draft_from_text(t)
        spec["name"] = _name_for(t, spec)
        h = H.create(tenant, un, spec, thread_id=tid)
        return _reply(turn, _say_built(h), h)
    return False


def _edit(h, t):
    spec = {**h.spec, "entities": [dict(e, fields=[dict(f) for f in e["fields"]]) for e in h.spec["entities"]]}
    m = RENAME.match(t)
    if m:
        spec["name"] = m.group("n").strip(); H.update_spec(h, spec, f"renamed to {spec['name']}")
        return f"Renamed your app to **{h.spec['name']}**."
    m = DROP_FIELD.match(t)
    if m:
        e = _find_entity(spec, m.group("e"))
        if not e: return None
        f = _find_field(e, m.group("f"))
        if not f: raise H.AppError(f"{e['label']} has no field called '{m.group('f').strip()}'. It has: " + ", ".join(x["label"] for x in e["fields"]) + ".")
        if len(e["fields"]) == 1: raise H.AppError(f"{e['label']} needs at least one field.")
        e["fields"] = [x for x in e["fields"] if x is not f]; H.update_spec(h, spec, f"removed {f['label']} from {e['label']}")
        return f"Removed **{f['label']}** from **{e['label']}**. Its existing data is kept in a backup and in the database, just hidden."
    m = ADD_TABLE.match(t)
    if m and not _find_entity(spec, m.group("e")):
        try: en = S.ident(re.sub(r"s$", "", m.group("e").strip().lower()), "table name")
        except S.SpecError as x: raise H.AppError(str(x))
        names = _opts(m.group("fs")) if m.group("fs") else ["title", "notes"]
        fields = []
        for i, n in enumerate(names[:30]):
            ty = guess_type(n)
            fields.append({"name": n, "label": n[:1].upper() + n[1:], "type": ty, "required": i == 0 and ty in ("text",)})
        spec["entities"].append({"name": en, "label": m.group("e").strip()[:1].upper() + m.group("e").strip()[1:], "fields": fields})
        H.update_spec(h, spec, f"added table {en}")
        return f"Added a **{h.spec['entities'][-1]['label']}** table."
    m = ADD_FIELD.match(t)
    if m:
        e = _find_entity(spec, m.group("e"))
        if not e: return None
        raw = m.group("f").strip()
        if _find_field(e, raw): raise H.AppError(f"{e['label']} already has a '{raw}' field.")
        ty = TYPES.get((m.group("t1") or m.group("t2") or "").lower()) or guess_type(raw)
        f = {"name": raw, "label": raw[:1].upper() + raw[1:], "type": ty, "required": False}
        if m.group("o"):
            f["type"] = "choice"; f["options"] = _opts(m.group("o"))
        elif ty == "choice": raise H.AppError("Say the options too, like: add a status field to leads with options new, won, lost.")
        e["fields"].append(f); H.update_spec(h, spec, f"added {raw} to {e['label']}")
        return f"Added **{f['label']}** to **{e['label']}**" + (f" (options: {', '.join(f['options'])})" if f.get("options") else f" ({f['type']})") + "."
    return None
