"""Minimal dependency-free PDF writer for finished reports (pulse, ad analysis, client report, usage). Standard Helvetica fonts,
WinAnsi text, A4, automatic page breaks, headings, paragraphs, bullets, metric tiles and simple tables. Output is plain PDF 1.4."""
import re, time, zlib

W, H, M = 595.0, 842.0, 48.0
ACCENT = (0.80, 0.62, 0.25)      # warm gold signal accent (premium look, not anyone else's brand)
INK, MUTED, LINE = (0.07, 0.07, 0.09), (0.42, 0.42, 0.46), (0.86, 0.86, 0.88)

# Helvetica advance widths (per 1000 em) for printable ASCII; anything else uses 556.
_HW = [278,278,355,556,556,889,667,191,333,333,389,584,278,333,278,278,556,556,556,556,556,556,556,556,556,556,278,278,584,584,584,556,
       1015,667,667,722,722,667,611,778,722,278,500,667,556,833,722,778,667,778,722,667,611,722,667,944,667,667,611,278,278,278,469,556,
       333,556,556,500,556,556,278,556,556,222,222,500,222,833,556,556,556,556,333,500,278,556,500,722,500,500,500,334,260,334,584]
def _w(s, size, bold=False):
    t = sum(_HW[ord(c) - 32] if 32 <= ord(c) < 127 else 556 for c in s)
    return t * size / 1000.0 * (1.05 if bold else 1.0)

def _esc(s):
    s = str(s).replace("\r", "")
    for a, b_ in (("\u2192", "->"), ("\u2190", "<-"), ("\u2191", "up"), ("\u2193", "down"), ("\u2265", ">="), ("\u2264", "<="), ("\u00d7", "x")): s = s.replace(a, b_)
    b = s.encode("cp1252", "replace")
    return b.replace(b"\\", b"\\\\").replace(b"(", b"\\(").replace(b")", b"\\)")

def _wrap(text, size, width, bold=False):
    out = []
    for para in str(text or "").split("\n"):
        line = ""
        for word in para.split(" "):
            cand = (line + " " + word) if line else word
            if _w(cand, size, bold) <= width: line = cand; continue
            if line: out.append(line)
            while _w(word, size, bold) > width and len(word) > 1:      # very long token: hard-split
                k = max(1, int(len(word) * width / max(1.0, _w(word, size, bold))))
                out.append(word[:k]); word = word[k:]
            line = word
        out.append(line)
    return out

