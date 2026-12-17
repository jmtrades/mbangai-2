"""Offline finishing for Film Studio. Only cut actual footage. Never loop a short take."""

import json
import os
from pathlib import Path
import shutil
import subprocess
import tempfile

from PIL import Image, ImageFont
from .creative_cut import SIZE, _font
from . import film_direction as direction


class EditError(ValueError):
    pass


def face(style):
    path = Path("/usr/share/fonts/truetype/dejavu/DejaVuSerif.ttf")
    if style == "Editorial" and path.exists():
        return str(path)
    return _font()


def available():
    return bool(shutil.which("ffmpeg") and shutil.which("ffprobe") and face("Bold"))


def _run(cmd, seconds=180):
    try:
        return subprocess.run(
            cmd, timeout=seconds, check=True, capture_output=True
        ).stdout
    except (OSError, subprocess.SubprocessError) as exc:
        raise EditError(
            "Could not read or encode this media. Check the file and try again."
        ) from exc


def inspect(path, audio=False):
    raw = _run(
        [
            "ffprobe",
            "-v",
            "error",
            "-protocol_whitelist",
            "file",
            "-select_streams",
            "a:0" if audio else "v:0",
            "-show_entries",
            "stream=width,height,duration,codec_name:format=duration,format_name",
            "-of",
            "json",
            str(path),
        ],
        20,
    )
    try:
        info = json.loads(raw)
        stream = info["streams"][0]
        fmt = info["format"]
        if not set(fmt["format_name"].split(",")) & (
            {"mp3", "wav", "mov", "mp4"} if audio else {"mov", "mp4"}
        ):
            raise ValueError
        duration = float(stream.get("duration") or fmt["duration"])
        if not 0 < duration < 3600:
            raise ValueError
        if not audio and (
            stream["codec_name"] != "h264"
            or not 360 <= min(stream["width"], stream["height"])
            or max(stream["width"], stream["height"]) > 4096
        ):
            raise EditError("Use H.264 MP4 footage between 360p and 4K.")
        return stream, duration
    except EditError:
        raise
    except (IndexError, KeyError, ValueError, TypeError) as exc:
        raise EditError(
            "Use a playable MP4 video or MP3, WAV or M4A audio track."
        ) from exc


def check(path, seconds, audio=False):
    stream, duration = inspect(path, audio)
    if duration + 0.075 < seconds:
        raise EditError(
            f"This file is {duration:.1f}s. Supply at least {seconds}s or shorten the edit."
        )
    return stream


def _lines(text, font, width):
    lines = []
    for word in text.split():
        if font.getlength(word) > width:
            return []
        if lines and font.getlength(lines[-1] + " " + word) <= width:
            lines[-1] += " " + word
        else:
            lines.append(word)
    # Rebalance the last two lines when greedy wrapping strands a word.
    if len(lines) > 1:
        pair = (lines[-2] + " " + lines[-1]).split()

        def width_diff(parts):
            a, b = map(font.getlength, parts)
            return abs(a - b) if max(a, b) <= width else float("inf")

        lines[-2:] = min(
            ((" ".join(pair[:j]), " ".join(pair[j:])) for j in range(1, len(pair))),
            key=width_diff,
        )
    return lines


