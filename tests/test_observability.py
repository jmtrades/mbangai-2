"""Observability gaps closed in docs/OBSERVABILITY.md: request log, route p95 and counters, errors.jsonl rotation, budget status,
config digest. Offline. Every data dir is a tmp_path; ledgers and activation records come from tests/_spend_fixture.py."""
import json
import os

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from operator_ai import ai_ledger as L
from operator_ai import config, metrics, request_log as RL
from tests import _spend_fixture as F

TOKEN = "tok-SECRET-abc123"
EMAIL = "jane.member@example.com"


@pytest.fixture
def data_dir(tmp_path, monkeypatch):
    monkeypatch.setattr(config, "DATA_DIR", tmp_path)
    RL._salts.clear()
    return tmp_path


@pytest.fixture
def clean_metrics(data_dir):
    with metrics._lk:
        metrics._q.clear(); metrics._routes.clear(); metrics._counters.clear()
    yield
    with metrics._lk:
        metrics._routes.clear(); metrics._counters.clear()


def _app():
    a = FastAPI()
    a.add_middleware(RL.RequestLogMiddleware)

    @a.get("/api/people/{who}")
    def person(who: str): return {"ok": True}

    @a.get("/api/boom")
    def boom(): raise RuntimeError("boom")

    @a.get("/page")
    def page(): return {"ok": True}
    return a


def _lines(data_dir):
    p = data_dir / "logs" / "requests.jsonl"
    return [json.loads(x) for x in p.read_text(encoding="utf-8").splitlines()] if p.exists() else []


# ---- 1. request log
def test_token_in_query_and_email_in_path_never_reach_the_line(data_dir, clean_metrics):
    r = TestClient(_app()).get(f"/api/people/{EMAIL}?token={TOKEN}&email={EMAIL}", headers={"x-session": f"T.acme.{TOKEN}", "cookie": f"opai_session=T.acme.{TOKEN}"})
    assert r.status_code == 200
    raw = (data_dir / "logs" / "requests.jsonl").read_text(encoding="utf-8")
    assert TOKEN not in raw and EMAIL not in raw and "jane" not in raw and "example.com" not in raw and "token" not in raw and "acme" not in raw
    [line] = _lines(data_dir)
    assert set(line) == {"time", "method", "route", "status", "duration_ms", "tenant", "request_id"}
    assert line["route"] == "/api/people/{who}" and line["method"] == "GET" and line["status"] == 200
    assert line["duration_ms"] >= 0 and len(line["tenant"]) == 16
    assert r.headers["x-request-id"] == line["request_id"]


def test_unmatched_path_with_email_is_logged_by_prefix_only(data_dir, clean_metrics):
    assert TestClient(_app()).get(f"/api/no/such/{EMAIL}?token={TOKEN}").status_code == 404
    [line] = _lines(data_dir)
    assert line["route"] == "(unmatched)/api" and line["status"] == 404 and line["tenant"] is None
    assert EMAIL not in json.dumps(line) and TOKEN not in json.dumps(line)


def test_client_request_id_and_odd_method_are_not_trusted(data_dir, clean_metrics):
    c = TestClient(_app())
    r = c.get("/api/people/x", headers={"x-request-id": EMAIL})
    assert EMAIL not in r.headers["x-request-id"]
    assert EMAIL not in json.dumps(_lines(data_dir))
    c.request("JANE@EXAMPLE", "/api/people/x")
    assert _lines(data_dir)[-1]["method"] == "OTHER"


def test_tenant_hash_is_stable_keyed_and_refused_sessions_get_none(data_dir, clean_metrics):
    a = RL.tenant_hash("acme")
    assert a == RL.tenant_hash("acme") and a != RL.tenant_hash("other")
    assert a not in __import__("hashlib").sha256(b"acme").hexdigest()   # keyed: a guessed id cannot be confirmed without the salt
    scope = {"type": "http", "headers": [(b"x-session", b"T.acme.secret")]}
    assert RL._tenant_id(scope, "/api/x", 200) == "acme" and RL._tenant_id(scope, "/api/x", 401) is None
    assert RL._tenant_id({"type": "http", "headers": []}, f"/t/{EMAIL}/x", 200) is None
    assert RL._tenant_id({"type": "http", "headers": []}, "/t/acme/x", 200) == "acme"
    assert RL._tenant_id({"type": "http", "headers": [(b"x-session", b"owner-session")]}, "/api/x", 200) is None


