"""Local, branded backup layouts for ad images, carousels and motion cuts."""
import base64
import io
import json
import os
import shutil
import subprocess
import tempfile
import unicodedata
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont, ImageOps

BG, INK, ACC = (14, 13, 10), (246, 243, 234), (255, 106, 43)
_FONTS = {
    True: ["/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf", "/usr/share/fonts/truetype/liberation/LiberationSans-Bold.ttf",
           "/usr/share/fonts/truetype/noto/NotoSans-Bold.ttf", "C:/Windows/Fonts/arialbd.ttf", "C:/Windows/Fonts/segoeuib.ttf"],
    False: ["/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf", "/usr/share/fonts/truetype/liberation/LiberationSans-Regular.ttf",
            "/usr/share/fonts/truetype/noto/NotoSans-Regular.ttf", "C:/Windows/Fonts/arial.ttf", "C:/Windows/Fonts/segoeui.ttf"],
}


def font(size, bold=True):
    for p in _FONTS[bold]:
        if os.path.isfile(p):
            try: return ImageFont.truetype(p, size)
            except OSError: pass
    try: return ImageFont.load_default(size=size)   # Pillow >= 10.1 ships a scalable default face
    except TypeError: return ImageFont.load_default()


def _wrap(d, text, f, width):
    words, lines, cur = str(text or "").split(), [], ""
    for w in words:
        t = (cur + " " + w).strip()
        if d.textlength(t, font=f) <= width or not cur: cur = t
        else: lines.append(cur); cur = w
    if cur: lines.append(cur)
    return lines


def _fit(d, text, width, max_h, start, bold=True, floor=28):
    """Largest size (from start down) at which the wrapped text fits the box."""
    s = start
    while s > floor:
        f = font(s, bold); ls = _wrap(d, text, f, width)
        # fix 13 Nov v2: every line must also fit the WIDTH (a long single word like PREPARATION was clipped at the edge)
        if len(ls) * int(s * 1.12) <= max_h and all(d.textlength(x, font=f) <= width for x in ls): return f, ls, int(s * 1.12)
        s = int(s * 0.9)
    f = font(floor, bold); ls = _wrap(d, text, f, width)
    while floor > 12 and any(d.textlength(x, font=f) > width for x in ls):   # last resort: shrink below the floor rather than clip
        floor -= 2; f = font(floor, bold); ls = _wrap(d, text, f, width)
    return f, ls, int(floor * 1.12)


def _palette(kit):
    k = kit or {}; p = {"bg": k.get("ink"), "ink": k.get("paper"), "accent": k.get("accent")}   # ad_design.kit(): dark ink as the ground
    def rgb(v, d):
        try:
            v = str(v).lstrip("#"); return tuple(int(v[i:i + 2], 16) for i in (0, 2, 4)) if len(v) == 6 else d
        except ValueError: return d
    return rgb(p.get("bg"), BG), rgb(p.get("ink"), INK), rgb(p.get("accent"), ACC)


def artwork(kit, role):
    """Decode only a bounded raster supplied by the active brand kit, never a path or URL."""
    if not kit or kit.get("independent_artwork") or not isinstance(kit.get("images"), dict):
        return None
    uri = (kit.get("images") or {}).get(role)
    if not isinstance(uri, str) or len(uri) > 8_000_128:
        return None
    prefix, _, data = uri.partition(",")
    if prefix not in {"data:image/" + ext + ";base64" for ext in ("png", "jpeg", "jpg", "webp")}:
        return None
    try:
        with Image.open(io.BytesIO(base64.b64decode(data, validate=True)), formats=["PNG", "JPEG", "WEBP"]) as source:
            if (source.width * source.height > 20_000_000 or getattr(source, "is_animated", False)
                    or max(source.size) > min(source.size) * 36):
                return None
            source.draft("RGB", (1920, 1920))
            image = ImageOps.exif_transpose(source).convert("RGBA")
            if role == "logo":
                box = image.getchannel("A").getbbox()
                if not box:
                    return None
                image = image.crop(box)
                if max(image.size) > min(image.size) * 36:
                    return None
            image.thumbnail((540, 250) if role == "logo" else (1920, 1920), Image.Resampling.LANCZOS)
            return image
    except (OSError, ValueError, SyntaxError, Image.DecompressionBombError):
        return None


