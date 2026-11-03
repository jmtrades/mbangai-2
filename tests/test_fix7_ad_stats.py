"""fix7: the member computer's ad-stats recipe read a 'sales' COUNT column as revenue (ROAS 0.01x on a £790 spend) and judged CPA on
leads. Revenue now comes only from a value/revenue column; conversions are the deepest stage present (sales > booked > leads); a
campaign that spent money and got zero sales ranks worst instead of dropping out of the ranking."""
import json, os, subprocess, pytest
from operator_ai.agentpc import recipes as R

PY = "/opt/mbang-agentpc/venv/bin/python"
pytestmark = pytest.mark.skipif(not os.path.exists(PY), reason="member computer venv not installed")

def _run(tmp_path, csv):
    (tmp_path / "uploads").mkdir(); (tmp_path / "uploads" / "a.csv").write_text(csv)
    (tmp_path / "code.py").write_text(R.AD_CODE)
    p = subprocess.run([PY, "code.py"], cwd=tmp_path, capture_output=True, text=True, timeout=120)
    assert p.returncode == 0, p.stderr[-800:]
    return json.loads(p.stdout.strip().splitlines()[-1]), p.stdout

def test_sales_count_is_not_revenue(tmp_path):
    r, out = _run(tmp_path, "campaign,spend,leads,booked,sales\nDEMO Over-50s video,320,41,12,3\nDEMO Beginner carousel,280,22,4,0\nDEMO Song lead form,190,35,9,2\n")
    t = r["totals"]
    assert "roas" not in t and "revenue" not in t
    assert r["key"] == "cpa" and r["conv_label"] == "sales" and t["cpa"] == 158.0 and t["cost_per_lead"] == 8.06 and t["cost_per_booking"] == 31.6
    assert r["best"] == "DEMO Song lead form" and r["worst"] == "DEMO Beginner carousel" and r["zero"] == ["DEMO Beginner carousel"]
    class C:
        def run(self, *a, **k): return "STDOUT:\n" + out
    s = R.ad_stats(C())
    assert "ROAS" not in s and "cost per sale £158.00" in s and "zero sales" in s

def test_meta_export_with_value_column_uses_roas(tmp_path):
    r, _ = _run(tmp_path, "Campaign name,Amount spent (GBP),Impressions,Link clicks,Results,Purchase conversion value\nA,100,10000,200,10,500\nB,50,4000,60,2,40\n")
    assert r["key"] == "roas" and r["totals"]["roas"] == 3.6 and r["best"] == "A" and r["worst"] == "B"
