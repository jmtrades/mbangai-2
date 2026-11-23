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
    (re.compile(r"\bMOCK\b"), "practice mode"),
    (re.compile(r"\b(?:owner\s+)?switch\s+live_[a-z_]+_enabled\s+is\s+(?:OFF|off)\b(?:\s*\([^)]*\))?"), "not switched on for your workspace yet"),
    (re.compile(r"\blive_[a-z_]+_enabled\b"), "a workspace setting"),
    (re.compile(r"\bOPERATOR_[A-Z0-9_]{3,}\b"), "a workspace setting"),
    (re.compile(r"\bllm_concurrency\b"), "parallel work"),
    (re.compile(r"\bSSRF[- ]guarded\b", re.I), "safety-checked"),
    (re.compile(r"\bSSRF\b"), "unsafe-address"),
    (re.compile(r"Hybrid recall:[^\"\n]*"), "Finding the right lessons"),
    (re.compile(r"\bBM25\b(?:\s*\+\s*local embeddings)?"), "keyword search"),
    (re.compile(r"\bRRF(?:\s+fusion)?\b"), "ranking"),
    (re.compile(r"\bxAI\b"), "the AI service"),
    (re.compile(r"\bGrok\b"), "the AI service"),
    (re.compile(r"\b(?:Jeremy\s+)?Haynes(?:'s|')?\b"), "the course"),
    (re.compile(r"\bKajabi\b"), "the course platform"),
    (re.compile(r"\bap\.j\.[A-Za-z0-9_.:-]+"), ""),
    (re.compile(r"\bneeds a Meta/Instagram Graph API key\b"), "needs Instagram connected"),
]


def text(s):
    if not isinstance(s, str) or not s: return s
    for rx, rep in _RULES:
        if rx.search(s): s = rx.sub(rep, s)
    return s


def clean(obj):
    """Every string value (and key) recursively; internal keys dropped."""
    if isinstance(obj, str): return text(obj)
    if isinstance(obj, list): return [clean(x) for x in obj]
    if isinstance(obj, dict):
        out = {}
        for k, v in obj.items():
            if isinstance(k, str) and DROP_KEY.match(k): continue
            if isinstance(v, str) and _SWITCH.match(v): continue
            out[text(k) if isinstance(k, str) else k] = clean(v)
        return out
    return obj


def _member():
    try:
        from . import tenancy
        return tenancy.is_client()
    except Exception:
        return False


async def middleware(request, call_next):
    """Registered in app.py inside the bound database, like source_names. JSON and CSV bodies of /api/* for member workspaces."""
    r = await call_next(request)
    if not request.url.path.startswith("/api/") or not _member(): return r
    ct = (r.headers.get("content-type") or "")
    if not (ct.startswith("application/json") or ct.startswith("text/csv") or ct.startswith("text/plain")): return r
    body = b"".join([c async for c in r.body_iterator])
    from starlette.responses import Response
    h = {k: v for k, v in r.headers.items() if k.lower() != "content-length"}
    if ct.startswith("application/json"):
        try: out = json.dumps(clean(json.loads(body or b"null"))).encode()
        except ValueError: out = text(body.decode("utf-8", "replace")).encode()
    else:
        out = text(body.decode("utf-8", "replace")).encode()
    return Response(out, status_code=r.status_code, headers=h, media_type=ct.split(";")[0])
