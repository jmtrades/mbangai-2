"""FINAL B3/B4: for members, every connector the platform hasn't configured (no keys, provider rejects us, redirect not registered,
waiting on review: Google Gmail/Calendar/Drive until O-2) is marked 'Coming soon' with no Connect button and its start is refused.
No connector without platform keys is ever shown as connectable."""
import pathlib
from operator_ai import connector_states as cs, oauth_connect as oc
from tests.test_oauth_connect import ENV, BASE

ROOT = pathlib.Path(__file__).resolve().parents[1]

def _keys_off(monkeypatch):
    monkeypatch.setattr(oc, "_secret_file", lambda: {}); monkeypatch.setenv("OPERATOR_PUBLIC_URL", BASE)
    for k in ENV: monkeypatch.delenv(k, raising=False)

def test_no_unconfigured_oauth_connector_looks_connectable(monkeypatch):
    _keys_off(monkeypatch)
    rows = cs.member_summary()
    oauth_ids = {r["id"] for r in rows if r["launch_state"] in ("setup_required", "provider_rejected", "redirect_not_registered", "pending_provider_review", "unsupported")}
    for r in rows:
        if r["id"] in oauth_ids and r["launch_state"] != "setup_required":
            assert r["status"] == "coming_soon", r
        if r["launch_state"] == "setup_required" and r["status"] == "available":
            assert not cs.launch_state(r["id"])["missing_env"], r   # 'available' only when nothing platform-side is missing

def test_google_stays_coming_soon_until_o2(monkeypatch):
    monkeypatch.delenv("OPERATOR_PROVIDERS_READY", raising=False)
    google = [r for r in cs.member_summary() if "google" in r["id"] or r["id"] in ("gmail", "gcal", "gdrive", "google_calendar", "google_drive")]
    assert google and all(r["status"] in ("coming_soon", "connected") for r in google), google

def test_member_card_shows_no_button_when_coming_soon():
    src = (ROOT / "web" / "src" / "components" / "ExecCards.tsx").read_text(encoding="utf-8")
    # master P2-13: the connect block (rolling-out note, then the OAuth button) is still wholly behind !soon; only its first branch moved
    assert "!soon && (o.rolling_out" in src and ") : o.ready ? (" in src and 'data-testid="ex-coming-soon"' in src

def test_member_text_never_names_env_or_redirects():
    for t in cs.MEMBER_TEXT.values():
        assert "OPERATOR_" not in t and "callback" not in t.lower() and "redirect" not in t.lower()
