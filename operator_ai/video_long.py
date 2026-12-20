"""Multi-minute Video Ads and AI Presenter UGC.

Each generation clip is at most 15 seconds. Longer requests are split into
sequential clips and stitched into one file. Member-facing copy never names
the renderer.
"""
import math
import re
import subprocess
from pathlib import Path

SEGMENT_SECONDS = 15
MIN_SECONDS = 3
MAX_SECONDS = 180
_DURATION_RX = re.compile(
    r"\b(\d{1,3})\s*(?:s|sec|secs|second|seconds)\b|\b(\d{1,2})\s*(?:m|min|mins|minute|minutes)\b",
    re.I,
)


def parse_seconds(*texts, default=None):
    blob = " ".join(str(t or "") for t in texts)
    found = []
    for m in _DURATION_RX.finditer(blob):
        if m.group(1):
            found.append(int(m.group(1)))
        elif m.group(2):
            found.append(int(m.group(2)) * 60)
    if not found:
        return default
    return clamp(max(found))


def clamp(seconds):
    try:
        n = int(seconds)
    except (TypeError, ValueError):
        return MIN_SECONDS
    return max(MIN_SECONDS, min(MAX_SECONDS, n))


def credits_for(seconds):
    return max(1, math.ceil(clamp(seconds) / SEGMENT_SECONDS))


def plan(seconds):
    total = clamp(seconds)
    parts = []
    left = total
    while left > 0:
        take = min(SEGMENT_SECONDS, left)
        if take < MIN_SECONDS and parts:
            parts[-1] += take
            break
        parts.append(take)
        left -= take
    return parts


def segment_prompt(brief, index, total, presenter=False):
    base = str(brief or "").strip()
    if total <= 1:
        return base
    role = "AI presenter" if presenter else "scene"
    return (
        f"{base} Continue this {role} as part {index + 1} of {total}. "
        "Keep the same person, wardrobe, lighting and offer. No on-screen text."
    )


def stitch(paths, dest):
    files = [Path(p) for p in paths if p and Path(p).is_file()]
    if not files:
        raise ValueError("No clips to join.")
    dest = Path(dest)
    dest.parent.mkdir(parents=True, exist_ok=True)
    if len(files) == 1:
        dest.write_bytes(files[0].read_bytes())
        return dest
    listing = dest.with_suffix(".concat.txt")
    listing.write_text("".join(f"file '{p.resolve()}'\n" for p in files), encoding="utf-8")
    try:
        subprocess.run(
            ["ffmpeg", "-y", "-loglevel", "error", "-f", "concat", "-safe", "0", "-i", str(listing),
             "-c", "copy", str(dest)],
            check=True, timeout=180, capture_output=True,
        )
    except (subprocess.CalledProcessError, subprocess.TimeoutExpired):
        subprocess.run(
            ["ffmpeg", "-y", "-loglevel", "error", "-f", "concat", "-safe", "0", "-i", str(listing),
             "-c:v", "libx264", "-c:a", "aac", "-movflags", "+faststart", str(dest)],
            check=True, timeout=300, capture_output=True,
        )
    finally:
        listing.unlink(missing_ok=True)
    if not dest.is_file() or dest.stat().st_size < 1000:
        raise ValueError("The joined video was empty.")
    return dest
