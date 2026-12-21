"""Static print faces from the same licensed, bundled Latin fonts as the browser.

The image build freezes the variable axes once. Local installations can derive
the same face on first use. Neither path opens customer files or remote URLs.
"""
from __future__ import annotations

from dataclasses import dataclass
from functools import lru_cache
import io
from pathlib import Path
import re
import zlib

SOURCE = Path(__file__).parent / "static" / "fonts"
PRINT = Path(__file__).parent / "_print_fonts"


def _convert(key, weight):
    from fontTools.ttLib import TTFont
    from fontTools.varLib.instancer import instantiateVariableFont

    with TTFont(SOURCE / (key + ".woff2"), recalcTimestamp=False) as font:
        if "glyf" not in font or font["OS/2"].fsType:
            raise ValueError("Unsupported print face")
        if "fvar" in font:
            axes = {a.axisTag: weight if a.axisTag == "wght" else a.defaultValue for a in font["fvar"].axes}
            instantiateVariableFont(font, axes, inplace=True, updateFontNames=True)
        font.flavor = None
        buf = io.BytesIO()
        font.save(buf)
        return buf.getvalue()


@dataclass(frozen=True)
class Face:
    family: str
    name: bytes
    widths: tuple[int, ...]
    bbox: tuple[int, ...]
    ascent: int
    descent: int
    cap: int
    stem: int
    size: int
    data: bytes

    def width(self, line, size):
        """Zero means the line needs a fallback, including unsupported glyphs."""
        try:
            codes = line.encode("cp1252")
        except UnicodeEncodeError:
            return 0
        if not all(self.widths[c] for c in codes):
            return 0
        return sum(self.widths[c] for c in codes) * size / 1000

    def add_pdf(self, objects):
        """Append the font stream, descriptor and WinAnsi widths. Return the font reference."""
        pos = len(objects)
        objects.append(b"<< /Length %d /Length1 %d /Filter /FlateDecode>>\nstream\n" %
                       (len(self.data), self.size) + self.data + b"\nendstream")
        objects.append(
            b"<< /Type /FontDescriptor /FontName /%s /Flags 32 /FontBBox [%d %d %d %d] "
            b"/Ascent %d /Descent %d /CapHeight %d /StemV %d /ItalicAngle 0 /FontFile2 %d 0 R >>"
            % (self.name, *self.bbox, self.ascent, self.descent, self.cap, self.stem, pos))
        objects.append(
            b"<< /Type /Font /Subtype /TrueType /BaseFont /%s /FirstChar 32 /LastChar 255 "
            b"/Widths [%s] /Encoding /WinAnsiEncoding /FontDescriptor %d 0 R >>"
            % (self.name, b" ".join(str(w).encode() for w in self.widths[32:]), pos + 1))
        return pos + 2


def _read(raw, family):
    from fontTools.ttLib import TTFont

    with TTFont(io.BytesIO(raw)) as font:
        head, metrics = font["head"], font["OS/2"]
        if metrics.fsType or "fvar" in font or "glyf" not in font:
            raise ValueError("Print face is not embeddable")
        name = font["name"].getDebugName(6) or ""
        if not re.fullmatch(r"[A-Za-z0-9.\-]{1,100}", name):
            raise ValueError("Invalid PostScript name")
        def units(v):
            return round(1000 * v / head.unitsPerEm)
        glyphs = font.getBestCmap()
        advance = font["hmtx"].metrics
        widths = [0] * 256
        for i in range(32, 256):
            ch = bytes([i]).decode("cp1252", "ignore")
            glyph = glyphs.get(ord(ch)) if ch else None
            if glyph:
                widths[i] = units(advance[glyph][0])
        box = tuple(units(v) for v in (head.xMin, head.yMin, head.xMax, head.yMax))
        return Face(family, name.encode(), tuple(widths), box, units(font["hhea"].ascent),
                    units(font["hhea"].descent), units(getattr(metrics, "sCapHeight", head.unitsPerEm * .7)),
                    120 if metrics.usWeightClass >= 600 else 80, len(raw), zlib.compress(raw))


@lru_cache(maxsize=64)
def face(key, bold):
    from .design_system import FONTS

    if key not in FONTS:
        return None
    weight = 700 if bold else 400
    try:
        path = PRINT / f"{key}-{weight}.ttf"
        return _read(path.read_bytes() if path.is_file() else _convert(key, weight), FONTS[key])
    except Exception as exc:
        from . import swallowed
        swallowed.note("brand_fonts.face", exc)
        return None


def prepare(directory):
    from .design_system import FONTS

    directory.mkdir(parents=True, exist_ok=True)
    for key, family in FONTS.items():
        for weight in (400, 700):
            raw = _convert(key, weight)
            if not _read(raw, family).width("ABC abc 0123", 16):
                raise ValueError(f"Incomplete print font {key}")
            (directory / f"{key}-{weight}.ttf").write_bytes(raw)


if __name__ == "__main__":
    prepare(PRINT)
