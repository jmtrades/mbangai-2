"""CLAUDE_JUNIOR_ITEMS_d108d5db JI-07 (NJ-17): the video-link downloader (yt-dlp) is used ONLY when OPERATOR_YTDLP is set (a path, or "on"
for the image's own copy). Unset: PATH is never searched and the member gets the switched-off message with the upload / paste fallback.
On: public Loom and Vimeo links only, audio only, capped at max_secs, no cookies or logins, temp files removed, and the member's one-time
"I own this video or have permission to use it" consent is required first."""
import shutil, subprocess
from pathlib import Path
import pytest
from operator_ai import video_links as V, agent_ops, footage_import, tenancy
from tests.exec_fakes import tenant as _tenant

ROOT = Path(__file__).resolve().parent.parent


@pytest.fixture
def fake_bin(tmp_path, monkeypatch):
    # Windows' which() needs a PATHEXT extension; the server (Linux) uses the bare name
    b = tmp_path / "bin" / ("yt-dlp.exe" if __import__("os").name == "nt" else "yt-dlp"); b.parent.mkdir(); b.write_text("#!/bin/sh\n"); b.chmod(0o755)
    monkeypatch.setenv("PATH", str(b.parent) + __import__("os").pathsep + __import__("os").environ.get("PATH", ""))
    return b


def test_env_unset_never_consults_path_and_says_switched_off(fake_bin, monkeypatch):
    monkeypatch.delenv("OPERATOR_YTDLP", raising=False)
    monkeypatch.setattr(shutil, "which", lambda *a, **k: (_ for _ in ()).throw(AssertionError("which() consulted")))
    assert V.exe() is None and agent_ops.ytdlp_path() is None and footage_import.ytdlp() is None
    with pytest.raises(V.Off) as e:
        V.download_audio("https://www.loom.com/share/abc123", user="boss", max_secs=60)
    assert "Reading video links is switched off on this server" in str(e.value)
    assert "upload" in str(e.value).lower() and "transcript" in str(e.value).lower()


def test_on_runs_audio_only_for_allowed_hosts_and_cleans_up(fake_bin, monkeypatch, tmp_path):
    monkeypatch.setenv("OPERATOR_YTDLP", str(fake_bin))
    seen = {}
    def run(cmd, **k):
        seen["cmd"] = cmd; out = Path(cmd[cmd.index("-o") + 1].replace("%(ext)s", "m4a")); out.write_bytes(b"audio"); seen["dir"] = out.parent
        return subprocess.CompletedProcess(cmd, 0, "", "")
    monkeypatch.setattr(V, "RUN", run)
    with tenancy.use(_tenant()):
        V.give_consent("boss")
        data = V.download_audio("https://vimeo.com/123456", user="boss", max_secs=90)
    assert data == b"audio"
    cmd = seen["cmd"]
    assert cmd[0] == str(fake_bin) and "-x" in cmd and cmd[cmd.index("-f") + 1] == "ba" and f"*0-90" in cmd
    assert not any(a.startswith("--cookies") or a in ("--username", "--password", "--netrc") for a in cmd)
    assert not seen["dir"].exists(), "temp files must be removed after the download"
    for bad in ("https://www.youtube.com/watch?v=x", "https://evil.example/loom.com/share/x", "https://example.com/v.mp4"):
        with tenancy.use(_tenant()):
            V.give_consent("boss")
            with pytest.raises(ValueError):
                V.download_audio(bad, user="boss", max_secs=60)
    with tenancy.use(_tenant()):
        V.give_consent("boss")
        V.download_audio("https://player.vimeo.com/video/42", user="boss", max_secs=60)


def test_on_means_the_images_own_copy(fake_bin, monkeypatch):
    monkeypatch.setenv("OPERATOR_YTDLP", "on")
    nc = __import__("os").path.normcase   # Windows reports PATHEXT in upper case; identity on Linux
    assert nc(V.exe() or "") == nc(str(fake_bin))


def test_no_consent_no_run(fake_bin, monkeypatch):
    monkeypatch.setenv("OPERATOR_YTDLP", str(fake_bin))
    monkeypatch.setattr(V, "RUN", lambda *a, **k: (_ for _ in ()).throw(AssertionError("ran without consent")))
    with tenancy.use(_tenant()):
        with pytest.raises(V.NeedsConsent):
            V.download_audio("https://www.loom.com/share/abc", user="boss", max_secs=60)
        V.give_consent("boss")
        c = V.consent()
        assert c["by"] == "boss" and c["at"] > 0


def test_dockerfile_pins_ytdlp():
    lock = (ROOT / "requirements.lock").read_text(encoding="utf-8")
    import re
    assert re.search(r"^yt-dlp==\d{4}\.\d+\.\d+$", lock, re.M), "yt-dlp must be pinned in requirements.lock (installed into the image)"
    assert "requirements.lock" in (ROOT / "deploy" / "Dockerfile").read_text(encoding="utf-8")


def test_chat_consent_sentence_records_consent_and_a_missing_consent_says_so(fake_bin, monkeypatch):
    """The member gives the one-time consent in chat with the exact sentence; until then a video link answers with the consent ask."""
    from operator_ai import review_input
    monkeypatch.setenv("OPERATOR_YTDLP", str(fake_bin))
    monkeypatch.setattr(V, "RUN", lambda *a, **k: (_ for _ in ()).throw(AssertionError("ran without consent")))
    with tenancy.use(_tenant()):
        monkeypatch.setattr(agent_ops, "video_link_ready", lambda: True)
        # no DNS in this test: the consent ask must not depend on a name lookup (a clean box with no resolver answered "couldn't open")
        import socket
        monkeypatch.setattr(socket, "getaddrinfo", lambda *a, **k: (_ for _ in ()).throw(socket.gaierror("no DNS in tests")))
        with pytest.raises(review_input.Unfetchable) as e:
            review_input._video("https://www.loom.com/share/abc")
        assert V.CONSENT_TEXT in str(e.value.args[0]) and e.value.reason == "consent"
        with pytest.raises(review_input.Unfetchable) as e2:                       # an internal address is still refused before anything else
            review_input._video("https://127.0.0.1/share/abc.mp4")
        assert V.CONSENT_TEXT not in str(e2.value.args[0])
        assert V.record_consent_from("please review this, I own this video or have permission to use it", "boss") is True
        assert V.consent()["by"] == "boss"
        assert V.record_consent_from("is this video any good?", "boss") is False
