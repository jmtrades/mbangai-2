"""Creative sets (upgrade round, phase C): one ask gives several ad designs in three sizes, plus mockups, all downloadable.

Built on the deck design engine (deck_design.py): every picture is first laid out as a SCENE of plain shapes, the scene is checked
(overflow, contrast, overlap, off the canvas, tiny type), and only then drawn. The PNG, the PowerPoint and the PDF all come from
that one scene, so the PowerPoint and the PDF match by construction.

  ad designs  ANGLES: each is a different hook AND a different visual idea (the promise, a problem call-out with old way / new way,
              how it works in three steps, what you get, one big statement, their own photo). A set keeps the first N that pass
              the check, each in SIZES (feed 4:5, story or reel cover 9:16, square 1:1).
  mockups     MOCKUPS: the member's offer page on a phone, laptop or tablet, a book or workbook cover, a webinar registration page
              in a browser window, a product bundle.
  extras      a five-slide carousel and a video thumbnail, when asked.
  files       one PNG per picture, a PowerPoint and a PDF per size and for the mockups, and one zip of everything. Files live in the
              member's own folder; another member's set id is "not found".

Words come from the caller (the member's own ad copy, already through the ad copy rules: no income claims, results, testimonials,
guarantees or scarcity). Nothing is posted, sent or uploaded anywhere. Flag: member_features.FEATURES["design.creatives"]."""
from __future__ import annotations
import colorsys, hashlib, io, json, re, shutil, time, uuid, zipfile
from pathlib import Path

from . import ad_design as D, brief_posters, deck_design as DD

FLAG = "design.creatives"
SCALE = 2.0                                  # scene points -> pixels (540 pt wide = 1080 px)
SIZES = {"feed": (540.0, 675.0, "Feed 4:5", "1080 x 1350"), "story": (540.0, 960.0, "Story or reel cover 9:16", "1080 x 1920"), "square": (540.0, 540.0, "Square 1:1", "1080 x 1080")}
ANGLES = {"promise": "The promise", "callout": "Problem call-out", "steps": "How it works", "checklist": "What you get", "note": "One big statement", "photo": "Your photo"}
MOCKUPS = {"phone": "Your offer page on a phone", "laptop": "Your offer page on a laptop", "tablet": "Your offer page on a tablet", "book": "Book or workbook cover",
           "page": "Webinar registration page", "bundle": "Product bundle"}
MOCK = (800.0, 600.0)
THUMB = (640.0, 360.0)
DEVICE = "#15171c"
SIMILAR_MAX = 0.7                            # two sets at or above this look alike (see similarity())
_GENERIC = re.compile(r"^\s*(?:the|our|my|your)?\s*(?:programme|program|course|offer|coaching|business|company|brand)?\s*$", re.I)


class CreativeError(Exception):
    """The set could not be made to the quality bar; the message is safe to show a member."""


def enabled():
    from . import member_features
    return member_features.visible(FLAG)


# ------------------------------------------------------------------ small drawing helpers
def _k(h): return 1.0 if h < 600 else 1.1 if h < 800 else 1.26
def _sz(k, *base): return tuple(max(12, round(s * k)) for s in base)

def _one_line(t, size, w, bold=False, font="Arial"):
    """The text cut at a word so it fits on one line of width w."""
    t = re.sub(r"\s+", " ", str(t or "")).strip()
    while t and DD._width(t, size, bold, font) > w:
        t = t.rsplit(" ", 1)[0].rstrip(" ,;:-") if " " in t else t[:-1]
    return t

def _scene(S, kind, **kw):
    return {"p": S.p, "kind": kind, "bg": S.bg, "w": S.w, "h": S.h, "notes": "", **kw}

def _centre(S, mark, top, bottom):
    """Move everything drawn since `mark` so the block sits in the middle of top..bottom."""
    ps = S.p[mark:]
    if not ps: return
    lo = min(q["y"] for q in ps); hi = max(q["y"] + q["h"] for q in ps)
    dy = top + max(0.0, bottom - top - (hi - lo)) / 2 - lo
    for q in ps: q["y"] += dy

def _brand(S, th, x, y, name, colour, bg, w=230.0):
    """The member's logo if they have one, else their name. Returns the y below it."""
    if th.get("logo") and Path(str(th["logo"])).is_file():
        S.image(x, y, 120.0, 36.0, th["logo"], bg, contain=True); return y + 36
    if name: return S.text(x, y, w, _one_line(name, 15, w, True, th["body_font"]), 15, colour, bg, True, hmax=20, role="eyebrow")
    return y

def _cta(S, th, y, c, label, fill, ink, m=40.0):
    """The bar at the bottom: who it is from on the left, the button on the right. y is the top of the 56 pt bar."""
    P = th["P"]; w = S.w - 2 * m; f = th["body_font"]
    text = _one_line(c.get("cta") or "Find out more", 16, w * 0.6, True, f)
    bw = DD._width(text, 16, True, f) + 40
    S.rect(m, y, w, 56.0, fill, r=14)
    lw = w - bw - 44
    ls = next((s for s in (14, 13, 12) if DD._width(label or "", s, True, f) <= lw), 12)
    label = _one_line(label, ls, lw, True, f) if label and lw > 70 else ""
    if label: S.text(m + 18, y + (56 - ls * DD.LH) / 2, lw, label, ls, ink, fill, True, hmax=18, role="body")
    bx = m + w - bw - 8 if label else m + (w - bw) / 2
    from . import cta_dest
    dest = cta_dest.pdf_uri(explicit=c.get("cta_url") or c.get("url"))
    S.rect(bx, y + 8, bw, 40.0, P["accent"], r=10, role="cta", link=dest)
    S.text(bx, y + 18.2, bw, text, 16, P["on_accent"], P["accent"], True, align="c", hmax=20, role="cta")

def _pill(S, th, x, y, t, fill, ink, size=12.0, maxw=440.0):
    f = th["body_font"]; t = _one_line(str(t or "").upper(), size, maxw - 28, True, f)
    if not t: return y
    w = DD._width(t, size, True, f) + 28
    S.rect(x, y, w, 28.0, fill, r=14); S.text(x, y + (28 - size * DD.LH) / 2, w, t, size, ink, fill, True, align="c", hmax=size * DD.LH + 1, role="eyebrow")
    return y + 28

def _label(c, brand):
    off = str(c.get("offer") or "").strip()
    return brand or ("" if _GENERIC.match(off) else off)


# ------------------------------------------------------------------ ad designs (each: a different hook and a different visual idea)
def _buyer_questions(c):
    bullets = c.get("bullets") or []
    return len(bullets) >= 2 and all(str(b).rstrip().endswith("?") for b in bullets)


def hooks(c):
    """The hook each angle leads with. They differ, so a set is never one line repeated in different clothes."""
    hl = [str(x) for x in (c.get("hook_lines") or []) if str(x).strip()]
    off = str(c.get("offer") or "").strip()
    checklist = "What you get" if _GENERIC.match(off) else f"What you get with {off}"
    if _buyer_questions(c):
        checklist = "Before you decide" if _GENERIC.match(off) else f"Considering {off}?"
    return {"promise": c.get("headline") or "", "callout": c.get("pain") or "", "steps": (hl[1] if len(hl) > 1 else "") or "Here is how it works",
            "checklist": checklist, "note": (hl[2] if len(hl) > 2 else "") or c.get("sub") or "",
            "photo": c.get("headline") or ""}

def _promise(th, c, w, h, brand):
    P = th["P"]; S = DD._Slide(th, P["band"], w, h); m = 40.0; k = _k(h)
    S.oval(w - 150, -90, 260, 260, P["accent"]); S.oval(w - 215, 95, 70, 70, P["accent2"])     # top-right corner only, clear of the words
    _brand(S, th, m, 40, brand, P["band_ink"], P["band"])
    top, bot = 185.0, h - 40 - 56 - 24; mark = len(S.p)
    y = _pill(S, th, m, top, c.get("eyebrow"), P["accent"], P["on_accent"]) + 18
    y = S.text(m, y, w - 2 * m, hooks(c)["promise"], _sz(k, 50, 44, 39, 34, 30, 26, 22), P["band_ink"], P["band"], True, head=True, hmax=(bot - top) * 0.56, role="title") + 14
    S.rect(m, y, 64, 5, P["band_accent"]); y += 21
    S.text(m, y, w - 2 * m, c.get("sub"), _sz(k, 19, 17, 15, 14, 13), P["band_muted"], P["band"], hmax=(bot - top) * 0.24, role="body")
    _centre(S, mark, top, bot)
    _cta(S, th, h - 40 - 56, c, _label(c, brand), P["card"], P["ink"])
    return _scene(S, "promise")

