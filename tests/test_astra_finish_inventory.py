"""Read-only student inventory against isolated fixtures, with all network connections blocked."""
import re
import socket
from tests.audit596_kit import model_off,client
from tests.test_L07_member_surface_clean import _gets,_fill


def test_student_routes(monkeypatch):
    from operator_ai.app import app
    model_off(monkeypatch)
    def no_connect(*a,**k):
        raise ConnectionError("Offline DEMO probe")
    monkeypatch.setattr(socket.socket,"connect",no_connect)
    c=client("student")
    banned=re.compile(r"(?i)\b(?:programmes?|SOPs?|course knowledge base|saved course notes|live_\w+_enabled|vault|speechSynthesis|grok_voice_embedding|faster_whisper|ffmpeg|Twilio|mock transport)\b|\(course\)|\[E\d|\[SCORE\]|\[cut:")
    failures = []
    checked = 0
    try:
        for path in _gets(app):
            if any(w in path for w in ("stream", "/oauth/", "/events/live", "/auth/", "checkout", "callback", "/delete", "/invite", "/payment/")):
                continue
            r = c.get(_fill(path, "1"), follow_redirects=False)
            if r.status_code >= 500:
                failures.append((path, r.status_code))
            if r.status_code == 200 and r.headers.get("content-type", "").startswith(("application/json", "text/")):
                checked += 1
                if banned.search(r.text):
                    failures.append((path, "internal wording"))
    finally:
        c.__exit__(None, None, None)
    assert checked > 50
    assert not failures
