"""xAI client (OpenAI-compatible). Key loaded at runtime from env or the secrets file; never logged, stored or returned.
Any failure raises LLMError -> agents fall back to retrieval-only/extractive output."""
import json, os, re, time
import httpx
from . import config

def _count(name):   # observability only: a counter can never change the outcome of a call
    try:
        from . import metrics
        metrics.incr(name)
    except Exception: pass

BASE = "https://api.x.ai/v1"
class LLMError(Exception):
    unbilled = False   # True when the provider cannot have billed this attempt (never sent, 404 model gone, 429): safe to try the backup model
import threading
_ST = {"last_ok": None, "last_err": None, "last_err_at": None, "kind": None, "fails": 0, "model_err_at": None}
_stl = threading.Lock()
CREDIT_COOLDOWN = 60   # after a 402, skip calls for 60 s (fast fallback), then probe again

def _kind(m):
    low = m.lower()
    if "402" in m or "credit" in low or "spending" in low: return "credits"
    if "401" in m or "403" in m: return "auth"
    if "429" in m: return "rate_limit"
    if low.startswith("ai busy"): return "busy"
    # audit 596 item 26: name the failure. "ConnectTimeout" is the endpoint not answering at all, so it is checked before "timeout".
    if any(x in low for x in _UNREACHABLE): return "unreachable"
    if "timeout" in low or "timed out" in low: return "timeout"
    if any(x in low for x in ("invalid json", "malformed response", "empty response")): return "bad_output"
    if "not set" in low: return "no_key"
    if "disabled" in low: return "disabled"
    if re.search(r"\bhttp 5\d\d\b", low): return "server"
    return "error"
_UNREACHABLE = ("connecterror", "connecttimeout", "connection refused", "connection reset", "name or service not known", "getaddrinfo", "nodename nor servname",
                "temporary failure in name resolution", "network is unreachable", "no route to host", "all connection attempts failed", "unsupportedprotocol",
                "invalidurl", "[errno 111]", "[winerror 10061]", "[errno -2]", "[errno -3]", "[errno 11001]")

# ---- audit 596 item 26: honest labels by error type. On 596beae5 every fallback after a provider error read "The AI writer was busy
# for a moment ... ask me again in a minute", whatever had failed (a refused key is not a busy spell and asking again does not fix it),
# and /ready said llm "disabled" while the endpoint was simply unreachable. FALLBACK_WORDS: (what happened, what to do about it).
RETRY_SOON = "ask me again in a minute for the full draft"
FALLBACK_WORDS = {
    "busy": ("The AI writer was busy for a moment", RETRY_SOON),
    "rate_limit": ("The AI service rate-limited this request", RETRY_SOON),
    "timeout": ("The AI writer took too long to answer and timed out", "ask me again for the full draft"),
    "unreachable": ("The AI service couldn't be reached from this server (a connection problem)",
                    "ask me again once the connection is back; if it keeps happening, check the connection under Settings if you manage this workspace"),
    "auth": ("The AI service refused this server's access key (a setup problem)",
             "check the AI key in this server's settings if you manage it; asking again won't fix it until that is done"),
    "no_key": ("AI writing isn't connected on this server (no AI key is set)", "connect AI writing in this server's settings if you manage it; asking again won't change it until then"),
    "disabled": ("AI writing is switched off on this server", "switch AI writing on in this server's settings if you manage it; asking again won't change it until then"),
    "credits": ("The AI service's spending limit has been reached", "top up the AI service if you manage it; asking again won't help until then"),
    "bad_output": ("The AI writer answered with something I couldn't use", "ask me again for the full draft"),
    "server": ("The AI service had an error on its side", RETRY_SOON),
    # Accurate for the person chatting: the workspace owner is not told to "ask the workspace owner",
    # and the sentence does not say "AI budget" (that was rewritten into the ungrammatical "check the AI writing").
    "spend_blocked": ("AI writing is paused for this workspace",
                      "Check AI writing for this workspace under Settings if you manage it. If you don't, ask whoever does. Asking again won't change it until that's done"),
    # round on 53d72055, C-1: the hold after a provider failure ("supplier unverified") is a provider problem being re-checked,
    # never the budget sentence above. The next turn runs the re-check itself (_ensure_supplier).
    "provider_recheck": ("The AI provider failed a moment ago; I'm re-checking it now", "try again in a minute for the full draft"),
    "error": ("The AI writer didn't finish this one", "ask me again for the full draft"),
}
RECHECK_CODE = "supplier_unverified"   # ai_ledger._supplier_gate: no real call has succeeded since the last failure
RECHECK_NOTE = "The AI provider failed a moment ago; I'm re-checking it now. Try again in a minute. This is not an AI answer: showing rules-only / saved output, labelled."
def _is_recheck(e):
    if isinstance(e, SpendBlocked): return getattr(e, "code", "") == RECHECK_CODE
    return "supplier unverified" in redact(e).lower()
NON_TRANSIENT = ("auth", "no_key", "disabled", "credits", "spend_blocked")
FALLBACK_TTL = 180.0   # an error explains a fallback only while it is recent: one failure never labels every later reply
_FB = {}; _fbl = threading.Lock()
def _fb_key():
    try:
        from . import tenancy
        return (tenancy.current() or {}).get("id") or ""
    except Exception: return ""
def error_kind(e):
    """auth | no_key | disabled | credits | rate_limit | busy | timeout | unreachable | bad_output | server | spend_blocked | error."""
    if _is_recheck(e): return "provider_recheck"
    if isinstance(e, SpendBlocked): return "spend_blocked"
    m = redact(e)
    return "spend_blocked" if m.startswith("AI spend blocked:") else _kind(m)
def note_fallback(e):
    """Remember why the last model call of this workspace failed (friendly() calls this: every caller that falls back passes through it)."""
    try:
        with _fbl:
            _FB[_fb_key()] = (error_kind(e), time.time())
            if len(_FB) > 2000: _FB.clear()
    except Exception: pass
def clear_fallback():
    with _fbl: _FB.pop(_fb_key(), None)
def fallback_kind(now=None):
    """Why a reply had to fall back right now, by error type; None when no recent failure explains it. A success clears it (_record)
    and it expires after FALLBACK_TTL, so a single error is never repeated on later replies."""
    now = now or time.time()
    with _fbl: hit = _FB.get(_fb_key())
    if hit and now - hit[1] <= FALLBACK_TTL: return hit[0]
    with _stl: st = dict(_ST)
    at = max(st.get("last_err_at") or 0, st.get("model_err_at") or 0)
    if at and now - at <= FALLBACK_TTL and at > (st.get("last_ok") or 0): return st.get("kind") or "error"
    return None
