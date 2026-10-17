import os, sys, tempfile
_tmp = tempfile.mkdtemp(prefix="opai_test_")
os.environ["OPERATOR_DATA_DIR"] = _tmp            # never touch the live data dir
os.environ["OPERATOR_DISABLE_LLM"] = "1"          # offline + deterministic: exercises the fallback paths
sys.path.insert(0, os.path.dirname(os.path.dirname(__file__)))
