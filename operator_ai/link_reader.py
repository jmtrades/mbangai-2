"""t865u / t866u: open ANY link a member pastes in chat and read what is at it, including call recordings.

Junior (2 Dec): "I have given the system a fathom link but it can't access it, it needs to be able to open links". Before this module a
Fathom share link went to the video downloader gate (yt-dlp, Loom/Vimeo only, switched off on the server) or to the headless browser,
whose innerText of Fathom's JavaScript player holds no transcript, so the member was told "I couldn't open this". Fathom (and Loom,
YouTube, Google Docs) publish the words of a shared recording or document as plain data, so no downloader and no speech-to-text is
needed to read them.

read(url) -> {"kind", "source", "url", "final_url", "title", "text", "segments", "screen_events", "summary", "duration_s", "media",
              "recording", "words", "note"}
  raises LinkError(msg, reason) with ONE honest message the member can act on (make the link shareable, paste the transcript,
  upload the file, connect Fathom). A private link is reported as private, never guessed at, never "bypassed".

Handlers: Fathom share links (transcript with speakers + timestamps, screen-share moments, video/audio address for frames), Loom
(transcript captions), YouTube (caption track), Google Docs / Sheets / Slides (export as text) and Drive (file name + Docs), Read.ai and
Zoom recording pages (rendered), and every other page: plain read first, then the sandboxed headless browser when the page needs
JavaScript.

Safety (same rules as browser_service / pin_proxy, C-7 and N-3): every request and every redirect hop is checked (public http(s) on
80/443 only, no raw IPs, no internal names, no credentials) and is sent THROUGH the pin proxy, which resolves the name once, refuses a
non-public answer and connects to exactly the address it checked (no DNS rebinding). Only reads: GET, plus the one read-only GraphQL
query Loom's own player uses for its transcript. Size and time capped. No cookies, no logins, no bot-check bypass. Page text is
untrusted: callers strip instruction-like lines before it reaches a model (untrusted.strip_directives).

sample_frames(media_url, times): a few still frames from a recording (ffmpeg over the pin proxy, https only, nothing written outside a
temp folder that is removed) so the call review can say what was on screen. describe_frames() is one priced vision call."""
from __future__ import annotations

import html as _html
import json
import re
import shutil
import subprocess
import tempfile
import urllib.parse
from pathlib import Path

MAX_BYTES = 4_000_000
MAX_TEXT = 60_000
TIMEOUT_S = 15
MAX_HOPS = 5
UA = "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124.0 Safari/537.36 MBangAI-reader/1.0 (+https://mbangai.com/support; read-only)"   # t935u: a contact URL, as Wikimedia's robot policy requires (403 without it)
URL_RX = re.compile(r"https?://[^\s<>\"')\]]+", re.I)

# ---------------------------------------------------------------- honest messages (one per situation, each says what to do)
FATHOM_PRIVATE = ("That Fathom recording is private, so I can't open it. In Fathom, open the call, click Share and set it to "
                  "\"Anyone with the link\" (public), then paste the share link (fathom.video/share/...) here again. Or paste the transcript "
                  "(Fathom: Transcript tab, Copy), and I'll review it.")
FATHOM_NO_TRANSCRIPT = ("That Fathom link opened, but Fathom hasn't made a transcript for it yet (it may still be processing). Try again in a few "
                        "minutes, or paste the transcript here.")
LOOM_PRIVATE = ("That Loom video is private or password-protected, so I can't open it. In Loom, click Share and allow anyone with the link to view, "
                "then paste it here again, or paste the transcript.")
LOOM_NO_TRANSCRIPT = ("That Loom opened, but it has no transcript I can read (Loom makes one a few minutes after recording, and only when the video "
                      "has speech). Paste the transcript, or upload the video file here.")
YT_BLOCKED = ("YouTube didn't let our server read that video's captions (it asks automated readers to sign in). Paste the transcript "
              "(YouTube: ... under the video, Show transcript, copy), or upload the video file here.")
YT_NO_CAPTIONS = "That YouTube video has no captions I can read. Paste the transcript, or upload the video file here."
GDOC_PRIVATE = ("That Google file isn't shared publicly, so I can't open it. In Google, click Share, set General access to \"Anyone with the "
                "link\" (Viewer), then paste the link again. Or paste the text here.")
DRIVE_MEDIA = ("That's a video or audio file on Google Drive. I can't read the words from a Drive link: download it and attach it here with the "
               "paperclip, or paste the transcript.")
READAI_PRIVATE = ("That Read.ai report needs a login, so I can't open it. In Read.ai, open the report, click Share and allow anyone with the link, "
                  "then paste it again. Or paste the transcript or summary here.")
ZOOM_PRIVATE = ("That Zoom recording needs a passcode or a login, so I can't open it. Turn on the transcript and share it publicly in Zoom "
                "(Recordings, Share, untick passcode), or paste the transcript here.")
LOGIN_WALL = "That page needs a login, so I can't open it. Paste the text here, or share a public link."
BOT_CHECK = "That site shows a bot check to automated readers, so I can't open it. Paste the text here instead."
BLOCKED_ADDR = "I can only open public web links (not internal or private addresses)."
NOT_FOUND = "That link doesn't open (the page wasn't found). Check the link and paste it again."
NO_ANSWER = "That site didn't answer just now. Try again in a minute, or paste the text here."
UNREACHABLE = "I couldn't reach that site just now. Try again in a minute, or paste the text here."
DNS_FAIL = "That site's address didn't resolve just now. Try again in a minute, or paste the text here."
TIMEOUT_MSG = "That site took too long to answer. Try again in a minute, or paste the text here."
BROWSER_BUSY = "The browser is busy with another page. Try again in a minute, or paste the text here."
EMPTY_PAGE = "That page opened but has almost no readable words. Paste the text here, or send a screenshot."


