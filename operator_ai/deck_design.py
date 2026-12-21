"""Deck design engine (upgrade round, phase B): one layout model behind every slide deck.

Before this, each deck builder drew its own single hard-coded look, the PDF came from a different writer than the PowerPoint, and
nothing checked the result. Here a deck is first laid out as a SCENE: for every slide a list of plain shapes (rect, oval, text,
image) on a 960 x 540 point page. The PowerPoint, the PDF and the browser deck are all drawn from that same scene, so they match by
construction, and the scene can be CHECKED before anyone sees it.

  variety    8 deck styles (STYLES) x the member's palette, fonts and light/tinted/dark mode (design_system / brand kit) x 9 slide
             layouts picked per slide from its content (cover, statement, numbered list, two columns, cards, compare, photo,
             steps, close). A member's next deck avoids the styles of their recent ones.
  customise  options() gives three clearly different styles with a preview; restyle() draws the same words in a new style and
             keeps every earlier version (restore()).
  self-check check() finds text that overflows its box, shapes off the slide, overlapping text, weak contrast, tiny type, empty
             slides and overloaded slides. build() repairs what it can (smaller type, a continuation slide, a safer colour) and
             reports what is left; a deck that still fails falls back to the old renderer.
  similarity signature() / similarity(): a 0..1 score of how alike two decks LOOK (style, palette, type, cover, layout mix).

No model calls and no network: this only decides how the member's own words are drawn. Flag: member_features.FEATURES["design.decks"]."""
from __future__ import annotations
import base64, colorsys, contextvars, hashlib, io, json, re, shutil, time, zlib
from pathlib import Path

from . import ad_design as D, brand_fonts, deck_action, pdfout

FLAG = "design.decks"
W, H, M = 960.0, 540.0, 64.0
LH = 1.22                                  # line height, the same in every output
MEMBER = contextvars.ContextVar("deck_design_member", default=None)   # username of the member a deck is being built for
SIMILAR_MAX = 0.6                          # two decks at or above this LOOK alike (see similarity())
# style -> (label, what it looks like). Order is stable: it is stored in design.json and shown to the member.
STYLES = {
    "rail": ("Colour rail", "A bold colour rail down the left, numbered chips"),
    "editorial": ("Editorial", "Ruled like a magazine page, big page numerals"),
    "cards": ("Soft cards", "Content sits on a rounded card over a tinted page"),
    "poster": ("Poster", "Dark, full-bleed slides with an accent underline"),
    "split": ("Split panel", "Headline in a dark side panel, points beside it"),
    "topbar": ("Top bar", "A colour bar across the top, square markers"),
    "corner": ("Circles", "Large soft circles in the corners"),
    "frame": ("Fine frame", "A thin inset frame with a colour tab"),
}
MARK = {"rail": "chip", "editorial": "num", "cards": "dot", "poster": "bar", "split": "chip", "topbar": "sq", "corner": "dot", "frame": "num"}
HEAD_FONTS = {"serif": "Georgia", "sans": "Arial"}
STYLE_FONT = {"topbar": "Trebuchet MS", "corner": "Trebuchet MS"}        # sans styles with their own face
FW = {"Arial": 1.0, "Georgia": 1.08, "Trebuchet MS": 1.02}               # width against Helvetica, which is what is measured


def enabled():
    from . import member_features
    return member_features.visible(FLAG)


# ------------------------------------------------------------------ text measuring
def _width(s, size, bold, font): return pdfout._w(s, size, bold) * FW.get(font, 1.0)

def wrap(t, size, w, bold=False, font="Arial"):
    return pdfout._wrap(str(t or ""), size, w / FW.get(font, 1.0), bold)

def _fit(t, w, hmax, sizes, bold, font):
    """The largest size in `sizes` whose wrapped text fits the box; the smallest when none does (check() then reports it)."""
    for s in sizes:
        ln = wrap(t, s, w, bold, font)
        # The low-level wrapper will split a long word to fit a narrow column.
        # First try smaller type that can preserve each word intact.
        if " ".join(" ".join(ln).split()) != " ".join(t.split()):
            continue
        if len(ln) * s * LH <= hmax and all(_width(x, s, bold, font) <= w + 0.5 for x in ln): return s, ln
    s = sizes[-1]; return s, wrap(t, s, w, bold, font)


class _Slide:
    """Shapes of one slide. Text boxes carry the colour behind them so contrast can be checked."""
    def __init__(self, theme, bg, w=W, h=H): self.t = theme; self.bg = bg; self.w = w; self.h = h; self.p = [{"k": "rect", "x": 0, "y": 0, "w": w, "h": h, "fill": bg, "role": "bg"}]
    def rect(self, x, y, w, h, fill, r=0, line=None, role="shape", link=None):
        rec = {"k": "rect", "x": x, "y": y, "w": w, "h": h, "fill": fill, "r": r, "line": line, "role": role}
        if link: rec["link"] = link
        self.p.append(rec)
    def oval(self, x, y, w, h, fill): self.p.append({"k": "oval", "x": x, "y": y, "w": w, "h": h, "fill": fill, "role": "shape"})
    def image(self, x, y, w, h, path, bg, contain=False): self.p.append({"k": "image", "x": x, "y": y, "w": w, "h": h, "path": str(path), "bg": bg, "contain": contain, "role": "image"})
    def text(self, x, y, w, t, sizes, colour, bg, bold=False, head=False, align="l", hmax=None, role="body"):
        """Adds a text box and returns the y just below it."""
        font = self.t["head_font"] if head else self.t["body_font"]
        sizes = sizes if isinstance(sizes, (list, tuple)) else [sizes]
        size, lines = _fit(str(t or "").strip(), w, hmax if hmax else 1e9, sizes, bold, font)
        h = len(lines) * size * LH
        self.p.append({"k": "text", "x": x, "y": y, "w": w, "h": h, "t": str(t or "").strip(), "lines": lines, "size": size, "bold": bold, "font": font,
                       "web_font": self.t.get("display_face" if head else "body_face"),
                       "serif": font == "Georgia", "colour": colour, "bg": bg, "align": align, "role": role, "hmax": hmax})
        return y + h


# ------------------------------------------------------------------ theme
def _seed(*parts): return int(hashlib.sha256("|".join(str(p or "").lower().strip() for p in parts).encode()).hexdigest()[:12], 16)

def theme(title="", topic="", username=None, style=None, nonce=0, avoid=()):
    """Palette, fonts and deck style for one deck. The member's brand kit colours win; without one the palette follows the deck's own
    topic, so decks for different businesses do not share a look. `avoid`: styles to steer away from (the member's recent decks)."""
    from . import design_system as DS
    profile, kit = {}, {}
    if username:
        try:
            from . import member_context; profile = dict(member_context.profile(username) or {})
        except Exception: profile = {}
        try:
            from . import brand_kit; kit = brand_kit.active_design(username, profile)
        except Exception: kit = {}
    prof = dict(profile); prof["niche"] = " ".join(x for x in (str(kit.get("niche") or ""), topic, title, str(profile.get("niche") or "")) if x)[:300]
    accent = (kit.get("colours") or {}).get("accent")
    lock = {}
    feel = str((kit.get("fonts") or {}).get("feel") or "")
    if feel in ("serif", "sans"): lock["pair_kind"] = feel
    vibe = str(kit.get("vibe") or "")
    if vibe in ("luxury", "high-energy"): lock["mode"] = "dark"
    elif vibe in ("minimal", "corporate"): lock["mode"] = "light"
    t = DS.generate(prof, brand=str(kit.get("name") or title), named_colour=accent if DS._hexok(accent) else None, nonce=nonce, lock=lock)
    # The portable measurement model still determines wrapping. Document
    # exports use the matching local face when the family is supported.
    selected = t
    if username:
        from . import member_context
        if member_context.FOR_CLIENT.get():
            selected = DS.for_member(username, profile, persist=False)
    supported = {name.casefold(): fid for fid, name in DS.FONTS.items()}
    supported.update({fid: fid for fid in DS.FONTS})
    fonts = kit.get("fonts") or {}
    display_face = supported.get(str(fonts.get("heading") or "").strip().casefold(), selected["head_font"])
    body_face = supported.get(str(fonts.get("body") or "").strip().casefold(), selected["body_font"])
    seed = _seed(title, topic, username, nonce, kit["name"]) if kit.get("name") else _seed(title, topic, username, nonce)
    order = sorted(STYLES, key=lambda s: _seed(seed, s))
    pref = {"luxury": ["poster", "editorial", "frame"], "editorial": ["editorial", "frame"], "minimal": ["frame", "topbar", "editorial"], "bold": ["rail", "poster", "split"],
            "playful": ["corner", "cards"], "corporate": ["topbar", "split", "rail"], "high-energy": ["poster", "rail", "split"]}.get(vibe, [])
    order = [s for s in pref if s in order] + [s for s in order if s not in pref]
    if style not in STYLES: style = next((s for s in order if s not in set(avoid)), order[0])
    head = STYLE_FONT.get(style) if t["head_kind"] == "sans" and STYLE_FONT.get(style) else HEAD_FONTS[t["head_kind"]]
    P = {k: t[k] for k in ("accent", "on_accent", "accent2", "paper", "card", "soft", "line", "band", "ink", "muted", "accent_text", "band_ink", "band_muted", "band_accent")}
    return {"style": style, "mode": t["mode"], "head_kind": t["head_kind"], "head_font": head, "body_font": "Arial", "P": P, "nonce": nonce, "radius": min(18, t["radius"]),
            "logo": kit.get("logo"), "photo": kit.get("photo"), "source": t["source"], "pair": selected["pair"],
            "display_face": display_face, "body_face": body_face}