def _card_list(S, th, x, y, cw, ch, fill, label, label_col, items, ink, dot, k):
    S.rect(x, y, cw, ch, fill, r=14)
    S.text(x + 18, y + 16, cw - 36, label, 11, label_col, fill, True, hmax=14, role="eyebrow")
    mark = len(S.p); yy = y + 40; each = max(22.0, (ch - 56) / max(1, len(items)) - 8)
    for it in items:
        S.oval(x + 18, yy + 6, 8, 8, dot)
        yy = S.text(x + 36, yy, cw - 54, it, _sz(k, 18, 16, 15, 14, 13, 12), ink, fill, hmax=each, role="bullet") + 8
    _centre(S, mark, y + 38, y + ch - 14)

def _callout(th, c, w, h, brand):
    P = th["P"]; S = DD._Slide(th, P["paper"], w, h); m = 40.0; k = _k(h)
    hb = round(h * (0.36 if h < 800 else 0.31))
    S.rect(0, 0, w, hb, P["accent"])
    y0 = _brand(S, th, m, 34, brand, P["on_accent"], P["accent"]) + 12
    mark = len(S.p)
    S.text(m, y0, w - 2 * m, hooks(c)["callout"], _sz(k, 42, 37, 32, 28, 24, 21), P["on_accent"], P["accent"], True, head=True, hmax=hb - y0 - 18, role="title")
    _centre(S, mark, y0, hb - 16)
    top, bot = hb + 22.0, h - 40 - 56 - 20; old = (c.get("old_way") or [])[:3]; new = (c.get("bullets") or [])[:3]
    if h > 800:
        ch = (bot - top - 14) / 2
        _card_list(S, th, m, top, w - 2 * m, ch, P["soft"], "THE OLD WAY", P["muted"], old, P["muted"], P["line"], k)
        _card_list(S, th, m, top + ch + 14, w - 2 * m, ch, P["band"], "THE NEW WAY", P["band_accent"], new, P["band_ink"], P["band_accent"], k)
    else:
        cw = (w - 2 * m - 14) / 2
        _card_list(S, th, m, top, cw, bot - top, P["soft"], "THE OLD WAY", P["muted"], old, P["muted"], P["line"], 1.0)
        _card_list(S, th, m + cw + 14, top, cw, bot - top, P["band"], "THE NEW WAY", P["band_accent"], new, P["band_ink"], P["band_accent"], 1.0)
    _cta(S, th, h - 40 - 56, c, _label(c, brand), P["card"], P["ink"])
    return _scene(S, "callout")

def _steps(th, c, w, h, brand):
    P = th["P"]; S = DD._Slide(th, P["soft"], w, h); m = 40.0; k = _k(h); f = th["body_font"]
    _brand(S, th, m, 38, brand, P["ink"], P["soft"])
    label = "What to ask" if _buyer_questions(c) else "How it works"
    pw = DD._width(label.upper(), 12, True, f) + 28
    _pill(S, th, w - m - pw, 34, label, P["band"], P["band_ink"])
    top, bot = 96.0, h - 40 - 56 - 20
    y = S.text(m, top, w - 2 * m, hooks(c)["steps"], _sz(k, 40, 35, 31, 27, 24, 21), P["ink"], P["soft"], True, head=True, hmax=(bot - top) * 0.3, role="title") + 18
    st = (c.get("steps") or [])[:3]; rh = (bot - y - 12 * (len(st) - 1)) / max(1, len(st))
    for i, s in enumerate(st):
        ry = y + i * (rh + 12)
        S.rect(m, ry, w - 2 * m, rh, P["card"], r=14, line=P["line"])
        S.rect(m + 16, ry + (rh - 40) / 2, 40, 40, P["accent"], r=10)
        S.text(m + 16, ry + (rh - 40) / 2 + 8.5, 40, str(i + 1), 19, P["on_accent"], P["accent"], True, align="c", hmax=24, role="num")
        mark = len(S.p)
        yy = S.text(m + 72, ry + 10, w - 2 * m - 90, s.get("t"), _sz(k, 18, 16, 15, 14, 13), P["ink"], P["card"], True, hmax=rh * 0.46, role="bullet") + 3
        if s.get("d"): S.text(m + 72, yy, w - 2 * m - 90, s.get("d"), _sz(k, 14, 13, 12), P["muted"], P["card"], hmax=rh * 0.42, role="body")
        _centre(S, mark, ry + 8, ry + rh - 8)
    _cta(S, th, h - 40 - 56, c, _label(c, brand), P["band"], P["band_ink"])
    return _scene(S, "steps")

def _checklist(th, c, w, h, brand):
    P = th["P"]; S = DD._Slide(th, P["card"], w, h); m = 46.0; k = _k(h)
    S.rect(0, 0, 12, h, P["accent"])
    _brand(S, th, m, 40, brand, P["ink"], P["card"])
    top, bot = 104.0, h - 40 - 56 - 22; mark = len(S.p)
    y = S.text(m, top, w - m - 40, str(c.get("eyebrow") or "").upper(), 12, P["accent_text"], P["card"], True, hmax=32, role="eyebrow") + 10
    y = S.text(m, y, w - m - 40, hooks(c)["checklist"], _sz(k, 40, 35, 31, 27, 24, 21), P["ink"], P["card"], True, head=True, hmax=(bot - top) * 0.34, role="title") + 22
    for b in (c.get("bullets") or [])[:3]:
        S.rect(m, y + 2, 22, 22, P["accent"], r=6); S.rect(m + 6, y + 10, 10, 6, P["on_accent"], r=2)
        y = S.text(m + 36, y, w - m - 76, b, _sz(k, 21, 19, 17, 15, 14), P["ink"], P["card"], hmax=(bot - top) * 0.16, role="bullet") + 16
    _centre(S, mark, top, bot)
    _cta(S, th, h - 40 - 56, c, _label(c, brand), P["band"], P["band_ink"], m=40.0)
    return _scene(S, "checklist")

def _note(th, c, w, h, brand):
    P = th["P"]; S = DD._Slide(th, P["accent"], w, h); m = 44.0; k = _k(h); on = P["on_accent"]
    S.rect(m, 44, 56, 6, on)
    top, bot = 80.0, h - 40 - 56 - 30; mark = len(S.p)
    y = S.text(m, top, w - 2 * m, hooks(c)["note"], _sz(k, 56, 49, 43, 38, 33, 28, 24), on, P["accent"], True, head=True, hmax=(bot - top) * 0.62, role="title") + 20
    nm = _label(c, brand)
    if nm: S.text(m, y, w - 2 * m, _one_line(nm, 16, w - 2 * m, True, th["body_font"]), 16, on, P["accent"], True, hmax=22, role="body")
    _centre(S, mark, top, bot)
    _cta(S, th, h - 40 - 56, c, "", P["band"], P["band_ink"])
    return _scene(S, "note")

# Photographic campaigns use one of the member's own uploads on every placement.
# The question, demonstration and invitation each have a separate composition.
ART = {"question": "The buyer's question", "demonstration": "The demonstration", "invitation": "The invitation"}


SPREADS = {"pair": "Two views", "detail": "Inside the offer", "field": "In practice"}


# Additional product-led layouts use only supplied source material. The
# designer can change the framing without inventing a promise or an answer.
EDITIONS = {"study": "The sequence", "contents": "Inside the offer",
            "objection": "A buyer question", "diptych": "Two perspectives",
            "poster": "A practical detail", "margin": "The deciding factor"}


def _editions(c):
    data = c.get("campaign") or {}
    steps, items, questions = (data.get(k) or [] for k in ("steps", "items", "questions"))
    offer = c.get("offer")
    if not offer:
        return {}
    choices = {}
    if len(steps) >= 2:
        choices["study"] = offer, steps[:3]
    if len(items) >= 2:
        choices["contents"] = items[0], [offer, *items[1:3]]
    if questions:
        choices["objection"] = questions[0], [offer]
    if len(steps) >= 2:
        choices["diptych"] = steps[0], [steps[1]]
        choices["poster"] = steps[-1], [offer]
    if len(questions) > 1:
        choices["margin"] = questions[1], [offer]
    return choices