def test_unhandled_exception_still_gets_a_500_line(data_dir, clean_metrics):
    r = TestClient(_app(), raise_server_exceptions=False).get("/api/boom")
    assert r.status_code == 500
    [line] = _lines(data_dir)
    assert line["status"] == 500 and line["route"] == "/api/boom"


def test_non_api_paths_are_not_logged_and_get_no_header(data_dir, clean_metrics):
    r = TestClient(_app()).get("/page")
    assert r.status_code == 200 and "x-request-id" not in r.headers and _lines(data_dir) == []


def test_log_failure_never_breaks_a_request(data_dir, clean_metrics, monkeypatch):
    (data_dir / "logs").write_text("a file where the directory should be")
    before = RL.STATS["dropped"]
    assert TestClient(_app()).get("/api/people/x").status_code == 200
    assert RL.STATS["dropped"] > before
    def bad(*a, **k): raise OSError("disk gone")
    monkeypatch.setattr(RL, "_finish", bad)
    assert TestClient(_app()).get("/api/people/x").status_code == 200


def test_rotation_is_by_size_with_a_bounded_number_of_files(data_dir, clean_metrics, monkeypatch):
    monkeypatch.setattr(RL, "MAX_BYTES", 200); monkeypatch.setattr(RL, "BACKUPS", 2)
    for i in range(60): RL.write_line({"i": i, "pad": "x" * 40})
    RL.write_line({"i": 60})   # the 60th write may itself have rotated, leaving no active file until the next line
    names = sorted(p.name for p in (data_dir / "logs").iterdir())
    assert names == ["requests.jsonl", "requests.jsonl.1", "requests.jsonl.2"]
    assert all(p.stat().st_size < 400 for p in (data_dir / "logs").iterdir())
    newest = json.loads((data_dir / "logs" / "requests.jsonl.1").read_text().splitlines()[-1])["i"]
    oldest = json.loads((data_dir / "logs" / "requests.jsonl.2").read_text().splitlines()[0])["i"]
    assert oldest < newest


def test_a_rotation_held_by_another_worker_is_skipped_and_a_stale_lock_clears(data_dir, monkeypatch):
    logs = data_dir / "logs"; logs.mkdir()
    f = logs / "requests.jsonl"; f.write_text("x" * 500)
    lock = logs / "requests.jsonl.rotate.lock"; lock.write_text("")
    assert RL._rotate(f, 100, 2) is False and f.exists()
    os.utime(lock, (1, 1))
    assert RL._rotate(f, 100, 2) is False and not lock.exists()   # stale lock removed; the next write rotates
    assert RL._rotate(f, 100, 2) is True and (logs / "requests.jsonl.1").exists()


def test_real_app_has_the_hook_and_logs_route_templates(tmp_path, monkeypatch):
    monkeypatch.setattr(config, "DATA_DIR", tmp_path); RL._salts.clear()
    from operator_ai.app import app
    assert any(m.cls is RL.RequestLogMiddleware for m in app.user_middleware)
    assert app.user_middleware[0].cls is RL.RequestLogMiddleware   # outermost, so guard refusals are logged too
    with TestClient(app) as c:
        r = c.get(f"/api/health?token={TOKEN}")
        c.get(f"/api/uploads/{EMAIL}?token={TOKEN}")
    assert r.status_code == 200 and r.headers["x-request-id"]
    raw = (tmp_path / "logs" / "requests.jsonl").read_text(encoding="utf-8")
    assert TOKEN not in raw and EMAIL not in raw
    routes = [json.loads(x)["route"] for x in raw.splitlines()]
    assert "/api/health" in routes


# ---- 2. route p95 and counters
def test_route_p95_is_per_route_and_memory_is_bounded(data_dir, clean_metrics):
    for i in range(100): metrics.record_route("/api/fast", 10)
    for i in range(40): metrics.record_route("/api/slow", 1000 + i)
    a = metrics.aggregate()
    rows = {r["route"]: r for r in a["top_routes"]}
    assert rows["/api/fast"]["p95_ms"] == 10 and rows["/api/slow"]["p95_ms"] >= 1030
    assert a["top_routes"][0]["route"] == "/api/fast"
    for i in range(metrics.ROUTE_SAMPLES * 2): metrics.record_route("/api/fast", 10)
    for i in range(metrics.ROUTE_MAX * 3): metrics.record_route(f"/api/r{i}", 1)
    assert len(metrics._routes) == metrics.ROUTE_MAX
    assert all(len(d) <= metrics.ROUTE_SAMPLES for d in metrics._routes.values())
    assert len(metrics.aggregate()["top_routes"]) == metrics.TOP_ROUTES