def fallback_reason(now=None):
    """(what happened, what the member can do) for a build that fell back to the outline. Honest by error type; 'busy' only when the
    failure really was a capacity wait."""
    k = fallback_kind(now)
    if k is None:
        if config.DISABLE_LLM: k = "disabled"
        elif not _load_key() and not _proxied(): k = "no_key"
        else: k = "error"
    return FALLBACK_WORDS.get(k, FALLBACK_WORDS["error"])
def ready_state():
    """The one word /ready reports for the model: disabled (switched off by config) | no_key | unreachable | auth_error | out_of_credits |
    rate_limited | timeout | budget_off | spend_blocked | degraded | checking | connected. Never 'disabled' for an endpoint that cannot be
    reached. No probe call is made."""
    return _status_core(False).get("ready", "degraded")

def _record(ok, err=None, key_ok=False):
    """key_ok: the provider authenticated the key and refused only this request (404 model gone, 429 rate limit). The header still
    shows it (model_err_at), but last_err_at, which un-verifies the supplier in ai_ledger.supplier(), is left alone: otherwise the
    ledger holds the CP-02 backup model in exactly the cases it exists for."""
    with _stl:
        if ok: _ST.update(last_ok=time.time(), fails=0); _FB.pop(_fb_key(), None)   # audit 596 item 26: a success ends the last failure's label
        elif key_ok: _ST.update(last_err=redact(err)[:160], model_err_at=time.time(), kind=_kind(str(err)), fails=_ST["fails"] + 1)
        else:
            _ST.update(last_err=redact(err)[:160], last_err_at=time.time(), kind=_kind(str(err)), fails=_ST["fails"] + 1)
            # A follow-on failure after a key check (the real call 500 right after the probe) is the same outage.
            # Stamp the check so the next call waits out the backoff instead of probing again immediately.
            if int(_sup.get("fails") or 0) > 0: _sup["at"] = time.time()

PROBE_EVERY = 120   # seconds between background probes while the state is unknown or in error
_probe = {"at": 0.0, "running": False}
def _probe_bg():
    """Tiny 1-token call in a background thread so the header reflects reality (credits, key, network) without waiting for real traffic."""
    with _stl:
        if _probe["running"] or time.time() - _probe["at"] < PROBE_EVERY: return
        _probe.update(running=True, at=time.time())
    def go():
        try: chat("Reply with OK.", "OK", max_tokens=1, _probe=True)
        except Exception: pass
        finally: _probe["running"] = False
    threading.Thread(target=go, daemon=True).start()

SUPPLIER_RECHECK = float(os.environ.get("OPERATOR_SUPPLIER_RECHECK_S", "30"))   # max seconds between on-demand key checks after a failure
# bot fix on 0811935b, P-2 (C-1): when the in-turn re-check also failed (the provider was still down that second), every turn for the
# next 30 s was held with "re-checking", even after the provider was healthy again. The wait now starts at
# SUPPLIER_RECHECK_MIN and doubles with each key check that fails in a row, up to SUPPLIER_RECHECK: a one-off blip recovers on the
# next turn (a second or two later), and a provider that stays down is still not re-checked on every call.
SUPPLIER_RECHECK_MIN = float(os.environ.get("OPERATOR_SUPPLIER_RECHECK_MIN_S", "1"))
_sup = {"at": 0.0, "fails": 0}; _sup_lock = threading.Lock()
def _recheck_wait():
    n = int(_sup.get("fails") or 0)
    return min(SUPPLIER_RECHECK, SUPPLIER_RECHECK_MIN * (2 ** max(0, n - 1)))
def _ensure_supplier():
    """Launch v2 (12 Nov): the spend ledger refuses every paid call until a real call has succeeded since the last failure (supplier
    verified). That check only ran from the status line, which never probes on a workspace whose own budget is 0 (the DEMO
    database), and every deploy starts a new process with no check done, so chat stayed rules-only. Now the first real call
    runs the 1-token key check itself (purpose 'probe', inside the cap), at most once per SUPPLIER_RECHECK seconds; a
    concurrent caller waits for it. Called before taking a concurrency slot, never inside one."""
    try:
        from . import ai_ledger
        sup = ai_ledger.supplier()
        if sup["verified"] or sup["source"] == "none":
            _sup["fails"] = 0
            return
    except Exception:
        return
    with _sup_lock:
        try:
            if ai_ledger.supplier()["verified"]:
                _sup["fails"] = 0
                return
            # round on 53d72055, C-1: the wait between checks is counted from the last check that ran AFTER the failure. A failure
            # newer than the last check means nothing has re-checked it yet, so this turn does (one 1-token call, reserved as
            # usual): the member's next turn after one provider error reaches the provider instead of waiting for the timer.
            # A check that already failed starts the backoff even when a follow-on 500 (the real call after the probe) stamps a
            # newer last_err_at: that is the same outage, not a new one, so it is not probed again on the next call.
            with _stl: _err_at = max(_ST.get("last_err_at") or 0, 0)
            _now = time.time()
            # A check that already failed waits out the backoff only for the outage it checked
            # (_sup["at"] is at or after that failure). A newer failure has not been re-checked yet (C-1).
            if _sup["at"] >= _err_at and _now - _sup["at"] < _recheck_wait():
                # A call that is still inside the backoff must not start the clock again from an earlier
                # probe. Continuous refusals share one check; a gap longer than the wait probes again (P-2).
                _sup["at"] = _now
                return
        except Exception: return
        _sup["at"] = time.time()
        try: chat("Reply with OK.", "OK", max_tokens=1, _probe=True)
        except Exception as e:
            print(f"[llm] key check failed: {redact(e)[:160]}", flush=True)
            # primary model gone / rate limited (unbilled): check the key on the backup model, or the backup could never be reserved
            if getattr(e, "unbilled", False) and BACKUP_MODEL and BACKUP_MODEL != config.LLM_MODEL:
                try: chat("Reply with OK.", "OK", max_tokens=1, _probe=True, model=BACKUP_MODEL)
                except Exception as e2: print(f"[llm] key check on backup failed: {redact(e2)[:160]}", flush=True)
        finally:
            # C-1: a check that fails records its own failure. Stamp the check AFTER it, so that failure is not "newer than the last
            # check": while the provider stays down, checks back off (P-2) up to SUPPLIER_RECHECK apart, not one per turn.
            _sup["at"] = time.time()
            try: _sup["fails"] = 0 if ai_ledger.supplier()["verified"] else int(_sup.get("fails") or 0) + 1
            except Exception: _sup["fails"] = int(_sup.get("fails") or 0) + 1