def _edition(th, c, w, h, brand, photos, angle, title, lines, portrait):
    """Compose each size independently. Leave space for story playback controls."""
    pal = th["P"]
    paper = pal["band"] if angle in ("objection", "poster") else pal["paper"]
    ink = D.on(paper)
    accent = pal["band_accent"] if paper == pal["band"] else pal["accent_text"]
    s = DD._Slide(th, paper, w, h)
    m, col = 32, w - 64
    top, bottom = (100, h - 136) if h > 800 else (32, h - 24)
    end = bottom - 68
    room = end - top

    def heading(x, y, width, limit, centered=False):
        return s.text(x, y, width, title, (54, 47, 41, 35, 30, 26, 23, 20), ink, paper,
                      True, True, align="c" if centered else "l", hmax=limit, role="title")

    def small(x, y, width, text, limit):
        return s.text(x, y, width, text, (20, 18, 16, 15, 14), ink, paper, hmax=limit, role="body")

    if angle == "study" and not portrait:
        # Keep wide equipment and work tables in one continuous frame.
        gap = min(96, room * .5 / len(lines))
        start = end - gap * len(lines)
        s.image(0, 0, w, start - 15, photos[0], paper)
        mark = len(s.p)
        heading(m, start, 181, end - start - 6)
        _centre(s, mark, start, end)
        for j, line in enumerate(lines):
            y = start + j * gap
            mark = len(s.p)
            s.text(230, y, 34, f"{j+1:02d}", 15, accent, paper, True, role="num")
            small(268, y, w - m - 268, line, gap - 9)
            _centre(s, mark, y, y + gap)
            if j:
                s.rect(230, y, w - m - 230, 1, accent)
    elif angle == "study":
        # An ordered demonstration, with the actual method in full beside each number.
        y = heading(m, top, col, room * .24)
        left = m + 44
        gap = min(82, (end - y) * .49 / len(lines))
        start = end - gap * len(lines)
        frames = photos[:3]
        width = (col - (len(frames) - 1) * 7) / len(frames)
        for j, path in enumerate(frames):
            s.image(m + j * (width + 7), y + 14, width, start - y - 30, path, paper)
        for j, line in enumerate(lines):
            y = start + j * gap
            s.rect(m, y, col, 1, accent)
            mark = len(s.p)
            s.text(m, y, 38, f"{j+1:02d}", 16, accent, paper, True, role="num")
            small(left, y, col - 44, line, gap - 10)
            _centre(s, mark, y, y + gap)
    elif angle == "contents" and portrait:
        # A full-height portrait beside the contents keeps labels and packaging in frame.
        width = min(256, round(room * .54))
        s.image(m, top, width, room, photos[0], paper, contain=True)
        x = m + width + 22
        mark = len(s.p)
        y = small(x, top, w - m - x, lines[0], room * .2)
        s.rect(x, y + 15, 40, 2, accent)
        y = heading(x, y + 31, w - m - x, room * .4)
        small(x, y + 15, w - m - x, "+ " + " + ".join(lines[1:]), room * .22)
        _centre(s, mark, top, end)
    elif angle == "contents":
        # Keep the two inclusion lines together instead of implying a close-up
        # depicts the accessory named in the text.
        y = small(m, top, col, lines[0], 48)
        s.rect(m, y + 12, col, 2, accent)
        y = heading(m, y + 22, col, room * .22)
        y = small(m, y + 5, col, "+ " + " + ".join(lines[1:]), room * .17)
        s.image(0, y + 18, w, end - y - 18, photos[0], paper)
    elif angle == "objection" and not portrait:
        y = small(m, top, col, lines[0], 48)
        y = heading(m, y + 16, col, room * .43)
        s.image(m, y + 22, col, end - y - 22, photos[0], paper)
    elif angle == "objection":
        # Frame the question as a prompt. Never add an unverified answer.
        mark = len(s.p)
        y = heading(m, top, col, room * .37, True)
        s.rect(w / 2 - 22, y + 12, 44, 2, accent)
        low = s.text(m, y + 28, col, lines[0], (20, 18, 16, 14), ink, paper,
                     align="c", hmax=54, role="body")
        split = end - (low - top) - 20
        _centre(s, mark, split, end)
        s.image(0, 0, w, split - 12, photos[0], paper)
    elif angle == "diptych" and not portrait:
        # Give each comparison a complete square image instead of slivers.
        width = (col - 14) / 2
        for j, line in enumerate((title, lines[0])):
            x = m + j * (width + 14)
            mark = len(s.p)
            s.text(x, top, width, line, (31, 27, 23, 20, 18, 16), ink, paper, True, True,
                   hmax=room - width - 22, role="body" if j else "title")
            _centre(s, mark, top, end - width - 20)
            s.image(x, end - width, width, width, photos[j], paper)
    elif angle == "diptych":
        upper = room * .5
        pic = col * (.37 if portrait else .46)
        for j, line in enumerate([title, lines[0]]):
            y = top + j * upper
            s.image(m if not j else w - m - pic, y, pic, upper - 8, photos[j], paper)
            x = m + pic + 20 if not j else m
            mark = len(s.p)
            s.text(x, y, col - pic - 20, line, (34, 29, 25, 22, 19, 17, 15), ink, paper,
                   not j, not j, hmax=upper - 20, role="body" if j else "title")
            _centre(s, mark, y, y + upper - 8)
    elif angle == "poster" and not portrait:
        y = heading(m, top, col, room * .37, True)
        y = s.text(m, y + 10, col, lines[0], (20, 18, 16, 14), ink, paper, align="c", hmax=48, role="body")
        s.image(0, y + 20, w, end - y - 20, photos[0], paper)
    elif angle == "poster":
        y = heading(m, top, col, room * .4)
        y = small(m, y + 10, col, lines[0], 50)
        s.image(m, y + 20, col * .68, end - y - 20, photos[0], paper)
        s.image(m + col * .68 + 7, y + 20, col * .32 - 7, end - y - 20, photos[1], paper)
    elif not portrait:
        # Let the image extend to the edge with a contrasting question beneath.
        mark = len(s.p)
        y = heading(m, top, col, room * .38)
        y = small(m, y + 8, col, lines[0], 50)
        split = end - (y - top) - 20
        _centre(s, mark, split, end)
        s.image(0, 0, w, split - 14, photos[0], paper)
    else:
        # One uninterrupted vertical print, and an inset margin for the copy.
        split = round(w * (.46 if portrait else .37))
        s.image(0, 0, split, end, photos[0], paper)
        x, width = split + 22, w - split - m - 22
        mark = len(s.p)
        y = heading(x, top, width, room * .63)
        s.rect(x, y + 16, 36, 3, accent)
        small(x, y + 35, width, lines[0], room * .23)
        _centre(s, mark, top, end)
    _photo_footer(s, th, c, m, col, bottom, brand, ink, paper, accent)
    return _scene(s, angle)


def _spread_options(c):
    offer = c.get("offer") or ""
    method = str(c.get("sub") or "").removeprefix(offer + ". ")
    # Never manufacture a benefit just to fill an unused spot in a layout.
    excluded = {offer, method, c.get("eyebrow"), c.get("cta"), c.get("headline")}
    facts = list(dict.fromkeys(t for t in c.get("bullets", []) if t and t not in excluded))
    if len(facts) < 2 or not method or not offer or method == offer:
        return {}
    pair_detail = method
    if facts[0].casefold() in method.casefold():
        pair_detail = " · ".join(facts[1:3])
    return {"pair": (facts[0], pair_detail), "detail": (facts[1], offer), "field": (method, offer)}


def _spread(th, c, w, h, name, images, angle, title, detail, ratio=1):
    """Crop around the centre of the supplied photographs. Keep type entirely on solid paper."""
    palette = th["P"]
    paper = palette["band"] if angle == "detail" else palette["paper"]
    ink = D.on(paper)
    accent = palette["band_accent" if angle == "detail" else "accent_text"]
    s = DD._Slide(th, paper, w, h)
    m, width = 32, w - 64
    top, bottom = (98, h - 136) if h > 800 else (32, h - 24)
    end = bottom - 64
    if angle == "pair" and ratio >= .9:
        # Wide photographs read as a sequence, with a caption between the frames.
        mark = len(s.p)
        y = s.text(m, 0, width, title, (42, 38, 34, 30, 26, 22), ink, paper,
                   True, True, hmax=(end - top) * .21, role="title")
        y = s.text(m, y + 8, width, detail, (20, 18, 16, 14), ink, paper, hmax=(end - top) * .2)
        start = (end + y) / 2
        _centre(s, mark, end - start, start)
        s.image(0, 0, w, end - start - 18, images[0], paper)
        s.image(0, start + 18, w, end - start - 18, images[1], paper)
    elif angle == "pair":
        # Side-by-side prints, one for the subject and one for the technique.
        y = s.text(m, top, width, title, (48, 44, 38, 34, 28, 24), ink, paper,
                   True, True, hmax=(end - top) * .25, role="title")
        caption = len(s.p)
        s.text(m, 0, width, detail, (21, 19, 17, 15), ink, paper, hmax=(end - top) * .23)
        s.p[caption]["y"] = end - s.p[caption]["h"]
        height = s.p[caption]["y"] - y - 36
        for i, path in enumerate(images[:2]):
            s.image(m + i * (width + 8) / 2, y + 16, (width - 8) / 2, height, path, paper)
    elif angle == "detail" and ratio >= .9:
        # Hold the whole object in frame when the source is square.
        y = s.text(m, top, width, title, (41, 37, 33, 29, 25, 21), ink, paper,
                   True, True, hmax=(end - top) * .23, role="title")
        y = s.text(m, y + 6, width, detail, (20, 18, 16, 14), accent, paper, hmax=48)
        height = end - y - 16
        display_width = min(width, height * ratio)
        s.image((w - display_width) / 2, y + 16, display_width, height, images[0], paper, contain=True)
    elif angle == "detail":
        # A portrait print running to the outer edge and a separate narrow caption column.
        x = m + width * .46
        s.image(x, 0, w - x, end, images[0], paper)
        col = x - m - 18
        mark = len(s.p)
        y = s.text(m, top, col, title, (40, 36, 31, 27, 24, 21), ink, paper,
                   True, True, hmax=(end - top) * .62, role="title")
        s.rect(m, y + 17, 38, 2, accent)
        s.text(m, y + 36, col, detail, (20, 18, 16, 14), ink, paper, hmax=(end - top) * .25)
        _centre(s, mark, top, end)
    else:
        # Full page photograph behind an inset, opaque instruction card.
        s.image(0, 0, w, h, images[0], paper)
        mark = len(s.p)
        y = s.text(m + 22, 0, width - 44, detail, (18, 16, 14), accent, paper, True,
                   hmax=46, role="eyebrow")
        y = s.text(m + 22, y + 10, width - 44, title, (36, 32, 28, 25, 22), ink, paper,
                   True, True, hmax=(end - top) * .4, role="title")
        for part in s.p[mark:]:
            part["y"] += end - y
        s.rect(m, end - y - 22, width, y + 90, paper)
        s.p.insert(mark, s.p.pop())
        m += 22
        width -= 44
    _photo_footer(s, th, c, m, width, bottom, name, ink, paper, accent)
    return _scene(s, angle)