def test_old_route_samples_leave_the_window(data_dir, clean_metrics):
    import time
    metrics.record_route("/api/old", 5, now=time.time() - metrics.WINDOW_S - 5)
    assert metrics.aggregate()["top_routes"] == []


def test_counters_sum_across_workers_and_unrecorded_is_none_not_zero(data_dir, clean_metrics):
    import time
    assert metrics.aggregate()["counters"] == {k: None for k in metrics.COUNTERS}
    metrics.incr("ai_busy_fallbacks"); metrics.incr("ai_busy_fallbacks"); metrics.incr("not_a_counter")
    other = metrics._dir() / "metrics-999999.json"
    other.write_text(json.dumps({"pid": 999999, "at": time.time(), "ms": [], "n": 0, "err": 0, "routes": {"/api/x": [7]}, "counters": {"ai_busy_fallbacks": 3, "provider_429s": 1}}))
    a = metrics.aggregate()
    assert a["counters"]["ai_busy_fallbacks"] == 5 and a["counters"]["provider_429s"] == 1 and a["counters"]["ai_slot_waits"] is None
    assert "not_a_counter" not in a["counters"]
    assert {"route": "/api/x", "samples": 1, "p95_ms": 7} in a["top_routes"]


def test_an_old_snapshot_without_the_new_fields_still_aggregates(data_dir, clean_metrics):
    import time
    (metrics._dir() / "metrics-999998.json").write_text(json.dumps({"pid": 1, "at": time.time(), "ms": [5], "n": 1, "err": 0}))
    assert metrics.aggregate()["requests_5m"] >= 1


def test_middleware_feeds_route_metrics(data_dir, clean_metrics):
    TestClient(_app()).get(f"/api/people/{EMAIL}")
    assert [r["route"] for r in metrics.aggregate()["top_routes"]] == ["/api/people/{who}"]


# ---- 3. errors.jsonl rotation
def test_errors_log_rotates_on_a_5xx_without_touching_its_writer(data_dir, clean_metrics, monkeypatch):
    monkeypatch.setattr(RL, "ERR_MAX_BYTES", 100); monkeypatch.setattr(RL, "ERR_BACKUPS", 2)
    logs = data_dir / "logs"; logs.mkdir()
    err = logs / "errors.jsonl"
    for round_ in range(4):
        err.write_text(json.dumps({"round": round_, "pad": "x" * 200}) + "\n")
        TestClient(_app(), raise_server_exceptions=False).get("/api/boom")
    names = sorted(p.name for p in logs.iterdir() if p.name.startswith("errors"))
    assert names == ["errors.jsonl.1", "errors.jsonl.2"]
    assert json.loads((logs / "errors.jsonl.1").read_text())["round"] == 3


def test_small_errors_log_is_left_alone(data_dir):
    logs = data_dir / "logs"; logs.mkdir()
    (logs / "errors.jsonl").write_text("{}\n")
    assert RL.rotate_errors_if_large() is False and (logs / "errors.jsonl").read_text() == "{}\n"


# ---- 4. budget status
def _tree(root): return sorted(str(p.relative_to(root)) for p in root.rglob("*"))


def test_budget_is_held_with_no_ledger_and_creates_nothing(tmp_path, monkeypatch):
    d = tmp_path / "fresh"; d.mkdir()
    monkeypatch.setattr(config, "DATA_DIR", d)
    s = L.budget_status()
    assert s["state"] == "HELD" and s["health"] == "ledger_missing"
    assert s["spent_usd"] is None and s["reserved_usd"] is None and s["unknown_usd"] is None
    assert s["thresholds"] == {"50": None, "80": None, "100": None}
    assert _tree(d) == []
    assert not L._dir().exists()


def test_budget_adds_no_file_to_an_empty_ledger_dir(tmp_path, monkeypatch):
    d = tmp_path / "fresh"; d.mkdir()
    monkeypatch.setattr(config, "DATA_DIR", d)
    L._dir().mkdir()
    assert L.budget_status()["state"] == "HELD"
    assert _tree(L._dir()) == []