class Doc:
    def __init__(self, title, subtitle="", label=""):
        self.title, self.subtitle, self.label = str(title), str(subtitle), str(label)
        try:   # buyer workspaces never see the course owner's brand, not even in a PDF footer
            from . import tenancy
            # addendum s.1: the product name "MBang AI" is fine; any other mention of the person becomes the product name
            if tenancy.is_client() and "mbang" in re.sub(r"(?i)\bM[\s-]?Bang\s+AI\b", "", self.label).lower().replace(" ", ""):
                from . import config
                self.label = config.brand()
        except Exception: pass
        self.pages, self.ops, self.y = [], None, 0.0
        self._new_page(first=True)

    # ---- low level
    def _new_page(self, first=False):
        if self.ops is not None: self.pages.append(self.ops)
        self.ops = []
        if first:
            self._rect(0, H - 118, W, 118, INK)
            self._rect(M, H - 120, 64, 3, ACCENT)
            self._text(M, H - 62, self.title[:80], 22, True, (1, 1, 1))
            if self.subtitle: self._text(M, H - 88, self.subtitle[:110], 10.5, False, (0.78, 0.78, 0.8))
            self.y = H - 150
        else:
            self._text(M, H - 34, self.title[:90], 8.5, True, MUTED); self._rect(M, H - 42, W - 2 * M, 0.6, LINE)
            self.y = H - 66

    def _rect(self, x, y, w, h, rgb): self.ops.append(b"%.3f %.3f %.3f rg %.2f %.2f %.2f %.2f re f" % (*rgb, x, y, w, h))
    def _text(self, x, y, s, size, bold=False, rgb=INK):
        self.ops.append(b"BT %.3f %.3f %.3f rg /%s %.1f Tf %.2f %.2f Td (" % (*rgb, b"F2" if bold else b"F1", size, x, y) + _esc(s) + b") Tj ET")
    def need(self, h):
        if self.y - h < M + 24: self._new_page()

    # ---- blocks
    def h(self, text, size=14):
        self.need(size + 22); self.y -= 10
        self._text(M, self.y - size, text, size, True); self.y -= size + 8
    def p(self, text, size=10.5, rgb=INK, bold=False, indent=0.0):
        for ln in _wrap(text, size, W - 2 * M - indent, bold):
            self.need(size + 5); self._text(M + indent, self.y - size, ln, size, bold, rgb); self.y -= size + 4.5
        self.y -= 4
    def note(self, text): self.p(text, 8.5, MUTED)
    def bullets(self, items, size=10.5):
        for it in items:
            lines = _wrap(it, size, W - 2 * M - 14)
            self.need(size + 5); self._rect(M + 2, self.y - size + 3, 3.2, 3.2, ACCENT)
            for i, ln in enumerate(lines):
                self.need(size + 5); self._text(M + 14, self.y - size, ln, size); self.y -= size + 4.5
        self.y -= 4
    def tiles(self, items):
        """items: [(label, value, hint)], up to 4 per row."""
        for i in range(0, len(items), 4):
            row = items[i:i + 4]; tw = (W - 2 * M - 10 * (len(row) - 1)) / max(1, len(row))
            self.need(64)
            for j, (lab, val, hint) in enumerate(row):
                x = M + j * (tw + 10)
                self._rect(x, self.y - 58, tw, 58, (0.965, 0.962, 0.955)); self._rect(x, self.y - 58, 2.2, 58, ACCENT)
                self._text(x + 10, self.y - 16, str(lab)[:28].upper(), 7.2, True, MUTED)
                self._text(x + 10, self.y - 36, str(val)[:18], 15, True)
                if hint: self._text(x + 10, self.y - 50, str(hint)[:34], 7.5, False, MUTED)
            self.y -= 68
    def table(self, head, rows, widths=None, size=8.5):
        n = len(head); avail = W - 2 * M
        widths = widths or [1.0] * n; tot = float(sum(widths)); cw = [avail * w / tot for w in widths]
        def clip(s, w):
            s = str("" if s is None else s)
            while s and _w(s, size) > w - 8: s = s[:-2] + "\u2026" if len(s) > 2 else ""
            return s
        def head_row():
            self.need(22); self._rect(M, self.y - 18, avail, 18, INK); x = M
            for k, c in enumerate(head): self._text(x + 4, self.y - 12.5, clip(c, cw[k]), size, True, (1, 1, 1)); x += cw[k]
            self.y -= 18
        head_row()
        for i, r in enumerate(rows):
            if self.y - 16 < M + 24: self._new_page(); head_row()
            if i % 2: self._rect(M, self.y - 16, avail, 16, (0.97, 0.97, 0.975))
            x = M
            for k in range(n): self._text(x + 4, self.y - 11.5, clip(r[k] if k < len(r) else "", cw[k]), size); x += cw[k]
            self.y -= 16
        self.y -= 8

    # ---- output
    def bytes(self):
        pages = self.pages + [self.ops]; n = len(pages)
        stamp = time.strftime("%d %b %Y %H:%M", time.localtime())
        objs = [None, b"<< /Type /Catalog /Pages 2 0 R >>", None,
                b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica /Encoding /WinAnsiEncoding >>",
                b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica-Bold /Encoding /WinAnsiEncoding >>"]
        kids = []
        for i, ops in enumerate(pages):
            foot = [b"BT 0.42 0.42 0.46 rg /F1 7.5 Tf %.2f %.2f Td (" % (M, 26.0) + _esc(f"{self.label + '  |  ' if self.label else ''}Generated {stamp}") + b") Tj ET",
                    b"BT 0.42 0.42 0.46 rg /F1 7.5 Tf %.2f %.2f Td (" % (W - M - 40, 26.0) + _esc(f"{i + 1} / {n}") + b") Tj ET"]
            raw = zlib.compress(b"\n".join(ops + foot))
            objs.append(b"<< /Length %d /Filter /FlateDecode >>\nstream\n" % len(raw) + raw + b"\nendstream")
            content = len(objs) - 1
            objs.append(b"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 %d %d] /Resources << /Font << /F1 3 0 R /F2 4 0 R >> >> /Contents %d 0 R >>" % (W, H, content))
            kids.append(len(objs) - 1)
        objs[2] = b"<< /Type /Pages /Kids [" + b" ".join(b"%d 0 R" % k for k in kids) + b"] /Count %d >>" % n
        out = bytearray(b"%PDF-1.4\n%\xe2\xe3\xcf\xd3\n"); offs = [0]
        for i in range(1, len(objs)):
            offs.append(len(out)); out += b"%d 0 obj\n" % i + objs[i] + b"\nendobj\n"
        xref = len(out)
        out += b"xref\n0 %d\n0000000000 65535 f \n" % len(objs) + b"".join(b"%010d 00000 n \n" % o for o in offs[1:])
        out += b"trailer\n<< /Size %d /Root 1 0 R /Info << /Producer (MBang AI) >> >>\nstartxref\n%d\n%%%%EOF\n" % (len(objs), xref)
        return bytes(out)
