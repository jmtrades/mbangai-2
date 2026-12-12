"""Wrong-type JSON bodies answer 422, never 500 (audit 596beae5 item 21).

Most routes take `p: dict = Body(...)` and read fields with p.get(...), so FastAPI checks only that the body is an object. A caller
who sends {"name": ["x"]} or {"text": 123} then reaches code written for text, which raised TypeError / AttributeError and came back
as "Something went wrong on our side" (500). The two sites the audit named validate explicitly (the uploads and roast routes). This
module is the net under every other route:

  * BodyTap (ASGI middleware) keeps a reference to the first 256 KB of a JSON request body as the route reads it. Nothing is parsed
    or copied unless the request fails.
  * The handler below sees a TypeError / AttributeError that escaped a route. It answers 422 ONLY when the error message names a JSON
    type that the caller's body really carried in place of text (a list, an object, a number, true/false, null; or text where the
    code wanted an object or a list). Then the request was malformed and the caller is told so.
  * Anything else is re-raised untouched and stays a 500 through the app's own unhandled-error path: a genuine server bug is never
    turned into a 422. The handled ones are still written to data/logs/errors.jsonl (type, short message, file:line, "handled": 422;
    never the body), so a real bug that happens to be reached by a wrong-type body stays visible to the owner in /api/ops/errors."""
import json, os, re, secrets, time, traceback

KEY = "opai.body_tap"
MAX_TAP = 256 * 1024
_JSON_NAMES = {list: "list", dict: "dict", int: "int", float: "float", bool: "bool", type(None): "NoneType", str: "str"}
_NAMED = re.compile(r"\b(list|dict|int|float|bool|NoneType|str)\b")
# text where the code wanted an object / a list / a number: only these shapes blame the body for a 'str'
_STR_BLAME = re.compile(r"'str' object has no attribute '(?:get|items|keys|values|append|extend|pop|update|setdefault|sort|insert|remove)'"
                        r"|string indices must be integers|'str' object cannot be interpreted as an integer|'str' object does not support item assignment"
                        r"|between instances of '\w+' and 'str'|between instances of 'str' and '\w+'|unsupported operand type\(s\)[^:]*: (?:'str' and '\w+'|'\w+' and 'str')"
                        r"|can only concatenate \w+ \(not \"str\"\)|\*\* must be a mapping, not str|must be a mapping, not 'str'")


class BodyTap:
    """Keeps the chunks of a JSON request body on the ASGI scope (references, no copy) so a failed request can be classified."""
    def __init__(self, app): self.app = app

    async def __call__(self, scope, receive, send):
        if scope.get("type") != "http" or scope.get("method") not in ("POST", "PUT", "PATCH", "DELETE"):
            return await self.app(scope, receive, send)
        ctype = b""
        for k, v in scope.get("headers") or ():
            if k == b"content-type": ctype = v.lower(); break
        if ctype and b"json" not in ctype: return await self.app(scope, receive, send)
        tap = scope[KEY] = {"chunks": [], "size": 0, "over": False}

        async def tapped():
            msg = await receive()
            if msg.get("type") == "http.request" and not tap["over"]:
                b = msg.get("body") or b""
                tap["size"] += len(b)
                if tap["size"] > MAX_TAP: tap["over"] = True; tap["chunks"].clear()
                elif b: tap["chunks"].append(b)
            return msg
        return await self.app(scope, tapped, send)


def body_types(scope):
    """Type names of the JSON values the caller sent (every level), or None when there was no readable JSON body."""
    tap = (scope or {}).get(KEY)
    if not tap or tap["over"] or not tap["chunks"]: return None
    try: v = json.loads(b"".join(tap["chunks"]))
    except (ValueError, UnicodeDecodeError, RecursionError): return None
    out, todo, n = set(), [v], 0
    while todo and n < 5000:
        x = todo.pop(); n += 1
        out.add(_JSON_NAMES.get(type(x), type(x).__name__))
        if isinstance(x, dict):
            todo.extend(x.values())
            if x: out.add("str")   # its keys: iterating an object where a list of objects was expected yields text
        elif isinstance(x, list): todo.extend(x)
    return out


# A ValueError that escaped a route is the caller's only when it is a failed conversion of a body value: int("abc"), float("x"),
# dict(["x"]), base64 that isn't base64, a date that isn't a date. Any other ValueError stays a 500.
_VALUE_BLAME = re.compile(r"invalid literal for int\(\)|could not convert string to float|dictionary update sequence element|Incorrect padding|Invalid base64|"
                          r"Non-base64 digit|base64 input|Invalid isoformat string|does not match format|cannot convert float (?:NaN|infinity) to integer|"
                          r"Exceeds the limit \(\d+ digits\) for integer string conversion|embedded null (?:byte|character)", re.I)

def blames_body(exc, types):
    """True when this TypeError / AttributeError names a type the caller's JSON carried where the code expected something else, or
    this ValueError is a failed conversion of a value the caller sent."""
    if not types: return False
    if isinstance(exc, ValueError): return bool(_VALUE_BLAME.search(str(exc)))
    if not isinstance(exc, (TypeError, AttributeError)): return False
    msg = str(exc)
    named = set(_NAMED.findall(msg))
    if (named - {"str"}) & types: return True
    return "str" in types and bool(_STR_BLAME.search(msg))


