"""Perfection round (16 Dec 2026), section 5E: one measured variety score for everything a member's build can look like.

Two members must never get lookalike output. Until now each asset type had its own token-level check (decks 0.6, creative
sets 0.7, pages none). This is one scorer for all of them, used by the regression tests and the owner's gallery:

    similarity(a, b) -> 0.0 (nothing in common) .. 1.0 (the same asset)        every pair of members must stay under MAX = 0.5

An asset is described by a plain dict (see `asset`):
    tokens   the member's design tokens (design_system.generate / for_member): palette, font pair, layout choices
    layout   the layout family actually used for THIS asset (a deck style, an ad angle, a page archetype + hero ...)
    copy     the words a reader sees
    shots    PNG bytes of the rendered asset, when it was rendered (one per page / slide / size). Optional.

The score is the weighted mean of five parts, each 0..1 (1 = same):
    picture  how alike the screenshots are: a 16x16 difference hash for structure plus a coarse colour histogram   (0.35)
    palette  CIE76 distance between accent, page and band colours                                                  (0.20)
    type     same heading font / same body font                                                                    (0.15)
    layout   same layout family; partial credit for shared layout choices                                          (0.15)
    copy     word-shingle overlap of the visible text                                                              (0.15)
A part with nothing to compare (no screenshots, no copy) is left out and the other weights are scaled up, so the score never
gets better just because something could not be measured: `parts` in the detail says what was compared.

DEMO_PROFILES are five fictional businesses used wherever the same brief is rendered for several members. They are test
data: every name carries DEMO and nothing here is a real business, person or result."""
import colorsys
import io
import itertools
import re

MAX = 0.5                      # every pair must score under this (the old deck bar was 0.6, creative sets 0.7)
WEIGHTS = {"picture": 0.35, "palette": 0.20, "type": 0.15, "layout": 0.15, "copy": 0.15}

DEMO_PROFILES = [
    {"username": "demo-fitness", "business_name": "DEMO Iron Path Coaching", "niche": "online fitness coaching", "avatar": "busy dads over 35",
     "audience": "busy dads over 35", "offer": "12-week strength reset", "tone": "blunt and direct", "brand_colour": ""},
    {"username": "demo-property", "business_name": "DEMO Keystone Property Mentoring", "niche": "real estate investing mentor", "avatar": "first-time landlords",
     "audience": "first-time landlords", "offer": "first rental deal programme", "tone": "calm and premium", "brand_colour": ""},
    {"username": "demo-agency", "business_name": "DEMO Northbeam B2B", "niche": "B2B lead generation agency", "avatar": "SaaS founders at 20 staff",
     "audience": "SaaS founders at 20 staff", "offer": "outbound pipeline retainer", "tone": "expert, no-nonsense", "brand_colour": ""},
    {"username": "demo-wellness", "business_name": "DEMO Rooted Calm Studio", "niche": "yoga and wellness for new mums", "avatar": "new mums",
     "audience": "new mums", "offer": "8-week online classes", "tone": "warm and gentle", "brand_colour": ""},
    {"username": "demo-finance", "business_name": "DEMO Ledgerwise", "niche": "bookkeeping for trades", "avatar": "plumbers and electricians",
     "audience": "plumbers and electricians", "offer": "monthly books done for you", "tone": "friendly and playful", "brand_colour": ""},
]

_STOP = frozenset("a an and are as at be by for from has have i in is it its of on or our so that the their this to we with you your".split())


def asset(tokens=None, layout=None, copy="", shots=()):
    """One asset in the shape `similarity` reads. layout: a string or a tuple/list of layout choices."""
    if isinstance(layout, str): layout = (layout,)
    return {"tokens": dict(tokens or {}), "layout": tuple(str(x) for x in (layout or ()) if x not in (None, "")),
            "copy": str(copy or ""), "shots": [s for s in (shots or ()) if s]}


