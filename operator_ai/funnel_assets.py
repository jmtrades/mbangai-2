"""Place a member's selected chat assets on their funnel after a separate review."""

import hashlib
import html
import json
import os
from pathlib import Path
import re
import secrets
import subprocess
import tempfile

from fastapi import HTTPException

from . import db, sites, uploads

IMAGE = re.compile(r"m-[0-9a-f]{12}\.jpg")
SLOTS = {"watch": ("video_file", "video"), "confirm": ("confirm_video_file", "confirm_video")}
MAX_STORIES = 6


def _thread(m, user):
    from . import agent

    if m.get("archived") or m.get("username") != user["username"]:
        raise HTTPException(404, "Funnel unavailable.")
    tid = m.get("thread_id")
    if tid:
        try:
            agent.get_thread(tid, user)
        except PermissionError:
            raise HTTPException(404, "Chat unavailable.") from None
    return tid


def _library(m, user):
    tid = _thread(m, user)
    if not tid:
        return
    rows = db.q("""SELECT meta FROM messages WHERE thread_id=? AND role='user'
                  AND meta LIKE '%"attachments"%' ORDER BY id DESC LIMIT 40""", (tid,))
    seen = set()
    for row in rows:
        try:
            items = json.loads(row["meta"]).get("attachments")
        except (ValueError, AttributeError, TypeError):
            continue
        for item in items if isinstance(items, list) else ():
            if not isinstance(item, dict) or item.get("owner") != user["username"]:
                continue
            fid = item.get("id")
            if not isinstance(fid, str) or fid in seen:
                continue
            seen.add(fid)
            try:
                meta = uploads.load(user["username"], fid)
                if not meta or meta.get("id") != fid:
                    continue
                ext = meta.get("ext")
                if meta.get("video") is True and ext in uploads.MOVIE_EXT:
                    kind = "video"
                elif meta.get("kind") == "image" and ext in uploads.IMG_EXT:
                    kind = "image"
                elif ext in {"txt", "docx", "pdf", "md", "vtt", "srt"} and meta.get("text"):
                    kind = "document"
                else:
                    continue
                path = uploads.file_path(user["username"], fid)
                if not path or path.is_symlink() or not path.is_file():
                    continue
            except (OSError, ValueError, KeyError, AttributeError, TypeError):
                continue
            yield {"id": fid, "name": meta["name"], "kind": kind, "bytes": meta.get("bytes"),
                   "seconds": meta.get("secs")}, path


def listing(slug, user):
    from . import vslfunnel as v

    m = v.own(slug, user)
    # Public editor DTO. A quote with an internal file path would be handled as
    # a training citation and removed by the member response filter.
    approved = [{key: row[key] for key in ("key", "name", "quote")} for row in _stories(m)]
    return {"files": [f for f, _ in _library(m, user)], "stories": approved,
            "live": bool(m.get("published")), "revision": revision(m)}


def _stories(m):
    return [r for r in m["copy"].get("member_stories", []) if r.get("confirmed") is True]


def revision(m):
    c = m["copy"]
    current = [m.get("published"), m.get("archived"), c.get("member_stories"),
               *(c.get(k) for pair in SLOTS.values() for k in pair)]
    return hashlib.sha256(json.dumps(current, sort_keys=True).encode()).hexdigest()[:24]


def attached(m, name):
    return any(m["copy"].get(pair[0]) == name for pair in SLOTS.values()) or any(
        s.get("file") == name for s in _stories(m)
    )


def validate_movie(path):
    """Accept a real, playable video stream, never a renamed audio file or a playlist."""
    from .vslfunnel import MAX_UPLOAD

    if path.stat().st_size > MAX_UPLOAD:
        raise HTTPException(413, "This page takes video files up to 300 MB. Export a smaller MP4 or add a video link.")
    with path.open("rb") as src:
        header = src.read(32)
    if header[4:8] != b"ftyp" and not header.startswith(b"\x1aE\xdf\xa3"):
        raise HTTPException(400, "Choose an MP4, MOV or WebM file with a video track.")
    try:
        result = subprocess.run(
            ["ffprobe", "-v", "error", "-protocol_whitelist", "file", "-format_whitelist",
             "mov,matroska,webm", "-select_streams", "V:0", "-show_entries",
             "stream=codec_name,width,height:format=duration", "-of", "json", str(path)],
            capture_output=True, timeout=20, check=True,
        )
        data = json.loads(result.stdout)
        video = data["streams"][0]
        if (video["width"] > 0 and video["height"] > 0 and 0 < float(data["format"]["duration"]) < 86400
                and video["codec_name"] in ("h264", "vp8", "vp9", "av1")):
            return
    except FileNotFoundError:
        raise HTTPException(503, "Video checks are unavailable. Your page has not changed.") from None
    except (subprocess.SubprocessError, TypeError, ValueError, KeyError, IndexError, OSError):
        pass
    raise HTTPException(400, "This video could not be checked for playback. Export it as an H.264 MP4 and retry.")


