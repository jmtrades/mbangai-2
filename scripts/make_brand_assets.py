"""Launch D2/D4: generate the MBang AI root icons and the 1200x630 Open Graph image from the app icon's shapes (web/public/icon.svg:
an orange rounded square with a light ring). Writes operator_ai/static/brand/{favicon.ico, apple-touch-icon.png, icon-192.png,
icon-512.png, og-image.png}. Pure Pillow; run it again only if the brand changes. No network."""
import sys
from pathlib import Path
from PIL import Image, ImageDraw, ImageFont

OUT = Path(__file__).resolve().parents[1] / "operator_ai" / "static" / "brand"
FONTS = Path(__file__).resolve().parents[1] / "operator_ai" / "static" / "fonts"
ORANGE, LIGHT, INK = (0xE4, 0x52, 0x1B), (0xFB, 0xFA, 0xF7), (0x0F, 0x0E, 0x0B)


def icon(n, rounded=True):
    s = 4 * n   # draw large, then downsample for smooth edges
    im = Image.new("RGBA", (s, s), (0, 0, 0, 0)); d = ImageDraw.Draw(im)
    if rounded: d.rounded_rectangle((0, 0, s - 1, s - 1), radius=int(s * 112 / 512), fill=ORANGE)
    else: d.rectangle((0, 0, s, s), fill=ORANGE)
    r, w = s * 96 / 512, s * 40 / 512; c = s / 2
    d.ellipse((c - r - w / 2, c - r - w / 2, c + r + w / 2, c + r + w / 2), outline=LIGHT, width=int(w))
    return im.resize((n, n), Image.LANCZOS)


def font(size, bold=True):
    for f in ([FONTS / "intertight.woff2", FONTS / "inter.woff2"] + [Path("C:/Windows/Fonts/segoeuib.ttf" if bold else "C:/Windows/Fonts/segoeui.ttf"),
              Path("/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf" if bold else "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf")]):
        try: return ImageFont.truetype(str(f), size)
        except Exception: continue
    return ImageFont.load_default()


def og():
    im = Image.new("RGB", (1200, 630), LIGHT); d = ImageDraw.Draw(im)
    im.paste(icon(220), (90, 205), icon(220))
    d.text((360, 215), "MBang AI", font=font(96), fill=INK)
    d.text((364, 335), "The AI assistant for coaching businesses.", font=font(38, bold=False), fill=(0x44, 0x42, 0x3C))
    d.text((364, 390), "It drafts, you approve.", font=font(38, bold=False), fill=(0x44, 0x42, 0x3C))
    d.rectangle((0, 610, 1200, 630), fill=ORANGE)
    return im


def main():
    OUT.mkdir(parents=True, exist_ok=True)
    icon(180, rounded=False).save(OUT / "apple-touch-icon.png")   # iOS rounds the corners itself
    icon(192).save(OUT / "icon-192.png"); icon(512).save(OUT / "icon-512.png")
    icon(64).save(OUT / "favicon.ico", sizes=[(16, 16), (32, 32), (48, 48), (64, 64)])
    og().save(OUT / "og-image.png", optimize=True)
    print("\n".join(sorted(p.name for p in OUT.iterdir())))
    return 0


if __name__ == "__main__": sys.exit(main())