class LinkError(Exception):
    def __init__(self, msg, reason=""):
        super().__init__(msg); self.msg = msg; self.reason = reason


# ---------------------------------------------------------------- guarded, pinned HTTP
class Resp:
    def __init__(self, status, url, text, headers=None):
        self.status, self.url, self.text, self.headers = int(status), url, text, dict(headers or {})

    def json(self):
        return json.loads(self.text)


def _guard(url):
    from . import browser_service as BS
    try: BS.guard_url(url)
    except BS.BrowseError: raise LinkError(BLOCKED_ADDR, "blocked_address") from None
    except Exception: raise LinkError(BLOCKED_ADDR, "blocked_address") from None


def _net_off():
    """The test suite never reaches the real network through this module unless a test opts in (OPERATOR_LINK_READER_NET=1) or fakes HTTP."""
    import os
    return os.environ.get("OPERATOR_ENV") == "test" and not os.environ.get("OPERATOR_LINK_READER_NET") and HTTP is _http and RENDER is _render


def _http(method, url, accept="text/html,application/xhtml+xml,*/*;q=0.5", body=None, headers=None, timeout=TIMEOUT_S, max_bytes=MAX_BYTES):
    """One read through the pin proxy, redirects followed by hand with every hop re-checked."""
    import httpx
    from . import pin_proxy
    cur, m = url, method.upper()
    if m not in ("GET", "POST"): raise LinkError(BLOCKED_ADDR, "method")
    for _hop in range(MAX_HOPS + 1):
        _guard(cur)
        h = {"User-Agent": UA, "Accept": accept, "Accept-Language": "en-GB,en;q=0.8", **(headers or {})}
        try:
            with httpx.Client(proxy=pin_proxy.url(), follow_redirects=False, timeout=timeout, headers=h, trust_env=False) as c:
                with c.stream(m, cur, **({"content": body} if body is not None else {})) as r:
                    if r.status_code in (301, 302, 303, 307, 308) and r.headers.get("location"):
                        cur = urllib.parse.urljoin(cur, r.headers["location"])
                        if r.status_code in (301, 302, 303): m, body = "GET", None
                        continue
                    data = b""
                    for chunk in r.iter_bytes():
                        data += chunk
                        if len(data) >= max_bytes: break
                    resp = Resp(r.status_code, cur, data[:max_bytes].decode(r.encoding or "utf-8", "replace"), r.headers)
                    pin = str(resp.headers.get("x-mbang-pin") or resp.headers.get("X-MBang-Pin") or "").lower()
                    if pin == "unreachable":
                        raise LinkError(UNREACHABLE, "unreachable")
                    if pin == "refused":
                        raise LinkError(BLOCKED_ADDR, "blocked_address")
                    return resp
        except LinkError: raise
        except Exception as e:
            low = str(e).lower()
            if "timed out" in low or "timeout" in low:
                raise LinkError(TIMEOUT_MSG, "timeout") from None
            if any(x in low for x in ("resolve", "nodename", "name or service", "temporary failure in name")):
                raise LinkError(DNS_FAIL, "dns") from None
            raise LinkError(UNREACHABLE, "unreachable") from None
    raise LinkError(NO_ANSWER, "redirects")


HTTP = _http   # tests replace this with a fake network


def get(url, **kw): return HTTP("GET", url, **kw)


# ---------------------------------------------------------------- helpers
_MD_LINK = re.compile(r"\[([^\]]*)\]\(([^)\s]+)\)")
_BARE = re.compile(r"(?<![\w@/])((?:www\.)?[a-z0-9](?:[a-z0-9-]{0,62}\.)+[a-z]{2,}(?:/[^\s<>\"')\]]*)?)", re.I)
_TRAIL = ".,;:!?\"')]*"


def normalise_url(raw):
    """One normaliser for every URL a member pastes.

    Strips trailing punctuation and markdown wrappers, decodes HTML entities, and prepends https:// to a bare domain
    or a www link. Returns '' when there is nothing left that could be an address."""
    s = _html.unescape(str(raw or "")).strip()
    if s.startswith("<") and s.endswith(">") and " " not in s[1:-1]:
        s = s[1:-1].strip()
    m = re.fullmatch(r"\[([^\]]*)\]\((.+)\)", s)
    if m:
        s = m.group(2).strip()
    s = _html.unescape(s).strip().rstrip(_TRAIL)
    if not s or any(c in s for c in " \t\r\n"):
        s = s.split()[0].rstrip(_TRAIL) if s.split() else ""
    if not s:
        return ""
    low = s.lower()
    if low.startswith("www."):
        s = "https://" + s
    elif not re.match(r"https?://", s, re.I) and re.match(r"^[a-z0-9](?:[a-z0-9-]{0,62}\.)+[a-z]{2,}(?:[/:?#].*)?$", s, re.I):
        s = "https://" + s
    return s


def _clean_url(u):
    return normalise_url(u)


def first_url(text):
    """The first link in a message: markdown, a full http(s) URL, or a bare domain / www link."""
    t = text or ""
    found = []
    for m in _MD_LINK.finditer(t):
        u = normalise_url(m.group(2))
        if u.startswith("http"):
            found.append((m.start(2), u))
    for m in URL_RX.finditer(t):
        u = normalise_url(m.group(0))
        if u.startswith("http"):
            found.append((m.start(), u))
    for m in _BARE.finditer(t):
        u = normalise_url(m.group(1))
        if u.startswith("http"):
            found.append((m.start(1), u))
    if not found:
        return None
    found.sort(key=lambda x: x[0])
    return found[0][1]


