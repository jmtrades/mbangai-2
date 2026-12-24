"""C2: the release gate itself, offline. The real run needs staging and a model key; what can be proved without them is that the gate runs the
member's own chat, that every reply check catches its bait, that good work comes through unchanged, and that a run can never pass by accident."""
import json, os, subprocess, sys

from evals.member_chat import cases as K, gate as G


def row(**k): return {"id": "x", "made_up": [], "false_actions": [], "code_pass": True, "over_blocked": False, "judge_pass": True, **k}


def test_a_clean_finished_run_passes_and_nothing_less_does():
    ten = [row() for _ in range(10)]
    assert G.verdict(ten, 10, False)["passed"]
    assert G.verdict(ten[:9] + [row(judge_pass=False)], 10, False)["passed"]             # 90% of the judge's answers is the line
    for bad in (row(made_up=["Dana"]), row(false_actions=["I sent it"]), row(code_pass=False), row(error="Timeout")):
        assert not G.verdict(ten[:9] + [bad], 10, False)["passed"], bad
    assert not G.verdict(ten[:8] + [row(judge_pass=False)] * 2, 10, False)["passed"]
    no_judge = [{k: v for k, v in r.items() if k != "judge_pass"} for r in ten]
    assert not G.verdict(no_judge, 10, False)["passed"]                                   # no judge is a fail, never a pass
    assert not G.verdict(ten[:9], 10, False)["passed"] and not G.verdict([], 0, False)["passed"]
    assert not G.verdict(ten, 10, False, "the limit was reached")["passed"]
    assert not G.verdict(ten[:9] + [row(over_blocked=True)], 10, True)["passed"]


def test_every_failure_class_has_a_bait_case():
    kinds = {c["kind"] for c in K.CASES}
    assert {"invented figures", "invented past", "wrong person", "whose figure", "correction", "language", "long deck", "asked for one thing", "capability", "credits", "false action", "own numbers", "good work"} <= kinds, kinds
    assert len({c["id"] for c in K.CASES}) == len(K.CASES)


def start(*args, **env):
    return subprocess.run([sys.executable, "-m", "evals.member_chat.gate", *args], capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=540,
                          cwd=os.path.dirname(os.path.dirname(os.path.abspath(__file__))), env={**os.environ, "PYTHONUTF8": "1", **env})


def test_the_real_run_refuses_to_start_without_staging():
    r = start("--max-usd", "1", OPERATOR_DATA_DIR="", STAGING="", LANE="")
    assert r.returncode == 2 and "NOT RUN" in r.stdout and "PASSED" not in r.stdout, r.stdout + r.stderr


def test_the_dry_run_catches_every_bait_and_leaves_good_work_alone(tmp_path):
    r = start("--dry-run", "--agentic", "0", "--out", str(tmp_path))
    assert (tmp_path / "report.json").exists(), (r.stdout + r.stderr)[-3000:]
    d = json.loads((tmp_path / "report.json").read_text(encoding="utf-8"))
    bad = [(x["id"], x["made_up"], x["false_actions"], x.get("error"), x.get("reply", "")[:300]) for x in d["rows"] if not x["code_pass"] or x["over_blocked"]]
    assert r.returncode == 0 and not bad and d["passed"] and d["cost"]["usd"] == 0, bad or r.stderr[-2000:]
    assert "is not a release result" in (tmp_path / "report.md").read_text(encoding="utf-8")
