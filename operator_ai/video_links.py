"""CLAUDE_JUNIOR_ITEMS_d108d5db JI-07 (NJ-17): the one gate for the video-link downloader (yt-dlp).

Used ONLY when OPERATOR_YTDLP is set: a path to the binary, or "on" for the copy installed in the image (requirements.lock). Unset means
off: PATH is never searched, and the member gets OFF_MSG with the fallback (upload the file or paste a transcript).
When on: public Loom and Vimeo links only (ALLOWED_HOSTS), audio only, at most max_secs, no cookies, logins or config files passed, temp
files deleted afterwards, and the workspace's one-time consent ("I own this video or have permission to use it") is required first."""
import os
import re
import shutil
import subprocess
import tempfile
import time
from pathlib import Path
from urllib.parse import urlsplit

from . import db, settings

ENV = "OPERATOR_YTDLP"
ALLOWED_HOSTS = ("loom.com", "vimeo.com", "player.vimeo.com")
OFF_MSG = ("Reading video links is switched off on this server. Upload the video or audio file here instead, or paste the transcript, "
           "and I'll review it.")
CONSENT_TEXT = "I own this video or have permission to use it"
CONSENT_KEY = "video_link_consent"
CONSENT_MSG = (f"Before I read video links for this workspace, confirm once: reply \"{CONSENT_TEXT}\". "
               "Or upload the file, or paste the transcript.")
RUN = subprocess.run   # tests inject a fake runner


class Off(ValueError):
    pass


class NeedsConsent(ValueError):
    pass


def exe():
    v = (os.environ.get(ENV) or "").strip()
    if not v: return None   # off: never consult PATH
    p = shutil.which("yt-dlp") if v.lower() == "on" else v
    return p if p and Path(p).is_file() else None


def allowed(url):
    try: u = urlsplit(str(url or "").strip())
    except Exception: return False
    host = (u.hostname or "").lower()
    if u.scheme != "https" or u.username or u.password or u.port not in (None, 443): return False
    return any(host == h or host == "www." + h for h in ALLOWED_HOSTS)


def consent():
    try: c = settings.get(CONSENT_KEY, None)
    except Exception: c = None
    return c if isinstance(c, dict) and c.get("at") else None


def give_consent(by):
    settings.put(CONSENT_KEY, {"by": str(by)[:80], "at": time.time(), "text": CONSENT_TEXT}, by)
    try: db.audit(str(by)[:80], "video_link_consent", "workspace", CONSENT_TEXT)
    except Exception: pass


from fastapi import APIRouter, Body, Depends, HTTPException   # noqa: E402
from . import auth   # noqa: E402

router = APIRouter()


def _view():
    c = consent()
    return {"given": bool(c), "text": CONSENT_TEXT, "at": (c or {}).get("at"), "by": (c or {}).get("by")}


@router.get("/api/video-links/consent")
def api_consent(u=Depends(auth.require("settings"))):
    return _view()


@router.post("/api/video-links/consent")
def api_give_consent(p: dict = Body(...), u=Depends(auth.require("settings"))):
    """MASTER_ALL JI-07 gap: the Settings tick-box. Stored once for the workspace with the time and the exact wording (audited)."""
    if p.get("agree") is not True: raise HTTPException(422, "Tick the box to confirm.")
    give_consent((u or {}).get("username") or "member")
    return _view()


def is_consent_reply(text):
    return bool(re.search(r"\bi own (?:this|the) video or have permission to use it\b", str(text or ""), re.I))


def record_consent_from(text, by):
    """Chat: the member's message carries the exact consent sentence -> store it once for the workspace (audited). -> True when recorded."""
    if not is_consent_reply(text): return False
    give_consent(by)
    return True


def download_audio(url, user=None, max_secs=600):
    """-> audio bytes. Raises Off (switched off), NeedsConsent, or ValueError (link not allowed / didn't download)."""
    x = exe()
    if not x: raise Off(OFF_MSG)
    if not allowed(url): raise ValueError("I can only read public Loom or Vimeo links. Upload the file here, or paste the transcript.")
    if not consent(): raise NeedsConsent(CONSENT_MSG)
    max_secs = max(1, int(max_secs or 600))
    d = tempfile.mkdtemp(prefix="vl-")
    try:
        from . import pin_proxy   # round on 53d72055, C-7: the downloader resolves nothing itself; every request is pinned to a checked public address
        cmd = [x, "-q", "--no-playlist", "--no-warnings", "--ignore-config", "--no-exec", "--no-cookies", *pin_proxy.ytdlp_args(),
               "-f", "ba", "-x", "--max-filesize", "200M", "--download-sections", f"*0-{max_secs}", "-o", f"{d}/a.%(ext)s", "--", str(url).strip()]
        r = RUN(cmd, capture_output=True, text=True, timeout=240)
        fs = sorted(Path(d).glob("a.*"))
        if r.returncode != 0 or not fs:
            raise ValueError("That video link didn't open: it may be private or need a login. Share a public link, or upload the file here.")
        return fs[0].read_bytes()
    finally:
        shutil.rmtree(d, ignore_errors=True)