def _host(url):
    try: return (urllib.parse.urlsplit(url).hostname or "").lower().rstrip(".")
    except Exception: return ""


def _on(host, *domains): return any(host == d or host.endswith("." + d) for d in domains)


def _strip(s): return re.sub(r"\s+", " ", _html.unescape(re.sub(r"<[^>]+>", " ", s or ""))).strip()


def ts(secs):
    s = int(float(secs or 0)); h, rem = divmod(s, 3600); m, s = divmod(rem, 60)
    return f"{h}:{m:02d}:{s:02d}" if h else f"{m}:{s:02d}"


def secs_of(stamp):
    try:
        parts = [float(x) for x in str(stamp).strip().split(":")]
    except ValueError: return None
    v = 0.0
    for p in parts: v = v * 60 + p
    return v


def _words(t): return len(re.findall(r"[A-Za-z][A-Za-z'’-]+", t or ""))


def _as_text(segments):
    return "\n".join(f"{s['speaker']}: {s['text']}" for s in segments if s.get("text"))


def _result(kind, source, url, final_url, title, text, segments=None, recording=False, **extra):
    text = (text or "").strip()[:MAX_TEXT]
    out = {"kind": kind, "source": source, "url": url, "final_url": final_url or url, "title": (title or "").strip()[:200], "text": text,
           "segments": segments or [], "screen_events": [], "summary": "", "duration_s": None, "media": {}, "recording": bool(recording),
           "words": _words(text), "note": ""}
    out.update(extra)
    return out


def kind_of(url):
    """Which handler a link goes to (no network)."""
    h = _host(url); p = urllib.parse.urlsplit(url).path if h else ""
    if _on(h, "fathom.video", "fathom.ai") and not h.startswith(("api.", "developers.")): return "fathom"
    if _on(h, "loom.com") and re.match(r"^/(?:share|embed|v)/", p): return "loom"
    if _on(h, "youtube.com", "youtu.be", "youtube-nocookie.com"): return "youtube"
    if h == "docs.google.com": return "gdoc"
    if h == "drive.google.com": return "gdrive"
    if _on(h, "read.ai"): return "readai"
    if _on(h, "zoom.us") and "/rec/" in p: return "zoom"
    if re.search(r"\.(?:mp4|mov|webm|m4a|mp3|wav)$", p, re.I): return "media_file"
    return "page"


RECORDING_KINDS = {"fathom", "loom", "youtube", "readai", "zoom", "media_file"}


def is_recording_link(url):
    k = kind_of(url)
    if k == "gdrive": return False
    return k in RECORDING_KINDS


# ---------------------------------------------------------------- Fathom
def _fathom_payload(htm):
    m = re.search(r'data-page="([^"]+)"', htm or "")
    if not m: return None
    try: return json.loads(_html.unescape(m.group(1)))
    except Exception: return None


SPEAKER_RX = re.compile(r"<p>\s*<a\b(?:(?=[^>]*?timestamp=([\d.]+)))?[^>]*>@?(\d+(?::\d\d){1,2})</a>\s*-\s*<b>(.*?)</b>\s*</p>", re.I | re.S)
PARA_RX = re.compile(r"<p(?:\s[^>]*)?>(.*?)</p>", re.I | re.S)
SCREEN_RX = re.compile(r"SCREEN SHARING:\s*</span>\s*(.*?)\s*-\s*<a[^>]*timestamp=([\d.]+)", re.I | re.S)


def _speaker(raw):
    """A speaker label without the e-mail address Fathom sometimes adds ("Jo Bloggs (jo@x.com)" -> "Jo Bloggs")."""
    s = re.sub(r"\s*\(?[\w.+-]+@[\w-]+(?:\.[\w-]+)+\)?", "", _strip(raw)).strip()
    return s[:60] or "Speaker"


def parse_fathom_transcript(htm, plain=""):
    """Fathom's copy-transcript HTML -> (segments [{t, ts, speaker, text}], screen events [{t, ts, what}])."""
    segs, events = [], []
    for ev in SCREEN_RX.finditer(htm or ""):
        t = float(ev.group(2))
        if not any(abs(e["t"] - t) < 1 for e in events): events.append({"t": t, "ts": ts(t), "what": _strip(ev.group(1))[:160]})
    heads = list(SPEAKER_RX.finditer(htm or ""))
    for i, h in enumerate(heads):
        chunk = (htm or "")[h.end(): heads[i + 1].start() if i + 1 < len(heads) else len(htm or "")]
        paras = []
        for pm in PARA_RX.finditer(chunk):
            inner = pm.group(1)
            if "SCREEN SHARING" in inner or re.search(r"<b>", inner): continue
            s = _strip(inner)
            if s: paras.append(s)
        t = float(h.group(1)) if h.group(1) else (secs_of(h.group(2)) or 0.0)
        text = " ".join(paras).strip()
        if text: segs.append({"t": t, "ts": h.group(2), "speaker": _speaker(h.group(3)), "text": text})
    if not segs and plain:   # the plain-text copy: "0:25 - Rob Sousa" then indented lines
        cur = None
        for line in plain.splitlines():
            m = re.match(r"^(\d+(?::\d\d){1,2}) - (.+)$", line.strip())
            if m:
                cur = {"t": secs_of(m.group(1)) or 0.0, "ts": m.group(1), "speaker": _speaker(m.group(2)), "text": ""}; segs.append(cur); continue
            if cur is not None and line.strip() and not line.strip().startswith(("SCREEN SHARING", "---", "VIEW RECORDING")):
                cur["text"] = (cur["text"] + " " + line.strip()).strip()
        segs = [s for s in segs if s["text"]]
    return segs, events