def status(probe=True):
    """Live AI status for the header: checking | connected | degraded | out_of_credits | disabled.
    Never says 'connected' until a real call has succeeded more recently than the last failure.
    probe=False (used by /ready, which the watchdog polls) reports the last known state without making a 1-token check call.
    Package 42: the authoritative spend gate is mandatory. A "ledger" block (ACTIVE/HELD, health, remaining USD, blocked reason)
    is always included, and while spend is blocked the state is "spend_blocked" with the plain reason in the label."""
    out = _status_core(probe)
    from . import ai_ledger
    led = ai_ledger.ledger_status()
    if led.get("health") == "ledger_missing":
        # audit 596 item 22: with no ledger set up there is no cap in force and nothing "remaining"; the $40 evaluation ceiling
        # (ai_ledger.TOTAL_CAP_USD) was shown as if it were this deployment's budget. Unknown is None, never a number.
        led = {**led, "cap_usd": None, "remaining_usd": None}
    out["ledger"] = led
    return out

def spend_block_reason(purpose="chat"):
    """Plain reason paid AI calls are blocked right now (ledger missing/corrupt, not activated, pricing not verified, no approval,
    cap used up), or None. Read-only. The load-test stub spends nothing and is never blocked."""
    if production_test_modes(): return "AI answers paused by an incompatible test configuration"
    if _stub_on(): return None
    try:
        from . import ai_ledger
        return ai_ledger.block_reason(purpose=purpose)
    except Exception as e:
        return f"spend ledger status unavailable ({type(e).__name__})"

_READY_WORD = {"auth": "auth_error", "rate_limit": "rate_limited", "busy": "rate_limited", "timeout": "timeout", "unreachable": "unreachable",
               "bad_output": "degraded", "server": "degraded", "error": "degraded"}
_KIND_LABEL = {"auth": "the AI service refused the key", "rate_limit": "rate-limited", "busy": "at capacity", "timeout": "timed out",
               "unreachable": "the AI service can't be reached", "bad_output": "unusable answers from the AI service", "server": "the AI service had an error"}
def _status_core(probe):
    """`state` keeps the header's vocabulary (the web header reads it); `ready` is the honest one-word state /ready reports (audit 596
    item 26): "disabled" only when switched off by config, "no_key" when no key is set, "unreachable" when the endpoint cannot be
    reached (also when the budget is 0 or spend is blocked: an endpoint that is down is not 'disabled')."""
    _probe = _probe_bg if probe else (lambda: None)
    if production_test_modes(): return {"state": "disabled", "ready": "disabled", "label": "AI answers are paused right now"}
    if config.DISABLE_LLM: return {"state": "disabled", "ready": "disabled", "label": "AI offline (switched off in this server's settings) · saved AI runs replayed"}
    if not _load_key(): return {"state": "disabled", "ready": "no_key", "label": "AI offline (no AI key set) · saved AI runs replayed"}
    with _stl: st = dict(_ST)
    _ea = max(st.get("last_err_at") or 0, st.get("model_err_at") or 0) or None; st["last_err_at"] = _ea   # the header counts 404/429 too
    err_newer = st["last_err_at"] and (not st["last_ok"] or st["last_err_at"] > st["last_ok"])
    if err_newer and st["kind"] == "unreachable":   # before the budget / spend checks: those would report "disabled" for a dead endpoint
        _probe()
        return {"state": "unreachable", "ready": "unreachable", "kind": "unreachable", "since": st["last_err_at"],
                "label": "AI unreachable: the AI service can't be reached from this server · some output is rules-only"}
    if budget_zero(): return {"state": "disabled", "ready": "budget_off", "label": "AI off (budget 0) · saved answers replayed, rules-only otherwise"}
    why = spend_block_reason()
    if why: return {"state": "spend_blocked", "ready": "spend_blocked", "reason": why,
                    "label": f"AI spend blocked: {why}. Saved answers replayed, rules-only otherwise (labelled, not AI answers)."}
    if not st["last_ok"] and not st["last_err_at"]:
        _probe(); return {"state": "checking", "ready": "checking", "label": "AI: checking connection"}
    if err_newer:
        _probe()   # keep re-checking so it recovers on its own once credits are topped up
        if st["kind"] == "credits": return {"state": "out_of_credits", "ready": "out_of_credits", "label": "AI paused (credits) · saved AI runs replayed", "since": st["last_err_at"]}
        return {"state": "degraded", "ready": _READY_WORD.get(st["kind"], "degraded"), "kind": st["kind"], "since": st["last_err_at"],
                "label": f"AI degraded ({_KIND_LABEL.get(st['kind'], st['kind'])}): some output is rules-only"}
    if time.time() - st["last_ok"] > 900: _probe()
    return {"state": "connected", "ready": "connected", "label": "AI connected", "last_ok": st["last_ok"]}

KEY_SOURCE = "none"   # "env" | "file" | "none": where the key was found (ai_ledger.supplier reports this, never the key)
def _load_key():
    global KEY_SOURCE
    k = os.environ.get("XAI_API_KEY", "").strip()
    if k:
        if KEY_SOURCE == "none": KEY_SOURCE = "env"
        return k
    try:
        if not config.secrets_file_allowed(): raise OSError("J6: env only on this host")
        for line in config.SECRETS_FILE.read_text().splitlines():
            if line.strip().startswith("XAI_API_KEY="):
                v = line.split("=", 1)[1].strip().strip('"').strip("'")
                if v: os.environ["XAI_API_KEY"] = v; KEY_SOURCE = "file"; return v
    except Exception:
        pass
    KEY_SOURCE = "none"
    return ""

def redact(s):
    k = os.environ.get("XAI_API_KEY", "")
    s = str(s)
    if k: s = s.replace(k, "[REDACTED]")
    return re.sub(r"(xai-|Bearer\s+)[A-Za-z0-9_\-]{8,}", r"\1[REDACTED]", s)[:300]

_OFF = threading.local()
class offline:
    """Context manager: no AI calls at all on this thread (chat raises, available() is False). Used by zero-AI maintenance like the demo reset."""
    def __enter__(self): self.prev = getattr(_OFF, "on", False); _OFF.on = True; return self
    def __exit__(self, *a): _OFF.on = self.prev
def budget_zero():
    """True = no AI spend approved for this workspace right now (agents use saved/replayed output or their rules-only path, labelled).
    A1 (20 Nov): ONE gate. The spend ledger (the per-commit activation or Junior's standing member approval, the same check every real
    call passes through in _ledger_begin) decides. The older per-workspace settings.ai_token_budget can still switch AI ON for a
    workspace (the ledger then still gates every real call), but a 0 there no longer turns member AI OFF behind the ledger's back:
    on 74f11483 it did, so chat answered rules-only while ai_standing.py printed ACTIVE."""
    try:
        from . import settings
        if int(settings.get("ai_token_budget", 0) or 0) > 0: return False
    except Exception:
        return True   # fail closed
    return _ledger_blocks()
