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
# Helvetica-Bold advance widths (the bold face is NOT a fixed 5% wider: i, l, t, f, r and the quotes grow far more).
_HB = [278,333,474,556,556,889,722,238,333,333,389,584,278,333,278,278,556,556,556,556,556,556,556,556,556,556,333,333,584,584,584,611,
       975,722,722,722,722,667,611,778,722,278,556,722,611,833,722,778,667,778,722,667,611,722,667,944,667,667,611,333,278,333,584,556,
       333,556,611,556,611,556,333,611,611,278,278,556,278,889,611,611,611,611,389,556,333,611,556,778,556,556,500,389,280,389,584]
# the WinAnsi characters copy uses most, (regular, bold); any other non-ASCII character is counted at its widest common width
_HX = {"\u2026": (1000, 1000), "\u2014": (1000, 1000), "\u2013": (556, 556), "\u2018": (222, 278), "\u2019": (222, 278),
       "\u201c": (333, 500), "\u201d": (333, 500), "\u2022": (350, 350), "\u00b7": (278, 278), "\u00a3": (556, 556), "\u20ac": (556, 556),
       "\u00a0": (278, 278), "\u00d7": (584, 584), "\u00b0": (400, 400), "\u2122": (1000, 1000), "\u00a9": (737, 737), "\u00ae": (737, 737)}
def _w(s, size, bold=False):
    tab = _HB if bold else _HW; t = 0
    for c in s:
        o = ord(c)
        t += tab[o - 32] if 32 <= o < 127 else _HX.get(c, (667, 722))[1 if bold else 0]
    return t * size / 1000.0

_SWAP = {"\u2192": "->", "\u2190": "<-", "\u2191": "up", "\u2193": "down", "\u2265": ">=", "\u2264": "<=", "\u00d7": "x", "\u2212": "-", "\u2011": "-", "\u2010": "-",
         "\u2610": "[ ]", "\u2611": "[x]", "\u2612": "[x]", "\u2713": "[x]", "\u2714": "[x]", "\u2705": "[x]", "\u25cf": "\u2022", "\u25aa": "\u2022", "\u2043": "\u2022", "\u202f": " ", "\u2009": " ", "\u2248": "~", "\u2260": "not equal to"}
def plain(s):
    """Text these fonts can draw. An emoji or symbol they can't is left out (it used to print as "?"), an accented letter keeps its base."""
    s = str("" if s is None else s).replace("\r", "")
    if s.isascii(): return s
    out = []
    for ch in s:
        ch = _SWAP.get(ch, ch)
        try: ch.encode("cp1252"); out.append(ch); continue
        except UnicodeEncodeError: pass
        import unicodedata
        out.append(unicodedata.normalize("NFKD", ch).encode("cp1252", "ignore").decode("cp1252"))
    t = "".join(out)
    return re.sub(r"(?m)^[ \t]+(?=\S)", lambda m: m.group(0) if m.group(0) in s else "", re.sub(r"(?<=\S)[ \t]{2,}(?=\S)", " ", t)) if t != s else s

def _esc(s):
    b = plain(s).encode("cp1252", "ignore")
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
                while k > 1 and _w(word[:k], size, bold) > width: k -= 1   # the estimate is an average: wide letters can still overflow
                out.append(word[:k]); word = word[k:]
            line = word
        out.append(line)
    return out

def _fit(s, size, width, bold=False):
    """One line that must stay inside `width`: shortened with an ellipsis when it would run past it."""
    s = " ".join(str("" if s is None else s).split())
    if _w(s, size, bold) <= width: return s
    while s and _w(s + "…", size, bold) > width: s = s[:-1]
    return s.rstrip() + "…"

def _pdf_uri(url):
    u = str(url or "").strip().replace("\\", "\\\\").replace("(", "\\(").replace(")", "\\)")
    return u.encode("latin-1", "replace")


