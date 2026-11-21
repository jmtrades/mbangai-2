"""J7 / D12 (CLAUDE_MASTER_FINAL): one owner display setting, `show_source_names`.

  true  (default) - the owner-only pages (#/knowledge, #/kbimport, #/console, #/live) show source names as today.
  false           - the same pages show neutral labels instead: "Library source A", "Library source B", ...

Member routes are always neutral whatever this says (members never reach these owner routes, and member answers and citations are
scrubbed elsewhere: name_scrub, layers). This module only rewrites the JSON of the owner-only routes in OWNER_PREFIXES, on the way out,
when the owner turned names off. A neutral corpus id ("library-source-b") is mapped back by resolve(), so actions keep working.

Junior: Settings > "Source names on owner pages", or POST /api/settings {"show_source_names": false}."""
import json, re

SETTING = "show_source_names"
# owner-only pages: Console (/api/owner/kb, /api/owner/queries), Knowledge import (/api/owner/kb-import), Live (/api/live/*),
# Library licences (/api/owner/library...)
OWNER_PREFIXES = ("/api/owner/kb", "/api/owner/queries", "/api/owner/library", "/api/live/")
# (pattern, corpus id whose letter stands in for it). Longest first, so "Jeremy Haynes" is one label, not two.
_NAMES = [(r"jeremy[\s_-]*haynes", "ref_ads_funnels"), (r"haynes", "ref_ads_funnels"), (r"jeremy", "ref_ads_funnels"),
          (r"jason[\s_-]*fladlien", "ref_webinars"), (r"fladlien", "ref_webinars"), (r"kajabi", "kajabi")]
_RX = re.compile("|".join(f"(?:{p})" for p, _ in _NAMES), re.I)
_URL = re.compile(r"^(?:https?|file)://", re.I)


def show():
    """The owner's choice (owner database). Anything but an explicit false keeps names on."""
    try:
        from . import settings
        return settings.get(SETTING, True) is not False
    except Exception:
        return True


def _corpora():
    try:
        from . import kb_sources
        return list(kb_sources.CORPORA)
    except Exception:
        return []


def letter(cid):
    ids = _corpora()
    i = ids.index(cid) if cid in ids else len(ids)
    s = ""
    while True:
        s = chr(65 + i % 26) + s; i = i // 26 - 1
        if i < 0: return s


def label(cid): return f"Library source {letter(cid)}"
def neutral_id(cid): return f"library-source-{letter(cid).lower()}"


def _named_ids():
    """Corpus ids that themselves contain a name (e.g. "kajabi") and so need a neutral id."""
    return [c for c in _corpora() if _RX.search(c)]


def resolve(cid):
    """A neutral id from the screen back to the real corpus id (unchanged when it isn't one)."""
    for c in _named_ids():
        if cid == neutral_id(c): return c
    return cid


def _which(m):
    t = m.group(0)
    for p, cid in _NAMES:
        if re.fullmatch(p, t, re.I): return cid
    return _NAMES[-1][1]


def text(s):
    if not isinstance(s, str) or not s or not _RX.search(s): return s
    if s in _named_ids(): return neutral_id(s)
    if _URL.match(s.strip()): return "(link hidden)"
    return _RX.sub(lambda m: label(_which(m)), s)


def neutral(obj):
    """Every string value and key, recursively."""
    if isinstance(obj, str): return text(obj)
    if isinstance(obj, list): return [neutral(x) for x in obj]
    if isinstance(obj, dict): return {text(k) if isinstance(k, str) else k: neutral(v) for k, v in obj.items()}
    return obj


def applies(path):
    return path.startswith(OWNER_PREFIXES)


async def middleware(request, call_next):
    """Registered in app.py. Rewrites the JSON of owner-only source pages when the owner turned names off. Never touches member
    workspaces (they can't open these routes; members are neutral already)."""
    r = await call_next(request)
    if not applies(request.url.path) or not (r.headers.get("content-type") or "").startswith("application/json"): return r
    try:
        from . import tenancy
        if tenancy.is_client() or show(): return r
    except Exception:
        return r
    body = b"".join([c async for c in r.body_iterator])
    from starlette.responses import Response
    try: out = json.dumps(neutral(json.loads(body or b"null"))).encode()
    except ValueError: out = body
    h = {k: v for k, v in r.headers.items() if k.lower() not in ("content-length",)}
    return Response(out, status_code=r.status_code, headers=h, media_type="application/json")
