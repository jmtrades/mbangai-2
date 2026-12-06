"""t972u scenario hunt: offline bootstrap, same isolation as tests/conftest.py (temp data dir, AI off, no network)."""
import os, sys, tempfile
_fixed = os.environ.get("T972U_DATA")   # persist_fuzz: one data dir shared by several processes / restarts (kept, not deleted)
_tmp = _fixed or tempfile.mkdtemp(prefix="opai_t972u_")
os.makedirs(_tmp, exist_ok=True)
os.environ["OPERATOR_DATA_DIR"] = _tmp
os.environ.setdefault("OPERATOR_KB_DIR", os.path.join(_tmp, "kb"))
os.environ.setdefault("OPERATOR_DEMO_DB", os.path.join(_tmp, "operator.db"))
os.environ.setdefault("OPERATOR_AGENTPC_BASE", os.path.join(_tmp, "agentpc-off"))
os.environ["OPERATOR_DISABLE_LLM"] = "1"
os.environ.setdefault("OPERATOR_UPKEEP", "0")
os.environ.setdefault("OPERATOR_TEMPLATE_FALLBACK", "1")
os.environ.setdefault("OPERATOR_PW_ITERATIONS", "1000")
os.environ.setdefault("OPERATOR_PAYWALL", "0")
os.environ.setdefault("OPERATOR_SECRET_KEY", "test-only-state-signing-key")
ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, ROOT)
OUT = os.environ.get("T972U_OUT", "/workspace/review/scenario-hunt-t972u")
import atexit, shutil
if not _fixed: atexit.register(shutil.rmtree, _tmp, True)
