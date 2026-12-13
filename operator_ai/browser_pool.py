"""One Chromium concurrency pool for browse.py and browser_service.

A 4 GB Render box cannot keep two independent browser semaphores. Both callers take slots from this pool, and a reaper
kills a tagged Chrome that outlived its deadline so a hung renderer cannot pin memory.
"""
from __future__ import annotations

import os
import subprocess
import threading
import time

# Render (4 GB): two Chromes is the ceiling unless OPERATOR_BROWSERS says otherwise. Elsewhere the historical default of 3 stays.
_DEFAULT = "2" if os.environ.get("RENDER") else "3"
SIZE = max(1, int(os.environ.get("OPERATOR_BROWSERS", _DEFAULT)))
POOL = threading.BoundedSemaphore(SIZE)
_LIVE: dict[str, float] = {}
_LK = threading.Lock()
_REAPER = {"on": False}
HARD_S = 100


def note(tag):
    if not tag:
        return
    with _LK:
        _LIVE[str(tag)[:80]] = time.time()
    _ensure_reaper()


def forget(tag):
    with _LK:
        _LIVE.pop(str(tag)[:80], None)


def status():
    with _LK:
        live = len(_LIVE)
    return {"size": SIZE, "live": live}


def _ensure_reaper():
    with _LK:
        if _REAPER["on"]:
            return
        _REAPER["on"] = True
    t = threading.Thread(target=_reap_loop, name="browser-reaper", daemon=True)
    t.start()


def _reap_loop():
    while True:
        time.sleep(20)
        now = time.time()
        with _LK:
            stale = [tag for tag, t0 in _LIVE.items() if now - t0 > HARD_S]
        for tag in stale:
            if os.name == "nt":
                continue
            try:
                subprocess.run(["pkill", "-9", "-f", tag], timeout=8, capture_output=True)
            except Exception:
                pass
            forget(tag)
