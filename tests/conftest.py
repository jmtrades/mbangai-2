import os, sys, tempfile
_tmp = tempfile.mkdtemp(prefix="opai_test_")
os.environ["OPERATOR_DATA_DIR"] = _tmp            # never touch the live data dir
os.environ.setdefault("OPERATOR_DEMO_DB", os.path.join(_tmp, "operator.db"))   # older test files: one file (tests/test_demo_split.py splits it)
os.environ.setdefault("OPERATOR_AGENTPC_BASE", os.path.join(_tmp, "agentpc-off"))   # agentpc-v1: suite never touches a real member-computer base
os.environ["OPERATOR_AD_CAPS_DEFAULT"] = '{"max_daily_budget": 1000000, "max_increase_pct": 1000000, "max_changes_per_day": 200}'   # legacy tests; test_spend_guard sets strict caps
os.environ["OPERATOR_DISABLE_LLM"] = "1"          # offline + deterministic: exercises the fallback paths
sys.path.insert(0, os.path.dirname(os.path.dirname(__file__)))

import atexit, shutil as _shutil
atexit.register(_shutil.rmtree, _tmp, True)       # don't leave a data dir in /tmp for every test run

# ent-v1: pytest used to exit 134 ("terminate called without an active exception"): daemon threads (job queue, agent turns,
# embeddings) were still writing to the temp data dir while atexit deleted it and the interpreter tore down native libraries
# under them. After the session ends we delete the temp dir and leave with pytest's own exit status, skipping that teardown.
_EXIT = {"status": 0}
def pytest_sessionfinish(session, exitstatus):
    _EXIT["status"] = int(exitstatus)
def pytest_unconfigure(config):
    if os.environ.get("OPERATOR_TEST_HARD_EXIT", "1") == "1":
        import sys as _sys
        try: _sys.stdout.flush(); _sys.stderr.flush()
        except Exception: pass
        _shutil.rmtree(_tmp, True)
        os._exit(_EXIT["status"])


# hardening2: approving an ad change needs a person's tap on that exact card (spend_guard.human_tap), which only the HTTP
# decide routes open. Older feature tests call decide() straight from Python to stand for "the owner tapped Approve", so
# this test-only fixture opens that tap around those direct calls. tests/test_spend_guard.py marks itself real_guard and
# runs with the production behaviour (no tap -> refused).
import pytest as _pytest

@_pytest.fixture(autouse=True)
def _owner_tap_for_direct_decides(request, monkeypatch):
    if request.node.get_closest_marker("real_guard"):
        yield; return
    try:
        from operator_ai import spend_guard as SG, meta_ads, exec_hub, db as _db
    except Exception:
        yield; return
    def wrap(fn, refmaker, usermaker):
        def inner(*a, **kw):
            if SG._TAP.get(): return fn(*a, **kw)
            with SG.human_tap(usermaker(*a, **kw), "test", refmaker(*a, **kw)):
                return fn(*a, **kw)
        inner.__wrapped__ = fn
        return inner
    def _u(a, kw, i):
        u = a[i] if len(a) > i else kw.get("user") or kw.get("u")
        return u if isinstance(u, dict) else {"username": str(u or "owner"), "role": "owner"}
    monkeypatch.setattr(meta_ads, "decide", wrap(meta_ads.decide, lambda *a, **k: f"meta:{a[0]}", lambda *a, **k: _u(a, k, 2)))
    monkeypatch.setattr(exec_hub, "decide", wrap(exec_hub.decide, lambda *a, **k: f"ex:{a[0]}", lambda *a, **k: _u(a, k, 2)))
    monkeypatch.setattr(_db, "decide", wrap(_db.decide, lambda *a, **k: f"queue:{a[0]}",
                                            lambda *a, **k: {"username": str(a[2] if len(a) > 2 else k.get("by", "owner")), "role": "owner"}))
    yield

def pytest_configure(config):
    config.addinivalue_line("markers", "real_guard: run with the production spend approval guard (no test tap)")
