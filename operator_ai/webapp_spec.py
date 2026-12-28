"""Web app builder (webapps-domains, 3 Dec 2026): the app spec a member's ask turns into, and its validation.

A spec is plain data, never code:
    {"name": "Client tracker", "auth": true,
     "entities": [{"name": "client", "label": "Clients", "fields": [
         {"name": "full_name", "type": "text", "required": true},
         {"name": "email", "type": "email", "unique": true},
         {"name": "stage", "type": "choice", "options": ["lead", "call booked", "client"]}]}]}

Every identifier is normalised to snake_case and checked against a strict allowlist pattern before it ever reaches SQL or JS,
so the generator (webapp_codegen) and the preview (webapp_preview) can only ever interpolate names that passed here.
Limits keep a generated app small enough to preview on the shared web container without touching its memory budget."""
import re

FIELD_TYPES = ("text", "longtext", "integer", "number", "money", "boolean", "date", "datetime", "email", "url", "phone", "choice")
IDENT = re.compile(r"^[a-z][a-z0-9_]{0,39}$")
RESERVED = {"id", "owner_id", "created_at", "updated_at", "users", "sessions", "user", "session", "app_meta", "rowid", "oid",
            "select", "from", "where", "table", "index", "order", "group", "limit", "offset", "insert", "update", "delete", "drop",
            "create", "alter", "join", "union", "values", "default", "null", "not", "and", "or", "check", "primary", "key",
            "references", "transaction", "auth", "api", "constructor", "prototype", "__proto__"}
MAX_ENTITIES, MAX_FIELDS, MAX_OPTIONS, MAX_TEXT = 12, 30, 25, 120


class SpecError(ValueError):
    pass


from .display_clip import clip

def ident(raw, what="name"):
    s = re.sub(r"[^a-z0-9]+", "_", str(raw or "").strip().lower()).strip("_")
    if s and s[0].isdigit(): s = "f_" + s
    s = s[:40].rstrip("_")
    if not IDENT.match(s or ""): raise SpecError(f"'{str(raw)[:40]}' can't be used as a {what}. Use letters, numbers and spaces.")
    if s in RESERVED or s.startswith("sqlite_"): raise SpecError(f"'{s}' is a reserved word, so it can't be a {what}. Pick another name.")
    return s


def _label(raw, fallback):
    s = re.sub(r"[\x00-\x1f<>\"`]", "", str(raw or "")).strip()[:MAX_TEXT]
    return s or fallback.replace("_", " ").capitalize()


def _plural(s): return s if s.endswith("s") else (s[:-1] + "ies" if s.endswith("y") and s[-2:-1] not in "aeiou" else s + "s")


def validate(spec):
    """Return a clean, normalised copy of the spec or raise SpecError with a plain-language reason."""
    if not isinstance(spec, dict): raise SpecError("The app description must be an object with a name and a list of things to store.")
    name = _label(spec.get("name"), "My app")
    ents = spec.get("entities")
    if not isinstance(ents, list) or not ents: raise SpecError("Tell me at least one thing the app should store, like clients or bookings.")
    if len(ents) > MAX_ENTITIES: raise SpecError(f"An app can store up to {MAX_ENTITIES} kinds of thing for now.")
    out, seen = [], set()
    for e in ents:
        if not isinstance(e, dict): raise SpecError("Each thing to store needs a name and fields.")
        en = ident(e.get("name"), "table name")
        if en in seen: raise SpecError(f"'{en}' is listed twice.")
        seen.add(en)
        fields = e.get("fields") or []
        if not isinstance(fields, list): raise SpecError(f"Fields for '{en}' must be a list.")
        if len(fields) > MAX_FIELDS: raise SpecError(f"'{en}' can have up to {MAX_FIELDS} fields for now.")
        fs, fseen = [], set()
        for f in fields or [{"name": "name", "type": "text", "required": True}]:
            if isinstance(f, str): f = {"name": f}
            if not isinstance(f, dict): raise SpecError(f"A field in '{en}' isn't readable.")
            fn = ident(f.get("name"), "field name")
            if fn in fseen: raise SpecError(f"'{en}.{fn}' is listed twice.")
            fseen.add(fn)
            ft = str(f.get("type") or "text").strip().lower()
            if ft not in FIELD_TYPES: raise SpecError(f"'{en}.{fn}' has type '{ft[:20]}'. Use one of: {', '.join(FIELD_TYPES)}.")
            clean = {"name": fn, "label": _label(f.get("label"), fn), "type": ft, "required": bool(f.get("required")), "unique": bool(f.get("unique"))}
            if ft == "choice":
                opts = [re.sub(r"[\x00-\x1f]", "", str(o)).strip()[:60] for o in (f.get("options") or [])]
                opts = list(dict.fromkeys(o for o in opts if o))
                if not opts or len(opts) > MAX_OPTIONS: raise SpecError(f"'{en}.{fn}' needs between 1 and {MAX_OPTIONS} options.")
                clean["options"] = opts
            fs.append(clean)
        if not fs: fs = [{"name": "name", "label": "Name", "type": "text", "required": True, "unique": False}]
        out.append({"name": en, "label": _label(e.get("label"), _plural(en)), "fields": fs,
                    "public_read": bool(e.get("public_read"))})
    return {"name": name, "auth": spec.get("auth", True) is not False, "entities": out, "version": 1}


