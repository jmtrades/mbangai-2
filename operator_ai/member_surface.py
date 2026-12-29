"""LAUNCH_TODAY L-07 (NEW-21 / LB-13 / LB-02 / LP2-09): the member-safe view of every member API response.

Member workspaces (buyer tenants, tenancy.is_client()) never see internal labels, switch names, provider names or stack traces. The
sources were fixed where they were found (coach plan steps, ledger wording, Workspace / KbImport copy, /api/config); this layer is the
backstop on the way out, so a string added later in some route can't leak the same way. Owner workspaces are untouched: owner routes
keep their internal fields.

  - keys dropped: llm_concurrency, live_*_enabled, and any key whose value is an OPERATOR_* switch name ("flag": "OPERATOR_...")
  - text rewritten in every string value: MOCK -> practice mode, uncollected -> Not charged, OPERATOR_* / live_*_enabled -> a neutral
    phrase, BM25 / RRF / SSRF / embeddings jargon -> plain words, provider names -> neutral, internal job ids (ap.j.*) removed, stack
    traces -> "Something went wrong"."""
import json, re

DROP_KEY = re.compile(r"^(?:llm_concurrency|live_[a-z_]+_enabled)$")
_SWITCH = re.compile(r"^OPERATOR_[A-Z0-9_]+$")

_RULES = [
    (re.compile(r"Traceback \(most recent call last\):.*", re.S), "Something went wrong. Nothing was charged; please try again."),
    (re.compile(r"File \"[^\"]+\.py\", line \d+[^\n]*"), ""),
    (re.compile(r"\(?\buncollected\s+([\d.]+)\s*:\s*balance empty\)?", re.I), r"(Not charged: balance was empty, \1 credits)"),
    (re.compile(r"\bMOCK\s+(\w+)\s+delivery only\b"), r"Practice mode: \1 messages are not sent"),
    (re.compile(r"\bTemplate(?:\s+fallback)?\s*\(AI unavailable\)\.?\s*", re.I), ""),   # C-04
    (re.compile(r"\bCRM hand-off needs GHL agency or sub-account admin login\b\.?"), "Connect your CRM to hand off attendees."),   # C-04
    (re.compile(r"\b(?:practice_)?mock_delivered\b|\bdelivered_mock\b"), "practice sends"),   # C-15
    (re.compile(r"\bMOCK\b"), "practice mode"),
    (re.compile(r"(?<![-\w])mock(?![-\w])", re.I), "practice"),   # C-15: "mode": "mock" and lower-case labels; "mock-up" stays
    (re.compile(r"\b(?:owner\s+)?switch\s+live_[a-z_]+_enabled\s+is\s+(?:OFF|off)\b(?:\s*\([^)]*\))?"), "not switched on for your workspace yet"),
    (re.compile(r"\blive_[a-z_]+_enabled\b"), "a workspace setting"),
    (re.compile(r"\bOPERATOR_[A-Z0-9_]{3,}\b"), "a workspace setting"),
    (re.compile(r"\bllm_concurrency\b"), "parallel work"),
    (re.compile(r"\bSSRF[- ]guarded\b", re.I), "safety-checked"),
    (re.compile(r"\bSSRF\b"), "unsafe-address"),
    (re.compile(r"Hybrid recall:[^\"\n]*"), "Finding a match"),
    (re.compile(r"\bBM25\b(?:\s*\+\s*local embeddings)?"), "keyword search"),
    (re.compile(r"\bRRF(?:\s+fusion)?\b"), "ranking"),
    (re.compile(r"\bxAI\b"), "the AI service"),
    (re.compile(r"\bGrok\b"), "the AI service"),
    (re.compile(r"\s*,?\s*\b(?:with|from|by|like|via|and|per|as)\s+(?:Jeremy\s+)?Haynes\b(?!['’])"), ""),
    (re.compile(r"\b(?:[Tt]he\s+)?(?:Jeremy\s+)?Haynes(?:['’]s?)?\s+(?=(?:method|approach|framework|process|system|way|playbook|style)\b)"), "the "),
    (re.compile(r"(^|[.!?\n]\s*)?\b(?:Jeremy\s+)?Haynes(?=\s+(?:is|was|has|had|does|did|will|can|would|tested|found|built|uses?|used|makes?|made|runs?|ran|likes?|wants?|thinks?|believes?|calls?|starts?|started|helped|helps|works?|worked|sells?|sold|charges?|charged|gets?|got|keeps?|kept)\b)"), lambda m: "the team" if m[1] is None else m[1] + "The team"),
    (re.compile(r"\b(?:Jeremy\s+)?Haynes(?:['’]s|['’])?\s*\b"), ""),
    (re.compile(r"\bKajabi\b"), "the course platform"),
    (re.compile(r"\bap\.j\.[A-Za-z0-9_.:-]+"), ""),
    (re.compile(r"\bneeds a Meta/Instagram Graph API key\b"), "needs Instagram connected"),
    # Member-facing copy never names the CRM vendor. Paths and lower-case ids ("/api/crm/ghl") are not copy and are left alone.
    (re.compile(r"\bGo ?High ?Level\b"), "your CRM"),
    (re.compile(r"\bHighLevel\b"), "your CRM"),
    (re.compile(r"\(GHL not connected\)"), "(your CRM not connected)"),   # upper case only: ids like "ghl-change" stay
    (re.compile(r"\b(?:live\s+)?GHL\b"), "your CRM"),
]


