"""Member settings are a narrow contract, not a dump of the internal store."""
import pytest
from operator_ai import db, settings, tenancy
from tests.test_api_exec import app, owner  # noqa: F401


def test_internal_values_never_reach_settings_or_audit(app):
    client, tid = owner(app)
    marker = "DEMO_PRIVATE_TEST_MARKER"
    with tenancy.use(tid):
        for key in ("ex_email_suppress", "mock_payment_secret", "business", "future_private_field"):
            settings.put(key, marker)
            assert settings.get(key) == marker
        assert not db.q("SELECT id FROM audit WHERE action='setting_changed' AND detail LIKE ?", ("%"+marker+"%",))
        db.audit("system", "setting_changed", "mock_payment_secret", marker)
    for response in (client.get("/api/settings"), client.post("/api/settings", json={"warm_threshold": 36}),
                     client.get("/api/audit")):
        assert response.status_code == 200
        assert marker not in response.text
    assert client.get("/api/settings").json()["warm_threshold"] == 36


@pytest.mark.parametrize("bad, status", [
    ({"live_meta_enabled": True}, 403), ({"bad_field": "x"}, 400), ({"followup_cadence": [4, 1]}, 400),
    ({"hot_threshold": 40, "warm_threshold": 40}, 400), ({"warm_threshold": True}, 400),
    ({"hot_threshold": 101}, 400), ({"risk_checkin_days": 1.25}, 400),
    ({"risk_min_outreach": -1}, 400), ({"ads_target_cost_per_call": -1}, 400),
    ({"lead_weights": None}, 400), ({"lead_weights": {"other": 100}}, 400),
    ({"lead_weights": {**settings.DEFAULTS["lead_weights"], "capital": 0}}, 400),
    ({"lead_weights": {**settings.DEFAULTS["lead_weights"], "capital": -5, "decision": 40}}, 400),
])
def test_invalid_form_never_partially_saves(app, bad, status):
    client, tid = owner(app)
    before = client.get("/api/settings").json()
    with tenancy.use(tid):
        last = db.q("SELECT MAX(id) AS n FROM audit WHERE action='setting_changed'", one=True)
    assert client.post("/api/settings", json={"brand": "DEMO revised name", **bad}).status_code == status
    assert client.get("/api/settings").json() == before
    with tenancy.use(tid):
        assert last == db.q("SELECT MAX(id) AS n FROM audit WHERE action='setting_changed'", one=True)


def test_valid_combined_threshold_change_and_decimal_cost(app):
    client, tid = owner(app)
    changed = {"warm_threshold": 76, "hot_threshold": 90, "ads_target_cost_per_call": 53.25}
    saved = client.post("/api/settings", json=changed)
    assert saved.status_code == 200
    assert changed.items() <= saved.json().items()
    assert changed.items() <= client.get("/api/settings").json().items()
    with tenancy.use(tid):
        audit = db.q("SELECT target FROM audit WHERE action='setting_changed' ORDER BY id DESC LIMIT 3")
        assert set(row["target"] for row in audit) == set(changed)


def test_unreadable_values_use_defaults_without_modifying_the_database(app):
    client, tid = owner(app)
    bad = {"brand": {}, "lead_weights": None, "hot_threshold": False, "ads_target_cost_per_call": "NaN"}
    with tenancy.use(tid):
        for key, value in bad.items():
            settings.put(key, value)
        response = client.get("/api/settings")
        assert response.status_code == 200
        for key, value in bad.items():
            assert response.json()[key] == settings.DEFAULTS[key]
            assert settings.get(key) == value


def test_member_cannot_submit_hidden_owner_controls(app):
    client, tid = owner(app)
    current = client.get("/api/settings").json()
    for name in ("llm_concurrency", "show_source_names", "avatar_call_enabled"):
        assert name not in current
        response = client.post("/api/settings", json={"brand": "DEMO new", name: 1 if name == "llm_concurrency" else True})
        assert response.status_code == 403
    assert client.get("/api/settings").json() == current