def _photo_footer(s, th, c, m, width, bottom, name, ink, paper, accent):
    s.rect(m, bottom - 48, width, 1.5, accent)
    left = width * .43
    _brand(s, th, m, bottom - 36, name, ink, paper, w=left)
    s.text(m + left + 10, bottom - 36, width - left - 10, c["cta"], (17, 16, 15, 14),
           accent, paper, True, align="r", hmax=40, role="body")


def _photographic(th, c, w, h, name, image, angle, title, detail, ratio=1):
    palette = th["P"]
    dark = angle == "demonstration"
    paper = palette["band"] if dark else palette["paper"] if angle == "question" else "#f8f6ee"
    ink = palette["band_ink"] if dark else D.on(paper)
    accent = palette["band_accent"] if dark else palette["accent_text"]
    if angle == "invitation" and th.get("head_font") == "Arial":
        th = {**th, "head_font": "Georgia"}
    s = DD._Slide(th, paper, w, h)
    story = h > 800
    m = 36
    top, bottom = (92, h - 130) if story else (32, h - 32)
    width = w - m * 2
    # Leave the photograph unlettered. Keep copy in the safe region even on a reel.
    if angle == "question" and ratio < .8:
        # The entire product should remain visible even on a square placement.
        start = w * .51
        ph = min(bottom - top - 62, (w - start) / ratio)
        s.image(start, (top + bottom - 62 - ph) / 2, w - start, ph, image, paper, contain=True)
        col = start - m - 20
        mark = len(s.p)
        y = s.text(m, top, col, title, (39, 35, 32, 29, 26, 23, 20), ink, paper,
                   True, True, hmax=(bottom - top - 62) * .58, role="title")
        s.text(m, y + 18, col, detail, (19, 17, 16, 14), ink, paper,
               hmax=(bottom - top - 62) * .36)
        _centre(s, mark, top, bottom - 62)
    elif angle == "question":
        ph = round(h * (.48 if story else .51))
        s.image(0, 0, w, ph, image, paper)
        start, end = ph + 18, bottom - 62
        mark = len(s.p)
        y = s.text(m, start, width, title, (44, 40, 37, 34, 31, 28, 25, 22), ink, paper,
                   True, True, hmax=(end - start) * .64, role="title")
        s.text(m, y + 9, width, detail, (19, 17, 16, 14), ink, paper, hmax=(end - start) * .31)
        _centre(s, mark, start, end)
    elif dark:
        # A detail crop at the edge, with the process caption on the opposite side.
        ph = (bottom - top) * .49
        s.image(0, top, w * .58, ph, image, paper)
        x = w * .58 + 24
        mark = len(s.p)
        s.text(x, top + 12, w - x - m, detail, (23, 21, 19, 17, 15), ink, paper,
               hmax=ph - 24, role="body")
        _centre(s, mark, top, top + ph)
        start, end = top + ph + 14, bottom - 64
        mark = len(s.p)
        s.text(m, start, width, title, (45, 40, 37, 34, 31, 28, 24, 21), ink, paper,
               True, True, hmax=end - start, role="title")
        _centre(s, mark, start, end)
    elif ratio < .8 and h == w:
        # Keep the full portrait opposite the invitation. A shallow landscape crop
        # can cut straight through a product label in a square placement.
        end = bottom - 62
        photo_w = min(.45 * w, (end - top) * ratio)
        s.image(m, top, photo_w, end - top, image, paper, contain=True)
        x = m + photo_w + 24
        col = w - m - x
        mark = len(s.p)
        y = s.text(x, top, col, title, (36, 32, 29, 26, 23, 20), ink, paper,
                   True, True, hmax=(end - top) * .49, role="title")
        s.text(x, y + 16, col, detail, (19, 17, 16, 14), ink, paper, hmax=(end - top) * .45)
        _centre(s, mark, top, end)
    else:
        y = s.text(m, top, width, title, (42, 38, 34, 30, 27, 23), ink, paper, True, True,
                   align="c", hmax=(bottom - top) * .22, role="title")
        end = bottom - 126
        s.image(m, y + 16, width, end - y - 16, image, paper)
        s.text(m, end + 14, width, detail, (19, 17, 15, 14), ink, paper, align="c", hmax=50)
    _photo_footer(s, th, c, m, width, bottom, name, ink, paper, accent)
    return _scene(s, angle)


def _photo_options(c, alternate=False):
    # Preserve complete phrases. A consequence of asking a question can be shown through the method.
    offer = c.get("offer") or ""
    method = str(c.get("sub") or "").removeprefix(offer + ". ")
    facts = [x for x in c.get("bullets") or [] if x and x not in (offer, method, c.get("eyebrow"))]
    campaign = c.get("campaign") or {}
    items = campaign.get("items") or []
    steps = campaign.get("steps") or []
    what = " · ".join(items[:2] or facts[:2])
    title = c.get("headline") or ""
    if alternate:
        # The second pass leads with inclusions, a practical question and the audience.
        who = str(c.get("eyebrow") or "")
        return {
            "question": (what or method, offer),
            "demonstration": (title, method),
            "invitation": (who, offer + ". " + method) if who and who.lower() not in offer.lower() else (offer, method),
        }
    # Use the caption to advance the demonstration. Repeating a step in
    # both columns wastes the only supporting line in a short placement.
    demo = (method, what or offer)
    if len(steps) >= 2:
        demo = (steps[0], " · ".join(steps[1:3]))
    elif any(x.casefold() in method.casefold() for x in (items or facts)[:2]):
        demo = (method, offer)
    return {
        "question": (title, method if title == offer else offer + ". " + method),
        "demonstration": demo,
        "invitation": (offer, what or method),
    }


def _photo(th, c, w, h, brand):
    """Their own uploaded photo across the top, the words on a solid band below it (never on the picture)."""
    P = th["P"]; S = DD._Slide(th, P["band"], w, h); m = 40.0; k = _k(h)
    ph = round(h * 0.44)
    S.image(0, 0, w, ph, th["photo"], P["band"])
    S.rect(0, ph, w, 6, P["accent"])
    top, bot = ph + 28.0, h - 40 - 56 - 20; mark = len(S.p)
    y = S.text(m, top, w - 2 * m, hooks(c)["photo"], _sz(k, 38, 33, 29, 26, 23, 20), P["band_ink"], P["band"], True, head=True, hmax=(bot - top) * 0.62, role="title") + 12
    S.text(m, y, w - 2 * m, c.get("sub"), _sz(k, 16, 15, 14, 13), P["band_muted"], P["band"], hmax=(bot - top) * 0.3, role="body")
    _centre(S, mark, top, bot)
    _cta(S, th, h - 40 - 56, c, _label(c, brand), P["card"], P["ink"])
    return _scene(S, "photo")

DRAW = {"promise": _promise, "callout": _callout, "steps": _steps, "checklist": _checklist, "note": _note, "photo": _photo}