def slate(plan, shot, last):
    """Use actual glyph metrics and reserve the right and bottom interface zones."""
    w, h = SIZE[plan["aspect"]]
    canvas = Image.new("RGBA", (w, h))
    style = plan["style"]
    primary = shot["caption"]
    secondary = plan["cta"] if last else ""
    if not (primary or secondary):
        return canvas
    upper = shot["position"] == "top"
    titles = plan.get("titles", {})
    layout = titles.get(
        "layout", {"Editorial": "Centre", "Bold": "Side rule"}.get(style, "Open")
    )
    center = layout == "Centre"
    aligned = layout == "End aligned"
    marked = layout == "Highlight"
    panel = layout == "Lower third"
    scale = {"Compact": 0.82, "Standard": 1, "Large": 1.2}[
        titles.get("scale", "Standard")
    ]
    accent = plan["accent"]
    margin = int(w * 0.085)
    width = int(w * (0.66 if panel or marked else 0.73))
    groups = []
    for i, text in enumerate((primary, secondary)):
        if not text:
            continue
        largest = round((48 if i else 80 if style == "Bold" else 68) * scale)
        weight = 650 if i else {"Bold": 820, "Editorial": 530, "Clean": 620}[style]
        family = titles.get("body" if i else "head")
        for size in range(largest, 24, -2):
            fallback = face(style if center or not i else "Bold")
            font = (
                direction.load_font(family, size, weight, text, fallback)
                if family
                else ImageFont.truetype(fallback, size)
            )
            lines = _lines(text, font, width)
            # Prefer a single line when a small size adjustment is sufficient.
            if len(lines) > 1 and size > largest * 0.83:
                continue
            if lines and len(lines) <= (2 if i else 3):
                break
        else:
            raise EditError(
                "Shorten the caption or call to action so it fits on screen."
            )
        lh = max(
            round(size * (1.32 if marked else 1.23)),
            max(font.getmask(line).size[1] for line in lines) + 14,
        )
        groups.append((i, font, lines, lh))
    height = sum(len(lines) * lh + 26 for _, _, lines, lh in groups)
    y = int(h * 0.135 if upper else h * 0.825 - height)
    extent = int((y + height if upper else h - y) + 0.1 * h)
    wash = Image.new("RGBA", (1, h))
    for k in range(min(extent, h)):
        wash.putpixel(
            (0, k if upper else h - k - 1),
            (7, 6, 8, round(200 * min(1, (extent - k) / (0.21 * h)))),
        )
    canvas.alpha_composite(wash.resize((w, h)))
    if panel:
        right = (
            margin
            + max(
                font.getmask(line).size[0]
                for _, font, lines, _ in groups
                for line in lines
            )
            + 44
        )
        canvas.paste((12, 14, 19, 232), (margin - 18, y - 27, right, y + height - 8))
        canvas.paste(accent, (margin - 18, y - 27, right, y - 19))
        margin += 12
    for i, font, lines, lh in groups:
        if i and not (panel or marked):
            start = (
                w // 2 - 37 if center else (margin + width - 74 if aligned else margin)
            )
            canvas.paste(plan["accent"], (start, y - 15, start + 74, y - 11))
        elif layout == "Side rule":
            canvas.paste(
                plan["accent"], (margin - 23, y, margin - 14, y + lh * len(lines) - 10)
            )
        for line in lines:
            glyphs = font.getmask(line, mode="L")
            mask = Image.frombytes("L", glyphs.size, bytes(glyphs))
            x = (w - mask.width) // 2 if center else margin
            if aligned:
                x = margin + width - mask.width
            colour = "#fffdf7"
            if marked:
                pad = max(4, (lh - mask.height) // 2 - 3)
                canvas.paste(
                    accent,
                    (x - 14, y - pad, x + mask.width + 14, y + mask.height + pad),
                )
                colour = max(
                    ("#ffffff", "#000000"),
                    key=lambda c: direction.design.contrast(c, accent),
                )
            canvas.paste(colour, (x, y, x + mask.width, y + mask.height), mask)
            y += lh
        y += 26
    return canvas


def _ff(*args):
    _run(
        [
            "ffmpeg",
            "-v",
            "error",
            "-nostdin",
            "-y",
            "-xerror",
            "-filter_threads",
            "2",
            "-filter_complex_threads",
            "2",
            *map(str, args),
        ]
    )


def title_graph(plan):
    """Keep timing and placement independent of the purchased source footage."""
    entry = plan.get("titles", {}).get("entry", "Fade")
    args = "shortest=1:format=auto"
    alpha = ",fade=t=in:st=0:d=0.16:alpha=1"
    if entry == "Dissolve":
        alpha = ",fade=t=in:st=0:d=0.45:alpha=1"
    if entry == "Cut":
        alpha = ""
    if entry in ("Rise", "Slide"):
        axis = "y" if entry == "Rise" else "x"
        delta = 36 if entry == "Rise" else -56
        args += f":{axis}='{delta}*pow(max(0,1-t/0.36),3)'"
    return f"[1:v]format=rgba{alpha}[o];[v][o]overlay={args},format=yuv420p[out]"


def assemble(plan, paths, dest, narration=None, music=None):
    w, h = SIZE[plan["aspect"]]
    total = sum(s["seconds"] for s in plan["shots"])
    if len(paths) != len(plan["shots"]):
        raise EditError("Missing footage.")
    if music:
        check(music, total, True)
    if narration and inspect(narration, True)[1] > total - 0.15:
        raise EditError("Shorten the narration to fit the edit.")
    with tempfile.TemporaryDirectory(dir=dest.parent) as tmp:
        d = Path(tmp)
        entries = []
        for i, (shot, path) in enumerate(zip(plan["shots"], paths)):
            seconds = shot["seconds"]
            start = shot.get("start", 0)
            check(path, seconds + start)
            focus = shot.get("focus", "center")
            x = {"left": "0", "right": "iw-ow"}.get(focus, "(iw-ow)/2")
            y = {"top": "0", "bottom": "ih-oh"}.get(focus, "(ih-oh)/2")
            overlay = d / "overlay.png"
            slate(plan, shot, i == len(paths) - 1).save(overlay)
            # Each scene is normalized independently to bound peak memory on long ads.
            graph = (
                f"[0:v]setpts=PTS-STARTPTS,fps=30,crop='min(iw,ih*{w}/{h})':'min(ih,iw*{h}/{w})':{x}:{y},"
                f"scale={w}:{h}:flags=lanczos,setsar=1,tpad=stop_mode=clone:stop_duration=0.1[v];"
                + title_graph(plan)
            )
            _ff(
                "-threads",
                2,
                "-protocol_whitelist",
                "file",
                "-ss",
                start,
                "-i",
                path,
                "-loop",
                1,
                "-framerate",
                30,
                "-i",
                overlay,
                "-filter_complex",
                graph,
                "-map",
                "[out]",
                "-an",
                "-frames:v",
                seconds * 30,
                "-c:v",
                "libx264",
                "-threads",
                2,
                "-crf",
                17,
                "-preset",
                "veryfast",
                d / f"{i}.mp4",
            )
            entries.append(f"file '{i}.mp4'\n")
        (d / "list").write_text("".join(entries))
        audio, filters, labels = [], [], []
        for path, level in ((music, "-25" if narration else "-16"), (narration, "-16")):
            if not path:
                continue
            idx = len(labels) + 1
            audio.extend(["-protocol_whitelist", "file", "-i", path])
            filters.append(
                f"[{idx}:a]atrim=duration={total},asetpts=PTS-STARTPTS,loudnorm=I={level}:TP=-2:LRA=9,"
                f"aresample=48000,apad=whole_dur={total}[a{idx}]"
            )
            labels.append(f"[a{idx}]")
        audio.extend(["-map", "0:v:0", "-c:v", "copy"])
        if labels:
            filters.append(
                "".join(labels)
                + f"amix=inputs={len(labels)}:normalize=0,alimiter=limit=0.94,"
                f"afade=t=out:st={total-.45}:d=0.45[a]"
            )
            audio.extend(
                [
                    "-filter_complex",
                    ";".join(filters),
                    "-map",
                    "[a]",
                    "-c:a",
                    "aac",
                    "-b:a",
                    "192k",
                ]
            )
        output = d / "final.mp4"
        _ff(
            "-f",
            "concat",
            "-safe",
            1,
            "-i",
            d / "list",
            *audio,
            "-t",
            total,
            "-movflags",
            "+faststart",
            output,
        )
        stream, duration = inspect(output)
        if (stream["width"], stream["height"]) != (w, h) or abs(
            duration - total
        ) > 0.08:
            raise EditError("The export failed the picture check.")
        if labels:
            check(output, total - 0.12, True)
        os.replace(output, dest)


def inspect_generated(path, seconds, previous=()):
    """Check actual decoded content before settling a generated film take.

    Use the same first three seconds for cross-take comparisons, regardless of
    trim. These low-resolution samples are only for near-identical frames and
    freezes. Motion, composition and brand fidelity still need human review.
    """
    import base64

    check(path, seconds)
    sample = _run(
        [
            "ffmpeg",
            "-v",
            "error",
            "-xerror",
            "-nostdin",
            "-protocol_whitelist",
            "file",
            "-threads",
            "2",
            "-i",
            str(path),
            "-an",
            "-t",
            str(seconds),
            "-vf",
            "fps=4,scale=32:32:flags=area,format=gray",
            "-threads",
            "1",
            "-f",
            "rawvideo",
            "-",
        ],
        45,
    )
    n = 32 * 32
    frames = [sample[i : i + n] for i in range(0, len(sample), n)]
    if len(frames) < seconds * 4 - 1:
        raise EditError("Incomplete footage. Try another take.")

    def distance(a, b):
        return sum(abs(x - y) for x, y in zip(a, b)) / len(a)

    if max(distance(frames[0], frame) for frame in frames[1:]) < 0.85:
        raise EditError(
            "The generated clip appears frozen. Try a different camera move."
        )
    if sum(max(f) - min(f) < 6 for f in frames) > len(frames) // 3:
        raise EditError("Too much of the shot is blank. Check the lighting direction.")
    signature = bytes(f[i] for f in frames[1:12:4] for i in range(0, n, 2))
    for prior in previous:
        old = base64.b64decode(prior)
        if len(signature) == len(old) and distance(signature, old) < 1.65:
            raise EditError(
                "The footage closely repeated another take. Change the angle or action."
            )
    return base64.b64encode(signature).decode("ascii")