def test_budget_flags_follow_the_ceiling_counting_all_three(tmp_path, monkeypatch):
    F.setup(tmp_path, monkeypatch, activate=True)
    F.verified_supplier(monkeypatch)
    s = L.budget_status()
    assert s["state"] == "ACTIVE" and s["cap_usd"] == 40.0 and s["used_usd"] == 0
    assert s["thresholds"] == {"50": False, "80": False, "100": False}

    def res(usd): return L.reserve("chat", usd, tenant="t", member="m")
    for _ in range(4): L.commit(res(5.0), 5.0)                        # 20 spent = exactly 50%
    s = L.budget_status()
    assert s["spent_usd"] == 20.0 and s["used_pct"] == 50.0 and s["thresholds"] == {"50": True, "80": False, "100": False}
    res(5.0); res(5.0)                                                # 10 reserved: 75%
    assert L.budget_status()["thresholds"]["80"] is False
    L.unknown(res(2.0), "timeout after send")                         # 2 unknown: 80% exactly, unknown counts
    s = L.budget_status()
    assert (s["spent_usd"], s["reserved_usd"], s["unknown_usd"], s["unknown_count"]) == (20.0, 10.0, 2.0, 1)
    assert s["used_pct"] == 80.0 and s["thresholds"] == {"50": True, "80": True, "100": False}
    for _ in range(2): res(4.0)                                       # 40: the ceiling
    assert L.budget_status()["thresholds"]["100"] is True


def test_budget_never_shows_zero_for_a_broken_ledger(tmp_path, monkeypatch):
    F.setup(tmp_path, monkeypatch, activate=False)
    lp = L._ledger_path(); lp.write_text(lp.read_text(encoding="utf-8").replace("identity", "identiti"), encoding="utf-8")
    s = L.budget_status()
    assert s["state"] == "HELD" and s["health"] != "ok" and s["spent_usd"] is None and s["thresholds"]["50"] is None


def test_budget_status_writes_nothing_to_an_existing_ledger(tmp_path, monkeypatch):
    F.setup(tmp_path, monkeypatch, activate=False)
    before = L._ledger_path().read_bytes()
    assert L.budget_status()["state"] == "HELD"
    assert L._ledger_path().read_bytes() == before


def test_system_shows_budget_as_status_and_alerts_stay_in_the_response(tmp_path, monkeypatch, clean_metrics):
    F.setup(tmp_path, monkeypatch, activate=True)
    F.verified_supplier(monkeypatch)
    keys = lambda: {a["key"] for a in metrics.system({})["alerts"]}
    assert "ai_budget" not in keys() and "ai_unknown" not in keys()
    L.commit(L.reserve("chat", 5.0, tenant="t", member="m"), 5.0)
    for _ in range(3): L.commit(L.reserve("chat", 5.0, tenant="t", member="m"), 5.0)
    j = metrics.system({})
    assert j["tiles"]["ai_budget"]["thresholds"]["50"] is True and "ai_budget" in {a["key"] for a in j["alerts"]}
    assert all(set(a) == {"level", "key", "text"} for a in j["alerts"])
    assert j["freshness"]["ai_budget"]["status"] == "ok"
    L.unknown(L.reserve("chat", 1.0, tenant="t", member="m"), "timeout")
    assert "ai_unknown" in keys()


def test_system_with_no_ledger_shows_held_without_alert_or_files(tmp_path, monkeypatch, clean_metrics):
    monkeypatch.setattr(config, "DATA_DIR", tmp_path)
    j = metrics.system({})
    assert j["tiles"]["ai_budget"]["state"] == "HELD"
    assert not {"ai_budget", "ai_ledger", "ai_unknown"} & {a["key"] for a in j["alerts"]}
    assert not L._dir().exists()


# ---- hold CLI
def test_hold_cli_records_and_says_it_does_not_stop_spend(tmp_path, monkeypatch, capsys):
    F.setup(tmp_path, monkeypatch, activate=True)
    F.verified_supplier(monkeypatch)
    L._cli(["hold", "incident 42"])
    out = json.loads(capsys.readouterr().out)
    assert out["stops_spend"] is False and out["entry"]["op"] == "hold" and out["entry"]["reason"] == "incident 42"
    assert L.verify()["ok"] is True
    rid = L.reserve("chat", 1.0, tenant="t", member="m")   # the gate is unchanged: this is why the output says so
    assert rid