def _ledger_blocks(purpose="chat"):
    try:
        from . import ai_ledger
        return ai_ledger.block_reason(purpose=purpose) is not None
    except Exception:
        return True   # fail closed

AI_OFF_PLAIN = {   # member-facing reasons: plain words, never a provider, a file or a ledger term
    "disabled": "AI answers are switched off on this server",
    "no_key": "AI answers are not connected on this server yet",
    "paused": "AI answers are paused right now",
    "today": "AI answers are paused for today: today's AI allowance is used up (back after midnight UTC)",
    "used_up": "AI answers are paused: the AI allowance is used up",
    "meter": "this workspace has reached today's usage limit",
}
def production_test_modes():
    """Neither play back answers nor send a paid request from a misconfigured test process."""
    modes = []
    if _stub_on(): modes.append("OPERATOR_LLM_STUB")
    if _cache_dir(): modes.append("OPERATOR_LLM_CACHE")
    if os.environ.get("OPERATOR_LLM_CACHE_ONLY", "").strip() == "1": modes.append("OPERATOR_LLM_CACHE_ONLY")
    if not modes: return ()
    from .live_ops import production
    return tuple(modes) if production() else ()


def ai_state(purpose="chat"):
    """A1: the single 'is AI on for this member right now' answer, with a plain reason. Same inputs as the real call path:
    DISABLE_LLM / offline(), the key, the spend ledger (block_reason: activation or standing approval, caps) and the usage meter.
    Returns {"on": bool, "code": str, "reason": str|None (member-facing), "detail": str|None (owner-facing)}."""
    if production_test_modes(): return {"on": False, "code": "paused", "reason": AI_OFF_PLAIN["paused"], "detail": "test configuration in production"}
    if config.DISABLE_LLM or getattr(_OFF, "on", False): return {"on": False, "code": "disabled", "reason": AI_OFF_PLAIN["disabled"], "detail": "DISABLE_LLM/offline"}
    if not _load_key(): return {"on": False, "code": "no_key", "reason": AI_OFF_PLAIN["no_key"], "detail": "no AI key source"}
    try:
        from . import ai_ledger
        why = ai_ledger.block_reason(purpose=purpose)
    except Exception as ex:
        why = f"ledger unreadable: {type(ex).__name__}"
    if why:
        code = "today" if ("resets 00:00 UTC" in why) else ("used_up" if "used up" in why else "paused")
        return {"on": False, "code": code, "reason": AI_OFF_PLAIN[code], "detail": why}
    if _meter_over(): return {"on": False, "code": "meter", "reason": AI_OFF_PLAIN["meter"], "detail": "usage meter over"}
    return {"on": True, "code": "on", "reason": None, "detail": None}
def _meter_over():
    try:
        from . import usage as _um; return _um.over("tokens") or _um.over("llm_call")
    except Exception: return False
def _off(): return config.DISABLE_LLM or getattr(_OFF, "on", False) or bool(production_test_modes()) or budget_zero() or _meter_over()

_DEMO = threading.local()
class demo_proxy:
    """DEMO tenant only (see demo_ai.py): model calls on this thread run on the owner's EXISTING budget via demo_ai.call
    (daily cap, deadline, OPERATOR_VOICE_DEMO_AI=0 off). offline() still wins. The budget setting is never changed."""
    def __init__(self, deadline=25.0): self.deadline = deadline
    def __enter__(self): self.prev = getattr(_DEMO, "on", None); _DEMO.on = self.deadline; return self
    def __exit__(self, *a): _DEMO.on = self.prev
import contextvars as _cv
_DEMO_CTX = _cv.ContextVar("llm_demo_pass", default=None)   # chat turns: inherited by worker threads started with copy_context().run
class demo_pass:
    """Same as demo_proxy, carried in a context variable so every step of a chat turn (which runs tools on copy_context() threads)
    gets the DEMO AI pass, not only the thread that set it."""
    def __init__(self, deadline=60.0): self.deadline = deadline
    def __enter__(self): self.tok = _DEMO_CTX.set(self.deadline); return self
    def __exit__(self, *a): _DEMO_CTX.reset(self.tok)
def _demo_deadline(): return getattr(_DEMO, "on", None) or _DEMO_CTX.get()
def _proxied(): return bool(_demo_deadline()) and not config.DISABLE_LLM and not getattr(_OFF, "on", False)

def available():
    if _proxied():
        from . import demo_ai
        return demo_ai.on()
    return real_available()
def real_available(): return (not _off()) and bool(_load_key())

def member_visible_fallback(e):
    """A note a member may read. The ledger reason stays in the server log: it names models and providers."""
    kind = error_kind(e)
    note_fallback(e)
    if kind == "timeout": return "The response timed out. Please try again."
    if kind in ("busy", "rate_limit"): return "The service is busy. Please try again shortly."
    return "I couldn't complete that request. Please try again."

def friendly(e):
    note_fallback(e)   # audit 596 item 26: the reply that follows this fallback names the real reason (fallback_reason)
    f = _friendly(e)
    return f if f.startswith(("AI offline", "AI busy", "AI spend blocked", "The AI provider failed")) else f + f" [detail: {redact(e)[:160]}]"

SPEND_BLOCKED_NOTE = "AI spend blocked: {reason}. This is not an AI answer: showing rules-only / saved output, labelled."

def _friendly(e):
    if _is_recheck(e): return RECHECK_NOTE
    if isinstance(e, SpendBlocked): return SPEND_BLOCKED_NOTE.format(reason=e.reason)
    m = redact(e); low = m.lower()
    if m.startswith("AI spend blocked:"): return SPEND_BLOCKED_NOTE.format(reason=m[len("AI spend blocked:"):].strip())
    if m.startswith("AI busy"): return m if "today's AI capacity" in m else BUSY
    if "402" in m or "credit" in low or "spending" in low: return "AI unavailable: the AI service's spending limit was reached. Showing retrieval-only output."
    if "401" in m or "403" in m: return "AI unavailable: the AI service refused the connection. Showing retrieval-only output."
    if "429" in m: return "AI rate-limited. Showing retrieval-only output."
    if _kind(m) == "unreachable": return "AI unavailable: the AI service can't be reached from this server (a connection problem). Showing retrieval-only output."
    if "timeout" in low or "timed out" in low: return "AI timed out. Showing retrieval-only output."
    if _kind(m) == "bad_output": return "AI unavailable: the AI service answered with something unusable. Showing retrieval-only output."
    if "not set" in low or "disabled" in low: return "AI offline right now (rules-only mode). Saved AI output is replayed where one exists, labelled."
    return f"AI unavailable ({m}). Showing retrieval-only output."

