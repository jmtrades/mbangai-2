"""One stop signal for this process's background work (Linux review of b789e869, item 8).

The app starts timer loops (goal runner, schedules, exec hub, trigger scheduler, ops worker, upkeep, alerts, leader heartbeat) and chat
turns run on their own threads. None of them had a way to be told the app is going down: a loop slept and ticked for as long as the
process lived. In production that only mattered for the seconds of a restart. In one long test process it meant a loop or a turn
started by one test kept working, and calling out, while later tests ran.

  wait(seconds)  what a loop sleeps on. Returns True the moment a stop is asked for, so the loop ends instead of ticking again.
  request()      ask everything to stop (the app's shutdown handler; the test suite at the end of each test file). Also runs the
                 registered stop hooks (halt live chat turns, stop the job workers).
  reset()        a new start: clear the signal (the app's startup handler).
  on_stop(fn)    register a hook for request().

Nothing here sends or cancels a provider call that is already on the wire; it stops the next step from starting."""
from __future__ import annotations
import threading

_EV = threading.Event()
_HOOKS: list = []
_LK = threading.Lock()


def requested() -> bool: return _EV.is_set()

def wait(seconds) -> bool:
    """Sleep up to `seconds`. True = a stop was asked for (end the loop); False = the time passed (do the next tick)."""
    return _EV.wait(max(0.0, float(seconds)))

def on_stop(fn):
    with _LK:
        if fn not in _HOOKS: _HOOKS.append(fn)
    return fn

def request():
    _EV.set()
    with _LK: hooks = list(_HOOKS)
    for fn in hooks:
        try: fn()
        except Exception as e: print("shutdown hook:", getattr(fn, "__name__", "?"), type(e).__name__, e)

def reset():
    _EV.clear()