# ------------------------------------------------------------------ slides in, layout kinds
# Leftovers that are never the member's words: markdown stars, template slots, filler text, a bare "None". The check flags them; norm() removes them.
JUNK = re.compile(r"\*{2,}|\blorem\s+ipsum\b|\{\{[^{}]*\}\}|\[(?:your|insert|add|enter|placeholder|todo|tbd)\b[^\[\]]{0,60}\]|\[object Object\]"
                  r"|^\s*(?:none|null|undefined|nan|n/a|tbd|todo)\s*[.!]?\s*$", re.I)
def tidy(t):
    """The text without those leftovers. Real words are never changed."""
    t = re.sub(r"\s+", " ", str(t if t is not None else "")).strip()
    if not JUNK.search(t): return t
    t = re.sub(r"\*{2,}", "", t)
    t = re.sub(r"\blorem\s+ipsum\b[^.!?]*[.!?]?", "", t, flags=re.I)
    t = re.sub(r"\{\{[^{}]*\}\}|\[(?:your|insert|add|enter|placeholder|todo|tbd)\b[^\[\]]{0,60}\]|\[object Object\]", "", t, flags=re.I)
    t = re.sub(r"\s+([,.;:!?])", r"\1", re.sub(r"\s+", " ", t)).strip(" -:;,")
    return "" if JUNK.search(t) or not re.search(r"\w", t) else t

def norm(slides):
    out = []
    for s in slides or []:
        if not isinstance(s, dict): continue
        head = tidy(s.get("headline") or s.get("title") or s.get("head") or "")
        body = [x for x in (tidy(b) for b in (s.get("body") or s.get("bullets") or []) if b is not None and str(b).strip()) if x]
        if not head and body: head, body = body[0], body[1:]      # a slide whose headline was only filler keeps its first real point as the headline
        if not head: continue                                      # nothing real on it: no blank slide
        out.append({"beat": re.sub(r"\s+", " ", str(s.get("beat") or s.get("segment") or "")).strip()[:60], "head": head, "body": body, "notes": str(s.get("notes") or "").strip()})
    return out

_PAIR = re.compile(r"^(old belief|new belief|before|after|then|now|myth|truth|problem|fix|without|with)\s*:\s*", re.I)
_LEFT = re.compile(r"^(old belief|before|then|myth|problem|without)\s*:", re.I)
_STEP = re.compile(r"^(step\s*\d+|\d+[.)])\s*[:.-]?\s*", re.I)
def kind(i, n, s, photo_left):
    b = s["body"]
    if i == 0: return "cover"
    if i == n - 1 and n > 2: return "close"
    beat = s.get("beat", "").lower()
    if 2 <= len(b) <= 4 and len(s["head"]) <= 100 and max(map(len, b)) <= 115:
        if beat == "opening poll" and (len(b) < 4 or max(map(len, b)) <= 70): return "poll"
        if len(b) == 2 and (re.fullmatch(r"practice \d+", beat) or beat in ("experiment", "rehearsal", "debrief")): return "worksheet"
        if beat in ("included", "takeaway", "field notes"): return "summary"
    if len(b) >= 2 and sum(1 for x in b if _PAIR.match(x)) >= 2 and max(sum(1 for x in b if _LEFT.match(x)), sum(1 for x in b if not _LEFT.match(x))) <= 3: return "compare"
    if not b or (len(b) == 1 and len(b[0]) <= 150): return "statement"
    if photo_left and re.search(r"about|story|who|intro|host|meet|why me", s["beat"] + " " + s["head"], re.I) and len(b) <= 4: return "photo"
    if 3 <= len(b) <= 5 and sum(1 for x in b if _STEP.match(x)) >= 3: return "steps"
    if len(b) == 3 and max(map(len, b)) <= 95: return "cards"
    if len(b) >= 4 and max(map(len, b)) <= 64: return "columns"
    return "list"


# ------------------------------------------------------------------ drawing one slide
def _chrome(S, th, i, n, s, title):
    """Style furniture for a content slide. Returns the box the content may use and the colours that sit on it."""
    P, st = th["P"], th["style"]; r = th["radius"]
    a = {"x": M, "y": 56.0, "w": W - 2 * M, "b": H - 58.0, "bg": S.bg, "ink": P["ink"], "muted": P["muted"], "acc": P["accent_text"], "panel": None}
    foot_bg, foot_c = S.bg, P["muted"]
    if st == "rail":
        S.rect(0, 0, 18, H, P["accent"]); a["x"] = 78; a["w"] = W - 78 - M
    elif st == "editorial":
        S.rect(M, 44, W - 2 * M, 1.5, P["ink"]); S.rect(M, H - 50, W - 2 * M, 1, P["line"]); a["y"] = 64
        S.text(W - M - 90, 54, 90, f"{i + 1:02d}", 30, P["accent_text"], S.bg, True, True, "r", role="num"); a["w"] = W - 2 * M - 100
    elif st == "cards":
        S.rect(30, 30, W - 60, H - 60, P["card"], r=max(10, r)); a.update(x=74, y=70.0, w=W - 148, b=H - 70.0, bg=P["card"]); foot_bg = P["card"]
    elif st == "poster":
        a.update(ink=P["band_ink"], muted=P["band_muted"], acc=P["band_accent"]); foot_c = P["band_muted"]
    elif st == "split":
        S.rect(0, 0, 300, H, P["band"]); a.update(x=340, w=W - 340 - M, panel=(40, 64, 220)); foot_bg = P["band"]; foot_c = P["band_muted"]
    elif st == "topbar":
        S.rect(0, 0, W, 46, P["accent"]); a["y"] = 78.0
    elif st == "corner":
        S.oval(W - 190, -150, 340, 340, P["soft"]); S.oval(-60, H - 80, 140, 140, P["accent"]); a["w"] = W - 2 * M - 90; a["x"] = M + 30
    elif st == "frame":
        S.rect(22, 22, W - 44, H - 44, None, line=P["line"]); S.rect(22, 22, 64, 10, P["accent"]); a["y"] = 62.0
    # footer: deck title + page, the same place on every slide
    fx = 40 if st == "split" else a["x"]
    S.text(fx, H - 34, 220 if st == "split" else 520, pdfout._fit(title, 9, 215 if st == "split" else 500), 9, foot_c, foot_bg, role="foot")
    if st != "editorial": S.text(W - M - 80, H - 34, 80, f"{i + 1} / {n}", 9, P["muted"] if st != "poster" else P["band_muted"], S.bg if st != "cards" else P["card"], align="r", role="foot")
    return a

def _eyebrow(S, th, a, s):
    P, st = th["P"], th["style"]
    if not s["beat"]: return a["y"]
    if st == "topbar":
        S.text(M, 16, 600, s["beat"].upper(), 11, P["on_accent"], P["accent"], True, role="eyebrow"); return a["y"]
    if a["panel"]:
        px, py, pw = a["panel"]; S.text(px, py, pw, s["beat"].upper(), 10, P["band_accent"], P["band"], True, role="eyebrow"); return a["y"]
    return S.text(a["x"], a["y"], a["w"], s["beat"].upper(), 11, a["acc"], a["bg"], True, role="eyebrow") + 10

def _title(S, th, a, s, y, sizes=(40, 36, 32, 28, 25, 22), hmax=150.0):
    P = th["P"]
    if a["panel"]:
        px, py, pw = a["panel"]
        S.text(px, py + 34, pw, s["head"], (32, 28, 25, 22, 20, 18, 16), P["band_ink"], P["band"], True, True, hmax=330, role="title")
        S.rect(px, H - 96, 46, 5, P["band_accent"]); return a["y"] + 8
    y = S.text(a["x"], y, a["w"], s["head"], sizes, a["ink"], a["bg"], True, True, hmax=hmax, role="title")
    if th["style"] == "poster": S.rect(a["x"], y + 10, 72, 5, P["band_accent"]); y += 15
    return y + 20

def _marker(S, th, a, x, y, j, size):
    """The style's bullet marker; returns the text indent."""
    P, m = th["P"], MARK[th["style"]]; mid = y + size * LH / 2
    if m == "chip":
        S.rect(x, mid - 14, 34, 28, P["accent"], r=6); S.text(x, mid - 8, 34, f"{j:02d}", 13, P["on_accent"], P["accent"], True, align="c", role="num"); return 50
    if m == "num":
        S.text(x, y + (size - 16) * 0.6, 36, f"{j:02d}", 16, a["acc"], a["bg"], True, True, role="num"); return 44
    if m == "dot": S.oval(x + 2, mid - 5, 10, 10, P["accent"] if a["bg"] != P["band"] else P["band_accent"]); return 28
    if m == "bar": S.rect(x, mid - 2, 18, 4, P["band_accent"] if th["style"] == "poster" else P["accent"]); return 34
    S.rect(x + 2, mid - 5, 10, 10, P["accent"]); return 28