def prepare_movie(src, dst, ext):
    """Copy only the video and first audio stream, removing names, location and chapters."""
    if ext not in (".webm", ".mp4", ".mov", ".m4v"):
        raise HTTPException(400, "Export this clip as MP4 or WebM before adding it to a page.")
    with src.open("rb") as source:
        header = source.read(32)
    if header[4:8] != b"ftyp" and not header.startswith(b"\x1aE\xdf\xa3"):
        raise HTTPException(400, "Choose an MP4, MOV or WebM video.")
    container = ["-f", "webm"] if ext == ".webm" else ["-movflags", "+faststart", "-f", "mp4"]
    try:
        subprocess.run(["ffmpeg", "-nostdin", "-v", "error", "-y", "-protocol_whitelist", "file",
                        "-format_whitelist", "mov,matroska,webm", "-i", str(src), "-map", "0:V:0", "-map", "0:a:0?",
                        "-map_metadata", "-1", "-map_metadata:s", "-1", "-map_chapters", "-1",
                        "-c:v", "copy", "-c:a", "copy" if ext == ".webm" else "aac", "-threads", "2",
                        *container, str(dst)], timeout=90, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, check=True)
    except FileNotFoundError:
        raise HTTPException(503, "Video preparation is unavailable. Your page has not changed.") from None
    except (OSError, subprocess.SubprocessError):
        raise HTTPException(400, "We couldn’t prepare this file. Export a smaller H.264 MP4 and retry.") from None
    validate_movie(dst)


def _stage(slug, file, path):
    from .vslfunnel import MAX_UPLOAD

    video = file["kind"] == "video"
    if video:
        if path.suffix.lower() not in (".mp4", ".mov", ".m4v", ".webm"):
            raise HTTPException(400, "Export this clip as an MP4 before adding it to a page.")
        if path.stat().st_size > MAX_UPLOAD:
            raise HTTPException(413, "Use a video under 300 MB or paste a video link in Set up.")
    with tempfile.NamedTemporaryFile(dir=sites.root() / slug, prefix=".import-", delete=False) as tmp:
        staged = Path(tmp.name)
    try:
        if video:
            ext = ".webm" if path.suffix == ".webm" else ".mp4"
            prepare_movie(path, staged, ext)
        else:
            # Re-encode only the pixels. Do not publish EXIF location or original file metadata.
            from PIL import Image, ImageOps

            try:
                with Image.open(path) as source:
                    if source.width * source.height > 32_000_000:
                        raise ValueError
                    image = ImageOps.exif_transpose(source)
                    image.thumbnail((1600, 1600))
                    image.convert("RGB").save(staged, format="JPEG", quality=90, optimize=True)
            except (OSError, ValueError, Image.DecompressionBombError):
                raise HTTPException(400, "Choose a readable photo smaller than 32 megapixels.") from None
            ext = ".jpg"
        return staged, "m-" + secrets.token_hex(6) + ext
    except BaseException:
        staged.unlink(missing_ok=True)
        raise


def _label(value, limit, field):
    from . import verifier

    if not isinstance(value, str) or len(value.strip()) > limit:
        raise HTTPException(400, f"Keep the {field} within {limit} characters.")
    value = value.strip()
    if value and (verifier.LEAK.search(value) or verifier.WRAPPER.search(value) or verifier.INTERNAL.search(value)):
        raise HTTPException(400, f"Remove internal references from the {field}.")
    return value