# ------------------------------------------------------------------ mockups
def _mini(S, th, c, brand, x, y, w, h, bar=True, form=False, r=0.0):
    """A small picture of the member's offer page inside a screen: their headline, what they get, the button."""
    P = th["P"]; f = th["body_font"]; pad = w * 0.08
    S.rect(x, y, w, h, P["paper"], r=r)
    yy = y + pad * 0.7
    if bar:
        bh = max(16.0, h * 0.075); S.rect(x, y, w, bh, P["band"])
        bs = max(6.0, min(11.0, bh * 0.48)); nm = _one_line(brand or c.get("offer") or "", bs, w * 0.6, True, f)
        if nm: S.text(x + pad, y + (bh - bs * DD.LH) / 2, w * 0.6, nm, bs, P["band_ink"], P["band"], True, hmax=bs * DD.LH + 1, role="mini")
        yy = y + bh + pad * 0.7
    else:
        yy += w * 0.11                                                    # clear of the camera cut-out
        if brand:
            bs = max(6.0, w * 0.04); S.text(x + pad, yy, w - 2 * pad, _one_line(brand, bs, w - 2 * pad, True, f), bs, P["ink"], P["paper"], True, hmax=bs * DD.LH + 1, role="mini"); yy += bs * 2.2
    cw = (w - 2 * pad) * (0.56 if form else 1.0)
    es = max(6.0, min(11.0, w * 0.034)); eb = _one_line(str(c.get("eyebrow") or "").upper(), es, cw, True, f)
    if eb: yy = S.text(x + pad, yy, cw, eb, es, P["accent_text"], P["paper"], True, hmax=es * DD.LH + 1, role="mini") + es * 0.7
    hs = [s for s in (round(w * 0.085), round(w * 0.075), round(w * 0.066), round(w * 0.058), 14, 13, 12) if s >= 12] or [12]
    yy = S.text(x + pad, yy, cw, c.get("headline"), sorted(set(hs), reverse=True), P["ink"], P["paper"], True, head=True, hmax=h * 0.34, role="title") + h * 0.025
    ss = max(6.5, min(15.0, w * 0.04))
    yy = S.text(x + pad, yy, cw, c.get("sub"), (ss, max(6.0, ss * 0.88)), P["muted"], P["paper"], hmax=h * 0.2, role="mini") + h * 0.035
    bh2 = max(16.0, min(40.0, w * 0.1)); cs = max(6.5, min(15.0, bh2 * 0.4))
    cta = _one_line(c.get("cta") or "Find out more", cs, cw - cs * 2, True, f)
    bw = cw if w < 300 else min(cw, DD._width(cta, cs, True, f) + cs * 3)
    if yy + bh2 <= y + h - pad * 0.5:
        S.rect(x + pad, yy, bw, bh2, P["accent"], r=bh2 * 0.25)
        S.text(x + pad, yy + (bh2 - cs * DD.LH) / 2, bw, cta, cs, P["on_accent"], P["accent"], True, align="c", hmax=cs * DD.LH + 1, role="mini"); yy += bh2 + h * 0.04
    if not form:
        ts = max(6.0, min(13.0, w * 0.036))
        for b in (c.get("bullets") or [])[:3]:
            if yy + ts * 1.6 > y + h - pad * 0.6: break
            S.oval(x + pad, yy + ts * 0.3, ts * 0.6, ts * 0.6, P["accent"])
            S.text(x + pad + ts * 1.2, yy, cw - ts * 1.2, _one_line(b, ts, cw - ts * 1.2, False, f), ts, P["ink"], P["paper"], hmax=ts * DD.LH + 1, role="mini"); yy += ts * 1.9
    else:   # the sign-up box beside the words
        fx = x + pad + cw + pad * 0.6; fw = x + w - pad - fx; fy = y + (h * 0.075 if bar else 0) + pad * 0.9; fh = min(h * 0.62, y + h - pad - fy)
        S.rect(fx, fy, fw, fh, P["card"], r=8, line=P["line"])
        ls = max(6.5, min(12.0, fw * 0.062)); iy = fy + fh * 0.1
        iy = S.text(fx + fw * 0.08, iy, fw * 0.84, "Save your seat", ls * 1.25, P["ink"], P["card"], True, hmax=ls * 1.25 * DD.LH + 1, role="mini") + fh * 0.06
        ih = fh * 0.16
        for lab in ("First name", "Email"):
            S.rect(fx + fw * 0.08, iy, fw * 0.84, ih, P["paper"], r=5, line=P["line"])
            S.text(fx + fw * 0.12, iy + (ih - ls * DD.LH) / 2, fw * 0.7, lab, ls, P["muted"], P["paper"], hmax=ls * DD.LH + 1, role="mini"); iy += ih + fh * 0.05
        S.rect(fx + fw * 0.08, iy, fw * 0.84, ih, P["accent"], r=5)
        S.text(fx + fw * 0.08, iy + (ih - ls * DD.LH) / 2, fw * 0.84, _one_line("Save my seat", ls, fw * 0.8, True, f), ls, P["on_accent"], P["accent"], True, align="c", hmax=ls * DD.LH + 1, role="mini")

def _stage(th):
    P = th["P"]; S = DD._Slide(th, P["soft"], *MOCK)
    S.oval(MOCK[0] / 2 - 250, MOCK[1] / 2 - 250, 500, 500, P["card"])
    S.oval(MOCK[0] - 190, -70, 240, 240, P["accent"]); S.oval(-80, MOCK[1] - 150, 220, 220, P["accent2"])
    return S

def _phone(S, th, c, brand, cx, cy, hh):
    ww = hh * 0.49; x, y = cx - ww / 2, cy - hh / 2; b = ww * 0.045
    S.rect(x, y, ww, hh, DEVICE, r=ww * 0.14)
    _mini(S, th, c, brand, x + b, y + b, ww - 2 * b, hh - 2 * b, bar=False, r=ww * 0.1)
    S.rect(cx - ww * 0.15, y + b + ww * 0.03, ww * 0.3, ww * 0.06, DEVICE, r=ww * 0.03)

def _laptop(S, th, c, brand, cx, cy, sw):
    sh = sw * 0.62; x, y = cx - sw / 2, cy - sh / 2 - 12
    S.rect(x - 10, y - 10, sw + 20, sh + 20, DEVICE, r=10)
    _mini(S, th, c, brand, x, y, sw, sh)
    S.rect(x - sw * 0.1, y + sh + 10, sw * 1.2, 14, "#c5c9d1", r=6); S.rect(cx - sw * 0.08, y + sh + 10, sw * 0.16, 5, "#9aa0ab", r=2)

def _tablet(S, th, c, brand, cx, cy, sw):
    sh = sw * 0.72; x, y = cx - sw / 2, cy - sh / 2
    S.rect(x - 14, y - 14, sw + 28, sh + 28, DEVICE, r=22)
    _mini(S, th, c, brand, x, y, sw, sh)

def _book(S, th, c, brand, cx, cy, hh, word="GUIDE"):
    P = th["P"]; bw = hh * 0.72; x, y = cx - bw / 2, cy - hh / 2; f = th["body_font"]
    S.rect(x + 12, y + 12, bw, hh, P["line"], r=4)                      # shadow
    S.rect(x + 5, y + 4, bw, hh - 8, "#f4f1ea", r=3)                     # page edges
    S.rect(x, y, bw, hh, P["band"], r=4); S.rect(x, y, bw * 0.06, hh, P["accent"], r=2)
    px = x + bw * 0.16; pw = bw * 0.74
    S.text(px, y + hh * 0.1, pw, word, 11, P["band_accent"], P["band"], True, hmax=14, role="eyebrow")
    off = str(c.get("offer") or "").strip(); title = c.get("headline") if _GENERIC.match(off) else off
    yy = S.text(px, y + hh * 0.17, pw, title, (34, 30, 27, 24, 21, 18, 16), P["band_ink"], P["band"], True, head=True, hmax=hh * 0.42, role="title") + 12
    S.rect(px, yy, 46, 4, P["band_accent"])
    S.text(px, yy + 16, pw, c.get("sub"), (13, 12), P["band_muted"], P["band"], hmax=hh * 0.2, role="body")
    if brand: S.text(px, y + hh * 0.89, pw, _one_line(brand, 12, pw, True, f), 12, P["band_ink"], P["band"], True, hmax=16, role="body")

def _window(S, th, c, brand, cx, cy, ww):
    P = th["P"]; wh = ww * 0.68; x, y = cx - ww / 2, cy - wh / 2
    S.rect(x, y, ww, wh, P["card"], r=12, line=P["line"])
    S.rect(x + 1, y + 1, ww - 2, 30, P["soft"], r=11)
    for i, col in enumerate(("#e2685c", "#e6b84f", "#5fb86a")): S.oval(x + 14 + i * 16, y + 11, 9, 9, col)
    S.rect(x + 76, y + 7, ww - 152, 17, P["paper"], r=8)
    cc = dict(c, eyebrow="Free live training")
    _mini(S, th, cc, brand, x + 1, y + 31, ww - 2, wh - 32, bar=True, form=True)

