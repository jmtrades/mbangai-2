"""F-099: every in-app screen (and the full-bleed AI chat) sits inside an error boundary with 'Try again' and an error reference,
and a lost connection shows a banner. Static checks on the source (the headless UI tests cover rendering)."""
from pathlib import Path

WEB = Path(__file__).resolve().parent.parent / "web" / "src"


def test_routes_are_wrapped_and_banner_mounted():
    app = (WEB / "App.tsx").read_text(encoding="utf-8")
    assert '<ScreenBoundary key={cur.key} name={cur.label}><cur.el me={me} go={go} /></ScreenBoundary>' in app
    assert '<ScreenBoundary name="AI chat" full>' in app and "<OfflineBanner />" in app


def test_boundary_and_banner_behaviour():
    r = (WEB / "components" / "Resilience.tsx").read_text(encoding="utf-8")
    assert "getDerivedStateFromError" in r and "Try again" in r and "Error ref" in r and 'role="alert"' in r
    assert 'addEventListener("offline"' in r and 'addEventListener("online"' in r and "You're offline" in r and 'role="status"' in r
    assert "fetch(" not in r and "sendBeacon" not in r   # nothing leaves the browser from here
