"""fix7: 'write a script for my break-even ad spend' on the member computer ran the competitor-research recipe (no recipe matched,
so the no-AI fallback defaulted to research). Now it has its own recipe, and a no-match job is saved, never swapped for research."""
import json, os, subprocess, types, pytest
from operator_ai.agentpc import recipes as R

PY = "/opt/mbang-agentpc/venv/bin/python"
ASK = ("On your computer, write and run a Python script that works out my break-even ad spend per student at £397 with a "
       "20% refund rate and 30% margin target, and give me the script and the results file.")

def _ctx(text):
    return types.SimpleNamespace(text=text, username="nobody-fix7", key="nobody-fix7")

def test_picks_unit_economics_not_research():
    name, fn = R.pick(ASK, _ctx(ASK))
    assert name == "unit_economics" and fn is R.unit_economics
    assert R.pick("what are my competitors charging", _ctx(""))[0] == "competitor"

def test_inputs_parsed():
    p = R._econ_inputs(_ctx(ASK), ASK)
    assert p["price"] == 397 and abs(p["refund"] - 0.2) < 1e-9 and abs(p["margin"] - 0.3) < 1e-9 and p["cur"] == "£"

@pytest.mark.skipif(not os.path.exists(PY), reason="member computer venv not installed")
def test_script_numbers(tmp_path):
    code = R.ECON_CODE % {"p": repr(json.dumps(R._econ_inputs(_ctx(ASK), ASK)))}
    out = subprocess.run([PY, "-c", code], cwd=tmp_path, capture_output=True, text=True, timeout=60)
    assert out.returncode == 0, out.stderr[-600:]
    r = json.loads(out.stdout.strip().splitlines()[-1])
    assert r["breakeven"] == 317.6 and r["target"] == 198.5      # 397*0.8 ; 317.6 - 397*0.3
    assert (tmp_path / "results/break_even.csv").exists() and "198.5" in (tmp_path / "results/break_even.md").read_text()

def test_fallback_never_runs_research_for_unrelated_job(monkeypatch):
    calls = []
    monkeypatch.setattr(R, "research", lambda c: calls.append("research") or "r")
    c = _ctx("tidy up my notes into a checklist")
    c.run = lambda tool, args, label="": calls.append(tool) or "ok"
    msg = R.fallback(c)
    assert "research" not in calls and "write_file" in calls and "tasks/" in msg
    c2 = _ctx("research the market for adult piano lessons"); c2.run = c.run
    assert R.fallback(c2) == "r"