def _log(request, exc, ref):
    try:
        from . import app as _app, request_log as _rl
        log = _app.ERR_LOG
        log.parent.mkdir(parents=True, exist_ok=True)
        fr = traceback.extract_tb(exc.__traceback__)[-1:] if exc.__traceback__ else []
        rec = {"ts": time.time(), "ref": ref, "method": request.method, "path": request.url.path[:200],
               "who": "member" if (request.headers.get("x-session") or request.cookies.get("opai_session") or "").startswith("T.") else "owner/staff",
               "type": type(exc).__name__, "msg": str(exc)[:300], "at": f"{os.path.basename(fr[0].filename)}:{fr[0].lineno}" if fr else "", "handled": 422}
        with open(log, "a") as f: f.write(json.dumps(_rl.scrub_error_record(rec)) + "\n")
    except Exception:
        try: print(f"[input_types] 422 for {type(exc).__name__} on {request.method} {request.url.path[:120]} (ref {ref}); the error log could not be written", flush=True)
        except Exception: pass


async def wrong_type(request, exc):
    if not blames_body(exc, body_types(request.scope)): raise exc   # not the caller's types: a real 500, handled as before
    ref = secrets.token_hex(4)
    _log(request, exc, ref)
    from fastapi.responses import JSONResponse
    return JSONResponse({"detail": "A field in the request body has the wrong type (for example a list or a number where text is expected). "
                                   f"Check the body and send it again. (ref {ref})", "code": "wrong_type", "ref": ref}, status_code=422)


def body_json(scope):
    """The parsed JSON body, or None when there wasn't one this handler can read."""
    tap = (scope or {}).get(KEY)
    if not tap or tap["over"] or not tap["chunks"]: return None
    try: return json.loads(b"".join(tap["chunks"]))
    except (ValueError, UnicodeDecodeError, RecursionError): return None


def _raising_line(exc):
    fr = traceback.extract_tb(exc.__traceback__) if exc.__traceback__ else []
    if not fr: return ""
    import linecache
    return linecache.getline(fr[-1].filename, fr[-1].lineno) or ""


async def missing_key(request, exc):
    """A route that indexes a field the caller left out is a 422, not a 500. A KeyError on our own data stays a 500."""
    if not isinstance(exc, KeyError) or not exc.args or not isinstance(exc.args[0], str): raise exc
    key = exc.args[0]
    obj = body_json(request.scope)
    if not isinstance(obj, dict) or key in obj: raise exc
    if not re.search(r"\b(?:p|body|payload|data|req|item)\s*\[", _raising_line(exc)): raise exc
    ref = secrets.token_hex(4)
    _log(request, exc, ref)
    from fastapi.responses import JSONResponse
    return JSONResponse({"detail": f"The request is missing '{key}'. Add it and send it again. (ref {ref})",
                         "code": "missing_field", "ref": ref}, status_code=422)


async def bad_json(request, exc):
    """Invalid JSON in the request body is the caller's. A JSON error after a body that parsed is still a 500."""
    tap = (request.scope or {}).get(KEY)
    if not tap or tap.get("over") or not tap.get("chunks"): raise exc
    try: json.loads(b"".join(tap["chunks"]))
    except (ValueError, UnicodeDecodeError, RecursionError):
        from fastapi.responses import JSONResponse
        return JSONResponse({"detail": "That wasn't valid JSON. Check the body and send it again.", "code": "bad_json"}, status_code=400)
    raise exc


async def db_busy(request, exc):
    """A lock that outlasted the retries is 'try again', not a crash. Any other database error stays a 500."""
    m = str(exc).lower()
    if "locked" not in m and "busy" not in m: raise exc
    from fastapi.responses import JSONResponse
    return JSONResponse({"detail": "The app is busy saving another change. Please try again in a moment.", "code": "busy"},
                        status_code=503, headers={"Retry-After": "2"})


def install(app):
    import sqlite3
    app.add_exception_handler(TypeError, wrong_type)
    app.add_exception_handler(AttributeError, wrong_type)
    app.add_exception_handler(ValueError, wrong_type)
    app.add_exception_handler(KeyError, missing_key)
    app.add_exception_handler(json.JSONDecodeError, bad_json)
    app.add_exception_handler(sqlite3.OperationalError, db_busy)
    app.add_middleware(BodyTap)


def text_fields(p, *names, where="body"):
    """Explicit validation for a route that takes a JSON object: each named field must be text (or absent / null). -> 422."""
    from fastapi import HTTPException
    if not isinstance(p, dict): raise HTTPException(422, f"The {where} must be a JSON object")
    for n in names:
        v = p.get(n)
        if v is not None and not isinstance(v, str):
            raise HTTPException(422, f"'{n}' must be text, not {'a list' if isinstance(v, list) else 'an object' if isinstance(v, dict) else 'true/false' if isinstance(v, bool) else 'a number'}")
