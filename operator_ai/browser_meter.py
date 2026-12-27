"""Billing v2 B3: browser / computer-agent minutes.

One BrowserRun per agent run or browser session. It holds the worst case up front (the per-run cap: 60 minutes / 4,200 credits (60 x 70) by
default, owner-configurable), bills per STARTED minute from start to stop, and stops the run early when it is going nowhere:
  * the same tool call with the same arguments 5 times in a row, or
  * no page or state change for 3 minutes.
Stopping settles the hold at the minutes actually used and gives the rest back. Nothing here talks to a provider.
"""
import contextlib, contextvars, hashlib, json, math, threading, time

ACTION = "browser_minute"
CAP_MINUTES = 60
CAP_CREDITS = 4200   # 60 minutes at 70 credits (pb-2026-11-11c)
REPEAT_LIMIT = 5
IDLE_SECS = 180


# MASTER_f630 LB-07 part 2: the most minutes a run started inside this context may hold. A research goal shows its member an estimate
# (goals.estimate) and its browser hold is never bigger than that; the run stops at the cap ('cap') and is settled at the minutes used.
_HOLD_CAP = contextvars.ContextVar("browser_hold_cap_minutes", default=None)


@contextlib.contextmanager
def hold_cap(minutes):
    tok = _HOLD_CAP.set(max(1, int(minutes)))
    try: yield
    finally: _HOLD_CAP.reset(tok)


class Stop(Exception):
    """The run was stopped by the meter (loop, idle or cap). .why is one of 'loop', 'idle', 'cap'."""
    def __init__(self, msg, why):
        super().__init__(msg); self.why = why


def _setting(name, default):
    try:
        from . import settings
        v = settings.get(name, default)
        return int(v) if v not in (None, "") else default
    except Exception:
        return default


def caps():
    return {"minutes": max(1, _setting("browser_run_cap_minutes", CAP_MINUTES)), "credits": max(1, _setting("browser_run_cap_credits", CAP_CREDITS))}


