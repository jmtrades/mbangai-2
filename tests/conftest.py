import os, sys, tempfile
_tmp = tempfile.mkdtemp(prefix="opai_test_")
os.environ["OPERATOR_DATA_DIR"] = _tmp            # never touch the live data dir
os.environ.setdefault("OPERATOR_DEMO_DB", os.path.join(_tmp, "operator.db"))   # older test files: one file (tests/test_demo_split.py splits it)
os.environ["OPERATOR_NEVER_INVITE"] = "owner.private@gmail.com,owner.second@gmail.com"   # fictional stand-ins for the hashed owner list
os.environ["OPERATOR_DISABLE_LLM"] = "1"          # offline + deterministic: exercises the fallback paths
sys.path.insert(0, os.path.dirname(os.path.dirname(__file__)))

import atexit, shutil as _shutil
atexit.register(_shutil.rmtree, _tmp, True)       # don't leave a data dir in /tmp for every test run