def _brand_font(kit, size, display, script=""):
    """Load bundled fonts only. Keep a local face for hosts without WOFF2 support."""
    if script:
        weight = "Bold" if display else "Regular"
        family = "CJK" if script in ("CJK", "HIRAGANA", "KATAKANA", "HANGUL") else script.title()
        for face in (f"/usr/share/fonts/truetype/noto/NotoSans{family}-{weight}.ttf",
                     f"/usr/share/fonts/opentype/noto/NotoSans{family}-{weight}.ttc"):
            if os.path.isfile(face):
                try:
                    return ImageFont.truetype(face, size)
                except OSError:
                    pass
        return font(size, display)
    face = str(kit.get("head_font" if display else "body_font") or "")
    if face and face.isascii() and face.isalnum() and len(face) <= 40:
        try:
            return ImageFont.truetype(str(Path(__file__).parent / "static" / "fonts" / (face + ".woff2")), size)
        except (OSError, ValueError):
            pass
    return font(size, display)


def _lines(draw, text, face, width):
    """Word wrap, then break only an individual unbreakable token wider than the column."""
    for line in _wrap(draw, text, face, width):
        if draw.textlength(line, font=face) <= width:
            yield line
            continue
        current = ""
        for char in line:
            if current and draw.textlength(current + char, font=face) > width:
                yield current
                current = ""
            current += char
        if current:
            yield current


def _balance(draw, lines, face, width):
    """Redistribute complete words within a short heading, keeping its line count."""
    if not 2 <= len(lines) <= 6:
        return lines
    lines = list(lines)
    for i in range(len(lines)-1, 0, -1):
        a, b = lines[i-1:i+1]
        if " " not in a:
            continue
        gap = draw.textlength(a, font=face) - draw.textlength(b, font=face)
        for _ in range(4):
            if gap <= 0 or " " not in a:
                break
            left, word = a.rsplit(" ", 1)
            right = word + " " + b
            length = draw.textlength(right, font=face)
            delta = draw.textlength(left, font=face) - length
            if length > width or abs(delta) >= gap:
                break
            a, b, gap = left, right, delta
        lines[i-1:i+1] = [a, b]
    return lines


def _block(draw, text, face, width, balance=False):
    rows = []
    lines = list(_lines(draw, text, face, width - 4))
    # Do not introduce spaces in an unbroken word or in a script without spaces.
    if balance and " ".join(lines) == " ".join(str(text).split()):
        lines = _balance(draw, lines, face, width - 4)
    for line in lines:
        l, t, r, b = draw.textbbox((0, 0), line, font=face)
        rows.append((line, -l, -t, r-l, b-t))
    gap = max(2, round(face.size * .21))
    height = sum(row[4] for row in rows) + max(0, len(rows)-1) * gap
    return face, rows, gap, height


def _paint(draw, block, x, y, colour):
    face, rows, gap, _ = block
    for line, dx, dy, _, height in rows:
        draw.text((x+dx, y+dy), line, font=face, fill=colour)
        y += height + gap


def _plan(draw, data, kit, width, height, unit, has_logo, scene=False):
    """Fit the whole composition together. Reserve CTA space before sizing any lines."""
    name = str(kit.get("name") or "").strip()
    eyebrow = str(data.get("eyebrow") or "").strip()
    label = name or eyebrow
    if name and eyebrow and name.casefold() != eyebrow.casefold():
        label = f"{name}   /   {eyebrow}"
    if kit.get("style") == "bold-type":
        label = label.upper()
    items = [("label", label, .027), ("headline", data.get("headline"), .112 if scene else .095),
             ("sub", data.get("sub"), .039)]
    items.extend(("point", t, .032) for t in (data.get("bullets") or [])[:3])
    items.append(("cta", data.get("cta"), .036))
    # Work in short-side units so a landscape image can't end up using portrait-sized type.
    cache = {}
    scripts = {str(value): next((unicodedata.name(c, "OTHER").split()[0] for c in str(value)
                                 if c.isalpha() and not unicodedata.name(c, "").startswith("LATIN")), "")
               for _, value, _ in items}
    for factor in (1.12, 1, .92, .84, .76, .69, .62, .55, .48, .42, .36, .30, .24, .18):
        blocks = []
        for kind, value, scale in items:
            if not str(value or "").strip() and not (kind == "label" and has_logo):
                continue
            display = kind in {"headline", "cta"}
            size = max(10, round(unit * scale * factor))
            key = size, display, scripts[str(value)]
            if key not in cache:
                cache[key] = _brand_font(kit, *key)
            ind = round(size * 1.1) if kind == "point" else 0
            pad = round(size * .85) if kind == "cta" else 0
            mark = round(unit * .16) if kind == "label" and has_logo else 0
            text_width = width - ind - 2*pad - mark
            if text_width < size:
                break
            block = _block(draw, value, cache[key], text_width, balance=display or kind == "sub")
            if kind == "headline" and 2 <= len(block[1]) <= 6 and len(block[1][-1][0].split()) == 1:
                # A slightly smaller title can keep the closing phrase together in a narrow column.
                for fraction in (.95, .90):
                    smaller = max(10, round(size * fraction)), display, scripts[str(value)]
                    if smaller not in cache:
                        cache[smaller] = _brand_font(kit, *smaller)
                    alternative = _block(draw, value, cache[smaller], text_width, balance=True)
                    if len(alternative[1]) < len(block[1]) or len(alternative[1][-1][0].split()) >= 2:
                        block = alternative
                        break
            if any(row[3] > text_width for row in block[1]):
                break
            leading = round(unit * factor * (.022 if kind == "point" else .034)) if blocks else 0
            h = max(block[3] + pad, round(unit * .065) if mark else 0)
            blocks.append((kind, block, ind, pad, leading, h))
        else:
            used = sum(b[-1] + b[-2] for b in blocks)
            if used <= height:
                return blocks, used
    raise ValueError("The copy is too long to fit this format. Shorten the description or list.")