# Dev/eval-only replay cache (off unless OPERATOR_LLM_CACHE is set): records model replies keyed by the exact request so citation
# post-processing can be iterated offline at zero AI cost. OPERATOR_LLM_CACHE_ONLY=1 makes a cache miss fail (no new AI calls).
def _cache_dir():
    d = os.environ.get("OPERATOR_LLM_CACHE", "").strip()
    return d or None
def _cache_key(body):
    import hashlib
    return hashlib.sha256(json.dumps(body, sort_keys=True).encode()).hexdigest()
def _cache_get(body):
    d = _cache_dir()
    if not d: return None
    f = os.path.join(d, _cache_key(body) + ".txt")
    if os.path.exists(f): return open(f, encoding="utf-8").read()
    if os.environ.get("OPERATOR_LLM_CACHE_ONLY") == "1": raise LLMError("cache miss (cache-only replay mode)")
    return None
def _cache_put(body, text):
    d = _cache_dir()
    if not d: return
    os.makedirs(d, exist_ok=True)
    with open(os.path.join(d, _cache_key(body) + ".txt"), "w", encoding="utf-8") as fh: fh.write(text)

# ---- Package 42: authoritative spend ledger + MANDATORY gate (operator_ai/ai_ledger.py). Every real network call is first
# reserved against an activated ledger, verified pricing and a bound approval (anything missing -> SpendBlocked BEFORE any I/O,
# whatever the environment says), committed with the actual usage afterwards, and marked UNKNOWN (never released, never blindly
# retried) when the request went out but the outcome is unclear. Only calls that provably never left the box, or were refused
# unbilled (401/402/403/404/429), are released, and only those may be retried.
class SpendBlocked(LLMError):
    """The spend gate denied the call. .code is stable (ledger_missing, pricing_unverified, no_approval, over_cap, ...),
    .reason is the plain sentence the chat/UI shows. Callers' rules-only/replay fallbacks stay labelled as not-AI."""
    def __init__(self, code, reason):
        self.code, self.reason = code, reason
        super().__init__(f"AI spend blocked: {reason}")
def _ledger_on(): return True   # kept for callers/tests that ask; the gate cannot be switched off
def _log_spend_block(code, reason, purpose=""):
    """Render logs must show why a paid call was refused. The reason is the ledger's plain sentence; secrets are stripped."""
    safe = redact(reason)[:300]
    where = f", purpose={purpose}" if purpose else ""
    print(f"[llm] AI call blocked by spend check ({code}{where}): {safe}", flush=True)
def _ledger_begin(body, purpose, images=0):
    from . import ai_ledger
    try: return ai_ledger.begin(body, purpose, images=images)
    except ai_ledger.LedgerError as e:
        code, reason = getattr(e, "code", "held"), getattr(e, "reason", str(e))
        _log_spend_block(code, reason, purpose)
        raise SpendBlocked(code, reason) from None
    except OSError as e:   # launch v2: e.g. ledger files a root shell created (PermissionError): blocked and labelled, never a raw crash
        print(f"[llm] spend ledger file error: {type(e).__name__}: {getattr(e, 'filename', '') or ''}", flush=True)
        raise SpendBlocked("ledger_io", f"the spend ledger files can't be opened by the app ({type(e).__name__}); restart the service to repair ownership") from None
def _ledger_end(rid, body, usage=None, status=None, error=None, sent=True):
    """status 200 with usage -> commit; otherwise failed() decides release (never sent / never-billed rejection) vs unknown.
    A ledger write failure after a sent request is itself an LLMError: spend must never happen unrecorded."""
    if rid is None: return
    from . import ai_ledger
    try:
        if status == 200 and usage is not None: ai_ledger.finish(rid, body, usage)
        else: ai_ledger.failed(rid, status, error, sent=sent)
    except ai_ledger.LedgerError as e: raise LLMError(f"AI ledger: {e}") from None
    except OSError as e: raise LLMError(f"AI ledger file error after the call: {type(e).__name__}") from None
def _never_sent(e):
    """True only for errors raised before a single request byte could reach the provider (connection never established)."""
    return isinstance(e, (httpx.ConnectError, httpx.ConnectTimeout, httpx.UnsupportedProtocol, httpx.InvalidURL))
UNKNOWN_NOTE = " (outcome unknown: the request may have been processed; it is held against the AI budget until reconciled and was not retried)"

USAGE = {"calls": 0}; _ul = threading.Lock()
def _add_usage(u):
    """Sum the numeric usage fields the API returns (prompt/completion tokens, and cost if the API reports it) for spend reporting."""
    try:
        from . import usage as _um; _um.record_llm(u)   # per-workspace, per-user metering (W6)
    except Exception: pass
    with _ul:
        USAGE["calls"] += 1
        for k, v in u.items():
            if isinstance(v, (int, float)): USAGE[k] = USAGE.get(k, 0) + v
            elif isinstance(v, dict):
                for k2, v2 in v.items():
                    if isinstance(v2, (int, float)): USAGE[f"{k}.{k2}"] = USAGE.get(f"{k}.{k2}", 0) + v2

# ---- capacity gate (launch, 1 Nov 2026): at most N model calls in flight for the whole server, and a few per member workspace,
# so 100+ members at once queue briefly instead of piling up threads/timeouts. Waiting too long -> a friendly "busy" error that
# every caller already turns into its labelled fallback.
MAX_INFLIGHT = int(os.environ.get("OPERATOR_LLM_MAX_INFLIGHT", "32"))
PER_WS_INFLIGHT = int(os.environ.get("OPERATOR_LLM_PER_WORKSPACE", "3"))
SLOT_WAIT = float(os.environ.get("OPERATOR_LLM_SLOT_WAIT", "40"))
BUSY = "AI busy: lots of people are using it right now. Try again in a minute."
_GSEM = threading.BoundedSemaphore(MAX_INFLIGHT)
_WS, _WSL = {}, threading.Lock()
def _ws_key():
    try:
        from . import tenancy
        t = tenancy.current()
        return t["id"] if t and t.get("kind") == "client" else None
    except Exception: return None
class _slot:
    def __enter__(self):
        self.k = _ws_key(); deadline = time.time() + SLOT_WAIT
        if self.k:   # launch48: platform-wide daily member AI ceiling (global_cap.py) -> the same friendly busy fallback
            from . import global_cap
            if global_cap.over(): _count("ai_busy_fallbacks"); raise LLMError(global_cap.MSG)
        if self.k:
            while True:
                with _WSL:
                    if _WS.get(self.k, 0) < PER_WS_INFLIGHT: _WS[self.k] = _WS.get(self.k, 0) + 1; break
                if time.time() > deadline: _count("ai_busy_fallbacks"); raise LLMError(BUSY)
                time.sleep(0.25)
        if not _GSEM.acquire(timeout=max(0.1, deadline - time.time())):
            self._ws_release(); _count("ai_busy_fallbacks"); raise LLMError(BUSY)
        if time.time() - (deadline - SLOT_WAIT) > 0.05: _count("ai_slot_waits")
        return self
    def _ws_release(self):
        if self.k:
            with _WSL:
                _WS[self.k] = max(0, _WS.get(self.k, 1) - 1)
                if not _WS[self.k]: _WS.pop(self.k, None)
    def __exit__(self, *a): _GSEM.release(); self._ws_release()
