"""Exact typography for paid stills. The image and text occupy disjoint regions."""
from __future__ import annotations

import hashlib
from pathlib import Path
import re

from PIL import Image, ImageDraw, ImageFilter, ImageFont, ImageOps

from . import ad_design, brand_kit, creative_cut, creative_gate

SIZES = {"1:1": (1080,1080), "4:5": (1080,1350), "9:16": (1080,1920), "16:9": (1920,1080)}


def plan(job):
    from .ad_direction import copy_line
    from .provider_scrub import creative_text as scrub
    cp, direction = job.get("copy") or {}, job.get("direction") or {}
    show = direction.get("text") is not False
    def field(name, limit, override=None):
        value = direction.get(override) or cp.get(name)
        if not show or not value:
            return ""
        line = copy_line(value, limit, exact=True)
        if not line or scrub(line) != line or re.search(r"\bDEMO\b|\[.*?\]", line, re.I):
            raise ValueError("Shorten the copy and remove placeholders before rendering.")
        return line
    aspect = job.get("want_aspect") or job["aspect"]
    head, cta = field("headline", 90, "hook"), field("cta", 48, "cta")
    result = {"aspect":aspect, "headline":head, "cta":cta, "sub":field("sub", 115) if head else "",
              "angle":direction.get("angle") or cp.get("angle") or "mechanism", "show":show}
    if not creative_gate.safe_ad_lines(result):
        raise ValueError("Review the claims in the headline and next step before rendering.")
    return result


def _font(name, size, bold=True):
    # Local licensed fonts only. Never interpret an uploaded font name as a path.
    family = "DejaVuSerif" if re.search("serif|playfair|garamond|lora", str(name), re.I) and "sans" not in str(name).lower() else "DejaVuSans"
    try:
        return ImageFont.truetype(family + ("-Bold" if bold else "") + ".ttf", size)
    except OSError:
        return ImageFont.truetype(creative_cut._font(), size)


def _fit(draw, words, name, width, height, max_size, minimum, bold=True):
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


def compose(src, dest, copy, kit, seed=""):
    aspect = copy["aspect"]
    w,h = SIZES[aspect]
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
            text,font,box = _fit(draw,copy[field],face if field=="headline" else "sans",width-2*pad,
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


def deliver(job, src, dest):
    kit = brand_kit.for_design(job["user"],brand_kit.subject_key(job.get("for_client")))
    return compose(src,dest,job["static_plan"],kit,job.get("brief",""))