def change(slug, user, payload):
    """References are re-resolved from the current chat. No caller-supplied paths or owners."""
    from . import vslfunnel as v

    m = v.own(slug, user)
    _thread(m, user)
    if payload.get("revision") != revision(m):
        raise HTTPException(409, "The page changed. Refresh the list before saving.")
    if m.get("published") and payload.get("update_live") is not True:
        raise HTTPException(409, "Confirm the change to your live page first.")
    slot = payload.get("slot")
    if slot not in ("watch", "confirm", "testimonial"):
        raise HTTPException(400, "Choose where to use this file.")
    remove = payload.get("remove") is True
    name = _label(payload.get("name", ""), 70, "display name")
    quote = _label(payload.get("quote", ""), 600, "quote")
    fid = payload.get("id")
    stories = _stories(m)
    old = None
    staged = None
    filename = ""
    if not remove:
        if payload.get("permission") is not True:
            raise HTTPException(400, "Confirm you have permission to share this material.")
        if slot == "testimonial" and (not name or len(stories) >= MAX_STORIES):
            raise HTTPException(400, "Enter the client’s approved display name. You can show up to six stories.")
        if fid:
            choice = next(((f, p) for f, p in _library(m, user) if f["id"] == fid), None)
            if not choice:
                raise HTTPException(404, "Attach that file in this chat first.")
            file, path = choice
            if slot != "testimonial" and file["kind"] != "video":
                raise HTTPException(400, "Choose a video for this part of the page.")
            if file["kind"] != "video" and not quote:
                raise HTTPException(400, "Add the exact words the client approved.")
            if file["kind"] != "document":
                staged, filename = _stage(slug, file, path)
        elif slot != "testimonial" or not quote:
            raise HTTPException(400, "Choose a video or add a real client quote.")
    try:
        with v._LOCK:
            current = v.own(slug, user)
            if revision(current) != payload["revision"] or current.get("thread_id") != m.get("thread_id"):
                raise HTTPException(409, "The page changed. Refresh the list before saving.")
            c = current["copy"]
            if slot == "testimonial":
                if remove:
                    story = next((s for s in stories if s["key"] == payload.get("key")), None)
                    if not story:
                        raise HTTPException(404, "This story is no longer on the page.")
                    old = story.get("file")
                    stories.remove(story)
                else:
                    stories.append({"key": secrets.token_hex(8), "name": name, "quote": quote,
                                    "confirmed": True, "file": filename})
                c["member_stories"] = stories
            else:
                key, embed = SLOTS[slot]
                old = c.get(key)
                c[key], c[embed] = filename, ""
            if staged:
                os.replace(staged, sites.root() / slug / filename)
            try:
                v._save(current)
            except BaseException:
                if filename:
                    (sites.root() / slug / filename).unlink(missing_ok=True)
                raise
            if old and (v.MEDIA_RX.fullmatch(old) or IMAGE.fullmatch(old)) and not attached(current, old):
                (sites.root() / slug / old).unlink(missing_ok=True)
    finally:
        if staged:
            staged.unlink(missing_ok=True)
    return v.state(current, user)


def render(m, ctx):
    from .vslfunnel import MEDIA_RX

    cards = []
    for story in _stories(m):
        name = html.escape(story["name"])
        quote = html.escape(story["quote"])
        file = story.get("file") or ""
        media = ""
        if file and (MEDIA_RX.fullmatch(file) or IMAGE.fullmatch(file)) and (sites.root() / m["slug"] / file).is_file():
            src = html.escape((ctx["base"] if ctx.get("download") else "") + "/s/" + m["slug"] + "/" + file)
            if IMAGE.fullmatch(file):
                media = f'<img loading="lazy" alt="" width="72" height="72" style="border-radius:50%;object-fit:cover" src="{src}">'
            else:
                media = (f'<video aria-label="Client story from {name}" controls playsinline preload="none" '
                         f'style="display:block;width:100%;max-height:520px;border-radius:12px;background:#151515" src="{src}"></video>')
        if quote or media:
            text = f'<blockquote style="margin:1em 0;white-space:pre-line">“{quote}”</blockquote>' if quote else ""
            cards.append(f'<figure class="proof" style="margin:0;min-width:0;overflow-wrap:anywhere">{media}{text}<figcaption>{name}</figcaption></figure>')
    if not cards:
        return ""
    return ('<section data-client-stories><div class="wrap"><h2>In their own words</h2>'
            '<div style="display:grid;gap:1.25rem;grid-template-columns:repeat(auto-fit,minmax(min(100%,260px),1fr))">'
            + "".join(cards) + '</div><p class="fine2">Shared with permission. Individual experiences vary.</p></div></section>')