def inflight(): return {"max": MAX_INFLIGHT, "free": _GSEM._value, "per_workspace": PER_WS_INFLIGHT, "workspaces_busy": len(_WS)}

# ---- load-test stub (staging only): OPERATOR_LLM_STUB=1 answers every model call locally after a simulated provider latency
# (OPERATOR_LLM_STUB_MS, default 1500), still through the capacity gate and usage metering, so a scale test exercises the real
# queueing and credit paths with zero AI spend. Never set on live (Render and the systemd unit do not set it).
def _stub_on(): return os.environ.get("OPERATOR_LLM_STUB") == "1"
_STUB_TEXT = ("Here's a clear plan for this week:\n\n- **Step 1:** pick one offer and one audience.\n- **Step 2:** post one helpful "
              "piece a day.\n- **Step 3:** follow up with everyone who replies.\n\nStart with step 1 today. (stub reply for load testing)")
def _stub_sleep():
    import random; ms = float(os.environ.get("OPERATOR_LLM_STUB_MS", "1500")); time.sleep(max(0.0, random.uniform(0.6, 1.4) * ms / 1000))
def _stub_chat(json_mode, max_tokens):
    with _slot():
        _stub_sleep()
        try: _add_usage({"prompt_tokens": 900, "completion_tokens": 250, "total_tokens": 1150})
        except Exception: pass
    return ({} if json_mode else _STUB_TEXT), 0.0

BACKUP_MODEL = os.environ.get("OPERATOR_LLM_BACKUP_MODEL", "grok-4.20-0309-reasoning").strip()   # launch v2 CP-02: same xAI key, second model; "" = none
_LAST_MODEL = threading.local()
def _record_model(name):
    from . import turn_evidence
    _LAST_MODEL.m = name
    turn_evidence.model_used(name)


_LAST_END = threading.local()   # B5: the provider says why it stopped. "length" is the token cap, whatever the text looks like
def _ended(choice): _LAST_END.r = (choice or {}).get("finish_reason") or None


def _wrote(system, user, out):
    """B7: credit prices the model came up with itself are kept with the turn, so a reply can't state one as the app's price."""
    from . import turn_evidence
    ev = turn_evidence.CURRENT.get()
    if ev is not None: ev.model_wrote(f"{system}\n{user}", out[0] if isinstance(out, tuple) else out)


def cut_off():
    """True when the last answer on this thread stopped at the token cap instead of finishing."""
    return getattr(_LAST_END, "r", None) in ("length", "interrupted")


def interrupted():
    return getattr(_LAST_END, "r", None) == "interrupted"


def last_model():
    """The model that answered the last chat() on this thread (primary or backup), for labels and the run trace."""
    return getattr(_LAST_MODEL, "m", None)

def chat(system, user, json_mode=False, temperature=0.2, max_tokens=1800, _probe=False, model=None):
    """Degradation chain (launch v2 CP-02): primary model (with its own retry) -> backup model on the same provider, only after an
    outcome the provider cannot have billed -> the caller's labelled cached / knowledge-base answer (LLMError reaches the caller)."""
    m = model or config.LLM_MODEL
    _ended(None)
    try:
        out = _chat_one(system, user, json_mode, temperature, max_tokens, _probe, m); _record_model(m); _wrote(system, user, out)
        if json_mode or _probe or not isinstance(out, tuple) or not (cut_off() and near_cut(out[0]) or broken(out[0], max_tokens)): return out
        try:   # F-025/F-027 rest: one regenerate (same chat-turn charge, F-141) with more room; else close what was left open
            out2 = _chat_one(system, user, json_mode, temperature, min(4000, int(max_tokens * 1.6) + 1), _probe, m); _wrote(system, user, out2)
            if not (cut_off() and near_cut(out2[0]) or broken(out2[0], int(max_tokens * 1.6) + 1)): return out2
        except LLMError: pass
        whole = repair(out[0])
        if cut_off() or near_cut(out[0]):
            from . import turn_evidence
            ev = turn_evidence.CURRENT.get()
            if ev is not None and len(whole) > 200: ev.cuts.append(whole.rstrip()[-60:])   # B5: if this ends up as the reply, the reply says it was cut short
        return whole, out[1]
    except SpendBlocked:
        raise
    except LLMError as e:
        if _probe or model or not BACKUP_MODEL or BACKUP_MODEL == m or not getattr(e, "unbilled", False): raise
        try:
            # An explicit model cannot fall back again. Repair stays on the authoring model.
            return chat(system, user, json_mode, temperature, max_tokens, model=BACKUP_MODEL)
        except LLMError:
            raise e from None

_END = re.compile(r"""[.!?:;)\]"'’”`*_>|-]\s*$""")
_LISTY = re.compile(r"^(?:[-*•]|\d+[.)]|#)")


def near_cut(text):
    """The text stops part-way through a line of prose. A capped answer that happened to end on a full stop or a list item reads complete."""
    last = ((text or "").rstrip().splitlines() or [""])[-1].strip()
    return bool(last) and not _END.search(last) and not last.startswith("#")


def broken(text, max_tokens=1800):
    """A reply a member must not see as-is: an unclosed code fence or bold marker, or prose cut off at the token cap (about 4 chars a
    token, ending mid-sentence on a plain line). Lists and headings that end without a full stop are fine."""
    t = (text or "").rstrip()
    if not t: return False
    if t.count("```") % 2 or t.count("**") % 2: return True
    last = t.splitlines()[-1].strip()
    near_cap = len(t) >= 0.9 * 4 * max(1, int(max_tokens or 0))
    return bool(near_cap and last and not _LISTY.match(last) and not _END.search(last))


def repair(text):
    """Close what the model left open and drop a trailing half-sentence, keeping every complete one."""
    t = (text or "").rstrip()
    if t.count("```") % 2: t += "\n```"
    if t.count("**") % 2:
        i = t.rfind("**"); t = t[:i] + t[i + 2:]
    lines = t.splitlines()
    if lines and not _END.search(lines[-1].strip()) and not _LISTY.match(lines[-1].strip()):
        cut = max(lines[-1].rfind(c) for c in ".!?")
        if cut > 0:
            lines[-1] = lines[-1][:cut + 1]; t = "\n".join(lines).rstrip()
    return t


