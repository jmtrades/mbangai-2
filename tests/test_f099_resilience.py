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


def test_failed_lists_never_read_as_empty():
    for f, swallow in [("components/VslFunnelCard.tsx", ".catch(() => setList([]))"), ("components/WebinarRunCard.tsx", ".catch(() => setList([]))"),
                       ("views/Agent.tsx", ".catch(() => setItems([]))"), ("views/Watch.tsx", ".catch(() => setRows([]))")]:
        src = (WEB / f).read_text(encoding="utf-8")
        assert swallow not in src and "ErrorBox" in src, f


def test_server_errors_read_as_plain_words():
    api = (WEB / "lib" / "api.ts").read_text(encoding="utf-8")
    assert "Something went wrong on our side. Nothing was lost" in api and "r.status >= 500" in api