# ------------------------------------------------------------------ colour
def _rgb(hx):
    m = re.fullmatch(r"#?([0-9a-fA-F]{6})", str(hx or "").strip())
    if not m: return None
    v = m.group(1); return tuple(int(v[i:i + 2], 16) / 255 for i in (0, 2, 4))


def _lab(hx):
    rgb = _rgb(hx)
    if rgb is None: return None
    lin = [c / 12.92 if c <= 0.04045 else ((c + 0.055) / 1.055) ** 2.4 for c in rgb]
    x = (lin[0] * 0.4124 + lin[1] * 0.3576 + lin[2] * 0.1805) / 0.95047
    y = lin[0] * 0.2126 + lin[1] * 0.7152 + lin[2] * 0.0722
    z = (lin[0] * 0.0193 + lin[1] * 0.1192 + lin[2] * 0.9505) / 1.08883
    f = lambda t: t ** (1 / 3) if t > 0.008856 else 7.787 * t + 16 / 116
    fx, fy, fz = f(x), f(y), f(z)
    return (116 * fy - 16, 500 * (fx - fy), 200 * (fy - fz))


def delta_e(a, b):
    """CIE76 distance between two hex colours (0 = same, about 2 = just visible, 100 = black against white). None if unreadable."""
    la, lb = _lab(a), _lab(b)
    if la is None or lb is None: return None
    return sum((p - q) ** 2 for p, q in zip(la, lb)) ** 0.5


PALETTE_KEYS = (("accent", 0.5), ("paper", 0.3), ("band", 0.2))   # what the eye reads first: the brand colour, the page, the dark band
FAR = 45.0                                                        # a distance this large or larger counts as "nothing in common"


def palette_sim(ta, tb):
    got, total = 0.0, 0.0
    for key, w in PALETTE_KEYS:
        d = delta_e((ta or {}).get(key), (tb or {}).get(key))
        if d is None: continue
        got += w * max(0.0, 1.0 - d / FAR); total += w
    return got / total if total else None


# ------------------------------------------------------------------ type and layout
def type_sim(ta, tb):
    ha, hb = (ta or {}).get("head_font"), (tb or {}).get("head_font")
    ba, bb = (ta or {}).get("body_font"), (tb or {}).get("body_font")
    if not (ha and hb): return None
    s = 0.7 * (ha == hb)
    if ba and bb: s += 0.3 * (ba == bb)
    elif ha == hb: s += 0.3
    if s == 0 and (ta or {}).get("head_kind") and (ta or {}).get("head_kind") == (tb or {}).get("head_kind"): s = 0.15   # both serif / both sans
    return s


def layout_sim(la, lb):
    if not la or not lb: return None
    if tuple(la) == tuple(lb): return 1.0
    n = max(len(la), len(lb)); same = sum(1 for x, y in zip(la, lb) if x == y)
    return 0.85 * same / n            # the same family is 1.0; sharing some choices is partial, never the full mark


def token_layout(t):
    """The layout choices a member's tokens make for pages (archetype, hero, backdrop, button, surface)."""
    from . import design_system as DS
    t = t or {}
    return tuple(str(t.get(k) or "") for k in ("archetype", "hero")) + (DS.backdrop_of(t),) + tuple(str(t.get(k) or "") for k in ("cta", "surface"))


# ------------------------------------------------------------------ copy
def _words(text):
    text = re.sub(r"<(script|style)\b.*?</\1>", " ", str(text or ""), flags=re.S | re.I)
    text = re.sub(r"<[^>]+>", " ", text)
    return [w for w in re.findall(r"[a-z0-9']+", text.lower()) if w not in _STOP and len(w) > 1]


def copy_sim(a, b, n=3):
    """Jaccard overlap of n-word shingles of the visible text (HTML tags, scripts and styles are ignored)."""
    wa, wb = _words(a), _words(b)
    if len(wa) < n or len(wb) < n: return None
    sa = {tuple(wa[i:i + n]) for i in range(len(wa) - n + 1)}; sb = {tuple(wb[i:i + n]) for i in range(len(wb) - n + 1)}
    return len(sa & sb) / len(sa | sb)


