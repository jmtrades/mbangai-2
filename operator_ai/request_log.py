"""One redacted JSON line per API request, under DATA_DIR/logs/requests.jsonl (in-app only: nothing is ever sent anywhere).

A line holds exactly: time, method, route (the template, never the raw path), status, duration_ms, tenant (keyed hash or null),
request_id. The query string, body, cookies, tokens, emails and member names never reach a line: its fields are built from a closed
list, so there is nothing to scrub. The same id goes back to the client as X-Request-ID on every response this middleware sees (an
unhandled exception is answered further out, by Starlette's ServerErrorMiddleware, so that 500 has no header but still gets its line).
A client's own X-Request-ID is ignored: it could carry anything.

Rotation is by size with a bounded number of files. errors.jsonl (written by app._unhandled) is rotated from here too, so its write
site did not have to change. Logging runs inside `try` everywhere: a full disk or read-only directory costs a line, never a request.
The running service buffers redacted events for stdout and the rotating local archive."""
import hashlib, hmac, json, os, re, time, uuid
from pathlib import Path
from starlette.requests import HTTPConnection
from . import config

def _int_env(name, default):
    try: return max(1, int(os.environ.get(name, "") or default))
    except ValueError: return default

MAX_BYTES = _int_env("OPERATOR_REQUEST_LOG_MB", 20) * 2**20
BACKUPS = _int_env("OPERATOR_REQUEST_LOG_FILES", 5)
ERR_MAX_BYTES = _int_env("OPERATOR_ERROR_LOG_MB", 20) * 2**20
ERR_BACKUPS = _int_env("OPERATOR_ERROR_LOG_FILES", 5)
ERR_CHECK_EVERY_S = 60   # 5xx answers check at once; this catches errors raised on non-API pages
API_PREFIXES = ("/api/", "/t/", "/mcp")
METHODS = frozenset(("GET", "HEAD", "POST", "PUT", "PATCH", "DELETE", "OPTIONS"))
_TENANT_ID = re.compile(r"[A-Za-z0-9_-]{1,64}")
STATS = {"dropped": 0}
_err_check = {"at": 0.0}
_salts = {}

_ABS_PATH = re.compile(r"""(?:[A-Za-z]:[\\/]|(?<![\w.])/(?:home|root|srv|var|tmp|opt|usr|etc|workspace|mnt|data|app|Users)/)[^\s'"<>:,;)]*""")
_SECRET = re.compile(r"(xai-|sk-|Bearer\s+|Key\s+)[A-Za-z0-9_:.\-]{8,}")
_EMAIL = re.compile(r"[A-Za-z0-9._%+-]+@[A-Za-z0-9-]+\.[A-Za-z0-9.-]+")
_LONG_ID = re.compile(r"(?<![A-Za-z0-9])(?=[A-Za-z_-]*[0-9])[A-Za-z0-9_-]{24,}(?![A-Za-z0-9])")   # a digit, so long code names survive
def scrub_error_text(s):
    """Error-log text: no server paths, keys, addresses or long tokens. Keeps the file's own name, which is what a reader needs."""
    s = _ABS_PATH.sub(lambda m: "[path]/" + re.split(r"[\\/]", m.group(0).rstrip("\\/"))[-1], str(s or ""))
    s = _SECRET.sub(lambda m: m.group(1) + "[REDACTED]", s)
    return _LONG_ID.sub("[id]", _EMAIL.sub("[email]", s))
def scrub_error_record(rec):
    """Also applied on read, so lines written before this existed don't leak through the owner's error page."""
    out = dict(rec)
    for k in ("msg", "path"):
        if k in out: out[k] = scrub_error_text(out[k])
    if "at" in out: out["at"] = re.split(r"[\/]", str(out["at"]))[-1]   # file:line only
    return out

def _logs_dir(): return Path(config.DATA_DIR) / "logs"
def log_path(): return _logs_dir() / "requests.jsonl"
def errors_path(): return _logs_dir() / "errors.jsonl"

def _rotate(path, max_bytes, backups):
    """path -> path.1 -> ... -> path.<backups>, oldest dropped, when path has reached max_bytes. One worker at a time (an O_EXCL lock
    file; one left by a crash goes stale after 60 s). True when it rotated; every failure just means a later write tries again."""
    path = Path(path)
    try:
        if path.stat().st_size < max_bytes: return False
    except OSError: return False
    lock = path.with_name(path.name + ".rotate.lock")
    try: os.close(os.open(lock, os.O_CREAT | os.O_EXCL | os.O_WRONLY))
    except FileExistsError:
        try:
            if time.time() - lock.stat().st_mtime > 60: lock.unlink()
        except OSError: pass
        return False
    except OSError: return False
    try:
        if path.stat().st_size < max_bytes: return False   # another worker rotated before this one took the lock
        path.with_name(f"{path.name}.{backups}").unlink(missing_ok=True)
        for i in range(backups - 1, 0, -1):
            src = path.with_name(f"{path.name}.{i}")
            if src.exists(): os.replace(src, path.with_name(f"{path.name}.{i + 1}"))
        os.replace(path, path.with_name(f"{path.name}.1"))
        return True
    except OSError: return False
    finally:
        try: lock.unlink()
        except OSError: pass

def rotate_errors_if_large(): return _rotate(errors_path(), ERR_MAX_BYTES, ERR_BACKUPS)