_STOP = {"a", "an", "the", "app", "web", "website", "site", "system", "tool", "portal", "dashboard", "simple", "full", "my", "our",
         "me", "for", "to", "track", "manage", "store", "keep", "with", "and", "of", "that", "build", "make", "create", "please", "database",
         "field", "fields", "column", "columns", "tracker", "trackers"}
_FIELD_HINTS = {
    "client": [("full_name", "text", True), ("email", "email", False), ("phone", "phone", False), ("notes", "longtext", False)],
    "lead": [("full_name", "text", True), ("email", "email", False), ("phone", "phone", False),
             ("source", "choice", False, ["ad", "referral", "social post", "website", "message", "other"]),
             ("stage", "choice", False, ["new", "contacted", "call booked", "won", "lost"]),
             ("next_follow_up", "date", False), ("notes", "longtext", False)],
    "booking": [("title", "text", True), ("starts_at", "datetime", True), ("notes", "longtext", False)],
    "appointment": [("title", "text", True), ("starts_at", "datetime", True), ("notes", "longtext", False)],
    "order": [("reference", "text", True), ("amount", "money", False), ("paid", "boolean", False)],
    "product": [("title", "text", True), ("price", "money", False), ("description", "longtext", False)],
    "invoice": [("reference", "text", True), ("amount", "money", True), ("due_on", "date", False), ("paid", "boolean", False)],
    "task": [("title", "text", True), ("due_on", "date", False), ("done", "boolean", False)],
    "note": [("title", "text", True), ("body", "longtext", False)],
}


_STATUS_OPTS = ["new", "contacted", "call booked", "won", "lost"]


def _named_fields(text):
    """Fields the member listed after a colon or 'with fields' ("... leads: name, email, status, next follow-up date") -> field dicts,
    typed from the name. [] when fewer than two are listed or one can't be a field name."""
    m = re.search(r"(?::|\bwith\s+(?:the\s+)?(?:fields?|columns?)\b\s*:?)\s*([^\n.?!:;]{3,300})", str(text or ""), re.I)
    if not m: return []
    parts = [re.sub(r"^\s*(?:and|a|an|the|their|its)\s+", "", x, flags=re.I).strip(" -") for x in re.split(r",(?!\d{3}(?!\d))|\band\b|/|\+", m.group(1))]
    parts = [x for x in parts if x]
    if not 2 <= len(parts) <= MAX_FIELDS or any(len(x) > 40 or len(x.split()) > 5 for x in parts): return []
    from .webapp_chat import guess_type
    out, seen = [], set()
    for i, raw in enumerate(parts):
        n = raw.lower()
        try: fn = ident("full_name" if n in ("name", "full name") else raw, "field name")
        except SpecError: return []
        if fn in seen: continue
        seen.add(fn)
        ty = guess_type(raw)
        f = {"name": fn, "label": raw[:1].upper() + raw[1:], "type": ty, "required": i == 0}
        if fn in ("status", "stage"): f.update(type="choice", options=_STATUS_OPTS)
        out.append(f)
    return out


def draft_from_text(text):
    """Offline first draft from a plain ask ("an app to track clients, bookings and invoices"). The member edits it before preview."""
    t = str(text or "").lower()
    m = re.search(r"(?:track|manage|store|for|with|of|keeps?)\s+([a-z ,&/-]+)", t)
    words = re.split(r"[,&/]| and ", m.group(1) if m else t)
    ents = []
    for w in words:
        toks = [x for x in re.findall(r"[a-z]+", w) if x not in _STOP]
        if not toks: continue
        base = toks[-1]
        base = base[:-3] + "y" if base.endswith("ies") else (base[:-1] if base.endswith("s") and not base.endswith("ss") else base)
        if base in _STOP or len(base) < 3 or base in (x["name"] for x in ents): continue
        hints = _FIELD_HINTS.get(base, [("title", "text", True), ("notes", "longtext", False)])
        fields = [{"name": h[0], "type": h[1], "required": h[2], **({"options": h[3]} if len(h) > 3 else {})} for h in hints]
        try: ents.append({"name": ident(base), "fields": fields})
        except SpecError: continue
        if len(ents) >= 6: break
    if not ents: ents = [{"name": "item", "fields": [{"name": "title", "type": "text", "required": True}, {"name": "notes", "type": "longtext"}]}]
    named = _named_fields(text)
    if named and len(ents) == 1: ents[0]["fields"] = named   # t984u live: "...track my gym leads: name, email, status, next follow-up date" gets those fields
    title = clip(re.sub(r"\s+", " ", str(text or "")).strip(),60) or "My app"
    return validate({"name": title[0].upper() + title[1:], "auth": True, "entities": ents})
