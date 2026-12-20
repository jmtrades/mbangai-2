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
    r"\b(\d{1,3})\s*[-–]?\s*(?:s|sec|secs|second|seconds)\b|\b(\d{1,2})\s*[-–]?\s*(?:m|min|mins|minute|minutes)\b",
    re.I,
)


def parse_seconds(*texts, default=None):
    found = []
    # "1 minute 30 seconds" describes one request. Do not add durations
    # from different clauses, prompt fields or quoted alternatives.
    for text in texts:
        blob = str(text or "")
        prev = None
        for m in _DURATION_RX.finditer(blob):
            secs = int(m.group(1)) if m.group(1) else int(m.group(2)) * 60
            if (prev and prev.group(2) and m.group(1)
                    and re.fullmatch(r"\s*(?:and\s+)?", blob[prev.end():m.start()], re.I)):
                secs += found.pop()
            found.append(secs)
            prev = m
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
    # Balance the last two clips so a short tail never creates an
    # over-length provider request or a sub-minimum trailing clip.
    count = credits_for(total)
    length, extra = divmod(total, count)
    return [length + (i < extra) for i in range(count)]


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
    files = list(paths)
    if any(not p or not Path(p).is_file() or not Path(p).stat().st_size for p in files):
        raise ValueError("A requested clip is missing.")
    files = [Path(p) for p in files]
    if not files:
        raise ValueError("No clips to join.")
    dest = Path(dest)
    dest.parent.mkdir(parents=True, exist_ok=True)
    if len(files) == 1:
        dest.write_bytes(files[0].read_bytes())
        return dest
    listing = dest.with_suffix(".concat.txt")
    def entry(path):
        name = str(path.resolve())
        if "\n" in name or "\r" in name:
            raise ValueError("Invalid clip filename.")
        return "file '" + name.replace("'", "'\\''") + "'\n"
    listing.write_text("".join(map(entry, files)), encoding="utf-8")
    try:
        subprocess.run(
            ["ffmpeg", "-y", "-loglevel", "error", "-f", "concat", "-safe", "0", "-i", str(listing),
             "-c", "copy", "-movflags", "+faststart", str(dest)],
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