# ------------------------------------------------------------------ pictures
def _image(png):
    from PIL import Image
    return Image.open(io.BytesIO(png)).convert("RGB")


def _pixels(im):
    # Pillow 12.1+ returns a tuple. Older local installations still use getdata.
    return im.get_flattened_data() if hasattr(im, "get_flattened_data") else im.getdata()


def dhash(png, size=16):
    """Difference hash: size*size bits, one per pixel, set when it is brighter than its right-hand neighbour. Structure, not colour."""
    try:
        im = _image(png).convert("L").resize((size + 1, size))
        px = _pixels(im); w = size + 1
        return [1 if px[r * w + c] > px[r * w + c + 1] else 0 for r in range(size) for c in range(size)]
    except Exception:
        return None


def colour_hist(png, bins=6):
    """Share of the picture in each of bins^3 colour boxes (a coarse histogram), from a 64x64 thumbnail."""
    try:
        im = _image(png).resize((64, 64)); out = {}
        for r, g, b in _pixels(im):
            k = (r * bins // 256, g * bins // 256, b * bins // 256); out[k] = out.get(k, 0) + 1
        n = float(64 * 64); return {k: v / n for k, v in out.items()}
    except Exception:
        return None


def shot_sim(a, b):
    """0..1 for two screenshots: half structure (difference hash; unrelated pictures agree on about half their bits, so 50% agreement
    is scored 0), half colour (histogram overlap)."""
    ha, hb = dhash(a), dhash(b); ca, cb = colour_hist(a), colour_hist(b)
    if ha is None or hb is None or ca is None or cb is None: return None
    agree = sum(1 for x, y in zip(ha, hb) if x == y) / len(ha)
    structure = max(0.0, 2 * agree - 1)
    colour = sum(min(v, cb.get(k, 0.0)) for k, v in ca.items())
    return 0.5 * structure + 0.5 * colour


def picture_sim(sa, sb):
    """Screenshots are compared in order (page 1 with page 1 ...); assets of different length compare what both have."""
    pairs = [shot_sim(x, y) for x, y in zip(sa or (), sb or ())]
    pairs = [p for p in pairs if p is not None]
    return sum(pairs) / len(pairs) if pairs else None


# ------------------------------------------------------------------ the score
def compare(a, b):
    """-> {"score": 0..1, "parts": {name: 0..1 or None}}. None parts were not measurable and carry no weight."""
    a, b = (asset(x.get("tokens"), x.get("layout"), x.get("copy"), x.get("shots")) for x in (a, b))
    parts = {"picture": picture_sim(a["shots"], b["shots"]), "palette": palette_sim(a["tokens"], b["tokens"]),
             "type": type_sim(a["tokens"], b["tokens"]), "layout": layout_sim(a["layout"], b["layout"]), "copy": copy_sim(a["copy"], b["copy"])}
    total = sum(WEIGHTS[k] for k, v in parts.items() if v is not None)
    score = sum(WEIGHTS[k] * v for k, v in parts.items() if v is not None) / total if total else 1.0   # nothing measurable is never a pass
    return {"score": round(score, 4), "parts": {k: (None if v is None else round(v, 4)) for k, v in parts.items()}}


def similarity(a, b): return compare(a, b)["score"]


def matrix(assets):
    """assets: {member: asset}. -> {"pairs": [{"a","b","score","parts"}], "worst": that pair with the highest score, "ok": every pair < MAX}."""
    pairs = []
    for x, y in itertools.combinations(sorted(assets), 2):
        c = compare(assets[x], assets[y]); pairs.append({"a": x, "b": y, **c})
    worst = max(pairs, key=lambda p: p["score"]) if pairs else None
    return {"pairs": pairs, "worst": worst, "max": MAX, "ok": bool(pairs) and all(p["score"] < MAX for p in pairs)}


def hue(hx):
    rgb = _rgb(hx)
    return None if rgb is None else colorsys.rgb_to_hls(*rgb)[0]


# ------------------------------------------------------------------ the same request, built for the five DEMO businesses
SIZES = ((1440, 900), (390, 844))     # what a visitor sees first on a laptop and on a phone


def demo_tokens(profiles=None):
    """Design tokens for each DEMO business the way members get them: allocated one after another, each kept clear of the
    ones before it (design_system.allocate). Nothing is saved."""
    from . import design_system as DS
    out = {}
    for p in profiles or DEMO_PROFILES:
        out[p["username"]] = DS.allocate(p, p["business_name"], list(out.values()))
    return out


def demo_pages(kind="webinar", page="register", tokens=None, profiles=None):
    """{username: html}: the page each DEMO business gets for the same request. The words are what the rules writer gives that
    business from its own profile (no model call), the look is its own tokens."""
    from . import funnel_design as FD, sites
    profiles = profiles or DEMO_PROFILES; tokens = tokens or demo_tokens(profiles); out = {}
    for p in profiles:
        t = tokens[p["username"]]
        md = "\n".join("- " + point for point in p.get("outline", ()))
        c = {**sites._rules_copy(kind, md, p, None, p.get("headline", "")),
             "brand": p["business_name"].removeprefix("DEMO "), "accent": t["accent"]}
        if kind == "webinar" and p.get("outline"):
            from . import workshop_layout
            c["workshop_layout"] = workshop_layout.plan(c, p.get("niche"), t)
        h = sites.render(kind, page, c, lambda x: f"/{x}")
        if kind == "vsl":
            # Exercise the visitor view, with the editor hint replaced when no recording exists.
            h = sites.finish({"kind": kind, "copy": c, "design": t, "published": True}, h)
        else:
            h = FD.apply(h, t)
        out[p["username"]] = h
    return out


def shoot(pages, out_dir, sizes=SIZES):
    """{name: html} -> {name: [png bytes, one per size]}: the first screen of each page, fonts from the app's own font files,
    no network. Returns None when this machine has no browser to render with (the callers then score without pictures)."""
    from pathlib import Path
    from .funnel_qa import render_offline
    try:
        from playwright.sync_api import sync_playwright
        from .chrome_bin import path as chrome_path, quiet_args
        chrome = chrome_path()
        if not chrome or not Path(chrome).exists(): return None
    except Exception:
        return None
    fonts = (Path(__file__).parent / "static" / "fonts").resolve().as_uri() + "/"
    d = Path(out_dir); d.mkdir(parents=True, exist_ok=True); out = {}
    with sync_playwright() as p:
        b = p.chromium.launch(executable_path=chrome, args=quiet_args(offline_proxy=True))
        try:
            for name, h in pages.items():
                f = d / f"{name}.html"; f.write_bytes(h.replace('url("/fx/fonts/', 'url("' + fonts).encode("utf-8"))
                out[name] = []
                for w, hh in sizes:
                    pg = b.new_page(viewport={"width": w, "height": hh}, device_scale_factor=1)
                    render_offline(pg, h)
                    png = pg.screenshot(full_page=False); (d / f"{name}-{w}.png").write_bytes(png); out[name].append(png); pg.close()
        finally: b.close()
    return out


def demo_matrix(kind="webinar", page="register", out_dir=None, profiles=None):
    """Every pair of DEMO businesses scored on the same page. With out_dir (and a browser) the pictures are part of the score;
    without, the score is tokens + layout + copy only and says so: "pictures" is False."""
    profiles = profiles or DEMO_PROFILES; toks = demo_tokens(profiles); pages = demo_pages(kind, page, toks, profiles)
    shots = shoot(pages, out_dir) if out_dir else None
    m = matrix({u: asset(toks[u], token_layout(toks[u]), h, (shots or {}).get(u)) for u, h in pages.items()})
    return {**m, "pictures": bool(shots), "tokens": toks}