def test_moving_the_activation_file_away_stops_spend_without_a_restart(tmp_path, monkeypatch):
    F.setup(tmp_path, monkeypatch, activate=True)
    F.verified_supplier(monkeypatch)
    assert L.reserve("chat", 1.0, tenant="t", member="m")
    (tmp_path / "activation.test.json").rename(tmp_path / "activation.moved.json")
    with pytest.raises(L.LedgerHeld) as e:
        L.reserve("chat", 1.0, tenant="t", member="m")
    assert e.value.code == "not_activated"
    assert L.budget_status()["state"] == "HELD"


def test_hold_cli_refuses_with_no_ledger_and_creates_nothing(tmp_path, monkeypatch):
    d = tmp_path / "fresh"; d.mkdir()
    monkeypatch.setattr(config, "DATA_DIR", d)
    with pytest.raises(L.LedgerHeld):
        L._cli(["hold", "no ledger here"])
    assert _tree(d) == []


# ---- 5. config digest
BASE = {"OPERATOR_ENV": "production", "OPERATOR_THREADS": "120", "XAI_MODEL_HINT": "a", "UNRELATED_VAR": "ignored", "OPERATOR_SESSION_KEY": "hunter2-value"}


def test_digest_is_stable_and_follows_non_secret_values():
    a = metrics.config_digest(BASE)
    assert a["digest"] == metrics.config_digest(dict(reversed(list(BASE.items()))))["digest"] and len(a["digest"]) == 64
    assert metrics.config_digest({**BASE, "OPERATOR_THREADS": "60"})["digest"] != a["digest"]
    assert metrics.config_digest({**BASE, "OPERATOR_NEW_SWITCH": "1"})["digest"] != a["digest"]


@pytest.mark.parametrize("name", ["OPERATOR_SESSION_KEY", "XAI_API_TOKEN", "STRIPE_SECRET", "GOOGLE_PRIVATE_THING", "META_APP_PASSWORD", "OPERATOR_WEBHOOK_URL"])
def test_rotating_a_secret_value_does_not_change_the_digest_but_adding_its_name_does(name):
    base = {k: v for k, v in BASE.items() if k != "OPERATOR_SESSION_KEY"}
    without = metrics.config_digest(base)["digest"]
    one = metrics.config_digest({**base, name: "value-one"})
    assert one["digest"] == metrics.config_digest({**base, name: "value-two"})["digest"]
    assert one["digest"] != without and name in one["secret_names_excluded"]


@pytest.mark.parametrize("value", ["postgres://user:hunter2@db/x", "xai-abc123", "Bearer abc", "https://h/p?token=abc", "sk-abc"])
def test_a_secret_shaped_value_under_an_innocent_name_is_excluded(value):
    other = value.replace("abc", "zzz").replace("hunter2", "zzz")
    a = metrics.config_digest({**BASE, "OPERATOR_UPSTREAM": value})
    assert a["digest"] == metrics.config_digest({**BASE, "OPERATOR_UPSTREAM": other})["digest"]
    assert "OPERATOR_UPSTREAM" in a["secret_names_excluded"]


def test_digest_output_contains_no_value_and_per_process_settings_do_not_move_it():
    a = metrics.config_digest(BASE)
    assert "hunter2" not in json.dumps(a) and "production" not in json.dumps(a)
    for k, v in (("OPERATOR_PORT", "8851"), ("OPERATOR_ROLE", "jobs"), ("OPERATOR_BUILD_SHA", "abc"), ("XAI_API_KEY", "loaded-at-runtime"), ("UNRELATED_VAR", "x"), ("OPERATOR_BLANK", "  ")):
        assert metrics.config_digest({**BASE, k: v})["digest"] == a["digest"], k


def test_digest_covers_the_config_module(monkeypatch):
    a = metrics.config_digest(BASE)["digest"]
    monkeypatch.setattr(config, "LLM_TIMEOUT", 999)
    assert metrics.config_digest(BASE)["digest"] != a


def test_system_exposes_the_digest(data_dir, clean_metrics):
    assert metrics.system({})["tiles"]["config_digest"] == metrics.config_digest()["digest"]
