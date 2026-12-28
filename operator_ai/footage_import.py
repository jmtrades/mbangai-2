"""Phase 1B: bring a member's own video in by link (Google Drive, Dropbox, Vimeo, Loom, or a direct .mp4/.mov link).

The file lands in the member's own upload folder exactly like a device upload (uploads.save_video: size cap, probe, word-timed transcript).
Security: every address, including each redirect hop, must pass browse.check (public http(s) only: no internal, loopback or metadata
addresses), downloads are capped at video_ads.MAX_BYTES while streaming, and yt-dlp (Vimeo / Loom pages only) runs with --no-exec and the
URL after "--". Without yt-dlp on the server, Vimeo and Loom links get a plain "download it and upload the file" answer, never a fake.
"""
import os, re, shutil, subprocess, tempfile, time, urllib.parse
from pathlib import Path
from . import video_ads as VA

DRIVE = re.compile(r"^https://(?:drive|docs)\.google\.com/(?:file/d/([A-Za-z0-9_-]{10,})|(?:open|uc)\?(?:[^#]*&)?id=([A-Za-z0-9_-]{10,}))")
DROPBOX = re.compile(r"^https://(?:www\.)?dropbox\.com/(?:s|scl/fi|sh)/", re.I)
VIMEO = re.compile(r"^https://(?:www\.|player\.)?vimeo\.com/(?:video/)?\d{5,}", re.I)
LOOM = re.compile(r"^https://(?:www\.)?loom\.com/(?:share|embed)/[a-f0-9]{16,}", re.I)
DIRECT = re.compile(r"^https?://[^\s?#]+\.(?:mp4|mov|m4v|webm|mkv)(?:[?#]\S*)?$", re.I)
LINK = re.compile(r"https?://\S+")
FETCH = None   # tests inject fn(url) -> (final_url, bytes_iter, content_type, filename)
YTDLP_RUN = None   # tests inject fn(url, out_dir) -> Path


class ImportError_(Exception):
    def __init__(self, msg, status=400):
        super().__init__(msg); self.msg, self.status = msg, status


def kind(url):
    u = (url or "").strip()
    if DRIVE.match(u): return "drive"
    if DROPBOX.match(u): return "dropbox"
    if VIMEO.match(u): return "vimeo"
    if LOOM.match(u): return "loom"
    if DIRECT.match(u): return "direct"
    return None

def find_link(text):
    for m in LINK.finditer(text or ""):
        u = m.group(0).rstrip(").,;!'\"")
        if kind(u): return u
    return None

def _safe(u):
    from . import browse
    if not re.fullmatch(r"https?://[^\s\x00-\x1f]{4,2000}", u or ""): raise ImportError_("That isn't a complete web link.")
    try: browse.check(u)
    except ValueError: raise ImportError_("I can only open public links (not internal or private addresses).")
    return u

def direct_url(url):
    """The download address for a share link (Drive: uc?export=download; Dropbox: dl=1)."""
    k = kind(url)
    if k == "drive":
        m = DRIVE.match(url); fid = m.group(1) or m.group(2)
        return f"https://drive.google.com/uc?export=download&id={fid}"
    if k == "dropbox":
        p = urllib.parse.urlsplit(url); q = dict(urllib.parse.parse_qsl(p.query)); q["dl"] = "1"
        return urllib.parse.urlunsplit((p.scheme, p.netloc, p.path, urllib.parse.urlencode(q), ""))
    return url

def _http(url):
    """GET with manual redirects so every hop passes the public-address check. -> (final_url, response)."""
    import requests
    cur = url
    for _ in range(6):
        _safe(cur)
        # security-audit S-01: through pin_proxy, so the address _safe checked is the one dialled (no DNS rebinding to this host / metadata)
        from . import pin_proxy
        # explicit proxies always win over HTTP(S)_PROXY / NO_PROXY in requests (resolve_proxies only fills schemes left unset)
        r = requests.get(cur, stream=True, timeout=(10, 60), allow_redirects=False, headers={"User-Agent": "MBangAI-footage-import/1.0"},
                         proxies={"http": pin_proxy.url(), "https": pin_proxy.url()})
        if r.status_code in (301, 302, 303, 307, 308) and r.headers.get("location"):
            cur = urllib.parse.urljoin(cur, r.headers["location"]); r.close(); continue
        if r.status_code >= 400: r.close(); raise ImportError_("That link didn't open (it may be private or deleted). Share it as 'anyone with the link', or upload the file.")
        return cur, r
    raise ImportError_("That link redirects too many times.")