def mockup(kind, th, c, brand, word=""):
    S = _stage(th); cx, cy = MOCK[0] / 2, MOCK[1] / 2
    if kind == "phone": _phone(S, th, c, brand, cx, cy, 520.0)
    elif kind == "laptop": _laptop(S, th, c, brand, cx, cy, 560.0)
    elif kind == "tablet": _tablet(S, th, c, brand, cx, cy, 560.0)
    elif kind == "book": _book(S, th, c, brand, cx, cy, 470.0, word or "GUIDE")
    elif kind == "page": _window(S, th, c, brand, cx, cy, 700.0)
    elif kind == "bundle":
        _laptop(S, th, c, brand, cx - 90, cy - 10, 440.0); _phone(S, th, c, brand, cx + 265, cy + 40, 360.0)
    else: raise KeyError(kind)
    return _scene(S, "mockup:" + kind)


# ------------------------------------------------------------------ extras: video thumbnail, carousel
def thumbnail(th, c, brand):
    P = th["P"]; w, h = THUMB; S = DD._Slide(th, P["band"], w, h); m = 34.0
    px = w * 0.6
    if th.get("photo") and Path(str(th["photo"])).is_file(): S.image(px, 0, w - px, h, th["photo"], P["band"])
    else:
        S.rect(px, 0, w - px, h, P["accent"]); S.oval(px + 40, 60, 190, 190, P["band"]); S.oval(px + 150, 210, 110, 110, P["accent2"])
    S.rect(px - 6, 0, 6, h, P["band_accent"])
    words = str(c.get("pain") or c.get("headline") or "").split()
    mark = len(S.p)
    y = _pill(S, th, m, 60, c.get("eyebrow"), P["accent"], P["on_accent"], maxw=px - m - 30) + 14
    S.text(m, y, px - m - 34, " ".join(words[:9]), (50, 44, 39, 34, 30, 26, 22), P["band_ink"], P["band"], True, head=True, hmax=190, role="title")
    _centre(S, mark, 40, h - 70)
    if brand: S.text(m, h - 46, px - m - 34, _one_line(brand, 14, px - m - 34, True, th["body_font"]), 14, P["band_muted"], P["band"], True, hmax=18, role="body")
    return _scene(S, "thumbnail")

def carousel(th, c, brand, slides=0):
    """Five slides for a carousel post (4:5): the hook, three steps, the next step. `slides`: the number the member asked for, hook and next step included (v5 P1-4)."""
    P = th["P"]; w, h = SIZES["feed"][:2]; m = 44.0; out = []; st = _points(c, slides); n = len(st) + 2
    def page(S, i, ink, bg): S.text(w - m - 60, h - 54, 60, f"{i} / {n}", 12, ink, bg, True, align="r", hmax=16, role="num")
    S = DD._Slide(th, P["band"], w, h); S.oval(w - 170, -100, 280, 280, P["accent"]); _brand(S, th, m, 44, brand, P["band_ink"], P["band"])
    mark = len(S.p); y = S.text(m, 200, w - 2 * m, c.get("pain") or c.get("headline"), (54, 47, 41, 36, 31, 27), P["band_ink"], P["band"], True, head=True, hmax=300, role="title") + 18
    S.text(m, y, w - 2 * m, "Swipe to see how it works", 17, P["band_muted"], P["band"], hmax=24, role="body"); _centre(S, mark, 190, h - 90); page(S, 1, P["band_muted"], P["band"])
    out.append(_scene(S, "carousel"))
    for i, s in enumerate(st):
        S = DD._Slide(th, P["card"], w, h); S.rect(0, 0, w, 12, P["accent"])
        mark = len(S.p)
        S.rect(m, 150, 84, 84, P["accent"], r=18); S.text(m, 150 + 20, 84, str(i + 1), 36, P["on_accent"], P["accent"], True, align="c", hmax=46, role="num")
        y = S.text(m, 262, w - 2 * m, s.get("t"), (46, 40, 35, 31, 27, 24), P["ink"], P["card"], True, head=True, hmax=200, role="title") + 14
        if s.get("d"): S.text(m, y, w - 2 * m, s.get("d"), (22, 20, 18, 16), P["muted"], P["card"], hmax=120, role="body")
        _centre(S, mark, 100, h - 90); page(S, i + 2, P["muted"], P["card"])
        out.append(_scene(S, "carousel"))
    S = DD._Slide(th, P["accent"], w, h); on = P["on_accent"]
    mark = len(S.p); y = S.text(m, 200, w - 2 * m, c.get("headline"), (48, 42, 37, 32, 28, 24), on, P["accent"], True, head=True, hmax=260, role="title") + 16
    y = S.text(m, y, w - 2 * m, c.get("sub"), (19, 17, 15), on, P["accent"], hmax=110, role="body") + 26
    _centre(S, mark, 120, h - 190)
    _cta(S, th, h - 150, c, _label(c, brand), P["band"], P["band_ink"], m=m); page(S, n, on, P["accent"])
    out.append(_scene(S, "carousel"))
    return out


# ------------------------------------------------------------------ check and repair
def _repair(scenes):
    """Weak contrast: swap in black or white, whichever reads better on what is really behind the words. Then the full check."""
    for sc in scenes:
        for p in sc["p"]:
            if p["k"] != "text": continue
            bg = DD.under(sc, p)
            if bg and not DD._lum_ok(p["colour"], bg, p["size"], p["bold"]): p["colour"] = D.on(bg); p["bg"] = bg
    return DD.check(scenes)

def _theme(th):
    """Pictures that are missing on disk are dropped, never drawn as a hole."""
    th = dict(th)
    for k in ("logo", "photo"):
        if th.get(k) and not Path(str(th[k])).is_file(): th[k] = None
    return th


# ------------------------------------------------------------------ build a set
def _slide_count(t):
    from . import carousel_copy
    return carousel_copy.count(t) if "carousel" in t else 0

def _points(c, slides=0):
    """The middle cards. Three steps unless a slide count was asked for; then the brief's own points fill it, never padding."""
    st = [s for s in (c.get("steps") or []) if isinstance(s, dict) and s.get("t")]
    if not 2 <= int(slides or 0) <= 12: return (c.get("steps") or [])[:3]
    seen = {str(s["t"]).strip().casefold() for s in st} | {str(c.get(k) or "").strip().casefold() for k in ("headline", "pain", "sub")}
    for x in [*(c.get("bullets") or []), *(c.get("hook_lines") or [])]:
        x = str(x or "").strip()
        if len(st) >= slides - 2: break
        if x and x.casefold() not in seen: seen.add(x.casefold()); st.append({"t": x, "d": ""})
    return st[:slides - 2]


def plan(text=""):
    """What an ask wants: how many ad designs, which mockups, a carousel, a thumbnail."""
    t = str(text or "").lower()
    m = re.search(r"\b(\d|three|four|five)\s+(?:different\s+|more\s+)?(?:ad\s+|static\s+|image\s+)?(?:creatives?|variations?|versions?|designs?|ads|options)\b", t)
    n = {"three": 3, "four": 4, "five": 5}.get(m.group(1), None) if m else None
    if m and n is None: n = int(m.group(1))
    mocks = []
    for k, rx in (("book", r"\b(?:e-?book|book|workbook|guide|lead\s+magnet|pdf)\s+(?:cover|mock-?up)|\bcover\s+for\s+my\s+(?:e-?book|book|workbook|guide)"), ("page", r"\b(?:webinar|registration|sign-?up|opt-?in)\b[^.?!\n]{0,30}\b(?:page|preview|mock-?up)|\bregistration\s+page"),
                  ("tablet", r"\b(?:tablet|ipad)\b"), ("laptop", r"\b(?:laptop|macbook|desktop|computer)\b"), ("phone", r"\b(?:phone|iphone|mobile)\b"),
                  ("bundle", r"\b(?:bundle|product\s+mock-?up|course\s+mock-?up|programme\s+mock-?up|program\s+mock-?up)\b")):
        if re.search(rx, t): mocks.append(k)
    for k in ("phone", "laptop"):
        if len(mocks) < 2 and k not in mocks: mocks.append(k)
    return {"n": max(3, min(5, n or 3)), "mockups": mocks[:4], "carousel": bool(re.search(r"\bcarousel", t)), "slides": _slide_count(t), "thumbnail": bool(re.search(r"\bthumbnail", t)),
            "word": "WORKBOOK" if "workbook" in t else "GUIDE"}

