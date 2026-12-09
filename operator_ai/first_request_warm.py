"""First-request warm-up (8 Dec 2026). The first member request after a start paid for work that is not that request's own: five
modules imported lazily on the way (whitelabel, voice_net, attribution, sample_scope, office_chat) with ~90 regex compiles between
them, the price book and credit rules read from disk for the first time, the request-log salt, the tenant registry connection, and
each workspace's credit tables / expired-hold sweep. Opening the board pack right after a deploy took ~0.35 s alone and over 0.5 s
on a busy machine (tests/test_A02: "GET is free and instant"), against ~0.03 s for every request after it.

That one-time work now happens at start, not inside a member's request:
  warm_process()      in the startup hook, once per process, synchronous (about 0.2 s): the imports, the regex compiles (by running
                      the member JSON scrubber over a sample line), the price book, credit rules, log salt and registry.
  warm_workspaces()   on a background thread after start (Render only, never under pytest): for each active member workspace, the
                      credit tables are created if missing and, where a wallet already exists, its balance is read once. That is the
                      same read every page view makes, and it runs the expired-hold sweep. No wallet is created here and nothing
                      is charged or granted that a page view would not do.

Both swallow every error: a warm-up can never stop the app starting."""
import importlib, os, threading, time

# modules a signed-in member's first requests import lazily (inside functions / middleware)
MODULES = ("whitelabel", "voice_net", "member_data_guard", "attribution", "sample_scope", "office_chat", "api_office", "paywall", "view_as",
           "public_site", "api_member_areas", "price_book", "credits", "credit_lots", "usage", "request_log", "notifications", "billing_state")
_SAMPLE = '{"ok": true, "text": "Warm-up line: a name, a link https://example.com/page, an email a@b.example and a number 12.", "items": [{"label": "Board pack"}]}'
_STATE = {"process": None, "workspaces": None}
_LOCK = threading.Lock()


def warm_process():
    """Once per process. Returns {"modules": n, "took_s": seconds}; a second call returns the first result with "again": True."""
    with _LOCK:
        if _STATE["process"] is not None: return {**_STATE["process"], "again": True}
        _STATE["process"] = {"modules": 0, "took_s": 0.0}
    t0 = time.perf_counter(); n = 0
    for m in MODULES:
        try: importlib.import_module("operator_ai." + m); n += 1
        except Exception: pass
    for step in (_scrubber, _prices, _log_salt, _registry):
        try: step()
        except Exception: pass
    _STATE["process"] = {"modules": n, "took_s": round(time.perf_counter() - t0, 3)}
    return dict(_STATE["process"])

def _scrubber():
    from . import app as _app
    _app.member_json_text(_SAMPLE)

def _prices():
    from . import price_book, credits
    price_book.current(); price_book.v2_enabled(); credits.config()

def _log_salt():
    from . import request_log
    request_log._salt()

def _registry():
    from . import tenancy
    tenancy.all_tenants()


def warm_workspaces(pause=0.02, limit=5000):
    """Credit tables + one balance read (which sweeps expired holds) for each active member workspace that already has a wallet."""
    from . import tenancy, credits, db
    n = swept = 0; t0 = time.perf_counter()
    for t in tenancy.all_tenants()[:limit]:
        if t.get("kind") != "client" or t.get("status") != "active": continue
        try:
            with tenancy.use(t):
                credits._init()
                if db.q("SELECT 1 AS x FROM credit_wallet WHERE id=1", one=True):
                    credits.balance(); swept += 1
            n += 1
        except Exception: pass
        if pause: time.sleep(pause)      # stay out of the way of real requests
    _STATE["workspaces"] = {"workspaces": n, "wallets_read": swept, "took_s": round(time.perf_counter() - t0, 3)}
    return dict(_STATE["workspaces"])

def start_background(delay=20):
    """Render only, never under pytest (same rule as the other boot warmers): one daemon thread, started once per process."""
    if not os.environ.get("RENDER") or os.environ.get("PYTEST_CURRENT_TEST"): return False
    with _LOCK:
        if _STATE.get("bg"): return False
        _STATE["bg"] = True
    def go():
        time.sleep(delay)
        try: warm_workspaces()
        except Exception as e: print("workspace warm-up:", type(e).__name__)
    threading.Thread(target=go, daemon=True, name="first-request-warm").start()
    return True

def status(): return {k: v for k, v in _STATE.items() if k != "bg"}