def _chat_one(system, user, json_mode, temperature, max_tokens, _probe, model):
    if _proxied():
        from . import demo_ai
        if not demo_ai.on(): raise LLMError("LLM disabled: DEMO AI pass off or daily cap reached")
        return demo_ai.call(lambda: _chat_one(system, user, json_mode, temperature, max_tokens, _probe, model), True, deadline=_demo_deadline())
    if _off():
        if not _probe and not config.DISABLE_LLM and not getattr(_OFF, "on", False):
            why = spend_block_reason("probe" if _probe else "chat")
            if why: _log_spend_block("ledger", why, "probe" if _probe else "chat")
            elif _meter_over(): _log_spend_block("meter", "usage meter over", "chat")
        raise LLMError("LLM disabled by OPERATOR_DISABLE_LLM")
    if _stub_on(): return _stub_chat(json_mode, max_tokens)
    from .media_providers import guard_model; guard_model(model)   # text only; image/video is Higgsfield-only
    key = _load_key()
    if not key: raise LLMError("XAI_API_KEY not set")
    if not _probe and _cache_dir():
        _b = {"model": model, "temperature": temperature, "max_tokens": max_tokens,
              "messages": [{"role": "system", "content": system}, {"role": "user", "content": user}], **({"response_format": {"type": "json_object"}} if json_mode else {})}
        ck = _cache_get(_b)
        if ck is not None:
            _cj = json.loads(ck) if json_mode else ck
            if not json_mode or isinstance(_cj, dict): return _cj, 0.0   # a cached non-object answer is asked again, never handed to a caller
    with _stl:
        if not _probe and _ST["kind"] == "credits" and _ST["last_err_at"] and time.time() - _ST["last_err_at"] < CREDIT_COOLDOWN and (not _ST["last_ok"] or _ST["last_err_at"] > _ST["last_ok"]):
            raise LLMError("HTTP 402 (cached): xAI credits / spending limit reached")
    body = {"model": model, "temperature": temperature, "max_tokens": max_tokens,
            "messages": [{"role": "system", "content": system}, {"role": "user", "content": user}]}
    if json_mode: body["response_format"] = {"type": "json_object"}
    t = time.time()
    purpose = "probe" if _probe else "chat"
    if not _probe: _ensure_supplier()
    with _slot():
      for attempt in range(2):  # one retry, and ONLY after an unbilled outcome (never sent, or 429): never after an unknown one
        _rid = _ledger_begin(body, purpose)   # mandatory gate: SpendBlocked before any I/O
        try:
            r = httpx.post(BASE + "/chat/completions", json=body, headers={"Authorization": f"Bearer {key}"}, timeout=config.LLM_TIMEOUT)
        except Exception as e:
            sent = not _never_sent(e)
            _ledger_end(_rid, body, error=type(e).__name__, sent=sent)   # sent -> UNKNOWN, kept against the cap
            if not sent and attempt == 0: time.sleep(2); continue
            _record(False, f"{type(e).__name__}: {e}"); _er = LLMError(redact(f"{type(e).__name__}: {e}") + (UNKNOWN_NOTE if sent else "")); _er.unbilled = not sent; raise _er from None
        if r.status_code != 200:
            _ledger_end(_rid, body, status=r.status_code)   # 401/402/403/404/429 released; 5xx and others UNKNOWN
            if r.status_code == 429 and attempt == 0: time.sleep(3); continue
            unk = r.status_code not in (401, 402, 403, 404, 429)
            _record(False, f"HTTP {r.status_code}: {r.text[:200]}", key_ok=r.status_code in (404, 429)); _er = LLMError(redact(f"HTTP {r.status_code}: {r.text[:200]}") + (UNKNOWN_NOTE if unk else "")); _er.unbilled = r.status_code in (404, 429); raise _er
        break
    _record(True)
    _usage = {}
    try: _usage = r.json().get("usage") or {}; _add_usage(_usage)
    except Exception: pass
    _ledger_end(_rid, body, usage=_usage, status=200)
    try: text = r.json()["choices"][0]["message"]["content"].strip(); _ended(r.json()["choices"][0])
    except Exception: raise LLMError("malformed response") from None
    if not text: raise LLMError("empty response")
    if not _probe: _cache_put(body, text if not json_mode else (re.search(r"\{.*\}", text, re.S) or [text])[0])
    if json_mode:
        m = re.search(r"\{.*\}", text, re.S)
        try:
            _j = json.loads(m.group(0) if m else text)
            if not isinstance(_j, dict): raise ValueError("not an object")   # 15 Dec: a bare list / string / number is not the object every caller reads with .get()
            return _j, round(time.time() - t, 1)
        except Exception:   # system-builder: the (billed) text rides on the error, so a caller can still read a truncated answer
            _er = LLMError("model returned invalid JSON"); _er.raw = text[:8000]; raise _er from None
    return text, round(time.time() - t, 1)


class _Retry(Exception): pass
STREAM_TRIES = max(1, int(os.environ.get("OPERATOR_LLM_STREAM_TRIES", "2")))
STREAM_BACKOFF_S = float(os.environ.get("OPERATOR_LLM_STREAM_BACKOFF_S", "1.5"))

def stream(system, user, temperature=0.4, max_tokens=900, model=None):
    """One independently gated backup only after a confirmed unbilled failure before output."""
    from contextlib import closing
    started, said = False, []
    _ended(None)
    try:
        with closing(_stream_one(system, user, temperature, max_tokens, model)) as source:
            for piece in source:
                started = True; said.append(piece)
                if "credit" in "".join(said[-6:]).lower(): _wrote(system, user, "".join(said))   # before the piece is shown
                yield piece
        if cut_off() and not interrupted(): yield from _carry_on(system, user, temperature, max_tokens, model, "".join(said))
    except LLMError as exc:
        if started or model or not exc.unbilled or not BACKUP_MODEL or BACKUP_MODEL == config.LLM_MODEL:
            raise
        yield from stream(system, user, temperature, max_tokens, BACKUP_MODEL)


CARRY_ON = ("\n\nYour reply so far stopped at the length limit. It ends with:\n<<<\n{tail}\n>>>\nWrite only what comes next, starting with the very next word. "
            "Do not repeat anything, do not start again and do not mention the limit. Finish within the space you have.")


def _carry_on(system, user, temperature, max_tokens, model, said):
    """B5: an answer that hit the token cap is continued once. If it still doesn't end, or can't be continued, the reply says so."""
    from . import completeness
    more = []
    _ended(None)
    try:
        for piece in _stream_one(system, user + CARRY_ON.format(tail=said[-1500:]), temperature, max_tokens, model):
            if not more and said[-1:].isspace(): piece = piece.lstrip()
            more.append(piece); yield piece
    except LLMError: pass
    if cut_off() or not more: yield "\n\n" + completeness.UNFINISHED


