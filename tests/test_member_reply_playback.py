"""The private app must play an audio blob without broadening the public CSP."""
import io
import wave
from contextlib import closing

import pytest
from fastapi.testclient import TestClient

from operator_ai import door_gate
from tests.test_api_exec import app, owner  # noqa: F401
from tests.test_member_momentum_ui import Server, _ctx, screens


def policy(response):
    assert response.status_code == 200
    return response.headers["content-security-policy"]


def test_audio_objects_are_scoped_to_the_selected_member_document(app):
    if not door_gate.built():
        pytest.skip("Requires the built web UI")
    visitor = TestClient(app)
    public = policy(visitor.get("/"))
    assert "blob:" not in public
    for path in ("/preview/", "/preview/index.html", "/preview/manifest.webmanifest"):
        assert policy(visitor.get(path)) == public
    member, _ = owner(app)
    for path in ("/", "/preview/", "/preview/index.html", "/preview/door.html"):
        response = member.get(path)
        assert policy(response) == public + "; media-src 'self' blob:"
        assert "private" in response.headers["cache-control"]
        assert "cookie" in response.headers["vary"].lower()
    assert policy(member.get("/preview/manifest.webmanifest")) == public
    # A mail link selects the public entry point, even in a signed-in browser.
    assert policy(member.get("/", params={"token": "SU-" + "a" * 26})) == public
    assert "blob:" not in policy(member.get("/api/me"))


def test_student_hears_one_complete_reply_without_a_media_policy_violation():
    if not screens.CHROME or not door_gate.built():
        pytest.skip("Requires the built web UI and Chromium")
    from playwright.sync_api import sync_playwright
    # A silent PCM fixture exercises native playback without invoking a speech service.
    sample = io.BytesIO()
    with wave.open(sample, "wb") as audio:
        audio.setnchannels(1)
        audio.setsampwidth(2)
        audio.setframerate(16000)
        audio.writeframes(bytes(16000))

    with closing(Server(prefix="DEMO_spoken_")) as srv, sync_playwright() as pw:
        browser = pw.chromium.launch(
            executable_path=screens.CHROME, headless=True,
            args=screens.chrome_quiet(offline_proxy=True) + ["--autoplay-policy=no-user-gesture-required", "--mute-audio"])
        ctx = _ctx(browser, srv, "iphone", srv.session("student"))
        page = ctx.new_page()
        page.set_default_timeout(60000)
        page.add_init_script("""
          localStorage.setItem('agent.speak','1');
          window.spoken = {plays:0, ends:0, blocked:0};
          document.addEventListener('securitypolicyviolation', e => {
            if (e.effectiveDirective === 'media-src') window.spoken.blocked++;
          });
          const nativePlay = HTMLMediaElement.prototype.play;
          HTMLMediaElement.prototype.play = function(...args) {
            if (this instanceof HTMLAudioElement && this.src.startsWith('blob:')) {
              this.addEventListener('playing', () => window.spoken.plays++, {once:true});
              this.addEventListener('ended', () => window.spoken.ends++, {once:true});
            }
            return nativePlay.apply(this, args);
          };
        """)
        requests = []

        def speech(route):
            requests.append(bool(route.request.post_data_json.get("text")))
            route.fulfill(content_type="audio/wav", body=sample.getvalue())

        page.route("**/agent/voice", lambda route: route.fulfill(json={"playback": True}))
        page.route("**/agent/tts", speech)
        page.goto(srv.base + "/#/agent", wait_until="domcontentloaded")
        field = page.get_by_role("textbox", name="Message", exact=True)
        field.fill("What should I improve first if 24 out of 80 calls show?")
        field.press("Enter")
        page.wait_for_function("() => window.spoken.ends || window.spoken.blocked")
        assert page.evaluate("window.spoken") == {"plays": 1, "ends": 1, "blocked": 0}
        assert requests == [True]
        browser.close()