# C-06 / R-1: the member's OWN data is never rewritten. Values under these keys are what the member typed (or imported), and any of the
# member's stored values that the rules would touch are masked inside server text, so "Sam Haynes" stays "Sam Haynes" everywhere.
USER_KEYS = frozenset(("display", "name", "business", "business_name", "username", "email", "first_name", "last_name", "full_name",
                       "company", "phone", "website", "user"))   # client profile sections split user notes from web results
# Editable form answers must round-trip verbatim. Field descriptions and other
# generated prose in the same response still go through both presentation passes.
_FORM_INPUT = {"/api/profile": "data", "/api/tenant/onboard": "answers"}
TRIGGER = re.compile(r"Grok|xAI|Haynes|Kajabi|MOCK|Jeremy|High ?Level|GHL", re.I)


def text(s, protect=()):
    if not isinstance(s, str) or not s: return s
    keep = []
    for p in protect:
        if p and p in s:
            s = s.replace(p, f"\x00{len(keep)}\x00"); keep.append(p)
    if "aynes" in s:   # the name goes with its credit ("Jeremy Haynes recommends calling fast" -> "Call fast"), never swapped for a source word
        from . import source_net
        s = source_net.no_credit(s, course=False)
    for rx, rep in _RULES:
        if rx.search(s): s = rx.sub(rep, s)
    for i, p in enumerate(keep): s = s.replace(f"\x00{i}\x00", p)
    return s


def clean(obj, protect=None, _key=None):
    """Every string value (and key) recursively; internal keys dropped. Values under USER_KEYS and the member's own values (protect)
    are left exactly as stored."""
    prot = sorted({p for p in (protect or ()) if isinstance(p, str) and p}, key=len, reverse=True)
    return _clean(obj, prot, _key)


_VALUE = {"mock": "practice", "delivered_mock": "delivered_practice"}   # C-15: enum values the member web reads (both spellings)


def _rename(k):
    """C-15: internal key names never say mock ("mock_delivered", "practice_mock_delivered" -> "practice_delivered")."""
    if not isinstance(k, str) or "mock" not in k.lower(): return k
    return re.sub(r"(?:practice_)+", "practice_", re.sub(r"mock", "practice", k, flags=re.I))