def _stream_one(system, user, temperature, max_tokens, model):
    if _proxied() or _off():
        text, _ = chat(system, user, temperature=temperature, max_tokens=max_tokens); yield text; return
    if _stub_on():
        with _slot():
            _stub_sleep()
            try: _add_usage({"prompt_tokens": 900, "completion_tokens": 250, "total_tokens": 1150})
            except Exception: pass
        for w in _STUB_TEXT.split(" "): yield w + " "
        return
    from .media_providers import guard_model; guard_model(model or config.LLM_MODEL)
    key = _load_key()
    if not key: raise LLMError("XAI_API_KEY not set")
    _ensure_supplier()
    body = {"model": model or config.LLM_MODEL, "temperature": temperature, "max_tokens": max_tokens, "stream": True,
            "stream_options": {"include_usage": True},
            "messages": [{"role": "system", "content": system}, {"role": "user", "content": user}]}
    got = False
    for attempt in range(STREAM_TRIES):   # ent-v1 retry with backoff, before the first token AND only after an unbilled outcome
      _rid = None; _usage = None           # (429 or never sent); a 5xx or a drop after send is UNKNOWN and is not retried
      try:
        with _slot():
          _rid = _ledger_begin(body, "stream")   # mandatory gate: SpendBlocked before any I/O
          with httpx.stream("POST", BASE + "/chat/completions", json=body, headers={"Authorization": f"Bearer {key}"}, timeout=config.LLM_TIMEOUT) as r:
            if r.status_code != 200:
                r.read()
                _ledger_end(_rid, body, status=r.status_code); _rid = None
                if r.status_code == 429 and attempt + 1 < STREAM_TRIES: raise _Retry()
                unk = r.status_code not in (401, 402, 403, 404, 429)
                _record(False, f"HTTP {r.status_code}: {r.text[:200]}", key_ok=r.status_code in (404, 429)); _er = LLMError(redact(f"HTTP {r.status_code}: {r.text[:200]}") + (UNKNOWN_NOTE if unk else "")); _er.unbilled = r.status_code in (404, 429); raise _er
            t_end = time.time() + max(120, 3 * config.LLM_TIMEOUT)   # hardening2: a slow-drip stream can't hold a reply (or a slot) forever
            for line in r.iter_lines():
                if time.time() > t_end:
                    if got: _ended({"finish_reason": "interrupted"}); break
                    raise httpx.ReadTimeout("stream exceeded total deadline")
                if not line.startswith("data:"): continue
                data = line[5:].strip()
                if data == "[DONE]": break
                try: j = json.loads(data)
                except Exception: continue
                if j.get("usage"):
                    _usage = j["usage"]
                    try: _add_usage(j["usage"])
                    except Exception: pass
                for ch in j.get("choices") or []:
                    if ch.get("finish_reason"): _ended(ch)
                    piece = (ch.get("delta") or {}).get("content")
                    if piece:
                        if not got: _record_model(body["model"])
                        got = True
                        yield piece
        _ledger_end(_rid, body, usage=_usage, status=200 if _usage is not None else None)   # no usage frame -> UNKNOWN until reconciled
        _rid = None
        if got and getattr(_LAST_END, "r", None) not in ("length", "stop"):
            _ended({"finish_reason": "interrupted"})
            _record(False, "incomplete stream")
            return
        if not got:
            _record(False, "empty response")
            raise LLMError("empty response")
        _record(True)
        return
      except _Retry:
        time.sleep(STREAM_BACKOFF_S * (2 ** attempt)); continue
      except GeneratorExit:   # the reader stopped early: the request was sent, settle with what arrived (no usage -> UNKNOWN)
        _ledger_end(_rid, body, usage=_usage, status=200 if _usage is not None else None)
        raise
      except LLMError:
        _ledger_end(_rid, body, error="LLMError")
        if got:
            _ended({"finish_reason": "interrupted"})
            return
        raise
      except Exception as e:
        sent = not _never_sent(e)
        _ledger_end(_rid, body, error=type(e).__name__, sent=sent)
        if got:
            _ended({"finish_reason": "interrupted"})
            return
        if attempt + 1 < STREAM_TRIES and not sent:
            time.sleep(STREAM_BACKOFF_S * (2 ** attempt)); continue
        err = LLMError(redact(f"{type(e).__name__}: {e}") + (UNKNOWN_NOTE if sent else ""))
        err.unbilled = not sent
        raise err from None


def vision(system, prompt, images, max_tokens=900, temperature=0.2):
    """Read images (screenshots / uploaded ad creatives) with the text model's image input. Analysis only, never generation.
    images: list of (bytes, mime). Same gates as chat(): offline, budget 0, and the mandatory spend gate (reserve -> commit /
    UNKNOWN; worst-case estimate includes an allowance per input image)."""
    import base64
    if _proxied() or _off(): raise LLMError("LLM disabled")
    key = _load_key()
    if not key: raise LLMError("XAI_API_KEY not set")
    content = [{"type": "image_url", "image_url": {"url": f"data:{m};base64,{base64.b64encode(b).decode()}", "detail": "high"}} for b, m in images[:4]]
    content.append({"type": "text", "text": prompt})
    body = {"model": os.environ.get("OPERATOR_VISION_MODEL", config.LLM_MODEL), "temperature": temperature, "max_tokens": max_tokens,
            "messages": [{"role": "system", "content": system}, {"role": "user", "content": content}]}
    _ensure_supplier()
    with _slot():
        _rid = _ledger_begin(body, "vision", images=len(images[:4]))   # mandatory gate: SpendBlocked before any I/O
        try: r = httpx.post(BASE + "/chat/completions", json=body, headers={"Authorization": f"Bearer {key}"}, timeout=max(60, config.LLM_TIMEOUT))
        except Exception as e:
            sent = not _never_sent(e)
            _ledger_end(_rid, body, error=type(e).__name__, sent=sent)
            raise LLMError(redact(f"{type(e).__name__}: {e}") + (UNKNOWN_NOTE if sent else "")) from None
    if r.status_code != 200:
        _ledger_end(_rid, body, status=r.status_code)
        _record(False, f"HTTP {r.status_code}: {r.text[:200]}"); raise LLMError(redact(f"HTTP {r.status_code}: {r.text[:200]}"))
    _record(True)
    _usage = {}
    try: _usage = r.json().get("usage") or {}; _add_usage(_usage)
    except Exception: pass
    _ledger_end(_rid, body, usage=_usage, status=200)
    try: return r.json()["choices"][0]["message"]["content"].strip()
    except Exception: raise LLMError("malformed response") from None