def _list(S, th, a, items, y, x=None, w=None, start=1, sizes=(28, 25, 22, 20, 18, 16, 14)):
    """Bullets in one column, all at one size, sized to fit the room left."""
    x = a["x"] if x is None else x; w = a["w"] if w is None else w; room = a["b"] - y
    ind = {"chip": 50, "num": 44, "dot": 28, "bar": 34, "sq": 28}[MARK[th["style"]]]
    font = th["body_font"]
    size = next((s for s in sizes if sum(len(wrap(b, s, w - ind, False, font)) * s * LH + s * 0.62 for b in items) <= room), sizes[-1])
    for j, b in enumerate(items, start):
        _marker(S, th, a, x, y, j, size)
        y = S.text(x + ind, y, w - ind, b, size, a["muted"] if th["style"] != "poster" else a["ink"], a["bg"], role="bullet") + size * 0.62
    return y

def _cover(S, th, s, title, n):
    P, st = th["P"], th["style"]; logo, photo = th.get("logo"), th.get("photo")
    dark = st in ("poster", "split")
    ink, sub, acc, bg = (P["band_ink"], P["band_muted"], P["band_accent"], P["band"]) if dark else (P["ink"], P["muted"], P["accent_text"], S.bg)
    x, w, y0, align = M, 560.0, 150.0, "l"
    if st == "rail": S.rect(0, 0, 18, H, P["accent"]); S.rect(W - 300, 0, 300, H, P["accent"]); x = 78
    elif st == "editorial": S.rect(M, 60, W - 2 * M, 2, P["ink"]); S.rect(M, H - 70, W - 2 * M, 2, P["ink"]); x, w, align = 130.0, W - 260, "c"
    elif st == "cards": S.rect(48, 48, W - 96, H - 96, P["card"], r=max(12, th["radius"])); S.oval(W - 250, H - 250, 170, 170, P["accent"]); bg = P["card"]; x = 100
    elif st == "poster": S.rect(0, H - 14, W, 14, P["accent"]); w = 700
    elif st == "split": S.rect(0, 0, W - 330, H, P["band"]); S.rect(W - 330, 0, 330, H, P["accent"])
    elif st == "topbar": S.rect(0, 0, W, 90, P["accent"]); y0 = 170
    elif st == "corner": S.oval(W - 330, -170, 520, 520, P["soft"]); S.oval(W - 240, H - 220, 150, 150, P["accent"]); S.oval(-70, H - 90, 160, 160, P["accent2"])
    elif st == "frame": S.rect(22, 22, W - 44, H - 44, None, line=P["line"]); S.rect(22, 22, 120, 12, P["accent"]); w = 620
    if photo and st in ("rail", "split"): S.image(W - (300 if st == "rail" else 330), 0, 300 if st == "rail" else 330, H, photo, P["accent"])
    elif photo and st in ("frame", "topbar", "poster"): S.image(W - M - 220, 190, 220, 220, photo, bg)
    if logo: S.image(x if align == "l" else W / 2 - 50, 70 if st != "topbar" else 108, 100, 44, logo, bg if st != "topbar" else S.bg, contain=True)
    y = y0
    if s["beat"]: y = S.text(x, y, w, s["beat"].upper(), 12, acc, bg, True, align=align, role="eyebrow") + 14
    y = S.text(x, y, w, s["head"] or title, (52, 46, 40, 35, 30, 26), ink, bg, True, True, align, hmax=215, role="title") + 18
    S.rect(x if align == "l" else W / 2 - 36, y, 72, 5, acc if dark else P["accent"]); y += 26
    for b in s["body"][:3]:
        y = S.text(x, y, w, b, (21, 19, 17, 15), sub, bg, align=align, hmax=66, role="bullet") + 8