def _clean(obj, prot, key):
    if isinstance(obj, str):
        if key in USER_KEYS: return obj
        if obj in _VALUE: return _VALUE[obj]
        # Internal judgement IDs are hidden in the member Autopilot view.
        if obj.startswith("ap.j."): return text(obj, prot)
        if key in ("id", "key", "channel", "connector", "url", "href", "link", "path") or (
                key and key.endswith(("_id", "_url", "_path", "_key"))):
            return obj
        if obj.startswith(("https://", "http://", "data:", "/", "#/")) and not re.search(r"\s", obj):
            return obj
        return text(obj, prot)
    if isinstance(obj, list): return [_clean(x, prot, key) for x in obj]
    if isinstance(obj, dict):
        out = {}
        for k, v in obj.items():
            if isinstance(k, str) and DROP_KEY.match(k): continue
            if isinstance(v, str) and _SWITCH.match(v): continue
            if obj.get("role") == "user" and k == "text":
                out[k] = v
                continue
            out[_rename(k) if isinstance(k, str) else k] = _clean(v, prot, k)
        return out
    return obj


def _strings(v, out):
    if isinstance(v, str):
        if v and TRIGGER.search(v):
            out.add(v)
            if v[:1] in "{[":
                try: _strings(json.loads(v), out)
                except ValueError: pass
    elif isinstance(v, dict):
        for x in v.values(): _strings(x, out)
    elif isinstance(v, (list, tuple)):
        for x in v: _strings(x, out)


_OWN = (("SELECT display FROM users", None), ("SELECT name, email, message, answers FROM leads", None),
        ("SELECT name FROM clients", None), ("SELECT name FROM students", None), ("SELECT name FROM client_profiles", None),
        ("SELECT data FROM profiles", None), ("SELECT v FROM settings WHERE k IN ('business','brand')", None))


def own_values():
    """The bound member workspace's stored values that a rule would touch (Grok / Haynes / MOCK ...). Read only, small: the LIKE filter
    keeps it to the rows that matter."""
    from . import db, tenancy
    out = set()
    try:
        t = tenancy.current() or {}
        _strings(t.get("name"), out)
    except Exception: pass
    for sql, _ in _OWN:
        cols = sql.split("SELECT ", 1)[1].split(" FROM ")[0].split(", ")
        like = " OR ".join(f"{c} LIKE ?" for c in cols for _w in _WORDS)
        args = tuple(f"%{w}%" for _c in cols for w in _WORDS)
        q = sql + (" AND (" if " WHERE " in sql else " WHERE (") + like + ") LIMIT 500"
        try: rows = db.q(q, args)
        except Exception: continue
        for r in rows or []: _strings(list(dict(r).values()), out)
    return out


_WORDS = ("grok", "xai", "haynes", "kajabi", "mock", "jeremy")


def mask(raw, values=None):
    """C-06: replace the member's own values (as they appear in this body, plain or JSON-escaped) with inert tokens before the
    workspace scrub layers run (attribution, client name scrub, whitelabel); unmask() puts them back. Returns (raw, keep)."""
    if not isinstance(raw, str) or not raw or not TRIGGER.search(raw): return raw, []
    vals = own_values() if values is None else values
    keep = []
    for v in sorted({x for x in vals if isinstance(x, str) and x}, key=len, reverse=True):
        for form in {v, json.dumps(v)[1:-1], json.dumps(v, ensure_ascii=False)[1:-1]}:
            if form and form in raw:
                tok = f"Zq{len(keep)}mbprotQz"; raw = raw.replace(form, tok); keep.append((tok, form))
    return raw, keep


def unmask(raw, keep):
    for tok, form in keep: raw = raw.replace(tok, form)
    return raw


def _member():
    try:
        from . import tenancy
        return tenancy.is_client()
    except Exception:
        return False