def _name_from(url, cd, ext_default="mp4"):
    m = re.search(r"filename\*?=(?:UTF-8'')?\"?([^\";]+)", cd or "", re.I)
    n = urllib.parse.unquote(m.group(1)) if m else os.path.basename(urllib.parse.urlsplit(url).path) or "video"
    if "." not in n or n.rsplit(".", 1)[-1].lower() not in VA.VIDEO_EXT: n = re.sub(r"\.[A-Za-z0-9]{1,5}$", "", n) + "." + ext_default
    return n[:120]

def _stream_to(chunks, dest):
    n = 0
    with open(dest, "wb") as f:
        for c in chunks:
            if not c: continue
            n += len(c)
            if n > VA.MAX_BYTES: raise ImportError_("That video is over 1 GB. Share a shorter or smaller version (1080p H.264 is plenty).", 413)
            f.write(c)
    if not n: raise ImportError_("That link gave an empty file.")
    return n

def _download_http(url, dest_dir):
    r = None
    try:
        if FETCH:
            final, chunks, ctype, name = FETCH(url)
        else:
            final, r = _http(direct_url(url))
            ctype = (r.headers.get("content-type") or "").lower(); name = _name_from(final, r.headers.get("content-disposition"))
            if "text/html" in ctype:
                raise ImportError_("That link opens a web page, not the video file. In Drive or Dropbox, set sharing to 'anyone with the link'"
                                   " (Drive files over about 100 MB need downloading and uploading here).")
            chunks = r.iter_content(1024 * 1024)
        if ctype and not (ctype.startswith("video/") or "octet-stream" in ctype or "binary" in ctype):
            raise ImportError_("That link isn't a video file.")
        tmp = Path(dest_dir) / f".import-{int(time.time() * 1000)}.part"
        try: _stream_to(chunks, tmp)
        except Exception: tmp.unlink(missing_ok=True); raise
        return tmp, name
    finally:
        if r is not None: r.close()

def ytdlp():
    from . import video_links   # JI-07 (NJ-17): only when OPERATOR_YTDLP is set; PATH is never searched otherwise
    return video_links.exe()

def _download_page(url, dest_dir):
    """Vimeo / Loom share pages need yt-dlp. Without it: an honest answer."""
    if YTDLP_RUN: return YTDLP_RUN(url, dest_dir), None
    exe = ytdlp()
    from . import video_links
    if exe and not video_links.allowed(url): raise ImportError_("I can only read public Loom or Vimeo links. Download the video and upload the file here.")
    if exe and not video_links.consent(): raise ImportError_(video_links.CONSENT_MSG)
    if not exe:
        raise ImportError_(("Vimeo" if kind(url) == "vimeo" else "Loom") + " page links can't be downloaded on this server yet. Download the video"
                           " (Vimeo: Download button; Loom: ⋯ → Download) and upload the file here.", 501)
    d = Path(tempfile.mkdtemp(prefix="fi-", dir=dest_dir))
    try:
        from . import pin_proxy   # round on 53d72055, C-7: same pin as the audio downloader (video_links.download_audio)
        r = subprocess.run([exe, "-q", "--no-playlist", "--no-warnings", "--ignore-config", "--no-exec", *pin_proxy.ytdlp_args(), "--max-filesize", "1G",
                            "-f", "bv*[height<=1080]+ba/b[height<=1080]/b", "--merge-output-format", "mp4", "-o", f"{d}/v.%(ext)s", "--", url],
                           capture_output=True, text=True, timeout=600)
        fs = sorted(d.glob("v.*"))
        if r.returncode != 0 or not fs: raise ImportError_("That video didn't download: it may be private or need a login. Download it and upload the file here.")
        out = Path(dest_dir) / f".import-{int(time.time() * 1000)}.{fs[0].suffix.lstrip('.')}"; os.replace(fs[0], out)
        return out, None
    finally: shutil.rmtree(d, ignore_errors=True)

