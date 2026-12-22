"""Chat photo decoding and a bounded text-only fallback for screenshots."""

import io
import subprocess
import threading

from PIL import Image, ImageOps

# Avoid simultaneous full-size decodes of large phone photos in the same worker.
_SLOT = threading.BoundedSemaphore(1)
_MAX_PIXELS = 52_000_000
_FORMATS = {"JPEG": "jpg", "PNG": "png", "WEBP": "webp", "GIF": "gif", "AVIF": "avif"}


def _bounds(image):
    width, height = image.size
    if not (
        0 < width <= 20000 and 0 < height <= 20000 and width * height <= _MAX_PIXELS
    ):
        raise ValueError("image dimensions")


def _jpg(image, edge):
    # Apply orientation before discarding camera metadata, including GPS.
    image = ImageOps.exif_transpose(image)
    image.thumbnail((edge, edge), Image.Resampling.LANCZOS)
    image = image.convert("RGB")
    image.info.clear()
    out = io.BytesIO()
    image.save(out, format="JPEG", quality=92)
    return out.getvalue()


def prepare(data, ext, *, analyse):
    """Return the stored bytes, their real extension and a separate vision input."""
    with _SLOT:
        if data[4:8] == b"ftyp" and data[8:12] in {
            b"heic",
            b"heix",
            b"hevc",
            b"hevx",
            b"heim",
            b"heis",
            b"mif1",
            b"msf1",
        }:
            import pillow_heif

            heif = pillow_heif.open_heif(data, convert_hdr_to_8bit=True)
            _bounds(heif)
            data = _jpg(heif.to_pillow(), 5000)
            ext = "jpg"
        with Image.open(io.BytesIO(data), formats=list(_FORMATS)) as photo:
            _bounds(photo)
            fmt = _FORMATS[photo.format]
            if fmt == "avif":
                data = _jpg(photo, 5000)
                fmt = "jpg"
            else:
                photo.verify()
        if not (fmt == "jpg" and ext == "jpeg"):
            ext = fmt
        reading = data
        if analyse:
            with Image.open(io.BytesIO(data)) as image:
                if (
                    max(image.size) > 2400
                    or len(data) > 4 * 1024 * 1024
                    or fmt in ("webp", "gif")
                ):
                    reading = _jpg(image, 2200)
        return data, ext, reading


def screenshot_text(data):
    """Use local OCR only when vision can't answer. It cannot identify objects."""
    try:
        with _SLOT:
            done = subprocess.run(
                ["tesseract", "stdin", "stdout", "-l", "eng"],
                input=data,
                stdout=subprocess.PIPE,
                stderr=subprocess.DEVNULL,
                timeout=10,
            )
        if done.returncode:
            return ""
        text = done.stdout[:60000].decode("utf-8", "replace").strip()
        return (
            text
            if len(text.split()) >= 3 and sum(c.isalpha() for c in text) >= 12
            else ""
        )
    except (OSError, subprocess.TimeoutExpired):
        return ""