def _logo(im, mark, box, bg):
    """Keep the complete mark and transparent edges, even for very wide wordmarks."""
    x, y, w, h = box
    badge = ImageOps.contain(mark, (w, h), Image.Resampling.LANCZOS)
    x += w - badge.width
    y += (h - badge.height)//2
    sample = badge.copy()
    sample.thumbnail((36, 36))
    pixels = sample.get_flattened_data() if hasattr(sample, "get_flattened_data") else sample.getdata()
    visible = [sum(px[:3])/3 for px in pixels if px[3] > 96]
    if visible and abs(sum(visible)/len(visible)-sum(bg)/3) < 92:
        ground = "#111419" if sum(visible)/len(visible) > 130 else "#FFFFFF"
        pad = max(2, h // 10)
        ImageDraw.Draw(im).rounded_rectangle((x-pad, y-pad, x+badge.width+pad, y+badge.height+pad), radius=pad, fill=ground)
    im.paste(badge, (x, y), badge)


def card(copy, size, kit=None, seed=0, *, scene=False):
    """A responsive ad using only this workspace's colours, fonts and uploaded artwork."""
    from .inhouse_ad import _motion_kit
    k = _motion_kit(kit)
    bg, ink, accent = _palette(k)
    w, h = size
    unit = min(w, h)
    # Keep captions, text and marks away from the UI on vertical story placements.
    margin = round(unit * .066)
    top = round(h * .085) if h/w >= 1.65 else margin
    bottom = round(h * .14) if h/w >= 1.65 else margin
    seed = int(seed or 0)
    im = Image.new("RGB", (w, h), bg)
    d = ImageDraw.Draw(im)
    logo = artwork(k, "logo")
    photo = artwork(k, "photo")
    if photo is None:
        photo = artwork(k, "headshot")
    portrait = photo is not None and photo.height > photo.width * 1.14
    wide = w/h > 1.25 or (portrait and h/w <= 1.35)
    area = None
    x = margin
    if photo is not None:
        if wide:
            pw = round(w * (.48 if seed % 3 else .43))
            area = (0 if seed % 2 else w-pw, 0, pw, h)
            x += pw if seed % 2 else 0
        else:
            share = .39 if h/w >= 1.5 or scene else .35
            if portrait:
                share = .49
            elif photo.width > photo.height:
                # Match the photographic panel to the source when it can fill more space.
                share = min(share + .065, max(share, w * photo.height / (h * photo.width)))
            ph = round(h * share)
            area = (0, 0, w, ph)
            top = ph + margin
        px, py, pw, ph = area
        # Retain edge detail on product shots and diagrams, including portrait assets in feeds.
        art = ImageOps.contain(photo, (pw, ph), Image.Resampling.LANCZOS)
        if art.size != (pw, ph):
            # Keep the panel in the brand palette. Transparent art uses the native background.
            sample = photo.copy()
            sample.thumbnail((6, 6), Image.Resampling.BOX)
            colour = sample.convert("RGB").resize((1, 1), Image.Resampling.BOX).getpixel((0, 0))
            solid = sample.getchannel("A").getextrema()[0] >= 254
            ground = min((ink, bg), key=lambda c: sum((x-y)**2 for x, y in zip(c, colour))) if solid else bg
            d.rectangle((px, py, px+pw-1, py+ph-1), fill=ground)
            px += (pw-art.width)//2
            py += (ph-art.height)//2
        im.paste(art, (px, py), art)
    cw = w - 2*margin - (area[2] if area and wide else 0)
    available = h-top-bottom
    blocks, used = _plan(d, copy, k, cw, available, unit, logo is not None, scene)
    editorial = k.get("style") == "editorial"
    if not area and k.get("style") == "minimal-frame":
        m = max(2, margin//3)
        d.rectangle((m, m, w-m-1, h-m-1), outline=accent, width=max(1, unit//400))
    y = top
    space = available - used
    if not blocks or blocks[0][0] != "label":
        y += space//2
    for i, (kind, block, ind, pad, gap, height) in enumerate(blocks):
        y += gap
        if i == 1 and blocks[0][0] == "label":
            y += space//(2 if blocks[-1][0] == "cta" else 3)
        if kind == "label":
            if logo is not None:
                mw = round(unit*.13)
                _logo(im, logo, (x+cw-mw, y, mw, height), bg)
            _paint(d, block, x, y+(height-block[3])//2, accent)
        elif kind == "cta":
            y = top+available-height
            bw = min(cw, max((row[3] for row in block[1]), default=0)+2*pad)
            radius = 0 if editorial else height//2 if k.get("style") in ("soft-round","sticker") else max(2,pad//3)
            d.rounded_rectangle((x, y, x+bw, y+height), radius=radius, fill=accent if seed % 2 else ink)
            _paint(d, block, x+pad, y+pad//2, bg)
        else:
            if kind == "point":
                r = max(2, ind//9)
                cy = y + block[1][0][4]//2
                if editorial:
                    d.line((x, cy, x+ind//2, cy), fill=accent, width=max(1, r//2))
                else:
                    d.ellipse((x, cy-r, x+2*r, cy+r), fill=accent)
            _paint(d, block, x+ind, y, ink)
        y += height
    return im


def render_images(copy, jobs, out_dir, kit=None, sizes=None, seed=0):
    """Same contract as inhouse_ad.render_images: jobs [(layout, aspect, filename)] -> written paths. The layout follows the copy and the available assets."""
    out_dir = Path(out_dir); out_dir.mkdir(parents=True, exist_ok=True); paths = []
    for _layout, aspect, name in jobs:
        p = out_dir / name; card(copy, sizes[aspect], kit, seed=seed).save(p, "PNG", optimize=True); paths.append(p)
    return paths


def encode(out_dir, name, args, caps, dur, fps, size, crf):
    """Bound CPU use. Verify duration, dimensions and frame count before publishing either renderer's MP4."""
    from .inhouse_ad import _srt
    nice = ["nice", "-n", "15"] if os.name != "nt" and shutil.which("nice") else []
    with tempfile.TemporaryDirectory(dir=out_dir, prefix=".encode-") as work:
        target = Path(work) / "video.mp4"
        subtitle = Path(work) / "captions.srt"
        subprocess.run([*nice, "ffmpeg", "-nostdin", "-loglevel", "error", "-xerror", "-filter_threads", "1",
                        "-protocol_whitelist", "file", "-threads", "1", *args, "-an", "-c:v", "libx264",
                        "-vf", f"fps={fps},scale=out_color_matrix=bt709:out_range=tv,format=yuv420p",
                        "-color_range", "tv", "-colorspace", "bt709", "-color_primaries", "bt709", "-color_trc", "bt709",
                        "-preset", "fast", "-crf", str(crf), "-t", str(dur), "-pix_fmt", "yuv420p",
                        "-movflags", "+faststart", "-threads", "2", str(target)], check=True, timeout=300)
        probe = subprocess.run([*nice, "ffprobe", "-v", "error", "-protocol_whitelist", "file", "-select_streams", "v:0",
                                "-show_entries", "stream=codec_name,width,height,duration,nb_frames,pix_fmt,color_range,color_space", "-of", "json", str(target)],
                               capture_output=True, text=True, timeout=20, check=True)
        streams = json.loads(probe.stdout).get("streams") or [{}]
        s = streams[0]
        if (s.get("codec_name") != "h264" or s.get("pix_fmt") != "yuv420p"
                or s.get("color_range") != "tv" or s.get("color_space") != "bt709"
                or (s.get("width"), s.get("height")) != tuple(size)
                or not abs(float(s.get("duration", 0)) - dur) <= 1.1/fps
                or abs(int(s.get("nb_frames", 0)) - round(dur*fps)) > 1):
            raise ValueError("The exported video did not match the requested format.")
        subtitle.write_text(_srt(caps), encoding="utf-8")
        mp4, srt = out_dir / f"{name}.mp4", out_dir / f"{name}.srt"
        subtitle.replace(srt)
        target.replace(mp4)
        return mp4, srt


def motion_lines(copy):
    """Use the actual call to action in both the video and its subtitle track."""
    lines = [str(s).strip() for s in (copy.get("hook_lines") or []) if str(s).strip()]
    cta = str(copy.get("cta") or "").strip()
    if cta:
        lines = [line for line in lines if line != cta]
    if not lines:
        lines = [str(copy.get("headline") or copy.get("offer") or cta)]
    if cta or len(lines) == 1:
        lines.append(cta or lines[-1])
    return lines


def motion_captions(copy, dur):
    """Allocate more reading time to longer lines, and reserve a clear closing action."""
    lines = motion_lines(copy)
    end = dur - min(3.4, dur * .43)
    weights = [1 + min(10, len(line.split())) * .18 for line in lines[:-1]]
    total = sum(weights)
    times = [end * sum(weights[:i]) / total for i in range(len(weights))] + [end, dur]
    return [(times[i], times[i+1], text) for i, text in enumerate(lines)]


def render_video(copy, name, out_dir, dur=12.0, size=(1080, 1920), fps=24, seed=0, kit=None):
    """Brand-matched cuts with complete on-screen copy and a synchronized end card."""
    if not shutil.which("ffmpeg"):
        raise FileNotFoundError("ffmpeg")
    out_dir = Path(out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    caps = motion_captions(copy, dur)
    with tempfile.TemporaryDirectory(prefix="ihb_") as work:
        tmp = Path(work)
        listing = []
        for i, (a, b, line) in enumerate(caps):
            end = i == len(caps)-1
            text = copy if end else {"eyebrow": copy.get("eyebrow"), "headline": line}
            image = card(text, size, kit, seed, scene=not end)
            # Keep paths relative to the concat file. No external protocols or filenames.
            path = tmp / f"cut{i:02d}.png"
            image.save(path)
            listing.append(f"file '{path.name}'\nduration {b-a:.6f}\n")
        playlist = tmp / "list.txt"
        playlist.write_text("".join(listing) + f"file '{path.name}'\n", encoding="ascii")
        args = ["-f", "concat", "-safe", "1", "-i", str(playlist)]
        return encode(out_dir, name, args, caps, dur, fps, size, 20)


def scene_png(sc, scale, rgb, measure, lh, w0, h0):
    """Upgrade round B: a laid-out scene (rectangles, ovals, the member's own pictures and text lines) as a PNG, for a machine with no
    browser. A layout renderer like card() above: it places what it is given and generates no imagery."""
    import io
    _rgb = rgb; rgb = lambda hx: tuple(round(v * 255) for v in _rgb(hx))
    w, h = int(round(sc.get("w", w0) * scale)), int(round(sc.get("h", h0) * scale))
    im = Image.new("RGB", (w, h), rgb(sc.get("bg") or "#ffffff")); dr = ImageDraw.Draw(im); S = lambda v: v * scale
    for p in sc["p"]:
        box = [S(p["x"]), S(p["y"]), S(p["x"] + p["w"]), S(p["y"] + p["h"])]
        if p["k"] == "rect":
            if p["w"] <= 0 or p["h"] <= 0: continue
            dr.rounded_rectangle(box, radius=S(min(p.get("r") or 0, p["w"] / 2, p["h"] / 2)), fill=rgb(p["fill"]) if p.get("fill") else None, outline=rgb(p["line"]) if p.get("line") else None, width=max(1, round(S(1.25))))
        elif p["k"] == "oval": dr.ellipse(box, fill=rgb(p["fill"]))
        elif p["k"] == "image" and p.get("_pic"):
            pic = Image.open(io.BytesIO(p["_pic"][0])).resize((max(1, round(S(p["w"]))), max(1, round(S(p["h"])))))
            im.paste(pic, (round(S(p["x"])), round(S(p["y"]))))
        elif p["k"] == "text":
            for j, ln in enumerate(p["lines"]):
                size = S(p["size"]); f = ImageFont.load_default(size=size); want = S(measure(ln, p["size"], p["bold"], p["font"])); got = f.getlength(ln) or 1
                if got > want: f = ImageFont.load_default(size=max(4, size * want / got)); got = f.getlength(ln)
                x = S(p["x"]) if p["align"] == "l" else S(p["x"]) + (S(p["w"]) - got) / (2 if p["align"] == "c" else 1)
                dr.text((x, S(p["y"] + j * p["size"] * lh + p["size"] * 0.08)), ln, font=f, fill=rgb(p["colour"]), stroke_width=1 if p["bold"] and size >= 14 else 0, stroke_fill=rgb(p["colour"]))
    b = io.BytesIO(); im.save(b, "PNG", optimize=True); return b.getvalue()
