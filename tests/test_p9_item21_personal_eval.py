"""P9 #21: the live personalisation eval. Dry run by default (plan + estimate, no model call); --run needs --approved-by and the
single-use ledger record for purpose eval-personal; a blocked ledger refuses before any call; the profile is restored even when
a call fails; the image carries the runner and the fixture. Offline, no spend."""
import importlib.util, json, sys
from pathlib import Path
import pytest

ROOT = Path(__file__).resolve().parents[1]


def _load():
    spec = importlib.util.spec_from_file_location("run_personal_eval_t", ROOT / "evals" / "personal" / "run_personal_eval.py")
    m = importlib.util.module_from_spec(spec); spec.loader.exec_module(m); return m


def test_dry_run_prints_plan_and_estimate_without_any_model_call(monkeypatch, capsys):
    pe = _load()
    from operator_ai import llm
    monkeypatch.setattr(llm, "chat", lambda *a, **k: (_ for _ in ()).throw(AssertionError("no model call in a dry run")))
    assert pe.main([]) == 0
    out = json.loads(capsys.readouterr().out)
    assert out["plan"]["calls"] == 15 and out["within_cap"] and out["total_usd"]["worst_case"] <= 0.80 and out["cap_usd"] == 0.80
    with pytest.raises(SystemExit): pe.main(["--run"])            # no --approved-by: refused


def test_blocked_ledger_refuses_before_any_call(monkeypatch, tmp_path):
    pe = _load()
    monkeypatch.setattr(pe, "preflight", lambda run_id: "no activation record")
    called = []; monkeypatch.setattr(pe, "_run", lambda *a, **k: called.append(1))
    res = pe.run("Junior", str(tmp_path / "o.json"))
    assert res["refused"].startswith("AI spend blocked") and not called


def test_profile_is_restored_even_when_a_call_fails(monkeypatch):
    pe = _load()
    from operator_ai import tenancy, workers
    from tests.exec_fakes import tenant
    with tenancy.use(tenant()):
        workers.init(); workers.put_profile("eval-personal", {"business_name": "Original Co", "offer": "the original offer"}, "test", demo=True)
        seen = []
        def boom(skill, req, user):
            seen.append(workers.get_profile(user)["data"].get("business_name")); raise RuntimeError("model down")
        monkeypatch.setattr(pe, "_write_one", boom)
        res = pe._run("eval-personal")
        assert set(seen) == {m["profile"]["business_name"] for m in pe.members().values()}   # it really switched A/B/C
        assert workers.get_profile("eval-personal")["data"]["business_name"] == "Original Co"
        assert all(not r["pass"] for r in res["rows"]) and res["errors"]


def test_activation_binds_the_personal_eval(monkeypatch):
    sys.path.insert(0, str(ROOT / "scripts"))
    import importlib; aa = importlib.import_module("ai_activate")
    assert aa.EVAL_MEMBERS["eval-personal"] == "eval-personal" and aa.EVAL_RUNNERS["eval-personal"].name == "run_personal_eval.py"
    assert aa.EVAL_MEMBERS["eval-visual"] == "eval-visual"                  # the visual eval is unchanged
    pe = _load(); assert (pe.EVAL_PURPOSE, pe.EVAL_MEMBER) == ("eval-personal", "eval-personal")


def test_image_carries_the_runner_and_fixture():
    from tests.test_image_includes_evals import image_files
    files = image_files()
    for need in ("/app/evals/personal/run_personal_eval.py", "/app/evals/personal/checks.py", "/app/tests/fixtures/members3.json"):
        assert need in files, need
