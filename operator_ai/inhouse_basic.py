"""Always-deliver fallback for the in-house ad studio (fix prompt 13 Nov, P0 ads): when headless Chrome can't run on this host, the
ad is still laid out from the member's own copy, with Pillow for stills and ffmpeg for the 9:16 motion cut. Plainer than the Chrome
templates (one clean layout, no web fonts) and labelled as such; never passed off as Higgsfield or as an AI image."""
import os
import hashlib
import re
import shutil
import subprocess
import tempfile
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont, ImageFilter, ImageOps

BG, INK, ACC, MUTED = (14, 13, 10), (246, 243, 234), (255, 106, 43), (190, 184, 170)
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


def _tint(c, k):
    return tuple(max(0, min(255, v + k)) for v in c)

def card(copy, size, kit=None, seed=0):
    """One finished still: eyebrow, headline, sub, up to three bullets, CTA pill. Returns a PIL image. Tall formats centre the block.
    seed (fix 13 Nov v2): each job gets its own variant (ground tint, accent bar side), so two renders are never the same bytes."""
    w, h = size; bg, ink, acc = _palette(kit); top = int(h * 0.08)
    seed = int(seed or 0); bg = _tint(bg, (seed % 5) * 4)
    if h > w * 1.4:
        used = _layout(ImageDraw.Draw(Image.new("RGB", (w, h), bg)), copy, w, h, bg, ink, acc, top, cta_on=False) - top
        top = max(top, int((h * 0.84 - used) / 2))
    im = Image.new("RGB", (w, h), bg); d = ImageDraw.Draw(im)
    bar = int(h * 0.012)
    if seed % 2: d.rectangle([0, h - bar, w, h], fill=acc)
    else: d.rectangle([0, 0, w, bar], fill=acc)
    _layout(d, copy, w, h, bg, ink, acc, top)
    return im