def slides_pdf(slides, title, label="", cta_url="", cta_label="Book a call"):
    """A slide deck as a PDF: one 16:9 page per slide, in the same order and with the same words as the .pptx and the browser preview
    (14 Dec: a 10-slide deck had a 2-page outline for a PDF). slides: [{headline|title, body|bullets, beat?}]."""
    PW, PH, PM = 960.0, 540.0, 64.0
    pages = []
    page_links = []
    n = len(slides)
    dest = ""
    try:
        from . import cta_dest
        dest = cta_dest.pdf_uri(explicit=cta_url)
    except Exception:
        dest = str(cta_url or "").strip()
    from .slide_copy import slide
    for i, s in enumerate(slides):
        s = slide(s)
        ops = []
        links = []
        dark = i == 0
        ink = (0.98, 0.97, 0.95) if dark else INK
        ops.append(b"%.3f %.3f %.3f rg 0 0 %.2f %.2f re f" % (*((0.07, 0.08, 0.09) if dark else (0.98, 0.97, 0.95)), PW, PH))
        def text(x, y, t, size, bold=False, rgb=ink, ops=ops):
            ops.append(b"BT %.3f %.3f %.3f rg /%s %.1f Tf %.2f %.2f Td (" % (*rgb, b"F2" if bold else b"F1", size, x, y) + _esc(t) + b") Tj ET")
        y = PH - PM
        beat = str(s.get("beat") or "").strip()
        if beat: text(PM, y, beat.upper()[:60], 11, True, ACCENT); y -= 30
        head = str(s.get("headline") or s.get("title") or "").strip()
        hs = 34 if len(head) <= 70 else 27
        for ln in _wrap(head, hs, PW - 2 * PM, True)[:4]:
            y -= hs; text(PM, y, ln, hs, True); y -= 8
        y -= 18
        for b in [str(b) for b in (s.get("body") or s.get("bullets") or []) if str(b).strip()][:6]:
            lines = _wrap(b, 19, PW - 2 * PM - 26)[:3]
            for j, ln in enumerate(lines):
                y -= 19
                if y < 44: break
                if j == 0: text(PM, y, "\u2022", 19)
                text(PM + 26, y, ln, 19); y -= 7
            y -= 8
        if dest and i == n - 1:
            bw, bh = 220.0, 36.0
            bx, by = PM, 48.0
            ops.append(b"%.3f %.3f %.3f rg %.2f %.2f %.2f %.2f re f" % (*ACCENT, bx, by, bw, bh))
            text(bx + 16, by + 12, str(cta_label or "Book a call")[:40], 12, True, (1, 1, 1))
            links.append((bx, by, bw, bh, dest))
        foot = _fit(f"{title}  |  {i + 1}/{n}" + (f"  |  {label}" if label else ""), 9, PW - 2 * PM)
        text(PM, 26, foot, 9, False, (0.55, 0.55, 0.58))
        pages.append(ops)
        page_links.append(links)
    if not pages:
        pages = [[]]; page_links = [[]]
    objs = [None, b"<< /Type /Catalog /Pages 2 0 R >>", None,
            b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica /Encoding /WinAnsiEncoding >>",
            b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica-Bold /Encoding /WinAnsiEncoding >>"]
    kids = []
    for ops, links in zip(pages, page_links):
        raw = zlib.compress(b"\n".join(ops))
        objs.append(b"<< /Length %d /Filter /FlateDecode >>\nstream\n" % len(raw) + raw + b"\nendstream")
        content = len(objs) - 1
        annots = []
        for x, y, w, h, uri in links:
            objs.append(b"<< /Type /Annot /Subtype /Link /Rect [%.2f %.2f %.2f %.2f] /Border [0 0 0] /A << /S /URI /URI (%s) >> >>" % (x, y, x + w, y + h, _pdf_uri(uri)))
            annots.append(len(objs) - 1)
        extra = (b" /Annots [" + b" ".join(b"%d 0 R" % a for a in annots) + b"]") if annots else b""
        objs.append(b"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 %d %d] /Resources << /Font << /F1 3 0 R /F2 4 0 R >> >> /Contents %d 0 R%s >>" % (PW, PH, content, extra))
        kids.append(len(objs) - 1)
    objs[2] = b"<< /Type /Pages /Kids [" + b" ".join(b"%d 0 R" % k for k in kids) + b"] /Count %d >>" % len(kids)
    out = bytearray(b"%PDF-1.4\n%\xe2\xe3\xcf\xd3\n"); offs = [0]
    for i in range(1, len(objs)):
        offs.append(len(out)); out += b"%d 0 obj\n" % i + objs[i] + b"\nendobj\n"
    xref = len(out)
    out += b"xref\n0 %d\n0000000000 65535 f \n" % len(objs) + b"".join(b"%010d 00000 n \n" % o for o in offs[1:])
    out += b"trailer\n<< /Size %d /Root 1 0 R /Info << /Producer (MBang AI) >> >>\nstartxref\n%d\n%%%%EOF\n" % (len(objs), xref)
    return bytes(out)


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
        self.page_links, self.links = [], []
        self._new_page(first=True)

    # ---- low level
    def _new_page(self, first=False):
        if self.ops is not None:
            self.pages.append(self.ops)
            self.page_links.append(self.links)
        self.ops = []
        self.links = []
        if first:
            # addendum-1 item 7: the title and the intro line wrap inside the margins (a long intro ran off the right edge)
            tl = _wrap(self.title, 22, W - 2 * M, True)[:3] or [""]
            sl = _wrap(self.subtitle, 10.5, W - 2 * M)[:6] if self.subtitle else []
            band = 118 + 27 * (len(tl) - 1) + 14.5 * max(0, len(sl) - 1)
            self._rect(0, H - band, W, band, INK)
            self._rect(M, H - band - 2, 64, 3, ACCENT)
            y = H - 62
            for ln in tl: self._text(M, y, ln, 22, True, (1, 1, 1)); y -= 27
            y += 1
            for ln in sl: self._text(M, y, ln, 10.5, False, (0.78, 0.78, 0.8)); y -= 14.5
            self.y = H - band - 32
        else:
            self._text(M, H - 34, _fit(self.title, 8.5, W - 2 * M, True), 8.5, True, MUTED); self._rect(M, H - 42, W - 2 * M, 0.6, LINE)
            self.y = H - 66

    def _rect(self, x, y, w, h, rgb): self.ops.append(b"%.3f %.3f %.3f rg %.2f %.2f %.2f %.2f re f" % (*rgb, x, y, w, h))
    def _text(self, x, y, s, size, bold=False, rgb=INK):
        self.ops.append(b"BT %.3f %.3f %.3f rg /%s %.1f Tf %.2f %.2f Td (" % (*rgb, b"F2" if bold else b"F1", size, x, y) + _esc(s) + b") Tj ET")
    def need(self, h):
        if self.y - h < M + 24: self._new_page()

    # ---- blocks
    def h(self, text, size=14):
        lines = _wrap(text, size, W - 2 * M, True) or [""]
        self.need(size + 22); self.y -= 10
        for ln in lines:
            self.need(size + 8); self._text(M, self.y - size, ln, size, True); self.y -= size + 4
        self.y -= 4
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
                self._text(x + 10, self.y - 16, _fit(str(lab)[:28].upper(), 7.2, tw - 16, True), 7.2, True, MUTED)
                self._text(x + 10, self.y - 36, _fit(str(val)[:18], 15, tw - 16, True), 15, True)
                if hint: self._text(x + 10, self.y - 50, _fit(str(hint)[:34], 7.5, tw - 16), 7.5, False, MUTED)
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
    def grid(self, head, rows, size=9.0):
        """A table whose cells wrap inside their column, so nothing is cut (table() above clips to one line)."""
        n = max(1, len(head)); avail = W - 2 * M; pad = 5.0
        want = [max([min(260.0, _w(str(c), size, i == 0)) for i, c in enumerate([head[k]] + [r[k] for r in rows])] + [30.0]) + 2 * pad for k in range(n)]
        tot = sum(want); cw = [avail * w / tot for w in want]
        def row(cells, bold, fill, rgb):
            wrapped = [_wrap(str(c), size, cw[k] - 2 * pad, bold) or [""] for k, c in enumerate(cells)]
            at = 0; most = max(len(x) for x in wrapped)
            while at < most:
                if self.y - (size + 12) < M + 24: self._new_page()
                fit = max(1, int((self.y - M - 24 - 8) // (size + 3.5))); part = min(fit, most - at); hgt = part * (size + 3.5) + 8
                if fill: self._rect(M, self.y - hgt, avail, hgt, fill)
                x = M
                for k in range(n):
                    for j, ln in enumerate(wrapped[k][at:at + part]): self._text(x + pad, self.y - 4 - size - j * (size + 3.5), ln, size, bold, rgb)
                    x += cw[k]
                self.y -= hgt; self._rect(M, self.y, avail, 0.6, LINE); at += part
        self.need(48); row(head, True, INK, (1, 1, 1))
        for i, r in enumerate(rows): row(r, False, (0.97, 0.97, 0.975) if i % 2 else None, INK)
        self.y -= 10
    def code(self, text, size=9.0):
        """A code or template block: its own lines and indents, on a light panel."""
        for raw in str(text).split("\n"):
            ind = len(raw) - len(raw.lstrip()); left = 10 + min(ind, 24) * 4.0
            for ln in _wrap(raw.strip(), size, W - 2 * M - left - 8) or [""]:
                self.need(size + 5); self._rect(M, self.y - size - 5, W - 2 * M, size + 5.2, (0.955, 0.955, 0.96)); self._text(M + left, self.y - size - 1, ln, size); self.y -= size + 5
        self.y -= 8
    def cta(self, label, url):
        """Draw a CTA button and attach a clickable URI annotation over the same box."""
        dest = str(url or "").strip()
        try:
            from . import cta_dest
            dest = cta_dest.pdf_uri(explicit=dest)
        except Exception:
            pass
        if not dest or dest in ("#",):
            return
        label = str(label or "Book a call")[:48]
        bw, bh = min(280.0, W - 2 * M), 36.0
        self.need(bh + 16)
        y = self.y - bh
        self._rect(M, y, bw, bh, ACCENT)
        self._text(M + 16, y + 12, label, 12, True, (1, 1, 1))
        self.links.append((M, y, bw, bh, dest))
        self.y = y - 14

    # ---- output
    def bytes(self):
        pages = self.pages + [self.ops]
        links = self.page_links + [self.links]
        n = len(pages)
        stamp = time.strftime("%d %b %Y %H:%M", time.localtime())
        objs = [None, b"<< /Type /Catalog /Pages 2 0 R >>", None,
                b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica /Encoding /WinAnsiEncoding >>",
                b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica-Bold /Encoding /WinAnsiEncoding >>"]
        kids = []
        for i, ops in enumerate(pages):
            foot = [b"BT 0.42 0.42 0.46 rg /F1 7.5 Tf %.2f %.2f Td (" % (M, 26.0) + _esc(_fit(f"{self.label + '  |  ' if self.label else ''}Generated {stamp}", 7.5, W - 2 * M - 56)) + b") Tj ET",
                    b"BT 0.42 0.42 0.46 rg /F1 7.5 Tf %.2f %.2f Td (" % (W - M - 40, 26.0) + _esc(f"{i + 1} / {n}") + b") Tj ET"]
            raw = zlib.compress(b"\n".join(ops + foot))
            objs.append(b"<< /Length %d /Filter /FlateDecode >>\nstream\n" % len(raw) + raw + b"\nendstream")
            content = len(objs) - 1
            annots = []
            for x, y, w, h, uri in (links[i] if i < len(links) else []):
                objs.append(b"<< /Type /Annot /Subtype /Link /Rect [%.2f %.2f %.2f %.2f] /Border [0 0 0] /A << /S /URI /URI (%s) >> >>" % (x, y, x + w, y + h, _pdf_uri(uri)))
                annots.append(len(objs) - 1)
            extra = (b" /Annots [" + b" ".join(b"%d 0 R" % a for a in annots) + b"]") if annots else b""
            objs.append(b"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 %d %d] /Resources << /Font << /F1 3 0 R /F2 4 0 R >> >> /Contents %d 0 R%s >>" % (W, H, content, extra))
            kids.append(len(objs) - 1)
        objs[2] = b"<< /Type /Pages /Kids [" + b" ".join(b"%d 0 R" % k for k in kids) + b"] /Count %d >>" % n
        out = bytearray(b"%PDF-1.4\n%\xe2\xe3\xcf\xd3\n"); offs = [0]
        for i in range(1, len(objs)):
            offs.append(len(out)); out += b"%d 0 obj\n" % i + objs[i] + b"\nendobj\n"
        xref = len(out)
        out += b"xref\n0 %d\n0000000000 65535 f \n" % len(objs) + b"".join(b"%010d 00000 n \n" % o for o in offs[1:])
        out += b"trailer\n<< /Size %d /Root 1 0 R /Info << /Producer (MBang AI) >> >>\nstartxref\n%d\n%%%%EOF\n" % (len(objs), xref)
        return bytes(out)
