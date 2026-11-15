"""Brand assets (landing redesign 15 Nov 2026): every root icon and the 1200x630 Open Graph image are derived from ONE file,
web/public/brand-mark.png (512x512, the circular avatar mark, transparent outside the circle). To change the logo, replace that file
and run this script. If it is missing, the hand-built mark web/public/brand-mark.svg is drawn instead (needs cairosvg).
Writes operator_ai/static/brand/{favicon.ico, apple-touch-icon.png, icon-192.png, icon-512.png, og-image.png}. Pillow only. No network."""
import io, sys
from pathlib import Path
from PIL import Image, ImageDraw, ImageFont, ImageFilter

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "operator_ai" / "static" / "brand"
PUB = ROOT / "web" / "public"
FONTS = ROOT / "operator_ai" / "static" / "fonts"
NAVY, INDIGO, VIOLET, LILAC, ORANGE, WHITE = (11, 10, 31), (33, 26, 122), (91, 77, 255), (165, 155, 255), (255, 106, 46), (255, 255, 255)


def source():
    png = PUB / "brand-mark.png"
    if png.is_file(): return Image.open(png).convert("RGBA")
    import cairosvg   # fallback only
    return Image.open(io.BytesIO(cairosvg.svg2png(url=str(PUB / "brand-mark.svg"), output_width=512, output_height=512))).convert("RGBA")


def mark(n):
    im = source(); s = min(im.size)
    im = im.crop(((im.width - s) // 2, (im.height - s) // 2, (im.width + s) // 2, (im.height + s) // 2)).resize((n * 4, n * 4), Image.LANCZOS)
    m = Image.new("L", im.size, 0); ImageDraw.Draw(m).ellipse((0, 0, im.width - 1, im.height - 1), fill=255)
    out = Image.new("RGBA", im.size, (0, 0, 0, 0)); out.paste(im, (0, 0), m)
    return out.resize((n, n), Image.LANCZOS)


def on_square(n, pad=0.0):
    sq = Image.new("RGBA", (n, n), NAVY + (255,)); inner = int(n * (1 - 2 * pad)); a = mark(inner)
    sq.paste(a, ((n - inner) // 2, (n - inner) // 2), a); return sq


def font(size, weight="Bold"):
    for f in [FONTS / "intertight.woff2", FONTS / "inter.woff2", Path("/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf"), Path("C:/Windows/Fonts/segoeuib.ttf")]:
        try:
            ft = ImageFont.truetype(str(f), size)
            try: ft.set_variation_by_name(weight)
            except Exception: pass
            return ft
        except Exception: continue
    return ImageFont.load_default()


def og():
    W, H = 1200, 630; im = Image.new("RGB", (W, H), NAVY); px = im.load()
    for y in range(H):
        for x in range(W):
            t = max(0.0, 1 - ((x - W * 0.3) ** 2 / (W * 0.75) ** 2 + (y - H * 0.45) ** 2 / (H * 0.9) ** 2) ** 0.5)
            px[x, y] = tuple(int(NAVY[i] + (INDIGO[i] - NAVY[i]) * t) for i in range(3))
    im = im.convert("RGBA"); glow = Image.new("RGBA", (W, H), (0, 0, 0, 0)); ImageDraw.Draw(glow).ellipse((70, 135, 440, 505), fill=VIOLET + (150,))
    im = Image.alpha_composite(im, glow.filter(ImageFilter.GaussianBlur(40))); d = ImageDraw.Draw(im)
    a = mark(330); im.paste(a, (90, 150), a); d.ellipse((86, 146, 424, 484), outline=(255, 255, 255, 60), width=3)
    x = 490; f64 = font(64)
    d.text((x, 150), "MBang", font=f64, fill=WHITE); d.text((x + d.textlength("MBang ", font=f64), 150), "AI", font=f64, fill=LILAC)
    for i, line in enumerate(["Everything it takes to", "scale your business.", "Run by MBang AI, 24/7."]): d.text((x, 248 + i * 58), line, font=font(46, "SemiBold"), fill=WHITE)
    d.text((x, 438), "Coaching, funnels, ads, follow-up. You approve.", font=font(26, "Regular"), fill=(205, 202, 235))
    d.text((x, 484), "Start free with 500 credits  \u00b7  mbangai.com", font=font(24, "Medium"), fill=(255, 179, 122))
    d.rectangle((0, H - 10, W, H), fill=ORANGE)
    return im.convert("RGB")


def main():
    OUT.mkdir(parents=True, exist_ok=True)
    on_square(180).convert("RGB").save(OUT / "apple-touch-icon.png")   # iOS rounds the corners itself
    on_square(192).save(OUT / "icon-192.png"); on_square(512).save(OUT / "icon-512.png")
    mark(64).save(OUT / "favicon.ico", sizes=[(16, 16), (32, 32), (48, 48), (64, 64)])
    og().save(OUT / "og-image.png", optimize=True)
    print("\n".join(sorted(p.name for p in OUT.iterdir())))
    return 0


if __name__ == "__main__": sys.exit(main())