def read_fathom(url):
    u = urllib.parse.urlsplit(url)
    if not re.match(r"^/share/", u.path or ""):
        raise LinkError(FATHOM_PRIVATE, "fathom_not_share_link")   # /calls/123 is the owner's own (logged-in) page
    r = get(url)
    if r.status in (401, 403, 404) or "/users/sign_in" in r.url or "/login" in r.url: raise LinkError(FATHOM_PRIVATE, "fathom_private")
    if r.status >= 400: raise LinkError(NO_ANSWER, f"http_{r.status}")
    pg = _fathom_payload(r.text) or {}
    props = pg.get("props") or {}
    call = props.get("call") or {}
    if not call or not props.get("copyTranscriptUrl"): raise LinkError(FATHOM_PRIVATE, "fathom_private")
    tu = str(props["copyTranscriptUrl"])
    if kind_of(tu) != "fathom": raise LinkError(FATHOM_NO_TRANSCRIPT, "fathom_transcript_host")
    tr = get(tu, accept="application/json")
    if tr.status in (401, 403): raise LinkError(FATHOM_PRIVATE, "fathom_private")
    try: tj = tr.json() if tr.status < 400 else {}
    except Exception: tj = {}
    segs, events = parse_fathom_transcript(str(tj.get("html") or ""), str(tj.get("plain_text") or ""))
    if not segs: raise LinkError(FATHOM_NO_TRANSCRIPT, "fathom_no_transcript")
    title = call.get("title") or call.get("topic") or (props.get("head") or {}).get("title") or "Fathom recording"
    dur = props.get("duration") or (call.get("duration_minutes") or 0) * 60
    media = {k: str(call[v]) for k, v in (("video", "video_url"), ("audio", "audio_url")) if call.get(v) and kind_of(str(call[v])) == "fathom"}
    return _result("recording", "fathom", url, r.url, title, _as_text(segs), segs, recording=True, screen_events=events,
                   duration_s=round(float(dur or 0)), media=media, started_at=call.get("started_at"),
                   note="Read from the Fathom share link: transcript with speakers and timestamps. Fathom's own AI summary isn't public on share links.")


# ---------------------------------------------------------------- Loom
LOOM_Q = ("query FetchVideoTranscript($videoId: ID!, $password: String) { fetchVideoTranscript(videoId: $videoId, password: $password) { "
          "... on VideoTranscriptDetails { id video_id source_url captions_source_url __typename } ... on GenericError { message __typename } __typename } }")


def parse_vtt(vtt):
    segs = []
    for block in re.split(r"\n\s*\n", (vtt or "").replace("\r", "")):
        lines = block.splitlines()
        at = next((i for i, l in enumerate(lines) if "-->" in l), None)
        if at is None: continue
        m = re.search(r"(?:(\d{1,2}):)?(\d{2}):(\d{2})[.,]\d{3}\s*-->", lines[at])
        if not m: continue
        raw = " ".join(l.strip() for l in lines[at + 1:] if l.strip())
        sm = re.match(r"^<v\s+([^>]+)>", raw)
        spk = sm.group(1).strip()[:60] if sm else "Speaker"
        text = _strip(raw)
        if not text: continue
        t = int(m.group(1) or 0) * 3600 + int(m.group(2)) * 60 + int(m.group(3))
        if segs and segs[-1]["speaker"] == spk and t - segs[-1]["t"] < 30 and len(segs[-1]["text"]) < 600:
            segs[-1]["text"] += " " + text
        else:
            segs.append({"t": float(t), "ts": ts(t), "speaker": spk, "text": text})
    return segs


def read_loom(url):
    m = re.search(r"/(?:share|embed|v)/([0-9a-f]{16,40})", urllib.parse.urlsplit(url).path or "", re.I)
    if not m: raise LinkError(LOOM_PRIVATE, "loom_bad_link")
    vid = m.group(1)
    title = ""
    oembed_hidden = False
    try:
        o = get("https://www.loom.com/v1/oembed?url=" + urllib.parse.quote(f"https://www.loom.com/share/{vid}", safe=""), accept="application/json")
        if o.status in (401, 403): raise LinkError(LOOM_PRIVATE, f"loom_http_{o.status}")
        if o.status == 404:
            oembed_hidden = True   # oEmbed 404 is not the end: the share page / transcript may still be public, or it needs the share steps
        elif o.status < 400: title = str(o.json().get("title") or "")
    except LinkError: raise
    except Exception: oembed_hidden = True
    body = json.dumps([{"operationName": "FetchVideoTranscript", "variables": {"videoId": vid, "password": None}, "query": LOOM_Q}])
    g = HTTP("POST", "https://www.loom.com/graphql", accept="application/json", body=body,
             headers={"Content-Type": "application/json", "apollographql-client-name": "web", "x-loom-request-source": "loom_web"})
    try: d = g.json()
    except Exception: d = None
    first = d[0] if isinstance(d, list) and d else d
    node = ((first.get("data") or {}).get("fetchVideoTranscript") or {}) if isinstance(first, dict) else {}
    if node.get("__typename") == "GenericError" or g.status in (401, 403): raise LinkError(LOOM_PRIVATE, "loom_private")
    cap = str(node.get("captions_source_url") or "")
    if not cap:
        raise LinkError(LOOM_PRIVATE if oembed_hidden else LOOM_NO_TRANSCRIPT, "loom_private" if oembed_hidden else "loom_no_transcript")
    c = get(cap, accept="text/vtt,*/*")
    segs = parse_vtt(c.text) if c.status < 400 else []
    if not segs: raise LinkError(LOOM_NO_TRANSCRIPT, "loom_no_transcript")
    return _result("recording", "loom", url, url, title or "Loom video", _as_text(segs), segs, recording=True,
                   duration_s=round(segs[-1]["t"]) if segs else None, note="Read from Loom's own transcript for the video.")


