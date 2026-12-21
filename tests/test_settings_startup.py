"""The compact Settings reads must keep the full views' access and financial semantics."""
import pytest
from fastapi.testclient import TestClient

from operator_ai import autonomy, credits, db, exec_hub, office, settings, tenancy
from tests.test_api_exec import app, owner  # noqa: F401

PRIVACY = "/api/office/workspace-data?privacy_only=1"
CHOICES = "/api/office/rules?choices_only=1"


@pytest.mark.parametrize("url", [PRIVACY, CHOICES])
def test_settings_reads_require_authentication(app, url):
    assert TestClient(app).get(url).status_code == 401


def test_privacy_uses_only_this_workspace_and_no_inventory_queries(app, monkeypatch):
    first, one = owner(app)
    second, two = owner(app)
    pending = {"code": "DEMO", "can_cancel": True}
    monkeypatch.setattr(office, "pending_delete", lambda tid: pending if tid == one else None)
    detail = first.get("/api/office/workspace-data").json()
    assert detail["pending_delete"] == pending and "tables" in detail
    assert two != one

    def forbidden(*args, **kwargs):
        pytest.fail("the privacy card must not count workspace tables")

    monkeypatch.setattr(office, "_n", forbidden)
    for client, expected in [(first, pending), (second, None), (first, pending)]:
        assert client.get(PRIVACY).json() == {
            "client": True, "delete_phrase": detail["delete_phrase"], "pending_delete": expected,
        }


def test_failed_privacy_read_never_reports_no_request(app, monkeypatch):
    client, _ = owner(app)

    def busy(*args):
        raise RuntimeError("DEMO diagnostic")

    monkeypatch.setattr(office, "pending_delete", busy)
    for url in (PRIVACY, "/api/office/workspace-data"):
        response = client.get(url)
        assert response.status_code == 503
        assert "try again" in response.json()["detail"] and "diagnostic" not in response.text


def test_practice_names_need_no_connection_reads_and_fail_closed(app, monkeypatch):
    client, tid = owner(app)
    full = client.get("/api/office/rules").json()["rules"]
    assert len(full) > 10 and all("standing" in row and "mode" in row for row in full)

    def forbidden():
        pytest.fail("the practice picker must not inspect connection modes")

    monkeypatch.setattr(exec_hub, "display_modes", forbidden)
    assert client.get(CHOICES).json() == {"rules": [{"id": row["id"], "label": row["label"]} for row in full]}
    with tenancy.use(tid):
        settings.put("office_tool_rules", {full[0]["id"]: "invalid"})
    assert client.get(CHOICES).status_code == 503
    with tenancy.use(tid):
        assert office.rule(full[0]["id"]) == "block"


@pytest.mark.parametrize("v2", ["0", "1"])
def test_limit_matches_statement_during_and_after_reservations(app, monkeypatch, v2):
    monkeypatch.setenv("OPERATOR_BILLING_V2", v2)
    _, tid = owner(app)
    with tenancy.use(tid):
        before = credits.balance()
        hold = credits.reserve("media_render", 1, "DEMO")
        assert hold
        try:
            statement = credits.balance()
            assert statement["reserved"] > 0 and statement["available"] < statement["balance"]
            with monkeypatch.context() as patch:
                patch.setattr(credits, "member_packs", lambda: pytest.fail("limit read requested the store"))
                assert credits.limit_balance() == {k: statement[k] for k in ("charged", "balance", "allowance")}
                assert autonomy.limits()["credits_cap"] == int(statement["balance"] + statement["allowance"])
        finally:
            credits.release(hold)
        assert credits.limit_balance()["balance"] == before["balance"]


@pytest.mark.parametrize("v2,expected", [(False, 23), (True, 27)])
def test_earlier_cycle_reserved_allowance_matches_billing_version(monkeypatch, v2, expected):
    monkeypatch.setattr(credits, "_charged", lambda: True)
    monkeypatch.setattr(credits, "_v2", lambda: v2)
    monkeypatch.setattr(credits, "_wallet", lambda: dict(allowance=20, allowance_left=15, topup_left=3, cycle_start=2))
    monkeypatch.setattr(db, "q", lambda query: [
        dict(from_allow=4, from_topup=2, amount=6, cycle_start=1),
        dict(from_allow=2, from_topup=1, amount=3, cycle_start=2),
    ])
    assert credits.limit_balance() == {"charged": True, "balance": expected, "allowance": 20}


def test_owner_limit_never_opens_a_wallet(monkeypatch):
    monkeypatch.setattr(credits, "_charged", lambda: False)
    monkeypatch.setattr(credits, "_wallet", lambda: pytest.fail("an uncharged account has no wallet"))
    assert credits.limit_balance() == {"charged": False}
    assert autonomy.limits()["credits_cap"] == 1_000_000