def write_line(rec):
    """Append one record. Never raises; a failed write only bumps STATS['dropped']."""
    try:
        data = (json.dumps(rec, separators=(",", ":")) + "\n").encode("utf-8")
        path = log_path()
        try: f = open(path, "ab", buffering=0)   # unbuffered: one O_APPEND write per line, so workers cannot interleave
        except FileNotFoundError:
            path.parent.mkdir(parents=True, exist_ok=True); f = open(path, "ab", buffering=0)
        with f:
            f.write(data); size = f.tell()
        if size >= MAX_BYTES: _rotate(path, MAX_BYTES, BACKUPS)
        return True
    except Exception:
        STATS["dropped"] += 1
        return False

def _salt():
    """Per-install random key, so a line's tenant hash cannot be confirmed by hashing guessed workspace ids. Shared by all workers."""
    key = str(config.DATA_DIR)
    if key in _salts: return _salts[key]
    p = Path(config.DATA_DIR) / "run" / "request_log.salt"
    p.parent.mkdir(parents=True, exist_ok=True)
    try:
        fd = os.open(p, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600)
        with os.fdopen(fd, "w") as f: f.write(uuid.uuid4().hex + uuid.uuid4().hex)
    except FileExistsError: pass
    val = p.read_bytes()
    if len(val) < 64: return None   # another worker is mid-write: this line goes without a tenant hash
    _salts[key] = val
    return val

def tenant_hash(tenant_id):
    try:
        salt = _salt()
        return hmac.new(salt, str(tenant_id).encode(), hashlib.sha256).hexdigest()[:16] if salt else None
    except Exception: return None

def _tenant_id(scope, path, status):
    """The member workspace the request names: /t/<id>/... or a T.<id>.<secret> session. Only the id segment is kept, and only if it
    is id-shaped. Null for the owner instance and anonymous requests; null on a 401, whose session claim was refused."""
    if status == 401: return None
    if path.startswith("/t/"): tid = (path.split("/", 3) + [""])[2]
    else:
        conn = HTTPConnection(scope)
        tok = conn.cookies.get("opai_session") or conn.headers.get("x-session") or ""
        parts = tok.split(".", 2) if tok.startswith("T.") else []
        tid = parts[1] if len(parts) == 3 else ""
    return tid if _TENANT_ID.fullmatch(tid) else None

def route_of(scope, path):
    """The matched route's template. A request answered before routing (a 401 from a middleware, a 404) has none: it is logged under
    its prefix only, because its raw path can hold anything."""
    tpl = getattr(scope.get("route"), "path", None)
    if isinstance(tpl, str) and tpl.startswith("/"): return tpl[:200]
    return "(unmatched)" + next((p.rstrip("/") for p in API_PREFIXES if path.startswith(p)), "")

_buffer = None
_worker = None


def start_buffer():
    import queue, threading
    global _buffer, _worker
    if _buffer is not None: return
    pending = queue.Queue(maxsize=4096)
    def consume():
        while True:
            event = pending.get()
            if event is None: break
            try:
                print(json.dumps(event, separators=(",", ":")), flush=True)
                write_line(event)
            except Exception:
                STATS["dropped"] += 1
    _worker = threading.Thread(target=consume, daemon=True, name="request-log")
    _worker.start()
    _buffer = pending


def stop_buffer():
    global _buffer
    pending, _buffer = _buffer, None
    if pending is not None:
        try: pending.put(None, timeout=1)
        except Exception: STATS["dropped"] += 1
        _worker.join(timeout=3)


def _record(rec):
    pending = _buffer
    if pending is None: return write_line(rec)
    try: pending.put_nowait(rec)
    except Exception: STATS["dropped"] += 1


def _finish(scope, path, method, request_id, status, ms):
    route = route_of(scope, path)
    tid = _tenant_id(scope, path, status)
    _record({"time": round(time.time(), 3), "method": method if method in METHODS else "OTHER", "route": route, "status": status,
                "duration_ms": ms, "tenant": tenant_hash(tid) if tid else None, "request_id": request_id})
    from . import metrics
    metrics.record_route(route, ms)

class RequestLogMiddleware:
    """Pure ASGI, so SSE and streaming bodies pass through untouched. Added last in app.py: it is the outermost user middleware and sees
    guard refusals too. Its duration runs to the end of the response body, so a stream's duration is the length of the stream."""
    def __init__(self, app): self.app = app

    async def __call__(self, scope, receive, send):
        path = scope.get("path", "") if scope.get("type") == "http" else ""
        if not path.startswith(API_PREFIXES):
            await self.app(scope, receive, send); return
        method, request_id, t0, seen = scope.get("method"), uuid.uuid4().hex, time.perf_counter(), {"status": 500}
        async def _send(message):
            if message["type"] == "http.response.start":
                seen["status"] = message["status"]
                message = {**message, "headers": [*message.get("headers", ()), (b"x-request-id", request_id.encode())]}
            await send(message)
        try: await self.app(scope, receive, _send)
        finally:
            try:
                _finish(scope, path, method, request_id, seen["status"], int((time.perf_counter() - t0) * 1000))
                now = time.time()
                if seen["status"] >= 500 or now - _err_check["at"] >= ERR_CHECK_EVERY_S:
                    _err_check["at"] = now; rotate_errors_if_large()
            except Exception: STATS["dropped"] += 1
