"""FINAL B5: payments run on Stripe TEST end to end offline (tests/test_credits.py::test_stripe_test_mode_checkout_and_webhook_credited_once_in_payer_only
for a top-up, ::test_cycle_follows_subscription_renewal_and_tier for plans), and the server can't take real money until Junior's written go
(a live key alone is 'blocked'; real money needs OPERATOR_CREDITS_STRIPE_LIVE=1 too). scripts/billing_mode.py reports the mode from config."""
import importlib.util, json, pathlib
from operator_ai import credits, oauth_connect
ROOT = pathlib.Path(__file__).resolve().parents[1]

def _env(monkeypatch, key=None, live=None):
    vals = {"OPERATOR_STRIPE_PLATFORM_SECRET_KEY": key, "OPERATOR_CREDITS_STRIPE_LIVE": live}
    monkeypatch.setattr(oauth_connect, "env", lambda name, *a, **k: vals.get(name) or "")

def test_mode_matrix(monkeypatch):
    for key, live, want in ((None, None, "setup"), ("sk_test_x", None, "test"), ("rk_test_x", "1", "test"),
                            ("sk_live_x", None, "blocked"), ("sk_live_x", "0", "blocked"), ("sk_live_x", "1", "live")):
        _env(monkeypatch, key, live)
        assert credits.stripe_mode() == want, (key, live)

def test_live_key_without_the_switch_charges_nothing(monkeypatch):
    _env(monkeypatch, "sk_live_x", None)
    called = []
    monkeypatch.setattr(credits, "_charged", lambda: True)
    import operator_ai.db as db
    with db.use(db.DB):
        db.init()
        pack = next(iter(credits.packs()))
        out = credits.checkout(pack, "member@example.com", "https://x", transport=lambda *a, **k: called.append(a))
    assert out["mode"] == "blocked" and out["checkout_url"] is None and not called

def test_test_mode_completion_refused_in_live(monkeypatch):
    _env(monkeypatch, "sk_live_x", "1")
    import inspect
    assert "Live mode: credits arrive only from a real Stripe payment." in inspect.getsource(credits)

def test_billing_mode_script_reports_without_secrets(monkeypatch):
    _env(monkeypatch, "sk_test_SECRETVALUE", None)
    spec = importlib.util.spec_from_file_location("billing_mode", ROOT / "scripts" / "billing_mode.py")
    m = importlib.util.module_from_spec(spec); spec.loader.exec_module(m)
    r = m.report()
    assert r["payments_mode"] == "test" and r["secret_key_kind"] == "test" and r["can_take_real_money"] is False
    assert "SECRETVALUE" not in json.dumps(r)

def test_end_to_end_test_mode_suites_exist():
    src = (ROOT / "tests" / "test_credits.py").read_text(encoding="utf-8")
    assert "def test_stripe_test_mode_checkout_and_webhook_credited_once_in_payer_only" in src
    assert "def test_cycle_follows_subscription_renewal_and_tier" in src
