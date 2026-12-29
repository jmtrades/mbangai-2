"""t961u: the name net (the course owner's name -> "the programme") is for MODEL-WRITTEN text only. It must never rewrite what the member
typed or what a connected account returned: a Whop product called "AI Mbang", a test product "ZZ-MBANG-TEST product (delete me)", a quoted
name, an id, an approval card's payload. Those spans are shielded behind placeholders while the nets run and put back untouched.

Shielded (the member's own data):
  - a quoted span in something the member typed that contains the name  ("AI Mbang", 'ZZ-MBANG-TEST')
  - a compound token in something the member typed that holds the name ZZ-MBANG-TEST, mbang_ai_test (the bare name alone is NOT shielded:
    "ask Mbang about it" is the person, and model prose naming him still gets the net)
  - every string inside an executor card or action (ex_connect / ex_action / ex_table, ex_<id> rows): they carry the member's payload and what
    the connected account answered
Nothing here touches what is sent to a provider: tool arguments are built from the raw message and stored raw; only OUTPUT text is netted."""
import contextvars, json, re

HINT = re.compile(r"m[\s-]?bang", re.I)
_QUOTED = re.compile(r'"([^"\n]{1,160})"|\u201c([^\u201d\n]{1,160})\u201d|\u2018([^\u2019\n]{1,160})\u2019|(?<![\w])\'([^\'\n]{1,160})\'(?![\w])')
_TOKEN = re.compile(r"\w[\w.\-/@]*")
_MAX_FULL = 400   # a whole card string is shielded up to this long; longer ones keep only their quoted spans and compound tokens

def spans_from_text(text):
    """Quoted spans and compound tokens that hold the name, in something the member typed."""
    out = set(); t = str(text or "")
    if not HINT.search(t): return out
    for m in _QUOTED.finditer(t):
        g = next((x for x in m.groups() if x), "")
        if g and HINT.search(g): out.add(g)
    for m in _TOKEN.finditer(t):
        tok = m.group(0).rstrip(".-/@")
        if HINT.search(tok) and re.sub(r"(?i)m[\s-]?bang(?:'s)?", "", tok).strip("-_./@"): out.add(tok)
    return out

def _is_member_node(o):
    if not isinstance(o, dict): return False
    return str(o.get("kind") or "").startswith("ex_") or (isinstance(o.get("id"), str) and o["id"].startswith("ex_") and ("payload" in o or "summary" in o or "result" in o or "area" in o))

def _strings(o, out):
    if isinstance(o, str):
        if HINT.search(o):
            out.add(o) if len(o) <= _MAX_FULL else out.update(spans_from_text(o))
    elif isinstance(o, dict):
        for v in o.values(): _strings(v, out)
    elif isinstance(o, (list, tuple)):
        for v in o: _strings(v, out)

def spans_from_obj(o, _out=None):
    """Walk parsed JSON (a thread, an event, an API body): the member's own typed messages and every executor card / action node."""
    out = set() if _out is None else _out
    if isinstance(o, dict):
        if _is_member_node(o): _strings(o, out); return out
        if o.get("role") == "user" and isinstance(o.get("text"), str): out |= spans_from_text(o["text"])
        for v in o.values():
            if isinstance(v, (dict, list, tuple)): spans_from_obj(v, out)
    elif isinstance(o, (list, tuple)):
        for v in o: spans_from_obj(v, out)
    return out

def spans_from_json_text(s):
    """Same, from JSON text (cheap when the name isn't in it)."""
    if not isinstance(s, str) or not HINT.search(s): return set()
    try: return spans_from_obj(json.loads(s))
    except Exception: return set()

def _variants(span):
    a = json.dumps(span)[1:-1]; b = json.dumps(span, ensure_ascii=False)[1:-1]
    return [v for v in dict.fromkeys([span, a, b]) if v]

def shield(s, spans):
    """(text with every span swapped for a placeholder, restore). Longest spans first; JSON-escaped forms too."""
    if isinstance(s, str) and not HINT.search(s): spans = {x for x in (QUOTED.get() or ()) if x in s}   # lines of their own file need no name in them
    if not spans or not isinstance(s, str): return s, (lambda x: x)
    table = []
    for sp in sorted({x for x in spans if x}, key=len, reverse=True):
        for v in _variants(sp):
            if v in s:
                key = f"opaikeep{len(table)}x"; table.append((key, v)); s = s.replace(v, key)
    if not table: return s, (lambda x: x)
    def restore(x):
        if not isinstance(x, str): return x
        for key, v in reversed(table): x = x.replace(key, v)
        return x
    return s, restore

def guarded(fn, s, spans):
    """fn(s) with the member's own spans shielded from it."""
    s2, back = shield(s, spans)
    return back(fn(s2))

# the spans for the turn being worked on (set when a turn starts, grown when an executor card is made)
KEEP = contextvars.ContextVar("member_data_keep", default=None)
QUOTED = contextvars.ContextVar("member_file_lines", default=None)   # item 10: short lines read back, word for word, from the file they attached
def start(spans=()):
    k = set(spans); KEEP.set(k); return k
def add(spans):
    k = KEEP.get()
    if k is None: k = start()
    k.update(spans or ())
def quote(lines): QUOTED.set(set(QUOTED.get() or ()) | {x for x in lines if x})
def current():
    return set(KEEP.get() or ()) | set(QUOTED.get() or ())


# Image text may itself be a claim. Protect only complete transcribed lines,
# never matching fragments of a new recommendation or generated ad.
IMAGE_LINES = contextvars.ContextVar("image_lines", default=frozenset())


def image_key(line):
    line = re.sub(r"^\s*(?:>\s*|(?:[-+*]|\d+[.)])\s+)*", "", line)
    plain = line.rstrip().removesuffix(".").strip(" \t*“”‘’\"'")
    return re.sub(r"(?i)^headline\s*:\s*", "", plain).strip(" \t*“”‘’\"'").removesuffix(".")


def guarded_image_lines(fn, text):
    lines = IMAGE_LINES.get()
    if not lines:
        return fn(text)
    from . import member_face
    kept = {}
    def protect(match):
        line = match[0]
        if image_key(line) not in lines:
            return line
        key = f"opaistill{len(kept)}x"
        if key in text:
            return line
        kept[key] = member_face.scrub(line)
        return key
    checked = fn(re.sub(r"[^\n]+", protect, text))
    for key, line in kept.items():
        checked = checked.replace(key, line)
    return checked