# ---------------------------------------------------------------- YouTube
def youtube_id(url):
    u = urllib.parse.urlsplit(url); h = _host(url)
    if h.endswith("youtu.be"): return (u.path or "/").strip("/").split("/")[0] or None
    q = urllib.parse.parse_qs(u.query).get("v")
    if q: return q[0]
    m = re.match(r"^/(?:shorts|live|embed)/([\w-]{6,20})", u.path or "")
    return m.group(1) if m else None


def _json_after(htm, marker):
    i = (htm or "").find(marker)
    if i < 0: return None
    j = htm.find("{", i)
    if j < 0: return None
    depth, k, ins, esc = 0, j, False, False
    while k < len(htm):
        ch = htm[k]
        if ins:
            if esc: esc = False
            elif ch == "\\": esc = True
            elif ch == '"': ins = False
        else:
            if ch == '"': ins = True
            elif ch == "{": depth += 1
            elif ch == "}":
                depth -= 1
                if depth == 0:
                    try: return json.loads(htm[j:k + 1])
                    except Exception: return None
        k += 1
    return None


_YT_PLAYER_CLIENT = {"clientName": "ANDROID_VR", "clientVersion": "1.62.27", "deviceMake": "Oculus", "deviceModel": "Quest 3",
                     "androidSdkVersion": 32, "osName": "Android", "osVersion": "12L", "hl": "en"}


def _yt_player_api(vid):
    """t935u: the watch page's caption links now need a proof-of-origin token and come back empty, so ask YouTube's public player
    endpoint (the one its own apps use) for the caption tracks instead. Read-only POST through the same guarded HTTP."""
    body = json.dumps({"context": {"client": _YT_PLAYER_CLIENT}, "videoId": vid}).encode()
    try:
        r = HTTP("POST", "https://www.youtube.com/youtubei/v1/player?prettyPrint=false", accept="application/json", body=body,
                 headers={"Content-Type": "application/json"})
        return r.json() if r.status < 400 else {}
    except (LinkError, ValueError): return {}


def _yt_tracks(pr):
    return (((pr.get("captions") or {}).get("playerCaptionsTracklistRenderer") or {}).get("captionTracks")) or []


def _yt_segments(tracks):
    """-> (segments, last caption response status)"""
    def rank(t):
        lang = str(t.get("languageCode") or "")
        return (0 if lang.startswith("en") else 1, 1 if t.get("kind") == "asr" else 0)
    base = str(sorted(tracks, key=rank)[0].get("baseUrl") or "")
    if kind_of(base) != "youtube": raise LinkError(YT_NO_CAPTIONS, "youtube_caption_host")
    c = get(re.sub(r"&fmt=\w+", "", base) + "&fmt=json3", accept="application/json")
    segs = []
    try:
        for ev in (c.json().get("events") or []):
            text = "".join(s.get("utf8", "") for s in (ev.get("segs") or [])).strip()
            if not text: continue
            t = float(ev.get("tStartMs") or 0) / 1000
            if segs and t - segs[-1]["t"] < 20 and len(segs[-1]["text"]) < 500: segs[-1]["text"] += " " + text
            else: segs.append({"t": t, "ts": ts(t), "speaker": "Speaker", "text": text})
    except Exception: segs = []
    return segs, c.status


def read_youtube(url):
    vid = youtube_id(url)
    if not vid or not re.fullmatch(r"[\w-]{6,20}", vid): raise LinkError(NOT_FOUND, "youtube_bad_link")
    page_err = None
    try:
        r = get(f"https://www.youtube.com/watch?v={vid}&hl=en")
        if r.status >= 400: page_err = LinkError(NOT_FOUND if r.status == 404 else NO_ANSWER, f"http_{r.status}")
    except LinkError as e:
        r, page_err = None, e
    pr = (_json_after(r.text, "ytInitialPlayerResponse") or {}) if r is not None and not page_err else {}
    status = (pr.get("playabilityStatus") or {}).get("status")
    tracks = _yt_tracks(pr)
    title = ((pr.get("videoDetails") or {}).get("title")) or ""
    segs, cstatus = (_yt_segments(tracks) if tracks else ([], 0))
    api = None
    if not segs:   # t935u: empty caption reply (token needed) or no page: the player endpoint's tracks
        api = _yt_player_api(vid)
        if api:
            pr = pr or api; title = title or ((api.get("videoDetails") or {}).get("title")) or ""
            status = status or (api.get("playabilityStatus") or {}).get("status")
            atr = _yt_tracks(api)
            if atr: tracks = tracks or atr; segs, cstatus = _yt_segments(atr)
    if not segs:
        if page_err and not tracks: raise page_err
        if not tracks and (status in ("LOGIN_REQUIRED", "UNPLAYABLE") or (r is not None and re.search(r"confirm you.re not a bot", r.text or "", re.I))):
            raise LinkError(YT_BLOCKED, "youtube_bot_check")
        if not tracks: raise LinkError(YT_NO_CAPTIONS, "youtube_no_captions")
        raise LinkError(YT_BLOCKED if cstatus in (403, 429) else YT_NO_CAPTIONS, "youtube_no_captions")
    dur = (pr.get("videoDetails") or {}).get("lengthSeconds") or ((api or {}).get("videoDetails") or {}).get("lengthSeconds")
    return _result("recording", "youtube", url, (r.url if r is not None else url), title or "YouTube video", _as_text(segs), segs, recording=True,
                   duration_s=int(dur) if str(dur or "").isdigit() else None, note="Read from the video's caption track (speakers aren't labelled in captions).")