def build(username, copy, title="", request="", nonce=0, want=None, topic="", *, previous_angles=(), used_photos=()):
    """Lay out and check a whole set. Returns {theme, brand, ads: [{angle, hook, scenes: {size: scene}}], mockups: [{kind, scene}],
    carousel: [scene], thumbnail: scene|None, dropped: [what failed its check]}. Raises CreativeError when fewer than three ad designs pass."""
    want = want or plan(request); c = dict(copy or {})
    eb = str(c.get("eyebrow") or "").strip()
    if len(eb) >= 44 and " " in eb: c["eyebrow"] = eb.rsplit(" ", 1)[0].rstrip(" ,;:-")     # a label cut mid-word upstream ends at a whole word here
    th = _theme(DD.theme(title or c.get("offer") or "", topic or " ".join(str(c.get(k) or "") for k in ("eyebrow", "offer", "headline")), username, None, nonce))
    brand, kit = "", {}
    if username:
        try:
            from . import brand_kit
            kit = brand_kit.active_design(username) or {}
            brand = str(kit.get("name") or "").strip()
        except Exception: brand = ""
    hk = hooks(c); seed = DD._seed(username, request, title, nonce)
    order = sorted((a for a in DRAW if a != "photo"), key=lambda a: DD._seed(seed, a))
    order = [a for a in ("promise", "callout") if a in order] + [a for a in order if a not in ("promise", "callout")] if nonce == 0 else order
    if not c.get("old_way") and "callout" in order:
        order.remove("callout")
    from . import member_context
    client = member_context.FOR_CLIENT.get()
    photos, visual = D.photo_story(kit, used=used_photos)
    ratios = {a.get("path"): (a.get("w") or 1) / (a.get("h") or 1) for a in kit.get("images") or []}
    posters = {}
    labels = {**ANGLES, **ART, **SPREADS, **EDITIONS, **brief_posters.NAMES}
    # Keep the internal QA categories stable. Describe the actual content on delivered cards.
    display = (dict(promise="Offer overview", steps="What to ask", checklist="Before you decide",
                    note="Buyer question") if _buyer_questions(c) else {})
    if photos:
        order = list(ART) + [a for a in order if a not in ("promise", "note")]
        if nonce:
            order[0], order[2] = order[2], order[0]
            labels.update(question="What is included", demonstration="The practical question", invitation="Who it is for")
        options = _photo_options(c, alternate=bool(nonce))
        spreads = _spread_options(c) if len(photos) > 1 else {}
        if spreads:
            # Lead a repeat request with the new photos and keep the requested count.
            order = (list(spreads) + order if nonce == 1 else
                     order[:3] + list(spreads) + order[3:])
            options.update(spreads)
        if nonce >= 3 and len(photos) > 1:
            editions = _editions(c)
            keys = list(editions)
            if ratios.get(photos[0], 1) >= .85:
                keys = [k for k in ("objection", "diptych", "contents", "study", "margin", "poster") if k in editions]
            # Each successive set leads with a different part of the brief.
            start = (nonce - 3) * 3
            if start < len(keys):
                order = keys[start:start+3] + order
                options.update(editions)
        hk.update({angle: title for angle, (title, _) in options.items()})
    elif th.get("photo") and not client:
        order.insert(1, "photo")
    elif not th.get("photo"):
        posters = brief_posters.concepts(c, seed, nonce)
        order = list(posters) + order
        hk.update({angle: data[0] for angle, data in posters.items()})
    if previous_angles and not photos:
        order.sort(key=lambda angle: (angle not in posters, angle in previous_angles, angle == previous_angles[0]))
    ads, dropped, seen = [], [], set()
    for a in order:
        if len(ads) >= want["n"]: break
        key = re.sub(r"\W+", " ", str(hk.get(a) or "").lower()).strip()
        if not key or (key in seen and a != "photo"): dropped.append({"what": labels[a], "why": "no separate hook for it"}); continue
        try:
            if a in posters:
                scs = {s: brief_posters.draw(th, c, w, h, brand, a, *posters[a])
                       for s, (w, h, _, _) in SIZES.items()}
            elif a in EDITIONS:
                primary = {"study": "demonstration", "contents": "invitation", "objection": "question",
                           "margin": "demonstration", "poster": "question", "diptych": "invitation"}[a]
                paths = list(dict.fromkeys([visual.get(primary) or photos[0], *photos]))
                portrait = ratios.get(paths[0], 1) < .85
                scs = {s: _edition(th, c, w, h, brand, paths, a, *options[a], portrait)
                       for s, (w, h, _, _) in SIZES.items()}
            elif a in SPREADS:
                role = {"pair": "question", "detail": "demonstration", "field": "invitation"}[a]
                primary = visual.get(role) or photos[0]
                paths = list(dict.fromkeys([primary, visual.get("demonstration") or photos[1], *photos]))
                scs = {s: _spread(th, c, w, h, brand, paths, a, *options[a], ratio=ratios.get(primary, 1)) for s, (w, h, _, _) in SIZES.items()}
            elif a in ART:
                photo = visual.get(a) or photos[len(ads) % len(photos)]
                scs = {s: _photographic(th, c, w, h, brand, photo, a, *options[a], ratio=ratios.get(photo, 1)) for s, (w, h, _, _) in SIZES.items()}
            else:
                scs = {s: DRAW[a](th, c, w, h, brand) for s, (w, h, _, _) in SIZES.items()}
            issues = _repair(list(scs.values()))
        except Exception as e: issues = [{"msg": type(e).__name__}]
        if issues: dropped.append({"what": labels[a], "why": issues[0]["msg"]}); continue
        seen.add(key); ads.append({"angle": a, "name": display.get(a, labels[a]), "hook": str(hk[a]), "scenes": scs})
    if len(ads) < 3: raise CreativeError("I couldn't lay out three ad designs that pass the quality check with these words. Shorten the headline or the offer name and ask again.")
    mocks = []
    devices = list(want.get("mockups") or []) + [x for x in MOCKUPS if x not in (want.get("mockups") or [])]
    if (client or c.get("grounded")) and not re.search(r"\b(?:mock[ -]?ups?|phone|laptop|tablet|book cover|bundle)\b", request, re.I):
        devices = []
    for k in devices:
        if len(mocks) >= max(2, len(want.get("mockups") or [])): break
        try:
            sc = mockup(k, th, c, brand, want.get("word") or ""); issues = _repair([sc])
        except Exception as e: issues = [{"msg": type(e).__name__}]
        if issues: dropped.append({"what": MOCKUPS[k], "why": issues[0]["msg"]}); continue
        mocks.append({"kind": k, "name": MOCKUPS[k], "scene": sc})
    car, thumb = [], None
    if want.get("carousel"):
        try:
            car = carousel(th, c, brand, want.get("slides") or 0)
            if _repair(car): dropped.append({"what": "Carousel", "why": "did not pass the check"}); car = []
        except Exception: car = []
    if want.get("thumbnail"):
        try:
            thumb = thumbnail(th, c, brand)
            if _repair([thumb]): dropped.append({"what": "Thumbnail", "why": "did not pass the check"}); thumb = None
        except Exception: thumb = None
    review = ""
    if client or c.get("grounded"):
        if not photos:
            review = "Layout drafts. Add a clear product photo or a shot of the method in Brand kit (at least 600 px on each side), then regenerate."
        elif len(photos) == 1:
            review = "These concepts use one photo. Add a detail shot and a wider view to test different visuals."
    return {"theme": th, "brand": brand, "review": review, "copy": c, "ads": ads, "mockups": mocks, "carousel": car, "thumbnail": thumb, "dropped": dropped, "title": title, "request": request, "nonce": nonce}


def signature(st):
    th = st["theme"]; h, l, s = colorsys.rgb_to_hls(*D._rgb(th["P"]["accent"]))
    # Independent of ad order, font and palette. A rearrangement alone isn't a new concept.
    concepts = sorted((a["angle"], a["hook"], [p.get("t") for p in a["scenes"]["feed"]["p"] if p["k"] == "text"],
                       [Path(p["path"]).name for p in a["scenes"]["feed"]["p"] if p["k"] == "image"]) for a in st["ads"])
    fingerprint = hashlib.sha256(json.dumps([concepts, sorted(m["kind"] for m in st["mockups"]),
                                            bool(st.get("thumbnail")), bool(st.get("carousel"))], sort_keys=True).encode()).hexdigest()
    photos = sorted({file for _, _, _, files in concepts for file in files})
    return {"concept": fingerprint, "photos": photos, "angles": [a["angle"] for a in st["ads"]], "hooks": [re.sub(r"\W+", " ", a["hook"].lower()).strip() for a in st["ads"]], "hue": round(h * 360), "sat": round(s, 2),
            "head": th["head_font"], "mode": th["mode"], "mockups": [m["kind"] for m in st["mockups"]]}

def similarity(a, b):
    """0..1, how alike two sets are: the words of the hooks 0.45, colour 0.30, the visual ideas used 0.15, typeface 0.10."""
    ha, hb = set(a["hooks"]), set(b["hooks"]); hook = len(ha & hb) / max(1, len(ha | hb))
    hue = abs(a["hue"] - b["hue"]) % 360; hue = min(hue, 360 - hue)
    colour = 1.0 if (a["sat"] < 0.12 and b["sat"] < 0.12) else max(0.0, 1 - hue / 60.0)
    aa, ab = set(a["angles"]), set(b["angles"]); ang = len(aa & ab) / max(1, len(aa | ab))
    return round(0.45 * hook + 0.30 * colour + 0.15 * ang + 0.10 * (a["head"] == b["head"]), 3)


