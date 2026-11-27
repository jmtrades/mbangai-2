"""Section 17 readiness semantics (readiness.candidate / configuration / runtime_capabilities / ready_report / health_report):
/readyz names the exact candidate (git SHA, else OPERATOR_BUILD_SHA, else a build stamp), its configuration without secret
values, and every unavailable capability; it answers 503 with reasons that say why; REAL_OK never comes from a mock adapter or
from model availability. Offline; temp data dir from conftest; no provider calls."""
import json, subprocess
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from tests._tools import git_exe, path_with

ROOT = Path(__file__).resolve().parents[1]
GOOD = {"disk_free_mb": 50_000, "mem_avail_mb": 4_000, "job_workers": 2, "role": "leader", "queue_depth": 0}


@pytest.fixture()
def rd(monkeypatch):
    from operator_ai import readiness
    readiness._CAND.clear()
    for k in ("OPERATOR_BUILD_SHA", "OPERATOR_BUILD_STAMP", "OPERATOR_READY_NO_GIT", "OPERATOR_ENV"): monkeypatch.delenv(k, raising=False)
    yield readiness
    readiness._CAND.clear()


def _git_head():
    r = subprocess.run([git_exe(), "rev-parse", "HEAD"], cwd=str(ROOT), capture_output=True, text=True)
    return r.stdout.strip() if r.returncode == 0 else None


def test_candidate_is_the_git_sha_of_the_running_checkout(rd, monkeypatch):
    monkeypatch.setenv("PATH", path_with(git_exe()))   # this test's precondition: the app can reach the installed git (the suite's minimal PATH leaves it out)
    head = _git_head()
    if not head: pytest.skip("not a git checkout here (git unavailable)")
    c = rd.candidate()
    assert c["sha"] == head and c["source"] == "git" and c["identified"] and isinstance(c["dirty"], bool)


def test_candidate_falls_back_to_build_sha_then_stamp_then_unidentified(rd, monkeypatch):
    monkeypatch.setenv("OPERATOR_READY_NO_GIT", "1")
    monkeypatch.setenv("OPERATOR_BUILD_SHA", "a" * 40)
    c = rd.candidate(refresh=True); assert (c["sha"], c["source"], c["identified"]) == ("a" * 40, "OPERATOR_BUILD_SHA", True)
    monkeypatch.delenv("OPERATOR_BUILD_SHA"); monkeypatch.setenv("OPERATOR_BUILD_STAMP", "bundle-2026-11-08T10:00Z-e7770a99")
    c = rd.candidate(refresh=True); assert (c["sha"], c["source"], c["build_stamp"]) == (None, "build_stamp", "bundle-2026-11-08T10:00Z-e7770a99")
    monkeypatch.delenv("OPERATOR_BUILD_STAMP")
    if (ROOT / "BUILD_STAMP").exists(): pytest.skip("a BUILD_STAMP file exists in this checkout")
    c = rd.candidate(refresh=True); assert (c["source"], c["identified"]) == ("unidentified", False)


def test_configuration_reports_secret_names_only_on_request_and_never_values(rd, monkeypatch):
    monkeypatch.setenv("OPERATOR_FIXTURE_TOKEN", "DEMO-secret-value-not-real")
    pub = rd.configuration()
    assert "secret_references" not in pub and pub["secret_reference_count"] >= 1 and "DEMO-secret-value-not-real" not in json.dumps(pub)
    ops = rd.configuration(include_secret_names=True)
    assert "OPERATOR_FIXTURE_TOKEN" in ops["secret_references"] and "DEMO-secret-value-not-real" not in json.dumps(ops)
    assert pub["env"] == "development" and pub["production"] is False


def test_ready_report_ok_names_candidate_config_and_unavailable_capabilities(rd):
    code, body = rd.ready_report(dict(GOOD), True, with_scorecard=False)
    assert code == 200 and body["ready"] is True and body["reasons"] == []
    assert body["candidate"]["source"] in ("git", "OPERATOR_BUILD_SHA", "build_stamp", "unidentified")
    caps = body["capabilities"]
    assert set(caps["available"]) | set(caps["unavailable"]) >= {"ffmpeg", "ffprobe", "pdftotext", "pdftoppm", "tesseract", "stt_runtime", "tts_runtime", "playwright"}
    assert all(isinstance(v, str) and v for v in caps["unavailable"].values())   # each missing one names what it blocks