def fetch(user, url, name=None):
    """Download the member's video from a link into THEIR upload folder. -> the same record a device upload returns (+ 'source')."""
    from . import uploads
    u = (url or "").strip(); k = kind(u)
    if not k: raise ImportError_("Share a Google Drive, Dropbox, Vimeo or Loom link, or a direct .mp4 / .mov link, or upload the file.")
    _safe(u)
    dest = uploads._dir(user)
    tmp, nm = (_download_page(u, dest) if k in ("vimeo", "loom") else _download_http(u, dest))
    nm = name or nm or f"{k}-video.mp4"
    if "." not in nm: nm += "." + (Path(tmp).suffix.lstrip(".") or "mp4")
    try: rec = uploads.save_video(user, nm, tmp)
    except uploads.UploadError as e: Path(tmp).unlink(missing_ok=True); raise ImportError_(str(e))
    return {**rec, "source": k}


def attach(user, url, *, original=False):
    """Explicit chat attachment. Never persist the link, query, redirect or remote filename."""
    from . import uploads
    try:
        u = _safe(url.strip())
        parsed = urllib.parse.urlsplit(u)
        if parsed.scheme != "https" or parsed.username is not None or parsed.password is not None:
            raise ImportError_("Use a public HTTPS download link without a login.")
        if kind(u) in {"loom", "vimeo"}:
            return fetch(user, u, name="linked-video.mp4")
        import contextlib
        with contextlib.ExitStack() as stack:
            if FETCH:
                final, chunks, ctype, name = FETCH(u)
            else:
                final, response = _http(direct_url(u))
                stack.callback(response.close)
                ctype = response.headers.get("content-type", "")
                chunks = response.iter_content(256 * 1024)
                name = response.headers.get("content-disposition", "")
            if not final.lower().startswith("https://"):
                raise ImportError_("Use a public HTTPS download link.")
            ctype = (ctype or "").split(";")[0].strip().lower()
            if ctype in ("text/html", "application/xhtml+xml"):
                raise ImportError_("That link opens a page. Use a public download link or attach the file.")
            allowed = uploads.IMG_EXT | uploads.MOVIE_EXT | uploads.DOC_EXT | {"txt","md","csv","srt","vtt"}
            mime = {**{v:k for k,v in uploads.MIME.items()}, "application/pdf":"pdf", "text/csv":"csv",
                    "application/vnd.openxmlformats-officedocument.wordprocessingml.document":"docx",
                    "video/mp4":"mp4", "video/quicktime":"mov", "video/webm":"webm", "video/x-matroska":"mkv"}
            ext = mime.get(ctype)
            if not ext:
                for path in (name or "", urllib.parse.urlsplit(final).path, parsed.path):
                    possible = path.rstrip('"').rsplit(".", 1)[-1].lower()
                    if possible in allowed:
                        ext = possible
                        break
            if not ext and ctype == "text/plain":
                ext = "txt"
            if ext not in allowed:
                raise ImportError_("Attach a video, photo, PDF, Word document or text brief.")
            if ext in uploads.MOVIE_EXT:
                with tempfile.NamedTemporaryFile(dir=uploads._dir(user), delete=False) as temp:
                    tmp = Path(temp.name)
                stack.callback(tmp.unlink, missing_ok=True)
                _stream_to(chunks, tmp)
                with tmp.open("rb") as f:
                    header = f.read(32)
                if not (header[4:8] in (b"ftyp", b"moov", b"wide", b"mdat", b"free") or header.startswith(bytes.fromhex("1a45dfa3"))):
                    raise ImportError_("That download isn't a video. Check the link or upload the original.")
                return uploads.save_video(user, "linked-video." + ext, tmp, original=original)
            data = bytearray()
            for chunk in chunks:
                if len(chunk) + len(data) > uploads.MAX_BYTES:
                    raise ImportError_("Choose a file under 40 MB.", 413)
                data.extend(chunk)
            if ((ext == "pdf" and not data.startswith(b"%PDF-"))
                    or (ext == "docx" and not data.startswith(b"PK\x03\x04"))
                    or (ext in uploads.TEXT_EXT and (b"\x00" in data or re.search(
                        rb"(?i)<(?:!doctype html|html|script|form)\b", data[:4096])))):
                raise ImportError_("The download doesn't match the file type. Attach the original file.")
            return uploads.save(user, "linked-file." + ext, bytes(data), ctype, original=original)
    except ImportError_:
        raise
    except uploads.UploadError as exc:
        raise ImportError_(str(exc)) from None
    except Exception:
        raise ImportError_("The download stopped. Check sharing permissions or attach the file.") from None