def rebuilt(resp, body, media_type=None):
    """`resp` with a new body and EVERY header kept, repeated ones included. Two Set-Cookie lines are two cookies: copying headers
    through a dict keeps only the last, which dropped the session cookie whenever a sign-in also set a second cookie.
    media_type None keeps the original content type."""
    from starlette.responses import Response
    out = Response(body, status_code=resp.status_code, media_type=media_type)
    drop = (b"content-length",) if media_type is None else (b"content-length", b"content-type")
    out.raw_headers = [h for h in out.raw_headers if h[0].lower() in (b"content-length", b"content-type")] + \
                      [(k, v) for k, v in resp.raw_headers if k.lower() not in drop]
    return out


async def middleware(request, call_next):
    """Registered in app.py inside the bound database, like source_names. JSON and CSV bodies of /api/* for member workspaces."""
    r = await call_next(request)
    path = request.url.path
    if not path.startswith("/api/"): return r
    member = _member()
    display = member or not re.match(r"^/api/(?:owner/(?!support/chat)|ops/|evals(?:/|$)|corpus(?:/|$))",path)
    # Raw, owner-only diagnostic reads retain connector evidence on the legacy API.
    # The UI uses /api/assistant in every workspace. Streams and shared views are always filtered.
    if (not member and request.scope.get("staff_message") and not request.scope.get("workspace_ui") and request.method=="GET"
            and re.fullmatch(r"/api/mbang/agent/threads/\d+/messages/\d+",path)):
        display = False
    if not member and (not display or request.scope.get("practice_audit") or request.scope.get("owner_decision_audit")): return r
    ct = (r.headers.get("content-type") or "")
    if not (ct.startswith("application/json") or ct.startswith("text/csv") or ct.startswith("text/plain")): return r
    if ct.startswith("text/csv"): return r   # C-06: CSV exports are the member's own data, never rewritten
    body = b"".join([c async for c in r.body_iterator])
    raw = body.decode("utf-8", "replace")
    prot = own_values() if TRIGGER.search(raw) else set()
    if ct.startswith("application/json"):
        try:
            parsed = json.loads(body or b"null")
            input_key = _FORM_INPUT.get(path) if member and isinstance(parsed, dict) else None
            inputs = {input_key: parsed.pop(input_key)} if input_key and input_key in parsed else {}
            if display:
                from .member_face import displayed
                # Old clients consume the fixed identity disclosure verbatim. A member reads the clean line on every route (B9).
                # The current UI, streams, shared chats and all generated
                # content use the presentation form.
                from .voice_style import PROGRAMME_DISCLOSURE
                disclosure = (not request.scope.get("workspace_ui") and not request.scope.get("member_reader") and request.method=="GET"
                              and re.fullmatch(r"/api/mbang/agent/threads/\d+/messages/\d+",path)
                              and isinstance(parsed,dict) and parsed.get("role")=="assistant"
                              and str(parsed.get("text","")).startswith(PROGRAMME_DISCLOSURE))
                if member or re.match(r"^/api/(?:runs|queue|inbox|studio/runs|workspace/runs|(?:assistant|mbang)/(?:creatives|deliverables|agent/threads))(?:/|$)", path):
                    from .member_face import scrub_run_output
                    parsed = scrub_run_output(parsed)
                else:
                    original = parsed
                    parsed = displayed(parsed)
                    # Keep exact connector names in the protected operator login
                    # inventory. All other fields still go through presentation.
                    if not member and path == "/api/live/summary" and request.method == "GET" and r.status_code == 200:
                        for row, source in zip(parsed.get("logins", []), original.get("logins", [])):
                            if "feature" in source:
                                row["feature"] = source["feature"]
                if disclosure:
                    public = displayed(PROGRAMME_DISCLOSURE,"text")
                    parsed["text"] = PROGRAMME_DISCLOSURE + parsed["text"][len(public):]
            if member: parsed = clean(parsed, protect=prot)
            if inputs: parsed.update(inputs)
            out = json.dumps(parsed).encode()
        except ValueError: out = text(raw, sorted(prot, key=len, reverse=True)).encode()
    else:
        from .member_face import assistant_text
        out = assistant_text(text(raw, sorted(prot, key=len, reverse=True))).encode()
    return rebuilt(r, out)