def _google_private(r):
    return r.status in (401, 403) or _host(r.url) == "accounts.google.com" or "ServiceLogin" in r.url


def read_gdoc(url):
    p = urllib.parse.urlsplit(url).path or ""
    m = re.match(r"^/(document|spreadsheets|presentation)/d/([\w-]{10,})", p)
    if not m: return read_page(url)
    kind, fid = m.groups()
    exp = {"document": f"https://docs.google.com/document/d/{fid}/export?format=txt",
           "spreadsheets": f"https://docs.google.com/spreadsheets/d/{fid}/export?format=csv",
           "presentation": f"https://docs.google.com/presentation/d/{fid}/export/txt"}[kind]
    r = get(exp, accept="text/plain,text/csv,*/*")
    if _google_private(r) or r.status in (401, 403, 404) or (r.status == 200 and "<html" in r.text[:500].lower() and "sign in" in r.text.lower()):
        raise LinkError(GDOC_PRIVATE, "google_private")
    if r.status >= 400: raise LinkError(GDOC_PRIVATE, f"google_http_{r.status}")
    text = r.text.lstrip("\ufeff").strip()
    if _words(text) < 3: raise LinkError(EMPTY_PAGE, "no_text")
    title = text.splitlines()[0][:120] if kind == "document" else {"spreadsheets": "Google Sheet", "presentation": "Google Slides"}[kind]
    return _result("document", "google_" + kind, url, r.url, title, text, note=f"Read from the shared Google {kind[:-1] if kind.endswith('s') else kind} (exported as text).")


def read_gdrive(url):
    p = urllib.parse.urlsplit(url).path or ""
    m = re.match(r"^/file/d/([\w-]{10,})", p) or re.match(r"^/open$", p)
    fid = m.group(1) if m and m.groups() else (urllib.parse.parse_qs(urllib.parse.urlsplit(url).query).get("id") or [None])[0]
    if not fid: return read_page(url)
    r = get(f"https://drive.google.com/file/d/{fid}/view")
    if _google_private(r) or r.status in (401, 403, 404): raise LinkError(GDOC_PRIVATE, "google_private")
    t = re.search(r"<title>(.*?)</title>", r.text or "", re.S)
    title = _html.unescape(t.group(1)).replace(" - Google Drive", "").strip() if t else "Google Drive file"
    mime = re.search(r'"(?:mimeType|itemType)"\s*:\s*"([^"]+)"', r.text or "")
    is_media = bool(re.search(r"\.(?:mp4|mov|webm|m4a|mp3|wav|mkv)$", title, re.I) or (mime and re.match(r"(?:video|audio)/", mime.group(1))))
    if is_media: raise LinkError(DRIVE_MEDIA, "drive_media")
    d = get(f"https://drive.google.com/uc?export=download&id={fid}", accept="text/plain,*/*", max_bytes=2_000_000)
    if _google_private(d): raise LinkError(GDOC_PRIVATE, "google_private")
    ct = str(d.headers.get("content-type") or "")
    if d.status < 400 and ct.startswith("text/") and "html" not in ct and _words(d.text) >= 3:
        return _result("document", "google_drive", url, d.url, title, d.text, note="Read from the shared Drive file.")
    raise LinkError(f"I can see the Drive file \"{title[:80]}\", but I can only read text from Docs, Sheets, Slides and plain-text files by link. "
                    "Download it and attach it here with the paperclip, or paste the text.", "drive_binary")


# ---------------------------------------------------------------- pages (plain read, then the sandboxed browser)
JS_SHELL = re.compile(r"enable javascript|<div id=\"(?:root|app|__next)\"\s*>\s*</div>|You need to enable JavaScript", re.I)


def _plain(url):
    from . import browser_service as BS
    r = get(url)
    if r.status in (401, 403):
        raise LinkError(LOGIN_WALL, f"http_{r.status}")
    if r.status == 404: raise LinkError(NOT_FOUND, "not_found")
    if r.status == 429: raise LinkError("That site is limiting requests. Try later or paste the text.", "rate_limit")
    if r.status >= 400: raise LinkError(NO_ANSWER, f"http_{r.status}")
    ct = str(r.headers.get("content-type") or "text/html")
    if ct.startswith("text/plain"): return {"final_url": r.url, "title": "", "text": r.text, "wall": None, "js": False}
    if not re.search(r"html|xml", ct): raise LinkError(f"That link is a file ({ct.split(';')[0]}), not a page. Attach the file here with the paperclip instead.", "binary")
    title, text, _meta, _links = BS.parse_html(r.text, r.url)
    mt = BS.parse_html(BS.main_html(r.text), r.url)[1]
    if _words(mt) >= 120: text = mt
    return {"final_url": r.url, "title": title, "text": text, "linked_profiles": BS.html_profiles(r.text, r.url),
            "wall": BS.wall_kind(title, text, r.url), "js": bool(JS_SHELL.search(r.text[:200000]))}


