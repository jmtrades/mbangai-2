"""Store the editor's media directly in its project, without transcription or generation."""

import json
from pathlib import Path
import subprocess
import uuid

from starlette.concurrency import run_in_threadpool

from . import uploads, video_ads, video_projects

_MOVIES = {".mp4": "video/mp4", ".mov": "video/quicktime", ".webm": "video/webm"}
_IMAGES = {".png": "PNG", ".jpg": "JPEG", ".jpeg": "JPEG", ".webp": "WEBP"}


def _validate(path):
    uploads._refuse_known_bad(path=path)
    try:
        if path.suffix in _IMAGES:
            from PIL import Image

            with Image.open(path) as pic:
                if pic.format != _IMAGES[path.suffix] or pic.width * pic.height > 40_000_000:
                    raise ValueError
                pic.verify()
            return
        with path.open("rb") as f:
            signature = f.read(12)
        if path.suffix == ".webm":
            if not signature.startswith(bytes.fromhex("1a45dfa3")):
                raise ValueError
        elif signature[4:8] != b"ftyp":
            raise ValueError
        probe = subprocess.run(
            [
                "ffprobe",
                "-v",
                "error",
                "-protocol_whitelist",
                "file",
                "-f",
                "matroska" if path.suffix == ".webm" else "mov",
                "-select_streams",
                "V:0",
                "-show_entries",
                "stream=width,height:format=duration",
                "-of",
                "json",
                str(path),
            ],
            check=True,
            capture_output=True,
            timeout=30,
        )
        meta = json.loads(probe.stdout)
        video = meta["streams"][0]
        if (
            not 0 < int(video["width"]) * int(video["height"]) <= 40_000_000
            or not float(meta["format"]["duration"]) > 0
        ):
            raise ValueError
    except Exception:
        raise uploads.UploadError("Choose a readable MP4, MOV, WebM, JPEG, PNG or WebP file.") from None


async def attach(pid, index, request, name, source_type):
    # Authorize before reading even a single byte. Recheck in attach_upload on commit.
    row = await run_in_threadpool(video_projects.get, pid)
    if not row:
        raise KeyError("not found")
    if index < 0 or index >= len(row["scenes"]):
        raise IndexError("Choose a scene.")
    ext = Path(name).suffix.lower()
    movie = ext in _MOVIES
    mime = request.headers.get("content-type", "").partition(";")[0].strip().lower()
    expected = _MOVIES.get(ext) or uploads.MIME.get(ext[1:])
    if (not movie and ext not in _IMAGES) or mime not in ("", "application/octet-stream", expected):
        raise uploads.UploadError("Choose a supported photo or video.")
    cap = video_ads.MAX_BYTES if movie else uploads.MAX_BYTES
    error = "Video files can be up to 1 GB." if movie else "Photos can be up to 40 MB."
    size = request.headers.get("content-length")
    if size is not None and (not size.isascii() or not size.isdigit() or len(size) > 12 or int(size) > cap):
        raise uploads.UploadError(error)
    folder = video_projects.root() / row["id"] / "attachments"
    folder.mkdir(parents=True, exist_ok=True)
    path = folder / (uuid.uuid4().hex + ext)
    saved = False
    try:
        length = 0
        with path.open("xb") as f:
            async for chunk in request.stream():
                length += len(chunk)
                if length > cap:
                    raise uploads.UploadError(error)
                if chunk:
                    await run_in_threadpool(f.write, chunk)
        if not length or (size is not None and length != int(size)):
            raise uploads.UploadError("The upload did not finish. Try again.")
        await run_in_threadpool(_validate, path)
        source = (
            "member_real_face"
            if source_type == "member_real_face"
            else ("uploaded_clip" if movie else "uploaded_image")
        )
        result = await run_in_threadpool(video_projects.attach_upload, pid, index, path, source_type=source)
        saved = True
        return result
    finally:
        if not saved:
            path.unlink(missing_ok=True)
