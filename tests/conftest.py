import os, sys, tempfile
_tmp = tempfile.mkdtemp(prefix="opai_test_")
os.environ["OPERATOR_DATA_DIR"] = _tmp            # never touch the live data dir
os.environ.setdefault("OPERATOR_DEMO_DB", os.path.join(_tmp, "operator.db"))   # older test files: one file (tests/test_demo_split.py splits it)
os.environ.setdefault("OPERATOR_AGENTPC_BASE", os.path.join(_tmp, "agentpc-off"))   # agentpc-v1: suite never touches a real member-computer base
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