# ------------------------------------------------------------------ files (the member's own folder)
_SID = re.compile(r"^[a-f0-9]{16}$")
_NAME = re.compile(r"^[a-z0-9][a-z0-9-]{0,80}\.(?:png|pdf|pptx|zip)$")
MIME = {"png": "image/png", "pdf": "application/pdf", "pptx": "application/vnd.openxmlformats-officedocument.presentationml.presentation", "zip": "application/zip"}

def _home(username):
    from .agent_memory import scope_dir
    return scope_dir("creative_sets") / hashlib.sha256(str(username).encode()).hexdigest()[:24]

def _slug(t): return re.sub(r"[^a-z0-9]+", "-", str(t or "").lower()).strip("-")[:28] or "set"

def _check_preview(data, item):
    from PIL import Image
    try:
        with Image.open(io.BytesIO(data), formats=["PNG"]) as im:
            if im.size != (item["w"], item["h"]):
                raise ValueError("Unexpected dimensions")
            im.verify()
    except Exception as exc:
        raise CreativeError("A preview didn’t render at the requested size. Please try generating the set again.") from exc


def _intact(username, rec):
    folder = _home(username) / rec["id"]
    try:
        for item in rec["items"]:
            _check_preview((folder / item["file"]).read_bytes(), item)
        docs = [doc[fmt] for doc in rec["docs"] for fmt in ("pptx", "pdf")]
        return all((folder / name).stat().st_size > 0 for name in [rec["zip"], *docs])
    except (KeyError, OSError, CreativeError):
        return False


def save(username, st):
    """Draw and write every file of a built set. Returns the saved record (see get())."""
    if not username: raise CreativeError("Sign in to make a creative set.")
    sid = uuid.uuid4().hex[:16]; d = _home(username) / sid; d.mkdir(parents=True, exist_ok=True)
    try:
        items, scenes = [], []
        def add(sc, fname, **meta): items.append({"file": fname, "w": int(round(sc["w"] * SCALE)), "h": int(round(sc["h"] * SCALE)), **meta}); scenes.append(sc)
        for i, a in enumerate(st["ads"], 1):
            for s in SIZES: add(a["scenes"][s], f"ad-{i}-{a['angle']}-{s}.png", kind="ad", n=i, angle=a["angle"], name=a["name"], hook=a["hook"], size=s, size_name=SIZES[s][2], pixels=SIZES[s][3])
        for m in st["mockups"]: add(m["scene"], f"mockup-{m['kind']}.png", kind="mockup", device=m["kind"], name=m["name"])
        for i, sc in enumerate(st["carousel"], 1): add(sc, f"carousel-{i}.png", kind="carousel", n=i, name=f"Carousel slide {i}")
        if st["thumbnail"]: add(st["thumbnail"], "thumbnail.png", kind="thumbnail", name="Video thumbnail")
        pngs, how = DD.to_pngs(scenes, SCALE)
        if len(pngs) != len(items):
            raise CreativeError("Some previews are missing. Please try generating the set again.")
        if any(part.get("_pic") is None for sc in scenes for part in sc["p"] if part["k"] == "image"):
            raise CreativeError("A brand image couldn’t load. Check the photos in Brand kit and try again.")
        for it, data in zip(items, pngs):
            _check_preview(data, it)
            (d / it["file"]).write_bytes(data)
        docs = []
        def doc(base, label, scs):
            if not scs: return
            deck = {"scenes": scs, "title": label}
            (d / f"{base}.pptx").write_bytes(DD.to_pptx(deck)); (d / f"{base}.pdf").write_bytes(DD.to_pdf(deck))
            docs.append({"base": base, "label": label, "pptx": f"{base}.pptx", "pdf": f"{base}.pdf", "pages": len(scs)})
        for s in SIZES: doc(f"ads-{s}", f"Ad designs, {SIZES[s][2]}", [a["scenes"][s] for a in st["ads"]])
        doc("mockups", "Mockups", [m["scene"] for m in st["mockups"]])
        doc("carousel", "Carousel", st["carousel"])
        if st["thumbnail"]: doc("thumbnail", "Video thumbnail", [st["thumbnail"]])
        zb = io.BytesIO()
        with zipfile.ZipFile(zb, "w", zipfile.ZIP_DEFLATED) as z:
            for f in sorted(d.iterdir()):
                if f.suffix in (".png", ".pptx", ".pdf"): z.write(f, f.name)
        (d / "everything.zip").write_bytes(zb.getvalue())
        from . import member_context
        rec = {"id": sid, "review": st.get("review", ""), "for_client": member_context.FOR_CLIENT.get(), "title": st.get("title") or "Creative set", "request": str(st.get("request") or "")[:400], "created": time.time(), "brand": st.get("brand") or "",
               "drawn": how, "items": items, "docs": docs, "zip": "everything.zip", "dropped": st.get("dropped") or [], "sig": signature(st),
               "counts": {"ads": len(st["ads"]), "sizes": len(SIZES), "previews": len(st["mockups"]), "carousel": len(st["carousel"]), "thumbnail": 1 if st["thumbnail"] else 0}}
        (d / "set.json").write_text(json.dumps(rec), encoding="utf-8")
        return rec
    except Exception:
        shutil.rmtree(d, ignore_errors=True); raise

def get(username, sid):
    """The member's own set, or None (a set that belongs to anyone else does not exist here)."""
    if not username or not _SID.match(str(sid or "")): return None
    try: rec = json.loads((_home(username) / sid / "set.json").read_text(encoding="utf-8"))
    except Exception: return None
    return rec if isinstance(rec, dict) and rec.get("id") == sid else None

def file_path(username, sid, name):
    rec = get(username, sid)
    if not rec or not _NAME.match(str(name or "")): return None
    known = {it["file"] for it in rec["items"]} | {x for dc in rec["docs"] for x in (dc["pptx"], dc["pdf"])} | {rec["zip"]}
    p = _home(username) / sid / name
    return p if name in known and p.is_file() else None

def recent(username, limit=12, *, for_client=None):
    out = []
    try: dirs = [p for p in _home(username).iterdir() if p.is_dir() and _SID.match(p.name)]
    except Exception: return out
    for p in dirs:
        rec = get(username, p.name)
        if rec and for_client is not None and (rec.get("for_client") or "") != for_client: continue
        if rec: out.append({"id": rec["id"], "title": rec["title"], "created": rec["created"], "counts": rec["counts"], "cover": rec["items"][0]["file"] if rec["items"] else "", "sig": rec.get("sig")})
    return sorted(out, key=lambda r: -r["created"])[:limit]

def delete(username, sid):
    if not get(username, sid): return False
    shutil.rmtree(_home(username) / sid, ignore_errors=True); return True

def make(username, copy, title="", request="", want=None, topic=""):
    """Prefer unused concepts inside this client's history. Never publish a smaller set as an upgrade."""
    from . import member_context
    cid = member_context.FOR_CLIENT.get()
    history = recent(username, 12, for_client=cid or "")
    used = {file for rec in history for file in (rec.get("sig") or {}).get("photos", [])}
    st = build(username, copy, title, request, 0, want, topic, used_photos=used)
    first = signature(st)
    if cid or st["copy"].get("grounded"):
        known = {(r.get("sig") or {}).get("concept"): r for r in reversed(history)}
        match = known.get(first["concept"])
        if match:
            # Use the actual sequence and questions before recycling the
            # original angles. Sparse briefs keep the simpler fallback.
            directions = (3, 4, 1, 2) if copy.get("campaign") and first["photos"] else (1, 2)
            for direction in directions:
                try:
                    alt = build(username, copy, title, request, direction, want, topic,
                                previous_angles=first["angles"], used_photos=used)
                except CreativeError:
                    continue
                if len(alt["ads"]) >= len(st["ads"]) and signature(alt)["concept"] not in known:
                    return save(username, alt)
            existing = get(username, match["id"])
            if existing and _intact(username, existing):
                return {**existing, "reused": True}
        return save(username, st)
    last = (history[0].get("sig") or {}) if history else {}
    if last and first["angles"] == last.get("angles") and similarity(first, last) >= SIMILAR_MAX:
        try:
            alt = build(username, copy, title, request, 1, want, topic, previous_angles=first["angles"], used_photos=used)
            if len(alt["ads"]) >= len(st["ads"]) and signature(alt)["angles"] != first["angles"]:
                st = alt
        except CreativeError:
            pass
    return save(username, st)


def placements(items, limit=3):
    """An explicit format list expands each hook. Legacy sets keep one still per angle."""
    seen, picks = set(), []
    for item in items:
        if item.get("kind") == "video":
            continue
        formats = [a for a in item.get("formats") or [] if a in ("1:1","4:5","9:16","16:9")]
        angle = item.get("angle")
        for ratio in formats or [item.get("aspect")]:
            key = (angle, item.get("hook"), ratio) if formats else angle
            if key in seen or (not formats and len(picks)>=limit):
                continue
            seen.add(key)
            picks.append({**item, "aspect":ratio, "angle": f"{angle} · {ratio}" if formats else angle})
    return picks
