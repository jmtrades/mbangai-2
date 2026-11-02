"""fix7: the member computer's competitor report listed a Cloudflare 'Just a moment...' page as a competitor and cut names mid-word
('..., wit'). Bot-check/error pages are now listed as unreadable, roundup articles are labelled, names are trimmed on a word."""
import json, os, subprocess, pytest
from operator_ai.agentpc import recipes as R

PY = "/opt/mbang-agentpc/venv/bin/python"
pytestmark = pytest.mark.skipif(not os.path.exists(PY), reason="member computer venv not installed")

def test_blocked_pages_left_out_and_names_clean(tmp_path):
    (tmp_path / "research").mkdir()
    long = "Learn piano as an adult with weekly live lessons and video feedback. " * 6
    srcs = [{"title": "Just a moment...", "text": "Checking your browser before accessing", "url": "https://a.example"},
            {"title": "Perfect Piano Academy: Self Directed Learning, with live support", "text": long + " £29/month book a free call", "url": "https://b.example"},
            {"title": "10 Best Piano Courses for Beginners in 2026: (Online) Reviewed", "text": long, "url": "https://c.example"},
            {"title": "Pianoroom - Free trial | Pianoroom", "text": long, "url": "https://d.example", "meta": {"og:site_name": "Pianoroom"}}]
    for i, s in enumerate(srcs, 1): (tmp_path / "research" / f"src_{i}.json").write_text(json.dumps(s))
    (tmp_path / "rep.py").write_text(R.REPORT_CODE % {"topic": json.dumps("online piano lessons")})
    p = subprocess.run([PY, "rep.py"], cwd=tmp_path, capture_output=True, text=True, timeout=120)
    assert p.returncode == 0, p.stderr[-800:]
    r = json.loads(p.stdout.strip().splitlines()[-1])
    assert r["n"] == 3 and r["unreadable"] == 1 and r["priced"] == 1
    assert "Just a moment" not in " ".join(r["names"]) and "Pianoroom" in r["names"]
    assert all(len(n) <= 49 and not n.endswith((" wit", ",")) for n in r["names"])
    md = (tmp_path / r["files"][0]).read_text()
    assert "roundup article" in md and "Pages that blocked the reader" in md and "## 1. Just a moment" not in md