def _interactive(th, s, i, n, title, kind):
    """Give the room a readable prompt and space to work, using the deck palette."""
    p, body = th["P"], s["body"]
    paper, ink = p["paper"], p["ink"]
    band, light, accent = p["band"], p["band_ink"], p["band_accent"]
    slide = _Slide(th, paper)
    width = W - M * 2
    if kind == "poll":
        slide.rect(0, 0, W, 188, band)
        slide.text(M, 40, width, s["beat"].upper(), 13, accent, band, True, role="eyebrow")
        slide.text(M, 73, width, s["head"], (39, 34, 29, 25, 21, 18), light, band,
                   True, True, hmax=101, role="title")
        columns = 2 if len(body) in (2, 4) else 3
        height = 115 if len(body) > columns else 232
        cw = (width - 18 * (columns - 1)) / columns
        for j, text in enumerate(body):
            x, y = M + (j % columns) * (cw + 18), 217 + (j // columns) * (height + 14)
            slide.rect(x, y, cw, height, p["soft"], r=th["radius"])
            slide.rect(x, y, 6, height, p["accent"])
            slide.text(x + 19, y + 14, 48, chr(65 + j), 18, p["accent_text"], p["soft"], True, role="num")
            slide.text(x + 19, y + 46, cw - 36, text, (28, 25, 22, 20, 18, 16, 14, 12),
                       ink, p["soft"], True, True, hmax=height - 54, role="bullet")
    else:
        slide.rect(0, 0, 414, 478, band)
        slide.text(M, 55, 300, s["beat"].upper(), 14, accent, band, True, role="eyebrow")
        slide.rect(M, 99, 48, 5, accent)
        slide.text(M, 132, 313, s["head"], (39, 34, 30, 26, 23, 20, 18, 16),
                   light, band, True, True, hmax=295, role="title")
        slot = 396 / len(body)
        for j, text in enumerate(body):
            y = 50 + j * slot
            slide.text(454, y, 42, f"{j + 1:02d}", 16, p["accent_text"], paper, True, role="num")
            slide.text(501, y, 390, text, (25, 22, 20, 18, 16, 14), ink, paper,
                       hmax=slot - (65 if kind == "worksheet" else 38), role="bullet")
            slide.rect(454, y + slot - 20, 437, 1.5, p["line"])
            if kind == "worksheet":
                slide.rect(454, y + slot - 52, 437, 1, p["line"])
    slide.text(M, H - 34, 520, pdfout._fit(title, 9, 500), 9, p["muted"], paper, role="foot")
    slide.text(W - M - 80, H - 34, 80, f"{i + 1} / {n}", 9, p["muted"], paper, align="r", role="foot")
    return slide


def _draw(th, s, i, n, title, k):
    if k in ("poll", "worksheet", "summary"): return _interactive(th, s, i, n, title, k)
    P, st = th["P"], th["style"]
    S = _Slide(th, P["band"] if st == "poster" else (P["soft"] if st == "cards" else P["paper"]))
    if k == "cover": _cover(S, th, s, title, n); return S
    if k == "close":   # the ask: a dark (or accent) slide whatever the style, so the last slide reads as the end
        S = _Slide(th, P["band"]); S.rect(0, 0, W, 12, P["accent"])
        y = 120.0
        if s["beat"]: y = S.text(M, y, W - 2 * M, s["beat"].upper(), 12, P["band_accent"], P["band"], True, align="c", role="eyebrow") + 14
        y = S.text(110, y, W - 220, s["head"], (44, 38, 33, 28, 24), P["band_ink"], P["band"], True, True, "c", hmax=180, role="title") + 22
        S.rect(W / 2 - 36, y, 72, 5, P["band_accent"]); y += 28
        for b in s["body"][:4]: y = S.text(150, y, W - 300, b, (22, 20, 18, 16, 14), P["band_muted"], P["band"], align="c", hmax=62, role="bullet") + 10
        if th.get("closing_action"):
            dest, label = th["closing_action"]
            bw, by = 200.0, min(y + 8, H - 90)
            S.rect(W / 2 - bw / 2, by, bw, 40, P["accent"], r=10, role="cta", link=dest)
            S.text(W / 2 - bw / 2, by + 10, bw, label, 16, P["on_accent"], P["accent"], True, align="c", hmax=22, role="cta")
        S.text(M, H - 34, 520, pdfout._fit(title, 9, 500), 9, P["band_muted"], P["band"], role="foot")
        S.text(W - M - 80, H - 34, 80, f"{i + 1} / {n}", 9, P["band_muted"], P["band"], align="r", role="foot")
        return S
    a = _chrome(S, th, i, n, s, title); mark = len(S.p); y = _eyebrow(S, th, a, s); b = s["body"]
    if k == "statement":
        if a["panel"]: y = _title(S, th, a, s, y); S.text(a["x"], 190, a["w"], b[0] if b else s["head"], (30, 26, 22, 19), a["ink"], a["bg"], False, True, hmax=250, role="bullet"); return S
        y = max(y, 185.0 if len(s["head"]) <= 90 else 150.0)
        y = S.text(a["x"], y, a["w"], s["head"], (48, 42, 36, 31, 26, 22), a["ink"], a["bg"], True, True, hmax=220, role="title") + 16
        S.rect(a["x"], y, 72, 5, P["band_accent"] if st == "poster" else P["accent"]); y += 24
        if b: S.text(a["x"], y, min(a["w"], 720), b[0], (26, 23, 20, 18, 16), a["muted"], a["bg"], hmax=max(40.0, a["b"] - y), role="bullet")
        return S
    y = _title(S, th, a, s, y)
    if a["panel"]: mark = len(S.p)
    if k == "list" or (k in ("cards", "columns", "compare", "steps") and a["w"] < 600 and k != "compare"):
        _list(S, th, a, b[:6], y)
    elif k == "columns":
        half = (len(b[:8]) + 1) // 2; cw = (a["w"] - 36) / 2
        _list(S, th, a, b[:half], y, a["x"], cw, sizes=(24, 21, 19, 17, 15, 14)); _list(S, th, a, b[half:8], y, a["x"] + cw + 36, cw, start=half + 1, sizes=(24, 21, 19, 17, 15, 14))
    elif k in ("cards", "steps"):
        items = [_STEP.sub("", x) for x in b[:5]] if k == "steps" else b[:3]; m = len(items); gap = 18.0; cw = (a["w"] - gap * (m - 1)) / m; ch = min(250.0, a["b"] - y)
        fill = P["soft"] if a["bg"] != P["soft"] else P["card"]
        if st == "poster": fill = P["paper"]
        ink = P["ink"]
        for j, x in enumerate(items):
            cx = a["x"] + j * (cw + gap); S.rect(cx, y, cw, ch, fill, r=min(12, th["radius"] + 4)); S.rect(cx, y, cw, 5, P["accent"])
            S.text(cx + 16, y + 20, cw - 32, f"{j + 1:02d}" if k == "cards" else f"Step {j + 1}", 15, D.on(fill) if D.contrast(P["accent_text"], fill) < 4.5 else P["accent_text"], fill, True, True, role="num")
            S.text(cx + 16, y + 50, cw - 32, x, (24, 21, 19, 17, 15, 13, 12), ink if D.contrast(ink, fill) >= 4.5 else D.on(fill), fill, hmax=ch - 66, role="bullet")
    elif k == "compare":
        left = [x for x in b if _LEFT.match(x)]; right = [x for x in b if not _LEFT.match(x)]
        cw = (a["w"] - 24) / 2; ch = a["b"] - y
        for j, (grp, fill, ink, lab) in enumerate(((left, P["soft"] if a["bg"] != P["soft"] else P["card"], P["ink"], P["muted"]), (right, P["accent"], P["on_accent"], P["on_accent"]))):
            if st == "poster" and j == 0: fill, ink, lab = P["paper"], P["ink"], P["muted"]
            cx = a["x"] + j * (cw + 24); S.rect(cx, y, cw, ch, fill, r=min(12, th["radius"] + 4)); yy = y + 18
            for x in grp[:3]:
                m = re.match(r"^([^:]{2,24}):\s*(.+)$", x)
                if m: yy = S.text(cx + 18, yy, cw - 36, m.group(1).upper(), 10, lab, fill, True, role="eyebrow") + 5; x = m.group(2)
                yy = S.text(cx + 18, yy, cw - 36, x, (22, 20, 18, 16, 14, 13), ink, fill, hmax=max(30.0, (ch - 36) / max(1, len(grp[:3])) - 20), role="bullet") + 12
    elif k == "photo":
        pw = 250.0; S.image(a["x"] + a["w"] - pw, y, pw, min(290.0, a["b"] - y), th["photo"], a["bg"]); _list(S, th, a, b[:4], y, a["x"], a["w"] - pw - 30)
    # a slide with little on it sits a third of the way down its free space, not jammed against the top
    low = max((q["y"] + q["h"] for q in S.p[mark:] if q.get("role") != "foot"), default=a["b"])
    dy = min(96.0, max(0.0, (a["b"] - low) / 3))
    if dy > 6:
        for q in S.p[mark:]:
            if q.get("role") != "foot": q["y"] += dy
    return S


# ------------------------------------------------------------------ self-check
def _lum_ok(fg, bg, size, bold):
    try: return D.contrast(fg, bg) >= (3.0 if size >= 24 or (bold and size >= 18.5) else 4.5)
    except Exception: return False

def under(sc, p):
    """The colour actually behind a text box: the last filled shape drawn before it that covers its middle (else the slide)."""
    cx, cy = p["x"] + p["w"] / 2, p["y"] + min(p["h"], p["size"] * LH) / 2
    if p["align"] == "l": cx = p["x"] + min(p["w"], max((_width(x, p["size"], p["bold"], p["font"]) for x in p["lines"]), default=0)) / 2
    elif p["align"] == "r": cx = p["x"] + p["w"] - min(p["w"], max((_width(x, p["size"], p["bold"], p["font"]) for x in p["lines"]), default=0)) / 2
    bg = sc.get("bg") or p["bg"]
    for q in sc["p"]:
        if q is p: break
        if q["k"] == "rect" and q.get("fill") and q["x"] <= cx <= q["x"] + q["w"] and q["y"] <= cy <= q["y"] + q["h"]: bg = q["fill"]
        elif q["k"] == "oval" and ((cx - q["x"] - q["w"] / 2) / (q["w"] / 2)) ** 2 + ((cy - q["y"] - q["h"] / 2) / (q["h"] / 2)) ** 2 <= 1: bg = q["fill"]
        elif q["k"] == "image" and q["x"] <= cx <= q["x"] + q["w"] and q["y"] <= cy <= q["y"] + q["h"]: bg = None   # text over a photo: never
    return bg

def check(scenes):
    """Design problems in a laid-out deck: [{slide, code, msg}]. Empty means every slide passed. Slides are numbered from 1."""
    out = []; add = lambda i, code, msg: out.append({"slide": i + 1, "code": code, "msg": msg})
    for i, sc in enumerate(scenes):
        W, H = sc.get("w", globals()["W"]), sc.get("h", globals()["H"])   # a scene can be any size (ad creatives, mockups); decks are 960 x 540
        texts = [p for p in sc["p"] if p["k"] == "text"]
        if not any(p["role"] == "title" and p["t"] for p in texts): add(i, "empty", "This slide has no headline.")
        if sum(1 for p in texts if p["role"] == "bullet") > 8: add(i, "dense", "Too many points on one slide.")
        for p in sc["p"]:
            if p.get("role") == "bg": continue
            if p["x"] < -200 or p["y"] < -200 or p["x"] + p["w"] > W + 200 or p["y"] + p["h"] > H + 200: add(i, "off_slide", "A shape sits outside the slide.")
        for p in texts:
            if p["x"] < 0 or p["y"] < 0 or p["x"] + p["w"] > W + 0.5 or p["y"] + p["h"] > H + 0.5: add(i, "off_slide", f"Text runs off the slide: {p['t'][:40]}")
            if p.get("hmax") and p["h"] > p["hmax"] + 0.5: add(i, "overflow", f"Text is too long for its space: {p['t'][:40]}")
            if any(_width(x, p["size"], p["bold"], p["font"]) > p["w"] + 1 for x in p["lines"]): add(i, "overflow", f"A line is wider than its box: {p['t'][:40]}")
            if JUNK.search(p["t"]): add(i, "junk", f"Leftover filler text: {p['t'][:40]}")
            if p["size"] < (5.5 if p["role"] == "mini" else 9 if p["role"] == "foot" else 10 if p["role"] in ("eyebrow", "num") else 12): add(i, "tiny", f"Type is too small to read: {p['t'][:40]}")
            bg = under(sc, p)
            if bg is None: add(i, "contrast", f"Text sits on top of a picture: {p['t'][:40]}")
            elif not _lum_ok(p["colour"], bg, p["size"], p["bold"]): add(i, "contrast", f"Text is hard to read against its background: {p['t'][:40]}")
        body = [p for p in texts if p["role"] in ("title", "bullet")]
        for x in range(len(body)):
            for y in range(x + 1, len(body)):
                a, b = body[x], body[y]
                ow = min(a["x"] + a["w"], b["x"] + b["w"]) - max(a["x"], b["x"]); oh = min(a["y"] + a["h"], b["y"] + b["h"]) - max(a["y"], b["y"])
                if ow > 2 and oh > 2: add(i, "overlap", f"Two pieces of text overlap: {a['t'][:30]} / {b['t'][:30]}")
        for p in sc["p"]:
            if p["k"] == "image" and not Path(p["path"]).is_file(): add(i, "image", "A picture is missing.")
    return out


# ------------------------------------------------------------------ build (layout + repair)
def _split(s):
    """A slide whose points do not fit becomes two: the same headline, the rest of the points, marked as continued."""
    b = s["body"]; half = (len(b) + 1) // 2
    return [dict(s, body=b[:half]), dict(s, body=b[half:], head=(s["head"] + " (continued)")[:140], notes="")]

def build(slides, title, username=None, style=None, nonce=0, avoid=(), topic=""):
    """Lay the deck out and repair it. Returns {scenes, theme, slides (as drawn), issues (what is left), fixed (what was repaired)}."""
    S = norm(slides); title = re.sub(r"\s+", " ", str(title or "")).strip() or "Slides"
    try:   # upgrade round D: the member's own writing rules (no emojis, words they never use) hold on slides too
        from . import member_style as _ms
        _r = _ms.rules(username) if username else None
        if _r and _ms.any_rule(_r): S = norm([dict(s, head=_ms.apply(s["head"], _r), body=[_ms.apply(x, _r) for x in s["body"]]) for s in S]); title = _ms.apply(title, _r) or title
    except Exception: pass
    th = theme(title, topic or " ".join(x["head"] for x in S[:3]), username, style, nonce, avoid)
    if len(S) >= 3:
        th["closing_action"] = deck_action.resolve(username, S[-1])
    fixed = []
    capped = []   # no layout draws more than a handful of points, so a longer slide continues on the next one: nothing is ever left off
    for i, s in enumerate(S):
        cap = 3 if i == 0 else 4 if (i == len(S) - 1 and len(S) > 2) else 6
        chunks = [s["body"][j:j + cap] for j in range(0, len(s["body"]), cap)] or [[]]
        capped.append(dict(s, body=chunks[0]))
        for c in chunks[1:]: capped.append(dict(s, body=c, head=(s["head"] + " (continued)")[:140], notes="", beat=s["beat"] if i else ""))
        if len(chunks) > 1: fixed.append({"slide": i + 1, "fix": "continued on the next slide"})
    S = capped
    for _ in range(4):   # each pass can only shorten the work left: split an overloaded slide, drop a missing picture
        photo_left = 2 if th.get("photo") and Path(str(th["photo"])).is_file() else 0
        if th.get("photo") and not photo_left: th["photo"] = None
        if th.get("logo") and not Path(str(th["logo"])).is_file(): th["logo"] = None
        scenes = []; n = len(S)
        for i, s in enumerate(S):
            k = kind(i, n, s, photo_left)
            if k == "photo": photo_left -= 1
            sc = _draw(th, s, i, n, title, k); scenes.append({"p": sc.p, "kind": k, "notes": s["notes"], "bg": sc.bg, "head": s["head"], "body": s["body"], "beat": s["beat"]})
        issues = check(scenes)
        bad = sorted({x["slide"] - 1 for x in issues if x["code"] in ("overflow", "dense", "overlap", "off_slide")}, reverse=True)
        todo = [i for i in bad if len(S[i]["body"]) >= 2 and 0 < i and len(S) < 60]
        if not todo: break
        for i in todo: S[i:i + 1] = _split(S[i]); fixed.append({"slide": i + 1, "fix": "split into two slides"})
    for sc in scenes:   # weak contrast: swap in black or white, whichever reads better on that background
        for p in sc["p"]:
            if p["k"] != "text": continue
            bg = under(sc, p)
            if bg and not _lum_ok(p["colour"], bg, p["size"], p["bold"]): p["colour"] = D.on(bg); p["bg"] = bg; fixed.append({"slide": scenes.index(sc) + 1, "fix": "text colour"})
    return {"scenes": scenes, "theme": th, "slides": S, "title": title, "issues": check(scenes), "fixed": fixed}


# ------------------------------------------------------------------ how alike two decks look
def signature(deck):
    th = deck["theme"]; h, l, s = colorsys.rgb_to_hls(*D._rgb(th["P"]["accent"]))
    mix = {}
    for sc in deck["scenes"]: mix[sc["kind"]] = mix.get(sc["kind"], 0) + 1
    return {"style": th["style"], "mode": th["mode"], "hue": round(h * 360), "sat": round(s, 2), "head": th["head_font"], "paper": th["P"]["paper"], "mix": mix}

def similarity(a, b):
    """0 (nothing alike) to 1 (the same look). Weights: deck style 0.35, colour 0.30, typeface 0.15, light/dark 0.10, layout mix 0.10.
    SIMILAR_MAX is 0.6: two decks can share a layout mix, a mode and a typeface (0.35) and still read as different, but sharing the deck
    style AND the colour (0.65), or the style plus type and mode (0.60), reads as the same template with the words swapped."""
    hue = abs(a["hue"] - b["hue"]) % 360; hue = min(hue, 360 - hue)
    grey = a["sat"] < 0.12 and b["sat"] < 0.12
    colour = 1.0 if grey else max(0.0, 1 - hue / 60.0)
    keys = set(a["mix"]) | set(b["mix"]); na = sum(a["mix"].values()) or 1; nb = sum(b["mix"].values()) or 1
    mix = 1 - sum(abs(a["mix"].get(k, 0) / na - b["mix"].get(k, 0) / nb) for k in keys) / 2
    return round(0.35 * (a["style"] == b["style"]) + 0.30 * colour + 0.15 * (a["head"] == b["head"]) + 0.10 * (a["mode"] == b["mode"]) + 0.10 * mix, 3)


def geometry(deck):
    """One fingerprint per slide of WHERE things sit (not what they say or their colour)."""
    return [hashlib.md5(repr(sorted((p["k"], p.get("role"), round(p["x"] / 8), round(p["y"] / 8), round(p["w"] / 8)) for p in sc["p"] if p.get("role") not in ("bg", "foot"))).encode()).hexdigest()[:10]
            for sc in deck["scenes"]]

def layout_change(a, b):
    """Share of slides (0..1) laid out differently between two geometry() lists."""
    n = max(len(a), len(b)) or 1
    return round(sum(1 for i in range(n) if i >= len(a) or i >= len(b) or a[i] != b[i]) / n, 3)


# ------------------------------------------------------------------ pictures (one clean JPEG per use, shared by every output)
def _jpeg(path, w, h, bg, contain, px=2.0):
    from PIL import Image, ImageOps
    im = Image.open(path); im = ImageOps.exif_transpose(im)
    tw, th_ = max(8, int(w * px)), max(8, int(h * px))
    canvas = Image.new("RGB", (tw, th_), tuple(round(v * 255) for v in D._rgb(bg)))
    if im.mode not in ("RGB", "RGBA"): im = im.convert("RGBA")
    im = ImageOps.contain(im, (tw, th_)) if contain else ImageOps.fit(im, (tw, th_))
    off = ((tw - im.width) // 2, (th_ - im.height) // 2)
    canvas.paste(im, off, im if im.mode == "RGBA" else None)
    b = io.BytesIO(); canvas.save(b, "JPEG", quality=86); return b.getvalue(), tw, th_

def _pics(scenes):
    cache = {}
    for sc in scenes:
        for p in sc["p"]:
            if p["k"] != "image": continue
            key = (p["path"], round(p["w"]), round(p["h"]), p["bg"], p["contain"])
            if key not in cache:
                try: cache[key] = _jpeg(p["path"], p["w"], p["h"], p["bg"], p["contain"])
                except Exception: cache[key] = None
            p["_pic"] = cache[key]
    return scenes


# ------------------------------------------------------------------ PowerPoint
def to_pptx(deck, footer=""):
    from . import design_system
    from pptx import Presentation
    from pptx.util import Pt, Emu
    from pptx.dml.color import RGBColor
    from pptx.enum.shapes import MSO_SHAPE
    from pptx.enum.text import PP_ALIGN, MSO_ANCHOR, MSO_AUTO_SIZE
    E = lambda v: Emu(int(round(v * 12700))); rgb = lambda h: RGBColor.from_string(h.lstrip("#").upper())
    first = (deck["scenes"] or [{}])[0]
    prs = Presentation(); prs.slide_width, prs.slide_height = E(first.get("w", W)), E(first.get("h", H))
    for sc in _pics(deck["scenes"]):
        # "Title Only" layout: the headline goes in the slide's real title, so the deck has an outline and screen readers can name each slide
        sl = prs.slides.add_slide(prs.slide_layouts[5]); bg = sl.background.fill; bg.solid(); bg.fore_color.rgb = rgb(sc["bg"])
        title = sl.shapes.title; tree = sl.shapes._spTree
        for p in sc["p"]:
            if p.get("role") == "bg": continue
            if p["k"] in ("rect", "oval"):
                rounded = p["k"] == "rect" and p.get("r")
                sh = sl.shapes.add_shape(MSO_SHAPE.OVAL if p["k"] == "oval" else MSO_SHAPE.ROUNDED_RECTANGLE if rounded else MSO_SHAPE.RECTANGLE, E(p["x"]), E(p["y"]), E(p["w"]), E(p["h"]))
                if rounded: sh.adjustments[0] = min(0.5, p["r"] / max(1.0, min(p["w"], p["h"])))
                if p.get("fill"): sh.fill.solid(); sh.fill.fore_color.rgb = rgb(p["fill"])
                else: sh.fill.background()
                if p.get("line"): sh.line.color.rgb = rgb(p["line"]); sh.line.width = Pt(1.25)
                else: sh.line.fill.background()
                sh.shadow.inherit = False
                if p.get("role") == "cta" and deck_action.destination(p.get("link")):
                    sh.click_action.hyperlink.address = p["link"]
            elif p["k"] == "image" and p.get("_pic"):
                sl.shapes.add_picture(io.BytesIO(p["_pic"][0]), E(p["x"]), E(p["y"]), E(p["w"]), E(p["h"]))
            elif p["k"] == "text":
                if p.get("role") == "title" and title is not None:
                    tb, title = title, None; tb.left, tb.top, tb.width, tb.height = E(p["x"]), E(p["y"]), E(p["w"] + 2), E(p["h"])
                    tree.remove(tb._element); tree.append(tb._element)             # drawn in order, like every other shape
                else: tb = sl.shapes.add_textbox(E(p["x"]), E(p["y"]), E(p["w"] + 2), E(p["h"]))
                tf = tb.text_frame; tf.word_wrap = True; tf.auto_size = MSO_AUTO_SIZE.NONE; tf.vertical_anchor = MSO_ANCHOR.TOP
                for m in ("margin_left", "margin_right", "margin_top", "margin_bottom"): setattr(tf, m, 0)
                para = tf.paragraphs[0]; para.line_spacing = Pt(p["size"] * LH); para.alignment = {"l": PP_ALIGN.LEFT, "c": PP_ALIGN.CENTER, "r": PP_ALIGN.RIGHT}[p["align"]]
                # Preserve editable text and the actual family name. Keep room for
                # substitutions when the recipient has no copy of the typeface.
                face = brand_fonts.face(p.get("web_font"), bool(p["bold"]))
                size = p["size"]
                lines = p["lines"] or [p["t"]]
                # Substituting a wider font can cause a *second* wrap inside
                # a measured line. A fixed-height frame then covers the next
                # text box. Budget for a wider bundled sans as well as the
                # chosen face and preserve the approved breaks explicitly.
                intact = " ".join(lines) == " ".join(p["t"].split())
                reserve = brand_fonts.face(design_system.PAIR["modern"][1], bool(p["bold"])) if face and intact else None
                if reserve and lines and all(face.width(line, size) and reserve.width(line, size) for line in lines):
                    widest = max(font.width(line, size) for line in lines for font in (face, reserve))
                    size *= min(1, p["w"] * .96 / widest)
                    if deck.get("slides"):
                        # In a presentation the editable outline must match
                        # the HTML headings verbatim for search, accessibility
                        # and copy/paste. Let the viewer wrap the fitted run.
                        lines = [p["t"]]
                    else:
                        # Fixed artwork uses the same line breaks as its PNG.
                        tf.word_wrap = False
                else:
                    # Keep native wrapping for unsupported scripts and words
                    # the layout engine split. Never edit their spelling.
                    lines = [p["t"]]
                for i, line in enumerate(lines):
                    if i:
                        para.add_line_break()
                    r = para.add_run()
                    r.text = line
                    f = r.font
                    f.size = Pt(size)
                    f.bold = bool(p["bold"])
                    f.color.rgb = rgb(p["colour"])
                    f.name = face.family if face else p["font"]
                if p.get("role") == "cta":
                    target = _action(sc)
                    if target:
                        tb.click_action.hyperlink.address = target["link"]
        if title is not None: tree.remove(title._element)                          # no headline on this slide: no empty placeholder left behind
        notes = "\n\n".join(x for x in (sc.get("notes"), footer) if x)
        if notes: sl.notes_slide.notes_text_frame.text = notes
    b = io.BytesIO(); prs.save(b); return b.getvalue()


# ------------------------------------------------------------------ PDF (matching embedded faces with portable fallbacks)
def _c(hx): return b"%.3f %.3f %.3f" % D._rgb(hx)
def _path_round(x, y, w, h, r):
    r = min(r, w / 2, h / 2); k = r * 0.5523
    pts = [("m", x + r, y), ("l", x + w - r, y), ("c", x + w - r + k, y, x + w, y + r - k, x + w, y + r), ("l", x + w, y + h - r), ("c", x + w, y + h - r + k, x + w - r + k, y + h, x + w - r, y + h),
           ("l", x + r, y + h), ("c", x + r - k, y + h, x, y + h - r + k, x, y + h - r), ("l", x, y + r), ("c", x, y + r - k, x + r - k, y, x + r, y)]
    return b" ".join((b" ".join(b"%.2f" % v for v in t[1:]) + b" " + t[0].encode()) for t in pts) + b" h"

def to_pdf(deck):
    pages, images = [], []
    # Resources belong to this document. The shared font cache only holds
    # public typeface data, never text or content from the workspace.
    resources = {}
    for sc in _pics(deck["scenes"]):
        ops = []; used = []; links = []; W, H = sc.get("w", globals()["W"]), sc.get("h", globals()["H"])
        for p in sc["p"]:
            y = H - p["y"] - p["h"]   # PDF origin is bottom-left
            if p.get("link"): links.append((p["x"], y, p["w"], p["h"], p["link"]))
            if p["k"] == "rect":
                shape = _path_round(p["x"], y, p["w"], p["h"], p["r"]) if p.get("r") else b"%.2f %.2f %.2f %.2f re" % (p["x"], y, p["w"], p["h"])
                if p.get("fill"): ops.append(_c(p["fill"]) + b" rg " + shape + b" f")
                if p.get("line"): ops.append(_c(p["line"]) + b" RG 1.25 w " + shape + b" S")
            elif p["k"] == "oval":
                ops.append(_c(p["fill"]) + b" rg " + _path_round(p["x"], y, p["w"], p["h"], min(p["w"], p["h"]) / 2) + b" f")
            elif p["k"] == "image" and p.get("_pic"):
                if p["_pic"] not in images: images.append(p["_pic"])
                k = images.index(p["_pic"]); used.append(k)
                ops.append(b"q %.2f 0 0 %.2f %.2f %.2f cm /Im%d Do Q" % (p["w"], p["h"], p["x"], y, k))
            elif p["k"] == "text":
                face = brand_fonts.face(p.get("web_font"), bool(p["bold"]))
                fallback = (b"Times-Bold" if p["bold"] else b"Times-Roman") if p["serif"] else (
                    b"Helvetica-Bold" if p["bold"] else b"Helvetica")
                for j, ln in enumerate(p["lines"]):
                    actual = face.width(ln, p["size"]) if face else 0
                    # Use the very same measured width and baseline as the SVG.
                    # Unsupported glyphs use the existing portable character map.
                    if actual:
                        lw = _width(ln, p["size"], p["bold"], p["font"])
                        scale = 100 * lw / actual
                        raw = ln.encode("cp1252").replace(b"\\", b"\\\\").replace(b"(", b"\\(").replace(b")", b"\\)")
                        key = face.name
                    else:
                        lw = pdfout._w(ln, p["size"], p["bold"]) * (0.93 if p["serif"] else 1.0)
                        scale, raw, key = 100, pdfout._esc(ln), fallback
                    if key not in resources:
                        resources[key] = (b"F%d" % (len(resources)+1), face if actual else None)
                    fn = resources[key][0]
                    x = p["x"] if p["align"] == "l" else p["x"] + (p["w"] - lw) / (2 if p["align"] == "c" else 1)
                    base = H - (p["y"] + p["size"] * 0.93 + j * p["size"] * LH)
                    ops.append(b"BT " + _c(p["colour"]) + b" rg /" + fn + b" %.1f Tf %.3f Tz %.2f %.2f Td (" % (p["size"], scale, x, base) + raw + b") Tj ET")
        pages.append((ops, sorted(set(used)), W, H, links))
    objs = [None, b"<< /Type /Catalog /Pages 2 0 R >>", None]
    fonts = []
    for key, (tag, face) in resources.items():
        if face:
            ref = face.add_pdf(objs)
        else:
            ref = len(objs)
            objs.append(b"<< /Type /Font /Subtype /Type1 /BaseFont /%s /Encoding /WinAnsiEncoding >>" % key)
        fonts.append(b"/%s %d 0 R" % (tag, ref))
    im_obj = []
    for data, w, h in images:
        objs.append(b"<< /Type /XObject /Subtype /Image /Width %d /Height %d /ColorSpace /DeviceRGB /BitsPerComponent 8 /Filter /DCTDecode /Length %d >>\nstream\n" % (w, h, len(data)) + data + b"\nendstream")
        im_obj.append(len(objs) - 1)
    kids = []
    for ops, used, W, H, links in pages:
        raw = zlib.compress(b"\n".join(ops))
        objs.append(b"<< /Length %d /Filter /FlateDecode >>\nstream\n" % len(raw) + raw + b"\nendstream"); content = len(objs) - 1
        xo = b" /XObject << " + b" ".join(b"/Im%d %d 0 R" % (k, im_obj[k]) for k in used) + b" >>" if used else b""
        annots = []
        for x, y, w, h, uri in links:
            objs.append(b"<< /Type /Annot /Subtype /Link /Rect [%.2f %.2f %.2f %.2f] /Border [0 0 0] /A << /S /URI /URI (%s) >> >>" % (x, y, x + w, y + h, pdfout._pdf_uri(uri)))
            annots.append(len(objs) - 1)
        extra = (b" /Annots [" + b" ".join(b"%d 0 R" % a for a in annots) + b"]") if annots else b""
        objs.append(b"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 %.2f %.2f] /Resources << /Font << %s >>%s >> /Contents %d 0 R%s >>" % (W, H, b" ".join(fonts), xo, content, extra))
        kids.append(len(objs) - 1)
    objs[2] = b"<< /Type /Pages /Kids [" + b" ".join(b"%d 0 R" % k for k in kids) + b"] /Count %d >>" % len(kids)
    out = bytearray(b"%PDF-1.4\n%\xe2\xe3\xcf\xd3\n"); offs = [0]
    for i in range(1, len(objs)):
        offs.append(len(out)); out += b"%d 0 obj\n" % i + objs[i] + b"\nendobj\n"
    xref = len(out)
    out += b"xref\n0 %d\n0000000000 65535 f \n" % len(objs) + b"".join(b"%010d 00000 n \n" % o for o in offs[1:])
    out += b"trailer\n<< /Size %d /Root 1 0 R /Info << /Producer (MBang AI) >> >>\nstartxref\n%d\n%%%%EOF\n" % (len(objs), xref)
    return bytes(out)


# ------------------------------------------------------------------ browser deck / previews (SVG of the same shapes)
def _e(s): return str(s).replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;").replace('"', "&quot;")
_CSS_FONT = {"Georgia": "Georgia,'Times New Roman',serif", "Arial": "Arial,Helvetica,sans-serif", "Trebuchet MS": "'Trebuchet MS',Arial,sans-serif"}
def slide_svg(sc, pictures=True, fonts=None):
    """fonts: {scene font name: css font-family} to draw with other faces (the PNG renderer embeds its own). Every line carries its
    measured width (textLength), so whatever typeface the viewer has, a line can never run past the box the check approved."""
    W, H = sc.get("w", globals()["W"]), sc.get("h", globals()["H"]); css = dict(_CSS_FONT, **(fonts or {}))
    def span(p, x, j, ln):
        lw = _width(ln, p["size"], p["bold"], p["font"])
        fit = f' textLength="{lw:.1f}" lengthAdjust="spacingAndGlyphs"' if lw >= 4 and len(ln) > 1 else ""
        return f'<tspan x="{x:.1f}" y="{p["y"] + p["size"] * 0.93 + j * p["size"] * LH:.1f}"{fit}>{_e(ln)}</tspan>'
    o = [f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {W:g} {H:g}" role="img">']
    for p in sc["p"]:
        if p["k"] == "rect":
            o.append(f'<rect x="{p["x"]:.1f}" y="{p["y"]:.1f}" width="{p["w"]:.1f}" height="{p["h"]:.1f}" rx="{p.get("r") or 0:.1f}" fill="{p.get("fill") or "none"}"'
                     + (f' stroke="{p["line"]}" stroke-width="1.25"' if p.get("line") else "") + "/>")
        elif p["k"] == "oval":
            o.append(f'<ellipse cx="{p["x"] + p["w"] / 2:.1f}" cy="{p["y"] + p["h"] / 2:.1f}" rx="{p["w"] / 2:.1f}" ry="{p["h"] / 2:.1f}" fill="{p["fill"]}"/>')
        elif p["k"] == "image":
            if pictures and p.get("_pic"):
                o.append(f'<image x="{p["x"]:.1f}" y="{p["y"]:.1f}" width="{p["w"]:.1f}" height="{p["h"]:.1f}" preserveAspectRatio="none" href="data:image/jpeg;base64,{base64.b64encode(p["_pic"][0]).decode()}"/>')
            else: o.append(f'<rect x="{p["x"]:.1f}" y="{p["y"]:.1f}" width="{p["w"]:.1f}" height="{p["h"]:.1f}" fill="{p["bg"]}"/>')
        elif p["k"] == "text":
            anchor = {"l": "start", "c": "middle", "r": "end"}[p["align"]]; x = p["x"] + (0 if p["align"] == "l" else p["w"] / 2 if p["align"] == "c" else p["w"])
            o.append(f'<text font-family="{css.get(p.get("web_font"), css.get(p["font"], css["Arial"]))}" font-size="{p["size"]:g}" font-weight="{700 if p["bold"] else 400}" fill="{p["colour"]}" text-anchor="{anchor}">'
                     + "".join(span(p, x, j, ln) for j, ln in enumerate(p["lines"])) + "</text>")
    return "".join(o) + "</svg>"


# ------------------------------------------------------------------ PNG (ad creatives, mockups): the same shapes as a picture
_PNG_FONTS = {"Arial": ("inter", "mbsans"), "Trebuchet MS": ("inter", "mbsans"), "Georgia": ("sourceserif", "mbserif")}   # self-hosted faces, so a picture looks the same on every machine

def _web_fonts(scenes):
    """Embed only the required bundled fonts. Never insert user text into CSS."""
    from . import design_system as DS
    used = {p.get("web_font") or p.get("font") for sc in scenes for p in sc["p"] if p["k"] == "text"}
    choices = {key: val for key, val in _PNG_FONTS.items() if key in used}
    for fid in used.intersection(DS.FONTS):
        choices[fid] = (fid, "mb" + fid)
    fonts, rules = {}, set()
    for key, (fid, family) in choices.items():
        uri = D._font_uri(fid)
        if uri:
            rules.add(f"@font-face{{font-family:{family};src:url({uri}) format('woff2');font-weight:100 900}}")
            fonts[key] = f"{family},Arial,Helvetica,sans-serif"
    return "".join(sorted(rules)), fonts


def _png_browser(scenes, scale):
    from playwright.sync_api import sync_playwright
    from . import inhouse_ad as I
    faces, fonts = _web_fonts(scenes)
    out = []
    with sync_playwright() as pw:
        br = I._browser(pw)
        try:
            for sc in scenes:
                w, h = int(round(sc.get("w", W) * scale)), int(round(sc.get("h", H) * scale))
                pg = br.new_page(viewport={"width": w, "height": h}, device_scale_factor=1)
                pg.set_content(f"<!doctype html><html><head><style>{faces}html,body{{margin:0;background:#fff}}svg{{display:block;width:{w}px;height:{h}px}}</style></head><body>{slide_svg(sc, fonts=fonts)}</body></html>", wait_until="load")
                pg.evaluate("async () => { await document.fonts.ready; }")
                out.append(pg.screenshot(type="png", clip={"x": 0, "y": 0, "width": w, "height": h})); pg.close()
        finally: br.close()
    return out

def _png_plain(sc, scale):
    """No browser on this machine: the same shapes drawn by the plain layout renderer. Plainer letters, same layout."""
    from . import inhouse_basic
    return inhouse_basic.scene_png(sc, scale, rgb=D._rgb, measure=_width, lh=LH, w0=W, h0=H)

def to_pngs(scenes, scale=2.0, browser=True):
    """One PNG per scene. Returns (list of PNG bytes, how: "browser" | "plain")."""
    scenes = _pics(scenes)
    if browser:
        try:
            from . import inhouse_ad as I
            if I.chrome_ok(): return _png_browser(scenes, scale), "browser"
        except Exception as e:
            from . import swallowed; swallowed.note("deck_design.png_browser", e)
    return [_png_plain(sc, scale) for sc in scenes], "plain"

def _action(scene):
    return next((p for p in scene["p"] if p.get("role") == "cta" and p["k"] == "rect"
                 and deck_action.destination(p.get("link"))), None)


def _action_overlay(scene):
    button = _action(scene)
    if not button:
        return ""
    label = next((p["t"] for p in scene["p"] if p.get("role") == "cta" and p["k"] == "text"), "View details")
    coords = f'left:{button["x"]/W:.5%};top:{button["y"]/H:.5%};width:{button["w"]/W:.5%};height:{button["h"]/H:.5%}'
    return (f'<a class="deck-action" href="{_e(button["link"])}" rel="noopener noreferrer" '
            f'aria-label="{_e(label)}" style="{coords}"></a>')


def to_html(deck, footer=""):
    scenes = _pics(deck["scenes"]); n = len(scenes); t = _e(deck["title"])
    words = lambda sc: f'<div class="sr"><h2>{_e(sc.get("head") or "")}</h2><ul>' + "".join(f"<li>{_e(x)}</li>" for x in sc.get("body") or []) + "</ul></div>"   # the slide's words for screen readers and copy/paste
    faces, fonts = _web_fonts(scenes)
    cards = "".join(f'<section class="s" aria-label="Slide {i + 1} of {n}"><div class="f"><div aria-hidden="true">{slide_svg(sc, fonts=fonts)}</div>{_action_overlay(sc)}</div>{words(sc)}' + (f'<aside><b>Speaker notes</b> {_e(sc["notes"])}</aside>' if sc.get("notes") else "") + "</section>" for i, sc in enumerate(scenes))
    css = (".sr{position:absolute;width:1px;height:1px;overflow:hidden;clip:rect(0 0 0 0);white-space:nowrap}" "body{margin:0;background:#e9e6df;font:15px/1.5 -apple-system,'Segoe UI',Helvetica,Arial,sans-serif;color:#16181d}.top{text-align:center;font-size:13px;color:#555;margin:18px 12px 0}"
           ".s{width:min(1100px,94vw);margin:22px auto}.f{position:relative;aspect-ratio:16/9;border-radius:10px;overflow:hidden;box-shadow:0 8px 30px rgba(0,0,0,.14);background:#fff}.f>div{height:100%}.deck-action{position:absolute}.deck-action:focus-visible{outline:3px solid currentColor;box-shadow:0 0 0 6px #fff}.f svg{display:block;width:100%;height:100%}"
           "aside{margin:8px 4px 0;font-size:13px;color:#555}@media print{@page{size:13.333in 7.5in;margin:0}body{background:#fff}.top,aside{display:none}.s{width:13.333in;margin:0;break-after:page}.f{border-radius:0;box-shadow:none}}")
    return (f'<!doctype html><html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><title>{t} · slides</title><style>{faces}{css}</style></head>'
            f'<body><p class="top">{t} · {n} slides' + (f" · {_e(footer)}, check before you present" if footer else "") + f" · Print to save as PDF</p>{cards}</body></html>")


# ------------------------------------------------------------------ files, versions, the member's recent styles
def _recent_file(username):
    from .agent_memory import scope_dir
    return scope_dir("deck_design") / (hashlib.sha256(str(username).encode()).hexdigest()[:24] + ".json")

def recent(username):
    if not username: return []
    try: return [x for x in json.loads(_recent_file(username).read_text(encoding="utf-8")) if isinstance(x, dict)][-8:]
    except Exception: return []

def _remember(username, key, sig):
    if not username: return
    try:
        rows = [x for x in recent(username) if x.get("key") != key] + [{"key": key, "sig": sig, "ts": time.time()}]
        _recent_file(username).write_text(json.dumps(rows[-8:]), encoding="utf-8")
    except Exception: pass

# ------------------------------------------------------------------ decks made for different members must not look alike
# Evening round 15 Dec, item 9: of 12 decks made for 12 different DEMO members, 10 of the 66 pairs scored over 0.6 on similarity().
# Each member's look was picked from their own inputs alone, and with 8 deck styles 12 members must share some. The fix: the LOOK of
# the last decks made on the platform (style, colour angle, typeface, light / dark; never a word of content, never who made it) is
# kept in one short list, and a new deck takes the first of its own candidate looks that stays clear of all of them.
LOOKS_KEPT = 16                            # how many recent looks a new deck is kept apart from
APART_MAX = 0.55                           # a candidate must score at or under this against each (layout mix counted as identical)
APART_NONCES = 6                           # how many of the member's alternative palettes are tried
_LOOKS_READY = False

def _looks_table():
    global _LOOKS_READY
    from . import tenancy
    if not _LOOKS_READY:
        tenancy.reg_exec("CREATE TABLE IF NOT EXISTS deck_looks(id INTEGER PRIMARY KEY AUTOINCREMENT, ts REAL, sig TEXT)", write=True); _LOOKS_READY = True
    return tenancy

def looks(n=LOOKS_KEPT):
    """The looks of the last n first-version decks made on this platform, oldest first. [] when the list can't be read."""
    try:
        rows = _looks_table().reg_exec("SELECT sig FROM deck_looks ORDER BY id DESC LIMIT ?", (int(n),))
        out = [json.loads(r["sig"]) for r in rows]
        return [x for x in reversed(out) if isinstance(x, dict) and "style" in x and "hue" in x]
    except Exception: return []

def look_add(sig):
    try:
        t = _looks_table()
        keep = {k: sig.get(k) for k in ("style", "mode", "hue", "sat", "head", "mix")}
        t.reg_exec("INSERT INTO deck_looks(ts, sig) VALUES(?,?)", (time.time(), json.dumps(keep)), write=True)
        t.reg_exec("DELETE FROM deck_looks WHERE id <= (SELECT MAX(id) FROM deck_looks) - ?", (LOOKS_KEPT * 4,), write=True)
    except Exception: pass

def _theme_sig(th):
    h, l, s = colorsys.rgb_to_hls(*D._rgb(th["P"]["accent"]))
    return {"style": th["style"], "mode": th["mode"], "hue": round(h * 360), "sat": round(s, 2), "head": th["head_font"], "mix": {}}

def _closest(sig, others):
    """The highest similarity of this look to any of the others, with the layout mix counted as identical (it is, for two decks of one kind)."""
    return max((similarity({**sig, "mix": o.get("mix") or {}}, o) for o in others), default=0.0)

def apart(title, username, avoid=(), others=None):
    """(style, nonce) for a new deck: the member's own default look when it is clear of the recent decks, else the first of their
    alternatives that is, else the one furthest from them. (None, 0) = the default look."""
    others = looks() if others is None else list(others)
    if not others: return None, 0
    try:
        base = theme(title, "", username, avoid=avoid)
        if _closest(_theme_sig(base), others) <= APART_MAX: return None, 0
        best = (_closest(_theme_sig(base), others), None, 0)
        for nonce in range(APART_NONCES):
            first = theme(title, "", username, nonce=nonce, avoid=avoid)["style"]
            order = [first] + [s for s in sorted(STYLES, key=lambda s: _seed(title, username, nonce, s)) if s != first and s not in set(avoid)]
            for s in order:
                c = _closest(_theme_sig(theme(title, "", username, style=s, nonce=nonce)), others)
                if c <= APART_MAX: return s, nonce
                if c < best[0]: best = (c, s, nonce)
        return best[1], best[2]
    except Exception:
        return None, 0


def _state(d):
    try: return json.loads((Path(d) / "design.json").read_text(encoding="utf-8"))
    except Exception: return None

def _save_version(d, deck, footer, username, st=None):
    d = Path(d); st = st or {"versions": [], "slides": None}
    files = {"deck.pptx": to_pptx(deck, footer), "deck.pdf": to_pdf(deck), "deck.html": to_html(deck, footer).encode("utf-8")}
    n = (max([v["n"] for v in st["versions"]], default=0)) + 1
    for name, data in files.items():
        (d / name).write_bytes(data); (d / f"v{n}-{name}").write_bytes(data)
    sig = signature(deck)
    st["versions"].append({"n": n, "style": deck["theme"]["style"], "nonce": deck["theme"]["nonce"], "ts": time.time(), "sig": sig, "geo": geometry(deck)})
    st["versions"] = st["versions"][-12:]; st["current"] = n; st["footer"] = footer; st["title"] = deck["title"]; st["username"] = username
    (d / "design.json").write_text(json.dumps(st, default=str), encoding="utf-8")
    return n, sig

def write(d, slides, title, footer="", username=None, key=""):
    """First version of a deck's files in folder d. Returns {pptx, pdf, html, style, slides, checked, fixed}; raises when the deck does not
    pass its own check, so the caller can fall back to the plain renderer."""
    username = username or MEMBER.get()
    avoid = [x["sig"]["style"] for x in recent(username)[-5:] if isinstance(x.get("sig"), dict)]
    style, nonce = apart(title, username, avoid)
    deck = build(slides, title, username, style=style, nonce=nonce, avoid=avoid)
    if deck["issues"] and (style or nonce): deck = build(slides, title, username, avoid=avoid)   # the look picked for distance does not fit these slides: the member's default look
    if deck["issues"]: raise ValueError("deck design check failed: " + "; ".join(f"{x['slide']}:{x['code']}" for x in deck["issues"][:6]))
    from . import member_context
    st = {"versions": [], "slides": slides, "source_title": title, "for_client": member_context.FOR_CLIENT.get()}
    n, sig = _save_version(d, deck, footer, username, st)
    _remember(username, key or Path(d).name, sig); look_add(sig)
    return {"pptx": "deck.pptx", "pdf": "deck.pdf", "html": "deck.html", "style": deck["theme"]["style"], "style_name": STYLES[deck["theme"]["style"]][0], "slides": len(deck["scenes"]),
            "checked": True, "fixed": len(deck["fixed"]), "version": n, "design": True}

def _rebuild(st, style, nonce):
    from . import member_context as mc
    user, cid = st.get("username"), st.get("for_client")
    with mc.for_saved_client(user, cid):
        return build(st["slides"], st.get("source_title") or st.get("title"), user, style=style, nonce=nonce)


def options(d, count=3):
    """Three other ways this deck could look: each a different style, with a preview of its cover and one content slide."""
    st = _state(d)
    if not st or not st.get("slides"): return None
    cur = next((v for v in st["versions"] if v["n"] == st.get("current")), st["versions"][-1])
    seen = [v["style"] for v in st["versions"]]
    order = sorted((s for s in STYLES if s != cur["style"]), key=lambda s: (s in seen, _seed(st.get("source_title"), s)))
    out = []
    for s in order[:count]:
        deck = _rebuild(st, s, cur.get("nonce", 0))
        if deck["issues"]: continue
        sc = _pics(deck["scenes"]); body = next((x for x in sc[1:] if x["kind"] not in ("close",)), sc[0])
        out.append({"style": s, "name": STYLES[s][0], "about": STYLES[s][1], "cover": slide_svg(sc[0]), "inside": slide_svg(body),
                    "difference": round(1 - similarity(signature(deck), cur["sig"]), 2)})
    return {"current": {"style": cur["style"], "name": STYLES[cur["style"]][0], "version": cur["n"]}, "options": out,
            "versions": [{"n": v["n"], "name": STYLES.get(v["style"], (v["style"],))[0], "ts": v["ts"], "current": v["n"] == st.get("current")} for v in st["versions"]]}

def restyle(d, style=None, key=""):
    """The same words in a different design, saved as a new version (earlier ones are kept). style None = the next unused style."""
    st = _state(d)
    if not st or not st.get("slides"): raise KeyError("no design for this deck")
    cur = next((v for v in st["versions"] if v["n"] == st.get("current")), st["versions"][-1])
    seen = [v["style"] for v in st["versions"]]
    if style not in STYLES: style = next((s for s in sorted(STYLES, key=lambda s: _seed(st.get("source_title"), s)) if s not in seen), None) or next(s for s in STYLES if s != cur["style"])
    deck = _rebuild(st, style, cur.get("nonce", 0))
    if deck["issues"]: raise ValueError("that design does not fit this deck")
    n, sig = _save_version(d, deck, st.get("footer") or "", st.get("username"), st)
    _remember(st.get("username"), key or Path(d).name, sig)
    return {"version": n, "style": style, "name": STYLES[style][0], "difference": round(1 - similarity(sig, cur["sig"]), 2), "slides": len(deck["scenes"]),
            "layout_change": layout_change(cur.get("geo") or [], geometry(deck))}

def restore(d, n):
    st = _state(d); d = Path(d)
    if not st or not any(v["n"] == n for v in st["versions"]): raise KeyError("no such version")
    for name in ("deck.pptx", "deck.pdf", "deck.html"):
        if not (d / f"v{n}-{name}").is_file(): raise KeyError("no such version")
    for name in ("deck.pptx", "deck.pdf", "deck.html"): shutil.copyfile(d / f"v{n}-{name}", d / name)
    st["current"] = n; (d / "design.json").write_text(json.dumps(st, default=str), encoding="utf-8")
    v = next(v for v in st["versions"] if v["n"] == n)
    return {"version": n, "style": v["style"], "name": STYLES.get(v["style"], (v["style"],))[0]}
