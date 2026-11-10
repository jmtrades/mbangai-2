"""P1: /health and /healthz name the commit the host actually deployed. In the Render image there is no .git, so the
host's RENDER_GIT_COMMIT wins over a hand-set OPERATOR_BUILD_SHA (which went stale once); a stale value is flagged."""
import pytest
from fastapi.testclient import TestClient

SHA = "b" * 40
OLD = "0d60aed7" + "0" * 32


@pytest.fixture()
def rd(monkeypatch):
    from operator_ai import readiness, ai_ledger
    readiness._CAND.clear(); ai_ledger._CAND.update(at=0.0, val=None)
    for k in ("OPERATOR_BUILD_SHA", "OPERATOR_BUILD_STAMP", "RENDER_GIT_COMMIT", "SOURCE_COMMIT", "GIT_COMMIT", "OPERATOR_AI_CANDIDATE_COMMIT"):
        monkeypatch.delenv(k, raising=False)
    monkeypatch.setenv("OPERATOR_READY_NO_GIT", "1")
    yield readiness
    readiness._CAND.clear(); ai_ledger._CAND.update(at=0.0, val=None)


def test_render_commit_beats_a_stale_build_sha_and_is_flagged(rd, monkeypatch):
    monkeypatch.setenv("RENDER_GIT_COMMIT", SHA); monkeypatch.setenv("OPERATOR_BUILD_SHA", OLD)
    c = rd.candidate(refresh=True)
    assert (c["sha"], c["source"], c.get("stale_env_sha")) == (SHA, "RENDER_GIT_COMMIT", True)


def test_matching_build_sha_is_not_flagged(rd, monkeypatch):
    monkeypatch.setenv("RENDER_GIT_COMMIT", SHA); monkeypatch.setenv("OPERATOR_BUILD_SHA", SHA[:8])
    assert not rd.candidate(refresh=True).get("stale_env_sha")


def test_build_sha_still_used_when_the_host_sets_nothing(rd, monkeypatch):
    monkeypatch.setenv("OPERATOR_BUILD_SHA", OLD)
    c = rd.candidate(refresh=True); assert (c["sha"], c["source"]) == (OLD, "OPERATOR_BUILD_SHA")


def test_health_and_healthz_report_the_deployed_commit(rd, monkeypatch):
    monkeypatch.setenv("RENDER_GIT_COMMIT", SHA); rd.candidate(refresh=True)
    from operator_ai.app import app
    c = TestClient(app)
    h = c.get("/health").json(); assert (h["ok"], h["sha"], h["sha_source"]) == (True, SHA, "RENDER_GIT_COMMIT")
    assert c.get("/healthz").json()["candidate"]["sha"] == SHA


def test_ai_ledger_candidate_uses_the_host_commit_without_git(rd, monkeypatch):
    from operator_ai import ai_ledger, config
    monkeypatch.setattr(config, "ROOT", config.ROOT / "no-such-dir-for-git")   # git rev-parse fails here
    monkeypatch.setenv("RENDER_GIT_COMMIT", SHA)
    assert ai_ledger.current_candidate() == SHA


def test_persistence_marker_counts_boots_and_keeps_its_creation_time(rd, monkeypatch, tmp_path):
    from operator_ai import config
    monkeypatch.setattr(config, "DATA_DIR", tmp_path); rd._PERSIST.clear()
    monkeypatch.setenv("RENDER_GIT_COMMIT", "1" * 40); rd.candidate(refresh=True)
    a = rd.persistence_marker(boot=True)
    monkeypatch.setenv("RENDER_GIT_COMMIT", "2" * 40); rd.candidate(refresh=True)   # a redeploy on the same disk
    b = rd.persistence_marker(boot=True)
    assert (a["boots"], b["boots"], b["created_at"], b["first_sha"], b["deploys_seen"]) == (1, 2, a["created_at"], "1" * 40, 2)
    assert rd.persistence_marker() == b and not b["write_error"]
    rd._PERSIST.clear()