class BrowserRun:
    def __init__(self, job_id=None, clock=time.time, detail=""):
        self.job_id, self.clock, self.detail = job_id, clock, detail
        self.hold = None; self.held_minutes = 0; self.t0 = None; self.stopped = None; self.settled = None; self.short = False
        self._last = None; self._repeat = 0; self._sig = None; self._changed = None; self._lock = threading.Lock()

    # ---- lifecycle
    def start(self):
        from . import credits
        self.t0 = self._changed = self.clock()
        c = caps(); per = max(1e-9, credits.cost(ACTION, 1) or 0)
        self.held_minutes = int(min(c["minutes"], c["credits"] // per)) if per > 1e-9 else c["minutes"]
        self.held_minutes = max(1, self.held_minutes)
        cap = _HOLD_CAP.get()
        if cap is not None and cap < self.held_minutes: self.held_minutes = cap   # LB-07: never more than the estimate the member saw
        try:   # P0-02 / AG-33: inside a chat turn the hold is never more than what the turn's quote has left
            from . import usage as _u
            left = _u.turn_remaining() if credits._charged() else None
            if left is not None and per > 1e-9: self.held_minutes = min(self.held_minutes, int(left // per))
        except Exception:
            pass
        if self.held_minutes < 1:   # no room left in this message's quote: nothing is held, nothing is spent
            self.stopped = "cap"; self.settled = 0
            raise Stop("This message's quote has no room left for a web visit. Ask again and I'll quote the research first.", "cap")
        # Phase 2: hold only what the balance covers (a member with 1,000 credits can still run ~14 minutes). When that runs out the
        # run stops with why='credits': the minutes used are billed, the rest released, everything found so far is kept.
        aff = _affordable_minutes(per)
        if aff is not None and aff < self.held_minutes:
            self.held_minutes, self.short = max(1, aff), True   # aff 0 -> the 1-minute hold below is refused (nothing spent)
        self.hold = credits.reserve_action(ACTION, self.held_minutes, job_id=self.job_id, detail=self.detail or "browser run")
        return self

    def minutes(self, now=None):
        if self.t0 is None: return 0
        return max(1, math.ceil(((now or self.clock()) - self.t0) / 60.0 - 1e-9))

    def stop(self, why="done"):
        """Settle at the started minutes (never more than the hold). Safe to call twice."""
        with self._lock:
            if self.settled is not None: return self.settled
            self.stopped = self.stopped or why
            used = min(self.minutes(), self.held_minutes) if self.t0 is not None else 0
            self.settled = 0
            if self.hold:
                from . import credits, price_book
                usd = round(float((price_book.current().get("cost_basis") or {}).get(ACTION, {}).get("usd") or 0) * used, 6) or None
                self.settled = credits.settle(self.hold, used, provider_cost_usd=usd, detail=f"{used} min, {self.stopped}")
                try:   # AG-26 (DFY A1): the chat turn this run belongs to puts what it kept on its receipt (receipt = ledger delta)
                    from . import usage as _u
                    box = _u._ONE.get()
                    if box is not None: box["extra_spent"] = float(box.get("extra_spent") or 0) + float(self.settled or 0)
                except Exception:
                    pass
            try:
                from . import usage
                usage.record("action:" + ACTION, used, f"browser run {self.stopped}", charge=False)
            except Exception:
                pass
            return self.settled

    def void(self, why="nothing read"):
        """AG-19 (DFY A1): the run produced nothing (no page read, browser didn't start): the whole hold goes back, 0 charged."""
        with self._lock:
            if self.settled is not None: return self.settled
            self.stopped = self.stopped or why; self.settled = 0
            if self.hold:
                from . import credits
                credits.release(self.hold, why)
            return 0

    def __enter__(self): return self.start()

    def __exit__(self, et, e, tb):
        self.stop("stopped: " + getattr(e, "why", type(e).__name__) if et else "done"); return False

    # ---- guards (call before / after every step)
    def observe(self, tool, args=None):
        """Before a step: raise Stop on a loop (same call 5x in a row), an idle run (no change for 3 min) or the per-run cap."""
        now = self.clock()
        key = hashlib.sha1(f"{tool}|{json.dumps(args or {}, sort_keys=True, default=str)}".encode()).hexdigest()
        self._repeat = self._repeat + 1 if key == self._last else 1; self._last = key
        if self._repeat >= REPEAT_LIMIT:
            self._halt("loop"); raise Stop(f"Stopped: the same step ran {REPEAT_LIMIT} times in a row without progress.", "loop")
        if self._changed is not None and now - self._changed >= IDLE_SECS:
            self._halt("idle"); raise Stop("Stopped: nothing on the page changed for 3 minutes.", "idle")
        if self.t0 is not None and now - self.t0 >= self.held_minutes * 60:
            if self.short:
                self._halt("credits")
                raise Stop(f"Paused: out of credits after {self.held_minutes} minutes. Nothing found so far is lost; top up and run it again "
                           "to continue.", "credits")
            self._halt("cap"); raise Stop(f"Stopped at this run's limit of {self.held_minutes} minutes.", "cap")

    def state(self, signature):
        """After a step: pass something that identifies the page/state (url + title, an observation). A change resets the idle timer."""
        sig = hashlib.sha1(str(signature).encode("utf-8", "replace")).hexdigest()
        if sig != self._sig:
            self._sig = sig; self._changed = self.clock()

    def _halt(self, why):
        self.stopped = why; self.stop(why)


def _affordable_minutes(per):
    """Whole minutes the workspace's available balance covers (None when it isn't charged or the balance can't be read)."""
    try:
        from . import credits
        b = credits.balance() or {}
        if not b.get("charged"): return None
        return int(max(0.0, float(b.get("available", b.get("balance")) or 0)) // per)   # LB-07: spendable, not the shown balance
    except Exception:
        return None


def start(job_id=None, detail=""):
    """A started BrowserRun, or None when it can't be metered (e.g. billing v1 / owner workspace: reserve_action gives no hold)."""
    return BrowserRun(job_id=job_id, detail=detail).start()
