"""Audit of 596beae5, item 31: operator_ai had 822 except-and-swallow sites. On the outbound paths (publish, send, queue, ledger,
schedules, engine) a swallowed exception is now always written to the log.

    try: ...
    except Exception: _sw.note("exec_hub.propose"); pass

note() reads the exception being handled (sys.exc_info), logs one WARNING line with the place, the exception type and its message
(never a payload), and counts it. The same place + type is logged at most once every LOG_EVERY_S seconds; the line then carries how
many were held back, so a hot loop cannot flood the log and nothing goes unrecorded. It never raises."""
import logging, sys, threading, time

log = logging.getLogger("operator_ai.swallowed")
LOG_EVERY_S = 60.0
_seen = {}          # (where, type name) -> [last logged at, held back since]
_counts = {}        # where -> total swallowed
_lock = threading.Lock()


def note(where, exc=None):
    try:
        e = exc if exc is not None else sys.exc_info()[1]
        name = type(e).__name__ if e is not None else "unknown"
        now = time.time()
        with _lock:
            _counts[where] = _counts.get(where, 0) + 1
            st = _seen.get((where, name))
            if st and now - st[0] < LOG_EVERY_S:
                st[1] += 1; return
            held = st[1] if st else 0
            _seen[(where, name)] = [now, 0]
            if len(_seen) > 4000: _seen.clear()
        msg = str(e)[:300].replace("\n", " ") if e is not None else ""
        log.warning("swallowed at %s: %s: %s%s", where, name, msg, f" (+{held} more of the same since the last line)" if held else "")
    except Exception:   # the logger itself must never break the path it watches
        return


def counts():
    """How many exceptions each place has swallowed since the process started (owner diagnostics, tests)."""
    with _lock: return dict(_counts)
