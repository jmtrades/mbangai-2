"""A full data disk, said honestly (audit of 596beae5, item 15).

With the data directory full, POST /api/leads and an upload answered 500, a thread post and GET /ready reset the connection, and the
liveness probes said ok. Three things now:

  low()            free space in the data directory is below the floor. /ready answers 503 with the reason while it is. The floor is
                   THROTTLE_MIN_FREE_MB when that is set (the box's one "minimum free MB" number, also read by operator_ai/throttle.py
                   and scripts/throttle.sh for memory), else OPERATOR_READY_MIN_DISK_MB (500, the floor /readyz already used).
  full()           free space is below OPERATOR_STORAGE_FULL_MB (16): nothing can be saved. A write request (POST / PUT / PATCH) is
                   answered 507 before it starts, so a half-written row or file is not left behind. DELETE and sign-out still work
                   (they free space or end a session).
  is_full_error()  a write that failed because the disk filled between the check and the write (OSError ENOSPC / EDQUOT, SQLite's
                   "database or disk is full"): 507 with the same plain message, not 500 and not a traceback.

The probe is shutil.disk_usage on the data directory, read on each call (one statvfs; no cache, so space coming back is seen at once).
A probe that cannot be read is "unknown": never reported as fine, never a reason to refuse a write by itself."""
from __future__ import annotations
import errno, os, shutil, sqlite3
from starlette.responses import JSONResponse
from . import config

MESSAGE = ("Storage full: the server has run out of disk space, so this could not be saved. "
           "Nothing you already saved is lost. Please try again in a few minutes.")
READY_FLOOR_DEFAULT_MB = 500     # OPERATOR_READY_MIN_DISK_MB's default (readiness.READY_MIN_DISK_MB)
FULL_DEFAULT_MB = 16
WRITE_METHODS = ("POST", "PUT", "PATCH")
ALWAYS = ("/api/auth/logout",)   # ending a session is never refused for space
_FULL_ERRNOS = {errno.ENOSPC, getattr(errno, "EDQUOT", errno.ENOSPC)}
_SQLITE_FULL = ("database or disk is full", "disk is full", "disk full")


def _int(name, default):
    try: return max(0, int((os.environ.get(name) or "").strip() or default))
    except ValueError: return default


def floor_setting():
    """(MB, the variable it came from). THROTTLE_MIN_FREE_MB when set, else OPERATOR_READY_MIN_DISK_MB."""
    if (os.environ.get("THROTTLE_MIN_FREE_MB") or "").strip(): return _int("THROTTLE_MIN_FREE_MB", 2048), "THROTTLE_MIN_FREE_MB"
    return _int("OPERATOR_READY_MIN_DISK_MB", READY_FLOOR_DEFAULT_MB), "OPERATOR_READY_MIN_DISK_MB"


def full_floor_mb(): return _int("OPERATOR_STORAGE_FULL_MB", FULL_DEFAULT_MB)


def free_mb():
    """Free MB in the data directory, or None when it cannot be measured."""
    try: return int(shutil.disk_usage(str(config.DATA_DIR)).free) // 2**20
    except Exception: return None


def state():
    """{'free_mb', 'min_free_mb', 'setting', 'ok'}: ok is False below the floor and None when the probe could not be read."""
    free = free_mb(); floor, name = floor_setting()
    return {"free_mb": free, "min_free_mb": floor, "setting": name, "ok": None if free is None else free >= floor}


def low_reason():
    """None, or the plain reason /ready gives while free space is below the floor."""
    s = state()
    if s["ok"] is not False: return None
    return (f"storage low: {s['free_mb']} MB free in the data directory, below the {s['min_free_mb']} MB floor "
            f"(THROTTLE_MIN_FREE_MB{'' if s['setting'] == 'THROTTLE_MIN_FREE_MB' else '; unset, so ' + s['setting']}). Free space or grow the disk.")


def full():
    free = free_mb()
    return free is not None and free < full_floor_mb()


def is_full_error(exc) -> bool:
    """True for an error that means "no space left": followed through __cause__ / __context__ (a wrapped write error)."""
    seen = 0
    while exc is not None and seen < 6:
        if isinstance(exc, OSError) and exc.errno in _FULL_ERRNOS: return True
        if isinstance(exc, sqlite3.Error) and any(t in str(exc).lower() for t in _SQLITE_FULL): return True
        exc = exc.__cause__ or exc.__context__; seen += 1
    return False


def response():
    return JSONResponse({"detail": MESSAGE, "code": "storage_full"}, status_code=507, headers={"Cache-Control": "no-store", "Retry-After": "120"})


class _StorageGuard:
    """Handle disk errors without buffering or wrapping each response body."""

    def __init__(self, app):
        self.app = app

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http":
            return await self.app(scope, receive, send)
        method, path = scope["method"], scope["path"]
        if method in WRITE_METHODS and path not in ALWAYS and full():
            return await response()(scope, receive, send)
        started = False

        async def forward(message):
            nonlocal started
            if message["type"] == "http.response.start":
                started = True
            await send(message)

        try:
            await self.app(scope, receive, forward)
        except Exception as exc:
            # An interrupted stream cannot be replaced with a second status.
            if started or not is_full_error(exc):
                raise
            print(f"storage full: {method} {path[:120]} -> 507 ({type(exc).__name__})", flush=True)
            await response()(scope, receive, send)


def install(app):
    app.add_middleware(_StorageGuard)