def _browser_error(e):
    kind = getattr(e, "kind", "") or ""
    low = str(e).lower()
    if kind == "busy" or "busy" in low:
        return LinkError(BROWSER_BUSY, "browser_busy")
    if kind == "credits":
        return LinkError(str(e), "browser_credits")
    if kind == "restricted": return LinkError(LOGIN_WALL, "login_wall")
    if kind == "rate_limit": return LinkError("That site is limiting requests. Try later or paste the text.", "rate_limit")
    if kind == "dns" or "doesn't resolve" in low or "did not resolve" in low or "address didn't resolve" in low:
        return LinkError(DNS_FAIL, "dns")
    if kind == "timeout" or "timed out" in low or "too long" in low:
        return LinkError(TIMEOUT_MSG, "timeout")
    if kind == "robots":
        return LinkError(str(e), "robots")
    if "bot" in low:
        return LinkError(BOT_CHECK, "bot_check")
    if "login" in low:
        return LinkError(LOGIN_WALL, "login_wall")
    if "404" in low or "wasn't found" in low or "not found" in low:
        return LinkError(NOT_FOUND, "not_found")
    if kind == "blocked" and any(x in low for x in ("public", "private", "internal", "refused")):
        return LinkError(BLOCKED_ADDR, "blocked_address")
    return LinkError(UNREACHABLE, f"browser_{kind or 'error'}")


def _render(url, member_paste=False):
    """The sandboxed headless browser (browser_service.read_page: pinned, metered, no cookies or logins)."""
    from . import browser_service as BS
    try:
        pg = BS.read_page(url, shots=False, phone=False, honor_robots=not member_paste)
    except BS.BrowseError as e:
        raise _browser_error(e) from None
    except Exception:
        raise LinkError(UNREACHABLE, "browser_error") from None
    if not isinstance(pg, dict): raise LinkError(UNREACHABLE, "browser_error")
    wall = pg.get("wall") or BS.wall_kind(pg.get("title"), pg.get("text"), pg.get("final_url") or url)
    return {"final_url": pg.get("final_url") or url, "title": pg.get("title") or "", "text": pg.get("text") or "", "wall": wall, "js": False,
            "linked_profiles": pg.get("linked_profiles", []) if not wall else [],
            "status": int(pg.get("status") or 0)}


RENDER = _render   # tests replace this


def _call_render(url, member_paste):
    if RENDER is _render:
        return RENDER(url, member_paste=member_paste)
    return RENDER(url)


def _real_404(pg):
    if not pg:
        return False
    if int(pg.get("status") or 0) == 404:
        return True
    blob = f"{pg.get('title') or ''} {(pg.get('text') or '')[:400]}".lower()
    return "404" in blob and "not found" in blob and _words(pg.get("text")) < 40


def read_page(url, wall_msg=LOGIN_WALL, source="page", min_words=40, member_paste=False):
    pg = None
    plain_missing = False
    try: pg = _plain(url)
    except LinkError as e:
        if e.reason in ("blocked_address", "binary", "rate_limit"): raise
        plain_missing = e.reason == "not_found"
        if e.reason not in ("not_found", "unreachable", "dns", "timeout", "network", "no_text") and e.reason.startswith("http_"):
            pg = None
        else:
            pg = None
    if pg and pg.get("wall") == "bot_check": raise LinkError(BOT_CHECK, "bot_check")
    if plain_missing or not pg or pg.get("js") or _words(pg.get("text")) < min_words:
        try:
            pg2 = _call_render(url, member_paste)
        except LinkError as e:
            if plain_missing or e.reason == "not_found":
                raise LinkError(NOT_FOUND, "not_found") from None
            if not pg:
                raise
            pg2 = None
        if pg2 and plain_missing and _real_404(pg2):
            raise LinkError(NOT_FOUND, "not_found")
        if pg2 and (pg2.get("wall") or not pg or _words(pg2.get("text")) > _words((pg or {}).get("text")) or plain_missing):
            if not (plain_missing and _real_404(pg2)):
                pg = pg2
    if not pg:
        raise LinkError(NOT_FOUND if plain_missing else (wall_msg if source in ("readai", "zoom") else EMPTY_PAGE), "not_found" if plain_missing else "no_text")
    if pg.get("wall") == "bot_check": raise LinkError(BOT_CHECK, "bot_check")
    if pg.get("wall") == "login_wall": raise LinkError(wall_msg, "login_wall")
    if _words(pg.get("text")) < 8: raise LinkError(wall_msg if source in ("readai", "zoom") else EMPTY_PAGE, "no_text")
    result = _result("page", source, url, pg.get("final_url"), pg.get("title"), pg.get("text"),
                     note="Opened read-only: plain read, then a sandboxed browser if the page needs JavaScript. No login, nothing clicked.")
    # Preserve only the chosen public page's links, never a discarded shell's.
    if source == "page" and not pg.get("wall") and pg.get("linked_profiles"):
        from . import browser_service as BS
        profiles = BS.linked_profiles(pg["linked_profiles"])
        if profiles:
            result["linked_profiles"] = profiles
    return result


def read_recording_page(url, source, wall_msg, member_paste=False):
    """Read.ai / Zoom: rendered page; a transcript in it ("0:12 Name: words" or "Name 0:12 words") becomes timestamped segments."""
    r = read_page(url, wall_msg=wall_msg, source=source, min_words=200, member_paste=member_paste)
    segs = []
    for m in re.finditer(r"(?m)^\s*(?:\[?(\d{1,2}:\d{2}(?::\d{2})?)\]?\s*[-–]?\s*)?([A-Z][\w .'-]{1,40}?)\s*(?:\(?(\d{1,2}:\d{2}(?::\d{2})?)\)?)?\s*[:\n]\s*(.{8,})$", r["text"]):
        stamp = m.group(1) or m.group(3)
        if not stamp: continue
        segs.append({"t": secs_of(stamp) or 0.0, "ts": stamp, "speaker": m.group(2).strip()[:60], "text": m.group(4).strip()[:2000]})
    if len(segs) >= 3:
        r.update(kind="recording", segments=segs, recording=True, text=_as_text(segs), words=_words(_as_text(segs)))
    r["recording"] = r.get("recording") or bool(segs)
    return r


