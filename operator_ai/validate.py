"""Request-body field helpers. Handlers take `p: dict = Body(...)`, so FastAPI guarantees an object but not the field types:
`{"text": 5}` or `{"role": {}}` used to reach `.strip()` / SQLite binds and come back as a 500. These helpers turn a wrong type
into a 422 with a plain message instead."""
from fastapi import HTTPException

def s(p, key, default="", maxlen=None, required=False, label=None):
    """A string field (None/missing -> default). Numbers are accepted and stringified; lists/objects are a 422."""
    v = p.get(key, None) if isinstance(p, dict) else None
    if v is None: v = default
    elif isinstance(v, bool) or not isinstance(v, (str, int, float)):
        raise HTTPException(422, f"'{label or key}' must be text")
    v = str(v)
    if required and not v.strip(): raise HTTPException(400, f"'{label or key}' is required")
    if maxlen is not None and len(v) > maxlen: raise HTTPException(400, f"'{label or key}' is too long ({maxlen:,} characters max)")
    return v

def i(p, key, default=None, lo=None, hi=None, label=None):
    """An integer field; strings of digits are accepted. Out-of-range or non-numeric is a 422."""
    v = p.get(key, None) if isinstance(p, dict) else None
    if v is None or v == "": return default
    if isinstance(v, bool): raise HTTPException(422, f"'{label or key}' must be a whole number")
    try: v = int(v) if not isinstance(v, float) or v.is_integer() else None
    except (TypeError, ValueError): v = None
    if v is None: raise HTTPException(422, f"'{label or key}' must be a whole number")
    if (lo is not None and v < lo) or (hi is not None and v > hi): raise HTTPException(422, f"'{label or key}' must be between {lo} and {hi}")
    return v

def d(p, key, label=None):
    """An object field (missing -> {})."""
    v = p.get(key, None) if isinstance(p, dict) else None
    if v is None: return {}
    if not isinstance(v, dict): raise HTTPException(422, f"'{label or key}' must be an object")
    return v

def l(p, key, label=None):
    """A list field (missing -> [])."""
    v = p.get(key, None) if isinstance(p, dict) else None
    if v is None: return []
    if not isinstance(v, list): raise HTTPException(422, f"'{label or key}' must be a list")
    return v

def scalars(p, keys, maxlen=None):
    """Check that each present key is text/number (not a list/object), without changing the body."""
    for k in keys: s(p, k, maxlen=maxlen)
    return p

class BadInput(HTTPException):
    def __init__(self, msg="A field has the wrong type"): super().__init__(422, msg)