def test_balance_outage_blocks_changes_without_disabling_stop_or_withdrawal(app, monkeypatch):
    client, tid = owner(app)
    path = "/api/assistant/autonomy"
    with tenancy.use(tid):
        settings.put(autonomy.KEY, {**autonomy.DEFAULT, "standing": True, "channels": ["email_send"]})
    with monkeypatch.context() as patch:
        def unavailable():
            raise RuntimeError("DEMO internal details")

        patch.setattr(credits, "limit_balance", unavailable)
        state = client.get(path)
        assert state.status_code == 200 and state.json()["limits"] is None
        assert state.json()["standing"] is True
        for body in [{"credits_cap": 499}, {"channels": []}, {"ad_cap_month": 5}]:
            result = client.post(path, json=body)
            assert result.status_code == 503 and "DEMO" not in result.text
        assert client.post(path, json={"standing": False}).json()["standing"] is False
        assert client.post(path + "/kill", json={}).json()["paused"] is True
        assert client.post(path + "/resume", json={}).status_code == 503
        current = client.get(path).json()
        assert current["paused"] and not current["standing"] and current["channels"] == ["email_send"]
        assert current["credits_cap"] == state.json()["credits_cap"]
    assert client.get(path).json()["limits"]["credits_cap"] > 0
    assert client.post(path + "/resume", json={}).json()["paused"] is False


def test_workspace_stop_checks_active_runs_only_in_this_workspace(app):
    from operator_ai import goals

    first, a = owner(app)
    second, b = owner(app)
    path = "/api/assistant/autonomy"
    initial = {s: s for s in (*goals.LIVE, "paused", "cancelled", "done", "stopped", "failed")}
    for tid in (a, b):
        with tenancy.use(tid):
            goals._ensure()
            for rid, status in initial.items():
                db.x("INSERT INTO goal_runs(id, status, goal) VALUES(?, ?, 'DEMO')", (rid, status))
    response = first.post(path + "/kill", json={})
    assert response.status_code == 200 and response.json()["paused_runs"] == len(goals.LIVE)
    assert response.json()["paused"] and not response.json().get("pause_pending")
    with tenancy.use(a):
        assert {r["id"]: r["status"] for r in db.q("SELECT id, status FROM goal_runs")} == {
            k: ("paused" if k in goals.LIVE else v) for k, v in initial.items()
        }
        assert {r["target"] for r in db.q("SELECT target FROM audit WHERE action='goal_pause'")} == set(goals.LIVE)
        with pytest.raises(ValueError, match="Settings"):
            goals.control("paused", "resume", {"role": "owner"})
        for rid in goals.LIVE:
            with pytest.raises(goals.Cancelled):
                goals.effect_guard({"id": rid})
    assert first.post(path + "/kill", json={}).json()["paused_runs"] == 0
    assert first.post(path + "/resume", json={}).json()["paused"] is False
    with tenancy.use(a):
        assert all(goals.run_status(rid) == "paused" for rid in goals.LIVE)
    assert second.get(path).json()["paused"] is False
    with tenancy.use(b):
        assert {r["id"]: r["status"] for r in db.q("SELECT id, status FROM goal_runs")} == initial
        assert not db.q("SELECT target FROM audit WHERE action='goal_pause'")


@pytest.mark.parametrize("fault", ["IGNORE", "FAIL, 'DEMO diagnostic'"])
def test_unconfirmed_job_pause_keeps_workspace_stopped_and_blocks_resume(app, fault):
    from operator_ai import goals

    client, tid = owner(app)
    path = "/api/assistant/autonomy"
    with tenancy.use(tid):
        goals._ensure()
        db.x("INSERT INTO goal_runs(id,status) VALUES('one','queued'),('two','running')")
        db.x(f"""CREATE TRIGGER demo_busy BEFORE UPDATE OF status ON goal_runs
                  WHEN OLD.id='two' BEGIN SELECT RAISE({fault}); END""")
    result = client.post(path + "/kill", json={})
    assert result.status_code == 200 and result.json()["paused"] is True
    assert result.json()["pause_pending"] and result.json()["paused_runs"] == 0
    assert "diagnostic" not in result.text
    assert client.get(path).json()["pause_pending"] is True
    assert client.post(path + "/resume", json={}).status_code == 409
    with tenancy.use(tid):
        assert autonomy.paused()
        assert not db.q("SELECT target FROM audit WHERE action='goal_pause'")
        assert goals.run_status("one") == "queued"
        assert goals.run_status("two") == "running"
        for rid in ("one", "two"):
            assert goals.step_run(rid) == 0
            with pytest.raises(goals.Cancelled, match="paused"):
                goals.effect_guard({"id": rid})
        db.x("DROP TRIGGER demo_busy")
    retry = client.post(path + "/kill", json={}).json()
    assert retry["paused"] and not retry.get("pause_pending") and retry["paused_runs"] == 2
    assert client.post(path + "/resume", json={}).json()["paused"] is False