# ---------------------------------------------------------------- entry point
def read(url, member_paste=False):
    import time as _time
    t0 = _time.time()
    url = normalise_url(url)
    try:
        if not re.fullmatch(r"https?://[^\s\x00-\x1f]{4,2000}", url or ""): raise LinkError("That isn't a link I can open. Paste the full address (https://...).", "bad_link")
        if _net_off(): raise LinkError(NO_ANSWER, "network_off")
        _guard(url)
        k = kind_of(url)
        if k == "fathom": out = read_fathom(url)
        elif k == "loom": out = read_loom(url)
        elif k == "youtube": out = read_youtube(url)
        elif k == "gdoc": out = read_gdoc(url)
        elif k == "gdrive": out = read_gdrive(url)
        elif k == "readai":
            try: out = read_recording_page(url, "readai", READAI_PRIVATE, member_paste=member_paste)
            except LinkError as e:
                if e.reason == "not_found": raise LinkError(READAI_PRIVATE, "readai_private") from None
                raise
        elif k == "zoom":
            try: out = read_recording_page(url, "zoom", ZOOM_PRIVATE, member_paste=member_paste)
            except LinkError as e:
                if e.reason == "not_found": raise LinkError(ZOOM_PRIVATE, "zoom_private") from None
                raise
        elif k == "media_file":
            raise LinkError("That's a direct video or audio file. Attach it here with the paperclip (MP4, MOV, MP3 or M4A) and I'll transcribe it, "
                            "or paste the transcript.", "media_file")
        else:
            out = read_page(url, member_paste=member_paste)
        _fetch_log(k, url, 200, "ok", t0)
        return out
    except LinkError as e:
        _fetch_log(kind_of(url) if url else "link", url, 0, e.reason or "error", t0)
        raise


def _fetch_log(kind, url, status, reason, t0):
    try:
        import time as _time
        from . import web_fetch
        web_fetch.log(kind or "link", url, status, reason, int((_time.time() - t0) * 1000))
    except Exception:
        pass


def transcript_text(got, with_times=True):
    """Speaker-labelled lines for the call review (one turn per line); timestamps stay in the segments, not in the text."""
    segs = got.get("segments") or []
    if not segs: return got.get("text") or ""
    return "\n".join(f"{re.sub(r'[:\n]', ' ', s['speaker']).strip() or 'Speaker'}: {s['text']}" for s in segs)


# ---------------------------------------------------------------- frames ("watching" the call)
FFMPEG = "ffmpeg"
RUN = subprocess.run   # tests inject a fake runner


def ffmpeg_ok(): return bool(shutil.which(FFMPEG))


def sample_frames(media_url, times, max_frames=4, width=640, timeout=60):
    """-> [(secs, jpeg bytes)]. Still frames at the given seconds from a public recording (HLS .m3u8 or a video file), read over the pin
    proxy, https only (no file:, no other protocols), each grab time-boxed. [] when it can't (never raises for the review)."""
    if not media_url or not ffmpeg_ok(): return []
    try: _guard(media_url)
    except LinkError: return []
    if not media_url.lower().startswith("https://"): return []
    from . import pin_proxy
    out = []
    d = tempfile.mkdtemp(prefix="lr-frames-")
    try:
        for i, t in enumerate(sorted({max(0, int(x)) for x in times})[:max_frames]):
            f = Path(d) / f"f{i}.jpg"
            cmd = [FFMPEG, "-nostdin", "-loglevel", "error", "-y", "-http_proxy", pin_proxy.url(),
                   "-protocol_whitelist", "https,tls,tcp,httpproxy,crypto,hls", "-user_agent", UA,
                   "-ss", str(t), "-i", media_url, "-frames:v", "1", "-vf", f"scale={width}:-2", "-q:v", "5", str(f)]
            try: RUN(cmd, capture_output=True, timeout=timeout, check=False)
            except Exception: continue
            if f.exists() and f.stat().st_size > 1000: out.append((t, f.read_bytes()))
    finally:
        shutil.rmtree(d, ignore_errors=True)
    return out


def pick_times(duration_s, moments=(), n=4):
    """Frame times: the review's key moments first, then evenly through the call."""
    ts_ = [float(m) for m in moments if m is not None][:n]
    dur = float(duration_s or 0)
    if dur > 0:
        for k in range(1, n + 1):
            if len(ts_) >= n: break
            ts_.append(dur * k / (n + 1))
    return sorted({int(x) for x in ts_})[:n]


def describe_frames(frames):
    """One vision call: what is on screen at each frame (slides, a pricing page, the rep on camera...). [] when AI is off."""
    if not frames: return []
    try:
        from . import llm
        if not llm.available(): return []
        txt = llm.vision("You describe still frames from a recorded sales call for a sales coach. Describe only what is visible: slides and their "
                         "headline, a pricing or offer page, a shared document, or people on camera (no guesses about who they are, no faces described). "
                         "One short line per frame.",
                         "Frames in order, at " + ", ".join(ts(t) for t, _ in frames[:4]) + ". Return JSON {\"frames\": [\"line\", ...]}.",
                         [(b, "image/jpeg") for _t, b in frames[:4]], max_tokens=400)
        m = re.search(r"\{.*\}", txt or "", re.S)
        lines = (json.loads(m.group(0)).get("frames") if m else None) or []
        return [{"t": t, "ts": ts(t), "seen": _strip(str(l))[:240]} for (t, _b), l in zip(frames, lines) if str(l).strip()]
    except Exception:
        return []
