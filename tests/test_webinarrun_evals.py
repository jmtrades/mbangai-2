"""Tier A sample of the webinar scenario harness (evals/webinars): a fresh subprocess, throwaway data dir, model off.
The full run (3000 scenarios) is done before promote: python -m evals.core evals.webinars.tier_a -n 3000."""
import json, subprocess, sys
from pathlib import Path
ROOT = Path(__file__).resolve().parents[1]

def test_scenarios_deterministic_and_cover_every_category():
    sys.path.insert(0, str(ROOT))
    from evals.webinars import scenarios as S
    a, b = S.scenarios(400, 7), S.scenarios(400, 7)
    assert a == b and len({x["id"] for x in a}) == 400
    assert {x["category"] for x in a} == set(S.CATS) and all(x["guard"] for x in a)
    from evals.webinars import tier_c as C
    c = C.scenarios(120)
    assert len(c) == 120 and len({x["params"]["topic"] for x in c}) > 20

def test_tier_a_sample_passes_gate(tmp_path):
    d = tmp_path / "data"; d.mkdir()     # the harness imports config before tier_a, so the staging data dir is exported up front (as run_eval.sh does)
    env = {"PATH": "/usr/bin:/bin", "HOME": str(tmp_path), "EVAL_SCRATCH": str(tmp_path), "OPERATOR_DATA_DIR": str(d), "OPERATOR_DEMO_DB": str(d / "operator.db"),
           "OPERATOR_AGENTPC_BASE": str(d / "agentpc-off"), "OPERATOR_DISABLE_LLM": "1", "OPERATOR_AGENT_SCHEDULES": "0"}
    out = tmp_path / "A.jsonl"
    r = subprocess.run([sys.executable, "-W", "ignore", "-m", "evals.core", "evals.webinars.tier_a", "--out", str(out), "-n", "3000", "--limit", "60"],
                       cwd=ROOT, env=env, capture_output=True, text=True, timeout=500)
    assert r.returncode == 0, r.stderr[-2000:]
    rows = [json.loads(x) for x in out.read_text().splitlines()]
    bad = [(x["id"], x.get("why") or x.get("err")) for x in rows if not all(x["checks"].values())]
    assert len(rows) == 60 and not bad, bad[:5]