def test_unmeasured_memory_is_reported_not_failed_and_not_zero(rd):
    code, body = rd.ready_report({**GOOD, "mem_avail_mb": None}, True, with_scorecard=False)
    assert code == 200 and body["checks"]["memory"] is None and body["memory_measured"] is False


@pytest.mark.parametrize("change,reason", [
    ({"db": False}, "database not answering"),
    ({"disk_free_mb": 10}, "disk free 10 MB"),
    ({"mem_avail_mb": 5}, "memory available 5 MB"),
    ({"job_workers": 0}, "background job workers are not running"),
])
def test_not_ready_is_503_with_the_reason(rd, change, reason):
    dbok = change.pop("db", True)
    code, body = rd.ready_report({**GOOD, **change}, dbok, with_scorecard=False)
    assert code == 503 and body["ready"] is False and any(reason in r for r in body["reasons"]), body["reasons"]


def test_production_needs_identified_candidate_split_db_and_guard(rd, monkeypatch, tmp_path):
    from operator_ai import db
    monkeypatch.setenv("OPERATOR_ENV", "production"); monkeypatch.setenv("OPERATOR_READY_NO_GIT", "1")
    single = tmp_path / "one.db"
    monkeypatch.setattr(db, "DB", single); monkeypatch.setattr(db, "DEMO_DB", single)
    class NoGuard:
        class state: production_guard = False
    rd.candidate(refresh=True)
    code, body = rd.ready_report(dict(GOOD), True, app=NoGuard, with_scorecard=False)
    txt = " | ".join(body["reasons"])
    assert code == 503 and "unidentified" in txt and "single-file" in txt and "guard" in txt and body["checks"]["production_config"] is False
    monkeypatch.setenv("OPERATOR_BUILD_SHA", "b" * 40); monkeypatch.setattr(db, "DEMO_DB", tmp_path / "demo.db")
    class Guard:
        class state: production_guard = True
    rd.candidate(refresh=True)
    code, body = rd.ready_report(dict(GOOD), True, app=Guard, with_scorecard=False)
    assert code == 200 and body["checks"]["production_config"] is True and body["candidate"]["sha"] == "b" * 40


def test_health_report_names_the_candidate_without_db(rd, monkeypatch):
    monkeypatch.setenv("OPERATOR_READY_NO_GIT", "1"); monkeypatch.setenv("OPERATOR_BUILD_SHA", "c" * 40)
    h = rd.health_report(12.7, "leader")
    assert h == {"ok": True, "uptime_s": 12, "role": "leader", "candidate": {"sha": "c" * 40, "dirty": None, "source": "OPERATOR_BUILD_SHA", "build_stamp": None, "identified": True}}


def test_mocks_and_model_availability_never_promote_real_ok(rd, monkeypatch):
    """The readiness body reports the scorecard as it is: a mock connection test and an available model with budget but no
    open spend gate leave the rows PRACTICE_OK / NEEDS_AI_BUDGET."""
    import time as _t
    from operator_ai import connections, llm, settings
    real = connections.status
    def fake(cid=None):
        out = real(cid)
        for c in out: c["ready"] = True; c["last_test"] = {"ok": True, "ts": _t.time(), "mock": True}
        return out
    monkeypatch.setattr(connections, "status", fake)
    monkeypatch.setattr(llm, "budget_zero", lambda: False); monkeypatch.setattr(llm, "real_available", lambda: True)
    g = settings.get
    monkeypatch.setattr(settings, "get", lambda k, d=None: 1000 if k == "ai_token_budget" else g(k, d))
    sc = rd._scorecard_split()
    statuses = {r["row"]: r["status"] for r in sc["not_real"]}
    for n in rd.AI_ROWS: assert statuses.get(n) == "NEEDS_AI_BUDGET"
    for n in rd.LOGIN_PRACTICE: assert statuses.get(n) == "PRACTICE_OK"
    assert sc["ai_live"] is False and "never promote" in sc["rule"]


def test_readyz_and_healthz_routes_carry_the_new_body_once_app_is_patched():
    """HTTP wiring through operator_ai/app.py (owned by the integrator): fails until the section-17 app.py patch is applied."""
    from operator_ai.app import app
    c = TestClient(app)
    h = c.get("/healthz").json(); assert "candidate" in h
    r = c.get("/readyz"); b = r.json()
    assert r.status_code in (200, 503) and "candidate" in b and "reasons" in b and "capabilities" in b and "configuration" in b
    assert (r.status_code == 200) == (b["reasons"] == [])