def _tick(d, x, y, r, col):
    d.line([(x + r * 0.55, y + r * 1.05), (x + r * 0.9, y + r * 1.4), (x + r * 1.5, y + r * 0.62)], fill=col, width=max(3, r // 4), joint="curve")


def _layout(d, copy, w, h, bg, ink, acc, y, cta_on=True):
    m = int(w * 0.075); cw = w - 2 * m
    ey = str(copy.get("eyebrow") or "").upper()
    if ey:
        f = font(max(22, w // 36)); d.text((m, y), ey, font=f, fill=acc); y += int(w / 36 * 2.2)
    f, ls, lh = _fit(d, copy.get("headline") or "", cw, int(h * 0.34), max(60, w // 9))
    for ln in ls: d.text((m, y), ln, font=f, fill=ink); y += lh
    y += int(h * 0.02)
    sub = copy.get("sub") or ""
    if sub:
        f, ls, lh = _fit(d, sub, cw, int(h * 0.14), max(30, w // 26), bold=False, floor=24)
        for ln in ls: d.text((m, y), ln, font=f, fill=MUTED); y += lh
    y += int(h * 0.03)
    fb = font(max(28, w // 30), False); r = max(20, w // 40)
    for b in (copy.get("bullets") or [])[:3]:
        if y > h * 0.78: break
        d.rounded_rectangle([m, y, m + 2 * r, y + 2 * r], radius=r // 2, fill=acc)
        _tick(d, m, y, r, bg)
        for i, ln in enumerate(_wrap(d, b, fb, cw - 3 * r)[:2]): d.text((m + 3 * r, y + i * int(w / 30 * 1.2)), ln, font=fb, fill=ink)
        y += int(max(2 * r, w / 30 * 1.2) * 1.6)
    cta = str(copy.get("cta") or "").strip()
    if cta and cta_on:
        f = font(max(30, w // 26)); tw = d.textlength(cta, font=f); ph = int(w / 26 * 2.1)
        y0 = min(h - int(h * 0.08) - ph, y + int(h * 0.04)) if h > w * 1.4 else h - int(h * 0.08) - ph
        d.rounded_rectangle([m, y0, m + tw + ph, y0 + ph], radius=ph // 2, fill=ink)
        d.text((m + ph // 2, y0 + ph // 2), cta, font=f, fill=bg, anchor="lm")
        y = y0 + ph
    return y


def render_images(copy, jobs, out_dir, kit=None, sizes=None, seed=0):
    """Same contract as inhouse_ad.render_images: jobs [(layout, aspect, filename)] -> written paths. Layout is ignored (one layout)."""
    out_dir = Path(out_dir); out_dir.mkdir(parents=True, exist_ok=True); paths = []
    for _layout, aspect, name in jobs:
        p = out_dir / name; card(copy, sizes[aspect], kit, seed=seed).save(p, "PNG", optimize=True); paths.append(p)
    return paths


def render_video(copy, name, out_dir, dur=12.0, size=(1080, 1920), fps=24, seed=0, kit=None):
    """9:16 MP4 from still frames: one frame per hook line, then the end card; ffmpeg crossfades are skipped (cuts only)."""
    if not shutil.which("ffmpeg"): raise FileNotFoundError("ffmpeg")
    out_dir = Path(out_dir); out_dir.mkdir(parents=True, exist_ok=True)
    w, h = size; lines = [str(x) for x in (copy.get("hook_lines") or []) if str(x).strip()][:6] or [copy.get("headline") or ""]
    bg, fg, accent = _palette(kit)
    end = 3.4; seg = max(0.8, (dur - end) / max(1, len(lines) - 1)) if len(lines) > 1 else dur - end
    tmp = Path(tempfile.mkdtemp(prefix="ihb_")); caps, t = [], 0.0
    try:
        listing = []
        for i, ln in enumerate(lines[:-1] if len(lines) > 1 else lines):
            im = Image.new("RGB", (w, h), _tint(bg, (int(seed or 0) % 5) * 4)); d = ImageDraw.Draw(im)
            f, ls, lh = _fit(d, ln.upper(), w - 160, int(h * 0.6), max(60, min(150, w // 7)))
            y = (h - lh * len(ls)) // 2
            for l2 in ls: d.text((80, y), l2, font=f, fill=accent if i % 2 else fg); y += lh
            p = tmp / f"s{i:02d}.png"; im.save(p); listing.append((p, seg)); caps.append((t, t + seg, ln)); t += seg
        p = tmp / "end.png"; card(copy, (w, h), kit=kit, seed=seed).save(p); listing.append((p, max(1.0, dur - t))); caps.append((t, dur, lines[-1]))
        lst = tmp / "list.txt"
        lst.write_text("".join(f"file '{q.as_posix()}'\nduration {s:.3f}\n" for q, s in listing) + f"file '{listing[-1][0].as_posix()}'\n")
        mp4 = out_dir / f"{name}.mp4"
        subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-f", "concat", "-safe", "0", "-i", str(lst), "-vf", f"fps={fps},format=yuv420p",
                        "-c:v", "libx264", "-preset", "medium", "-crf", "20", "-t", f"{dur:.2f}", "-movflags", "+faststart", "-threads", "2", str(mp4)],
                       check=True, timeout=300)
        from .inhouse_ad import _srt
        srt = out_dir / f"{name}.srt"; srt.write_text(_srt(caps))
        return mp4, srt
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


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


def _font(name, size, bold=True):
    # Local licensed fonts only. Never interpret an uploaded font name as a path.
    family = "DejaVuSerif" if re.search("serif|playfair|garamond|lora", str(name), re.I) and "sans" not in str(name).lower() else "DejaVuSans"
    try:
        return ImageFont.truetype(family + ("-Bold" if bold else "") + ".ttf", size)
    except OSError:
        from . import creative_cut
        return ImageFont.truetype(creative_cut._font(), size)


def _fit_panel(draw, words, name, width, height, max_size, minimum, bold=True):
    for size in range(max_size, minimum-1, -2):
        font = _font(name, size, bold)
        lines = []
        for word in words.split():
            if lines and draw.textlength(lines[-1]+" "+word,font=font) <= width:
                lines[-1] += " "+word
            else:
                lines.append(word)
        if len(lines)>1 and " " not in lines[-1] and lines[-2].count(" ") >= 2:
            left, move = lines[-2].rsplit(" ",1)
            if draw.textlength(move+" "+lines[-1],font=font) <= width:
                lines[-2], lines[-1] = left, move+" "+lines[-1]
        text = "\n".join(lines)
        box = draw.multiline_textbbox((0,0),text,font=font,spacing=size//6)
        if box[2]-box[0] <= width and box[3]-box[1] <= height:
            return text,font,box
    raise ValueError("This text needs a shorter line to fit the placement.")


def _photo(image, size):
    # Keep all edges of the true product. Extend only the background to the panel edges.
    clean = ImageOps.contain(image,size,method=Image.Resampling.LANCZOS)
    bg = ImageOps.fit(image,size).filter(ImageFilter.GaussianBlur(36))
    bg.paste(clean,((size[0]-clean.width)//2,(size[1]-clean.height)//2))
    return bg


def compose_photo(src, dest, copy, kit, sizes, seed=""):
    """Lay the member's exact words beside an existing photograph. Never generate a replacement image."""
    from . import ad_design, creative_gate
    aspect = copy["aspect"]
    w,h = sizes[aspect]
    digest = hashlib.sha256((seed+copy["angle"]+copy["headline"]).encode()).digest()
    dark,paper,button = (("#182943","#f5efe5","#d8ef75"),("#401723","#ffefe8","#ef9d7f"),
                         ("#0b342e","#fbf8ed","#f7c452"),("#2e2437","#fff8e8","#debbf3"))[digest[0]%4]
    colours = kit.get("colours") or {}
    def colour(key, fallback):
        c = str(colours.get(key) or "")
        return c if re.fullmatch("#[0-9a-fA-F]{6}",c) else fallback
    ink = colour("ink",colour("primary",dark))
    bg = colour("paper",colour("background",paper))
    accent = colour("accent",button)
    if ad_design.contrast(ink,bg)<4.5:
        ink = ad_design.on(bg,"#000000")
    split = w>h or (aspect=="1:1" and digest[2]%3==0)
    story = aspect=="9:16"
    reverse = bool(digest[3]%2) and not story
    left,top,right,bottom = (60,225,920,1530) if story else (54,54,w-54,h-54)
    report = {"safe":(left,top,right,bottom),"ink":ink,"paper":bg,"accent":accent,"items":[]}
    im = Image.new("RGB",(w,h),bg)
    with Image.open(src) as opened:
        photo = ImageOps.exif_transpose(opened).convert("RGB")
    product = next((a["path"] for a in kit.get("images",[]) if a.get("own") and a.get("role")=="product"),None)
    def scene(size):
        if not product:
            return _photo(photo,size)
        # Preserve the actual packaging in a dedicated panel, alongside the generated scene.
        width,height=size
        split_at=int(width*.62)
        result=Image.new("RGB",size,bg)
        result.paste(_photo(photo,(split_at,height)))
        with Image.open(product) as raw:
            exact=ImageOps.exif_transpose(raw).convert("RGBA")
            exact.thumbnail((width-split_at-32,height-36),Image.Resampling.LANCZOS)
            result.paste(exact,((width+split_at-exact.width)//2,(height-exact.height)//2),exact)
        return result
    if not (copy["headline"] or copy["cta"]):
        im = scene((w,h))
    else:
        if split:
            panel = int(w*.52)
            rect = (0,0,w-panel,h) if reverse else (panel,0,w,h)
            if reverse:
                left = w-panel+54
            else:
                right = panel-54
        else:
            panel = round(h*(.55 if story else .56))
            rect = (0,panel,w,h) if reverse else (0,0,w,h-panel)
            if reverse:
                bottom = panel-42
            else:
                top = max(top,h-panel+40)
        x,y,r,b=rect
        im.paste(scene((r-x,b-y)),(x,y))
        draw = ImageDraw.Draw(im)
        logo = kit.get("logo")
        if logo and Path(logo).is_file():
            with Image.open(logo) as raw:
                mark=raw.convert("RGBA")
                mark.thumbnail((220,62),Image.Resampling.LANCZOS)
                im.paste(mark,(left,top),mark)
                top += mark.height+22
        else:
            draw.rectangle((left,top,left+86,top+8),fill=accent)
            top += 28
        fonts = kit.get("fonts") or {}
        face = fonts.get("display") or fonts.get("heading") or ("serif" if digest[4]%2 else "sans")
        width = right-left
        for field in ("cta","sub","headline"):
            if not copy.get(field):
                continue
            action = field=="cta"
            sub = field=="sub"
            pad = 30 if action else 0
            text,font,box = _fit_panel(draw,copy[field],face if field=="headline" else "sans",width-2*pad,
                (96 if action else 114 if sub else bottom-top), (40 if action else 36 if sub else 96),
                (30 if action else 28 if sub else 44),not sub)
            height = box[3]-box[1]
            y = bottom-height-(20 if action else 0) if action or sub else top+(bottom-top-height)//2
            color = ad_design.on(accent,"#000000") if action else ink
            if action:
                draw.rounded_rectangle((left,y-20,left+box[2]-box[0]+2*pad,bottom),radius=15,fill=accent)
            origin = (left+pad-box[0],y-box[1])
            draw.multiline_text(origin,text,font=font,fill=color,spacing=font.size//6)
            report["items"].append(dict(field=field,text=text,bounds=draw.multiline_textbbox(origin,text,font=font,spacing=font.size//6),
                                        contrast=ad_design.contrast(color,accent if action else bg)))
            bottom = y-20-20*action
    im.save(dest,format="PNG")
    creative_gate.check_static(dest,copy,report)
    return report
