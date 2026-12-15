"""Next round (15 Dec), item 7: one place where a planner call's arguments are validated and coerced before any tool reads them.

A call is what the model's plan (or a button, or a queued follow-up) hands a tool: {"tool": "research", "query": "...", ...}. The model
can put anything in it: a number where a tool reads text, a list where it reads a flag, a 50,000 character string, a null byte. Live,
that crashed two tools (ad research, creative brief) and the member saw "One step didn't finish". Now every call passes through
coerce() first (agent.plan for the model's calls, agent._call_tool for every call):

  text keys   -> a str (numbers become text; a list / dict / flag is dropped), control characters removed, cut to a sane length
  id keys     -> a str or an int, anything else dropped
  number keys -> a finite number, or dropped ("days": {"x": 1} never reaches int())
  list keys   -> a list (a bare string becomes a one-item list; anything else dropped), items that are not text / number / dict dropped
  dict keys   -> a dict, or dropped
  flag keys   -> True / False ("false", "no", 0, [] and {} are False)
  "tool"      -> a str ("" when it is not one, which no tool table holds, so the call is skipped upstream)

A dropped key is REMOVED, so a tool's own default applies (c.get("request") or turn.user_text). Keys this module does not know are
left exactly as they are: tools hand each other structured values (a parent run, a parsed schedule) and those are not the model's.
Nothing here calls a model, reads the database or raises."""
import math, re

TEXT_MAX = 20000
TEXT = frozenset("""request query url skill kind question instruction prompt piece text title target playbook offer audience price keyword key headline flow
job name area capability rep export temperature tag who workflow role label cta mode op action slot email company first_name aid sub which why how metric
optin_head employment client href value topic niche location city country language tone style platform channel subject body message note notes
angle hook goal brand product competitor""".split())
IDS = frozenset("id client_id deliverable_id existing ref thread_id lead_id".split())
NUMBERS = {"days": (1, 366), "pb_score": (-1e6, 1e6), "max_tokens": (1, 8000), "at": (0, 1e11), "daily": (0, 1e7), "concepts": (1, 12), "count": (0, 1000), "limit": (1, 1000), "part": (-1000, 1000)}   # part: which item inside a piece (thread_followups), an int
LISTS = frozenset("lines asked platforms faq parties calls ids urls steps items".split())
DICTS = frozenset("plan locked gens parsed parent answers".split())
FLAGS = frozenset("launch answered confirmed consent_confirmed consent_answer keeps_approval sensitive submit video score blocked filled auto_send consent_marketing final".split())
TEXT_OR_FLAG = frozenset(("account",))   # the app itself passes "account": True (no_bulk_delete); the model may pass an account name
_CTRL = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f]|[\ud800-\udfff]")
_FALSE = frozenset(("", "false", "no", "n", "0", "off", "none", "null", "undefined"))
DROP = object()


def text(v, limit=TEXT_MAX):
    """-> the value as clean text, or DROP."""
    if isinstance(v, bool) or v is None: return DROP
    if isinstance(v, (int, float)):
        if isinstance(v, float) and not math.isfinite(v): return DROP
        v = str(int(v)) if isinstance(v, float) and v == int(v) else str(v)
    if not isinstance(v, str): return DROP
    return _CTRL.sub("", v)[:limit]


def number(v, lo, hi):
    if isinstance(v, bool) or v is None: return DROP
    if isinstance(v, str):
        m = re.fullmatch(r"\s*(-?\d{1,12}(?:\.\d{1,6})?)\s*", v)
        if not m: return DROP
        v = float(m.group(1))
    if not isinstance(v, (int, float)) or (isinstance(v, float) and not math.isfinite(v)): return DROP
    if v < lo or v > hi: return DROP
    return int(v) if v == int(v) else v


def flag(v):
    if isinstance(v, bool): return v
    if isinstance(v, str): return v.strip().lower() not in _FALSE
    if isinstance(v, (int, float)): return bool(v)
    return False   # a list / dict / null is never a yes


def _item(v):
    if isinstance(v, dict): return v
    t = text(v, 2000)
    return t


def listing(v):
    if isinstance(v, str): v = [v] if v.strip() else []
    if not isinstance(v, (list, tuple)): return DROP
    out = [x for x in (_item(i) for i in list(v)[:200]) if x is not DROP]
    return out


def coerce(call):
    """-> the same call (changed in place) with every known argument the right type; {} for something that is not a call at all."""
    if not isinstance(call, dict): return {}
    for k in list(call.keys()):
        if not isinstance(k, str):
            call.pop(k, None); continue
        v = call[k]
        if k == "tool":
            call[k] = v if isinstance(v, str) else ""; continue
        if v is None: continue   # null means "not given": tools already read it that way
        if k in TEXT_OR_FLAG: new = v if isinstance(v, bool) else text(v)
        elif k in TEXT: new = text(v)
        elif k in IDS: new = v if isinstance(v, int) and not isinstance(v, bool) else text(v, 200)
        elif k in NUMBERS: new = number(v, *NUMBERS[k])
        elif k in LISTS: new = listing(v)
        elif k in DICTS: new = v if isinstance(v, dict) else DROP
        elif k in FLAGS: new = flag(v)
        else: continue
        if new is DROP: call.pop(k, None)
        else: call[k] = new
    return call
