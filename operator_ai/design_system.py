"""Per-member design system (design-variety, 3 Dec 2026).

Every member gets their OWN look for funnels, webinar funnels, landing pages and ads, derived from their brand, niche, audience
and offer, persisted so all of their assets match each other, and allocated so it differs from every other member's in the
same workspace:

  type     one of 24 curated heading/body pairings, all SIL Open Font Licence Google Fonts, self-hosted under /fx/fonts
           (operator_ai/static/fonts, licence notes in FONTS_LICENCE.md); picked to fit tone and niche
  palette  accent from (in order) a colour the member named, their uploaded logo, their website, else their niche family with
           a per-member hue shift; harmony (mono / analogous / complementary / split / triadic) for the second accent;
           light, tinted or dark mode. EVERY text/background pair is checked to WCAG AA (4.5:1) and repaired if it fails.
  layout   one of 8 archetypes (section order + where proof sits) x 7 hero styles x 6 CTA styles x 4 section surfaces
  ads      one of 6 ad creative styles + the member's fonts and palette, so ad and page read as one business

Public API:
  generate(profile, brand, ...)            pure, deterministic tokens (no storage)
  for_member(username, profile, ...)       the member's persisted system (created and allocated on first use)
  regenerate(username, tweak, profile)     new look or a tweak ('serif', 'darker', 'green', 'new layout'), history kept
  parse_tweak(text)                        chat sentence -> tweak dict (or None)
  contrast_checks(tokens)                  every AA pair with its ratio
No model calls, no third-party requests, no copy: this only decides how pages and ads LOOK."""
from __future__ import annotations
import colorsys, contextlib, hashlib, json, os, re, time
from pathlib import Path
from . import ad_design as D

V = 2
# ------------------------------------------------------------------ fonts (all OFL, Google Fonts; woff2 latin subset)
FONTS = {"fraunces": "Fraunces", "spacegrotesk": "Space Grotesk", "playfair": "Playfair Display", "outfit": "Outfit", "intertight": "Inter Tight",
         "lora": "Lora", "inter": "Inter", "manrope": "Manrope", "plexsans": "IBM Plex Sans", "dmsans": "DM Sans", "sora": "Sora",
         "archivo": "Archivo", "bricolage": "Bricolage Grotesque", "sourceserif": "Source Serif 4", "jakarta": "Plus Jakarta Sans",
         "worksans": "Work Sans", "nunito": "Nunito", "cormorant": "Cormorant Garamond", "syne": "Syne", "figtree": "Figtree",
         "newsreader": "Newsreader", "bitter": "Bitter", "rubik": "Rubik", "librefranklin": "Libre Franklin", "dmserif": "DM Serif Display",
         "josefin": "Josefin Sans", "raleway": "Raleway"}
FALLBACK = {"serif": 'Georgia,"Iowan Old Style","Times New Roman",serif', "sans": 'ui-sans-serif,system-ui,-apple-system,"Segoe UI",Roboto,Arial,sans-serif'}
# (id, head, head kind, body, body kind, head weight, tracking em, label, fits)
PAIRS = [
    ("editorial", "fraunces", "serif", "inter", "sans", 650, -0.02, "Editorial serif + clean sans", "warm neutral coach health"),
    ("grotesk", "spacegrotesk", "sans", "inter", "sans", 700, -0.035, "Bold grotesk", "direct agency b2b"),
    ("premium", "playfair", "serif", "manrope", "sans", 700, -0.01, "Premium display serif", "pro finance property relationship"),
    ("friendly", "outfit", "sans", "manrope", "sans", 700, -0.025, "Friendly geometric", "warm playful health coach"),
    ("direct", "intertight", "sans", "inter", "sans", 800, -0.04, "Direct tight sans", "direct fitness b2b"),
    ("advisor", "lora", "serif", "plexsans", "sans", 650, -0.01, "Calm professional serif", "pro finance b2b"),
    ("modern", "sora", "sans", "dmsans", "sans", 700, -0.03, "Modern tech sans", "b2b agency neutral"),
    ("expressive", "bricolage", "sans", "figtree", "sans", 800, -0.035, "Expressive grotesque", "playful agency fitness"),
    ("classic", "sourceserif", "serif", "worksans", "sans", 650, -0.015, "Classic book serif", "pro coach finance"),
    ("startup", "jakarta", "sans", "dmsans", "sans", 800, -0.03, "Crisp startup sans", "b2b coach neutral"),
    ("luxe", "cormorant", "serif", "raleway", "sans", 600, -0.005, "Luxury high-contrast serif", "pro property relationship"),
    ("statement", "syne", "sans", "worksans", "sans", 700, -0.02, "Art-school statement", "agency playful"),
    ("newsroom", "newsreader", "serif", "librefranklin", "sans", 600, -0.015, "Newsroom serif", "pro finance coach"),
    ("sturdy", "bitter", "serif", "rubik", "sans", 700, -0.02, "Sturdy slab serif", "fitness property direct"),
    ("franklin", "librefranklin", "sans", "inter", "sans", 800, -0.03, "Gothic headline sans", "direct b2b finance"),
    ("warmdisplay", "dmserif", "serif", "dmsans", "sans", 400, -0.01, "Warm display serif", "warm relationship coach"),
    ("soft", "nunito", "sans", "figtree", "sans", 800, -0.02, "Soft rounded sans", "health warm playful"),
    ("geometric", "josefin", "sans", "worksans", "sans", 700, 0.0, "Vintage geometric", "property pro relationship"),
    ("rounded", "rubik", "sans", "nunito", "sans", 700, -0.02, "Rounded athletic", "fitness playful"),
    ("heavy", "archivo", "sans", "inter", "sans", 800, -0.03, "Heavy direct-response", "direct fitness agency"),
    ("elegant", "raleway", "sans", "sourceserif", "serif", 800, -0.02, "Elegant sans + book body", "pro health relationship"),
    ("scholar", "sourceserif", "serif", "dmsans", "sans", 700, -0.015, "Scholarly serif", "b2b finance coach"),
    ("approachable", "figtree", "sans", "lora", "serif", 800, -0.03, "Approachable sans + serif body", "coach health warm"),
    ("consultant", "manrope", "sans", "sourceserif", "serif", 800, -0.03, "Consultant sans + serif body", "b2b pro finance"),
]
PAIR = {p[0]: p for p in PAIRS}

# ------------------------------------------------------------------ niche -> accent families
FAMILIES = {
    "fitness": ["#0f766e", "#c2410c", "#15803d", "#1d4ed8", "#be123c", "#ca8a04"], "health": ["#0f766e", "#15803d", "#0e7490", "#7c3aed", "#65a30d"],
    "finance": ["#1e3a8a", "#0f4c5c", "#14532d", "#3730a3", "#7c2d12", "#0369a1"], "b2b": ["#1e3a8a", "#0f4c5c", "#334155", "#4338ca", "#0e7490"],
    "agency": ["#6d28d9", "#be185d", "#c2410c", "#0f766e", "#db2777"], "coach": ["#7e22ce", "#9a3412", "#0f766e", "#b91c1c", "#1d4ed8", "#a16207"],
    "property": ["#14532d", "#78350f", "#1e3a8a", "#0f4c5c", "#9a3412"], "relationship": ["#be185d", "#9d174d", "#7e22ce", "#b45309", "#e11d48"],
    "default": ["#1d4ed8", "#0f766e", "#7c3aed", "#c2410c", "#be123c", "#15803d", "#0e7490"]}
NICHE_MAP = [(r"fit|gym|weight|fat|nutrition|strength|body|run|athlet|sport", "fitness"), (r"health|wellness|yoga|sleep|therap|mind|physio|dent|clinic|skin", "health"),
             (r"financ|cfo|account|tax|wealth|invest|bookkeep|money|insur", "finance"), (r"saas|b2b|software|consult|cyber|engineer|legal|law|it\b|tech", "b2b"),
             (r"agency|marketing|ads|lead gen|seo|brand|content|design|photo|creator", "agency"),
             (r"property|real estate|realtor|landlord|mortgage|airbnb|rental|home", "property"),
             (r"dating|relationship|marriage|love|wedding", "relationship"), (r"coach|mentor|course|life|career|business|teach|tutor", "coach")]
NAMED = {"blue": "#1d4ed8", "navy": "#1e3a8a", "dark blue": "#1e3a8a", "light blue": "#0284c7", "sky": "#0284c7", "green": "#15803d", "dark green": "#166534",
         "emerald": "#059669", "teal": "#0f766e", "red": "#b91c1c", "purple": "#7c3aed", "violet": "#7c3aed", "pink": "#be185d", "orange": "#c2410c",
         "gold": "#a16207", "yellow": "#ca8a04", "black": "#111827", "grey": "#4b5563", "gray": "#4b5563", "brown": "#78350f", "maroon": "#7f1d1d",
         "burgundy": "#7f1d1d", "coral": "#e4572e", "mint": "#059669", "lime": "#65a30d", "indigo": "#4338ca", "magenta": "#a21caf", "cyan": "#0e7490"}

# ------------------------------------------------------------------ layout
ARCHETYPES = [   # section order for the movable blocks; proof position follows from it
    ("proof-first", "Proof straight after the hero", ["proof", "learn", "who", "faq", "band"]),
    ("story-led", "Who it's for first, then the method", ["who", "learn", "proof", "band", "faq"]),
    ("benefit-stack", "Benefits, proof, fit, questions", ["learn", "proof", "who", "faq", "band"]),
    ("objection-first", "Questions answered before proof", ["learn", "faq", "proof", "who", "band"]),
    ("lean", "Short: benefits then the ask", ["learn", "band", "who", "proof", "faq"]),
    ("authority", "Fit and proof lead", ["who", "proof", "learn", "faq", "band"]),
    ("cta-early", "Second ask high on the page", ["band", "learn", "who", "proof", "faq"]),
    ("deep-dive", "Long-form, proof near the close", ["learn", "who", "faq", "band", "proof"]),
]
ARCH = {a[0]: a for a in ARCHETYPES}
HEROES = {"split": "Copy left, form/card right", "split-rev": "Form/card left, copy right", "centred": "Centred stack",
          "band": "Dark full-width hero", "poster": "Poster: huge headline, card below", "editorial": "Editorial: ruled, left-aligned, narrow",
          "offset": "Tinted panel with offset card"}
CTAS = {"block": "Full-width block button", "pill": "Rounded pill", "sharp": "Square, uppercase", "outline": "Outlined",
        "raised": "Raised with depth", "arrow": "Pill with arrow"}
SURFACES = {"lines": "Hairline dividers", "alt": "Alternating tinted bands", "cards": "Sections as cards", "plain": "Airy, no dividers"}
# What sits behind the top of the page. Every text colour on each one is a pair contrast_checks() verifies.
BACKDROPS = {"none": "Plain page colour", "tint": "Soft tint", "band": "Dark band", "accent": "Solid brand colour", "grid": "Fine grid",
             "dots": "Dot pattern", "panel": "Two-tone panel", "glow": "Soft corner glow"}
AD_STYLES = {"bold-type": "Big uppercase type, square buttons", "editorial": "Light serif-style headline, outlined button",
             "minimal-frame": "Inset frame, quiet type", "sticker": "Highlighter emphasis, tilted tag", "soft-round": "Soft rounded shapes",
             "underline": "Underlined emphasis, text-link CTA"}
MODES = ("light", "tinted", "dark")
HARMONY = {"mono": 0.0, "analogous": 0.083, "complementary": 0.5, "split": 0.42, "triadic": 0.333}

# ------------------------------------------------------------------ colour helpers
def _h(s): return int(hashlib.sha256(str(s or "").lower().strip().encode()).hexdigest()[:12], 16)
def _hls(hx):
    r, g, b = D._rgb(hx); return colorsys.rgb_to_hls(r, g, b)
def _from_hls(h, l, s): return D._hex(colorsys.hls_to_rgb(h % 1.0, max(0, min(1, l)), max(0, min(1, s))))
def contrast(a, b): return D.contrast(a, b)
def ensure(fg, bg, need=4.5):
    """Move fg's lightness away from bg (keeping hue) until it passes `need` against bg."""
    h, l, s = _hls(fg); dark_bg = D.lum(bg) < 0.25
    for _ in range(60):
        c = _from_hls(h, l, s)
        if contrast(c, bg) >= need: return c
        l += 0.02 if dark_bg else -0.02
    return "#ffffff" if dark_bg else "#000000"
def delta(a, b):
    """CIE76 distance on Lab (> ~15 reads as a clearly different colour)."""
    def lab(hx):
        rgb = [((v + 0.055) / 1.055) ** 2.4 if v > 0.04045 else v / 12.92 for v in D._rgb(hx)]
        x = (rgb[0] * .4124 + rgb[1] * .3576 + rgb[2] * .1805) / .95047; y = rgb[0] * .2126 + rgb[1] * .7152 + rgb[2] * .0722
        z = (rgb[0] * .0193 + rgb[1] * .1192 + rgb[2] * .9505) / 1.08883
        f = lambda t: t ** (1 / 3) if t > 0.008856 else 7.787 * t + 16 / 116
        return 116 * f(y) - 16, 500 * (f(x) - f(y)), 200 * (f(y) - f(z))
    p, q = lab(a), lab(b); return sum((i - j) ** 2 for i, j in zip(p, q)) ** .5
def _hexok(x): return bool(re.fullmatch(r"#[0-9a-fA-F]{6}", str(x or "")))

def logo_colour(src):
    """Dominant brand colour of a logo (path, bytes or data: URI): most common saturated colour, ignoring white/black/grey."""
    try:
        import base64, io
        from PIL import Image
        if isinstance(src, (bytes, bytearray)): im = Image.open(io.BytesIO(src))
        elif isinstance(src, str) and src.startswith("data:"): im = Image.open(io.BytesIO(base64.b64decode(src.split(",", 1)[1])))
        else: im = Image.open(src)
        im = im.convert("RGBA"); im.thumbnail((96, 96))
        counts = {}
        for r, g, b, a in im.getdata():
            if a < 128: continue
            h, l, s = colorsys.rgb_to_hls(r / 255, g / 255, b / 255)
            if s < 0.25 or l < 0.12 or l > 0.9: continue
            k = (r // 24, g // 24, b // 24); w = counts.get(k, (0, 0, 0, 0)); counts[k] = (w[0] + 1, w[1] + r, w[2] + g, w[3] + b)
        if not counts: return None
        n, r, g, b = max(counts.values())
        if n < 12: return None
        return D._hex((r / n / 255, g / n / 255, b / n / 255))
    except Exception:
        return None

def family(niche):
    n = str(niche or "").lower()
    for rx, f in NICHE_MAP:
        if re.search(rx, n): return f
    return "default"

def tone_of(profile):
    t = str((profile or {}).get("tone") or "").lower()
    if re.search(r"blunt|direct|no[- ]nonsense|bold|punchy|aggressive", t): return "direct"
    if re.search(r"warm|kind|caring|gentle|friendly|empath", t): return "warm"
    if re.search(r"play|fun|cheeky|light", t): return "playful"
    if re.search(r"calm|professional|formal|expert|authorit|premium|luxury", t): return "pro"
    return "neutral"

def _seed(profile, brand, salt=""):
    p = profile or {}
    return _h("|".join(str(x or "") for x in (brand or p.get("business_name"), p.get("niche"), p.get("avatar") or p.get("audience"),
                                                p.get("offer"), p.get("tone"), salt)))

# ------------------------------------------------------------------ palette
def palette(acc0, fam, tone, mode, harmony, seed, src):
    """All colours for one member, every text pair AA-checked and repaired."""
    h0, l0, s0 = _hls(acc0)
    if src == "niche":   # per-member hue/saturation shift so two members in one niche don't share an accent
        h0 = (h0 + (((seed >> 5) % 9) - 4) * 0.018) % 1.0; s0 = max(0.35, min(0.95, s0 + (((seed >> 9) % 5) - 2) * 0.06))
    fill = ensure(_from_hls(h0, l0, s0), "#ffffff", 4.6)   # button fill: white text on it passes AA in every mode
    h, l, s = _hls(fill)
    a2 = _from_hls(h + HARMONY[harmony], 0.45, min(1, max(s, 0.45)))
    if mode == "dark":
        paper = _from_hls(h, 0.07 + ((seed >> 13) % 3) * 0.01, min(s, 0.30)); card = _from_hls(h, 0.11, min(s, 0.25))
        soft = _from_hls(h, 0.16, min(s, 0.30)); line = _from_hls(h, 0.24, min(s, 0.18))
        ink = _from_hls(h, 0.95, min(s, 0.20)); muted = _from_hls(h, 0.74, min(s, 0.12))
        band, band_ink = _from_hls(h, 0.19, min(s, 0.35)), ink
    else:
        tint = mode == "tinted"
        paper = _from_hls(h, 0.955 if tint else 0.982, (0.45 if tint else 0.25) if tone in ("warm", "playful") or fam in ("health", "relationship", "coach") else (0.30 if tint else 0.14))
        card = "#ffffff"; soft = _from_hls(h, 0.93, min(0.6, s)); line = _from_hls(h, 0.88, min(s, 0.2))
        ink = _from_hls(h, 0.09, min(s, 0.35)); muted = _from_hls(h, 0.34, min(s, 0.14))
        band, band_ink = _from_hls(h, 0.12, min(s, 0.45)), "#ffffff"
    out = {"accent": fill, "on_accent": "#ffffff", "accent2": a2, "paper": paper, "card": card, "soft": soft, "line": line, "band": band}
    # repair every text colour against every surface it sits on
    out["ink"] = ensure(ensure(ensure(ink, paper), card), soft)
    out["muted"] = ensure(ensure(ensure(muted, paper), card), soft)
    acc_t = fill if mode != "dark" else _from_hls(h, 0.70, max(0.55, s))
    out["accent_text"] = ensure(ensure(ensure(acc_t, paper), card), soft)
    out["band_ink"] = ensure(band_ink, band)
    out["band_muted"] = ensure(_from_hls(h, 0.82 if D.lum(band) < 0.3 else 0.3, min(s, 0.15)), band)
    out["band_accent"] = ensure(_from_hls(h, 0.72, max(0.6, s)) if D.lum(band) < 0.3 else fill, band)
    out["accent2_text"] = ensure(a2, paper)
    return out

CHECKS = [("ink", "paper"), ("muted", "paper"), ("ink", "card"), ("muted", "card"), ("ink", "soft"), ("muted", "soft"), ("on_accent", "accent"),
          ("accent_text", "paper"), ("accent_text", "card"), ("accent_text", "soft"), ("band_ink", "band"), ("band_muted", "band"),
          ("band_accent", "band"), ("accent2_text", "paper")]
def contrast_checks(t):
    """[(fg, bg, ratio)] for every text/background pair the pages and ads use. AA = 4.5 for normal text."""
    return [(f, b, round(contrast(t[f], t[b]), 2)) for f, b in CHECKS]
def aa_ok(t): return all(r >= 4.5 for _, _, r in contrast_checks(t))

# ------------------------------------------------------------------ generation
def _prefs(tone, fam):
    """Pairs ranked by fit to this member's tone and niche (best first), stable."""
    def score(p):
        tags = p[8].split(); return (tone in tags) * 2 + (fam in tags) * 2 + ("neutral" in tags) * 0.5
    return sorted(PAIRS, key=lambda p: -score(p))

def generate(profile=None, brand="", website_kit=None, named_colour=None, logo=None, nonce=0, lock=None):
    """Deterministic tokens for this member's inputs. nonce picks the n-th alternative (regenerate / collision avoidance).
    lock: tweak dict that pins choices {'pair','pair_kind','accent','mode','archetype','hero','backdrop','cta','surface','ad_style'}."""
    p = profile or {}; lock = lock or {}
    fam = family(" ".join(str(p.get(k) or "") for k in ("niche", "offer", "avatar"))); tone = tone_of(p)
    seed = _seed(p, brand, f"n{nonce}" if nonce else "")
    bits = lambda shift, n: (seed >> shift) % n
    seed2 = _h(f"{seed}|more")   # the first seed is 48 bits and is used up by bit 47; later choices draw on a second one
    # palette source
    named = lock.get("accent") or named_colour
    src = "niche"
    if named and str(named).lower() in NAMED: acc0, src = NAMED[str(named).lower()], "named"
    elif named and _hexok(named): acc0, src = str(named), "named"
    elif logo and _hexok(logo): acc0, src = logo, "logo"
    elif website_kit and website_kit.get("source") == "website" and _hexok(website_kit.get("accent")): acc0, src = website_kit["accent"], "website"
    else: acc0 = FAMILIES[fam][bits(0, len(FAMILIES[fam]))]
    mode_pool = (["light", "tinted", "dark"] if tone in ("direct", "pro") or fam in ("agency", "fitness") else ["light", "tinted", "light", "dark"])
    mode = lock.get("mode") if lock.get("mode") in MODES else mode_pool[bits(17, len(mode_pool))]
    harmony = list(HARMONY)[bits(21, len(HARMONY))]
    pal = palette(acc0, fam, tone, mode, harmony, seed, src)
    # type
    ranked = _prefs(tone, fam)
    if lock.get("pair") in PAIR: pair = PAIR[lock["pair"]]
    else:
        pool = [x for x in ranked if not lock.get("pair_kind") or x[2] == lock["pair_kind"]] or ranked
        k = bits(25, 4); pair = pool[(k + nonce) % len(pool)]   # nonce 0: one of the 4 best fits; later nonces walk down the fit ranking
    ratio = {"direct": 1.333, "playful": 1.3, "warm": 1.25, "pro": 1.2, "neutral": 1.25}[tone]
    radius = [0, 4, 8, 12, 18, 24][bits(29, 6)] if not (fam in ("finance", "b2b") or tone == "pro") else [0, 2, 4, 6][bits(29, 4)]
    arche = lock.get("archetype") if lock.get("archetype") in ARCH else ARCHETYPES[bits(33, len(ARCHETYPES))][0]
    hero = lock.get("hero") if lock.get("hero") in HEROES else list(HEROES)[bits(37, len(HEROES))]
    cta = lock.get("cta") if lock.get("cta") in CTAS else list(CTAS)[bits(41, len(CTAS))]
    surface = lock.get("surface") if lock.get("surface") in SURFACES else list(SURFACES)[bits(45, len(SURFACES))]
    if lock.get("backdrop") in BACKDROPS: backdrop = lock["backdrop"]
    elif hero == "band": backdrop = "band"      # the band hero is the dark band by definition
    elif hero == "offset": backdrop = "tint"    # the offset hero sits on the soft tint
    else: backdrop = list(BACKDROPS)[(seed2 + nonce) % len(BACKDROPS)]
    ad_style = lock.get("ad_style") if lock.get("ad_style") in AD_STYLES else list(AD_STYLES)[(bits(3, 6) + nonce) % 6]
    order = ARCH[arche][2]
    proof = "early" if order.index("proof") <= 1 else ("late" if order.index("proof") >= 4 else "mid")
    return {"v": V, "touch_targets": 1, "family": fam, "tone": tone, "source": src, "accent_in": acc0, "mode": mode, "harmony": harmony, **pal,
            "pair": pair[0], "pair_label": pair[7], "head_font": pair[1], "head_kind": pair[2], "body_font": pair[3], "body_kind": pair[4],
            "head_weight": pair[5], "tracking": pair[6], "ratio": ratio, "base": 17, "radius": radius, "space": 7 + (seed2 >> 8) % 3,
            "archetype": arche, "order": ">".join(order), "proof": proof, "hero": hero, "backdrop": backdrop, "cta": cta, "surface": surface, "ad_style": ad_style,
            "nonce": nonce}

def backdrop_of(t):
    """Tokens saved before backdrops existed keep the look they had: dark for the band hero, tint for offset, plain otherwise."""
    b = t.get("backdrop")
    return b if b in BACKDROPS else {"band": "band", "offset": "tint"}.get(t.get("hero"), "none")
def layout_sig(t): return (t.get("archetype"), t.get("hero"), t.get("cta"), t.get("surface"))
def signature(t): return (t.get("pair"), t.get("accent"), layout_sig(t))

def _first_surface(t):
    # Pale grids, dots and washes can have different names but still look alike.
    b = backdrop_of(t)
    return t.get({"accent": "accent", "band": "band", "tint": "soft"}.get(b, "paper"), "#ffffff")


def _clash(t, others):
    """Penalty for looking like someone else's system: shared pairing, shared layout, close accent."""
    pen = 0.0
    for o in others:
        if o.get("pair") == t["pair"]: pen += 3
        if layout_sig(o) == layout_sig(t): pen += 4
        elif (o.get("archetype"), o.get("hero")) == (t["archetype"], t["hero"]): pen += 1
        # the top of the page is what people see first: the same hero on the same backdrop reads as the same page
        if o.get("hero") == t["hero"]: pen += 1.5
        if backdrop_of(o) == backdrop_of(t): pen += 1.5
        shared = sum(x == y for x, y in zip(layout_sig(t), layout_sig(o)))
        if shared + int(backdrop_of(o) == backdrop_of(t)) >= 3: pen += 3
        if delta(_first_surface(o), _first_surface(t)) < 20: pen += 4
        d = delta(o.get("accent", "#000000"), t["accent"])
        if d < 15: pen += 3 if t["source"] == "niche" else 0.5   # a colour the member chose is theirs even if a neighbour is close
        elif d < 28 and t["source"] == "niche": pen += 1.5       # two teals a shade apart still read as the same brand
        # the same colour on the same page colour in the same mode is the same palette, whoever chose the colour
        if d < 10 and o.get("mode") == t["mode"] and o.get("paper") == t["paper"]: pen += 8
        if signature(o) == signature(t): pen += 100
    return pen

def allocate(profile, brand="", others=(), tries=48, **kw):
    """The best-fitting system that clashes least with the other members' (nonce 0 = best fit for the brand)."""
    best = None; lock = kw.pop("lock", None) or {}
    for n in range(tries):
        t = generate(profile, brand, nonce=n, lock=lock, **kw)
        pen = _clash(t, others) + n * 0.01
        if best is None or pen < best[0]: best = (pen, t)
        if pen < 0.5: break
        # before walking further from the best-fitting fonts and colours, see if a different top of the page alone clears the
        # clash: first another hero layout, then another backdrop behind it
        here = (pen, t)
        for key, pool in (("hero", HEROES), ("backdrop", BACKDROPS), ("cta", CTAS)):
            if key in lock: continue
            if key == "cta" and here[0] < 0.5: break
            keep = {"backdrop": ("hero",), "cta": ("hero", "backdrop")}.get(key, ())
            base = {**lock, **{k: here[1][k] for k in keep}}
            for i, x in enumerate(pool):
                if x == here[1][key] or (key == "backdrop" and here[1]["hero"] in ("band", "offset")): continue
                t2 = generate(profile, brand, nonce=n, lock={**base, key: x}, **kw)
                pen2 = _clash(t2, others) + n * 0.01 + (i + 1) * 0.001
                if pen2 < here[0]: here = (pen2, t2)
        if here[0] < best[0]: best = here
        if best[0] < 0.5: break
    return best[1]

# ------------------------------------------------------------------ persistence (one JSON per member, per workspace)
def _root():
    from . import config
    d = Path(config.DATA_DIR) / "design_systems" / _tid(); d.mkdir(parents=True, exist_ok=True); return d
def _tid():
    try:
        from . import tenancy; return (tenancy.current() or {}).get("id") or "main"
    except Exception: return "main"
def _file(username): return _root() / (hashlib.sha256(str(username).encode()).hexdigest()[:24] + ".json")
@contextlib.contextmanager
def _locked():
    import fcntl
    f = open(_root() / ".lock", "a+")
    try:
        fcntl.flock(f, fcntl.LOCK_EX); yield
    finally:
        fcntl.flock(f, fcntl.LOCK_UN); f.close()
def _others(username):
    me = _file(username).name; out = []
    for f in _root().glob("*.json"):
        if f.name == me: continue
        try: out.append(json.loads(f.read_text())["tokens"])
        except Exception: continue
    return out
def load(username):
    try: return json.loads(_file(username).read_text())
    except Exception: return None
def _save(username, rec):
    f = _file(username); tmp = f.with_suffix(".tmp"); tmp.write_text(json.dumps(rec)); os.replace(tmp, f)

def _inputs(user_or_name, profile):
    """Brand inputs from what the member gave us: brand colour, logo upload, website colours."""
    p = profile or {}; out = {"named_colour": p.get("brand_colour") or p.get("brand_color") or None, "logo": None, "website_kit": None}
    try:
        imgs = D.assets({"username": user_or_name} if isinstance(user_or_name, str) else user_or_name)
        if imgs.get("logo"): out["logo"] = logo_colour(imgs["logo"])
    except Exception: pass
    return out

def for_member(username, profile=None, brand="", website_kit=None, named_colour=None, logo=None, persist=True):
    """The member's design system. First use allocates one (fit to their brand, different from everyone else's) and saves it;
    later calls return the same tokens so every page and ad they make matches. A colour named for one asset tints that asset only."""
    if not username: return generate(profile, brand, website_kit=website_kit, named_colour=named_colour, logo=logo)
    from . import member_context as mc
    if mc.FOR_CLIENT.get():
        from . import brand_kit
        client = mc.profile(username)
        kit = brand_kit.active_design(username, client)
        accent = (kit.get("colours") or {}).get("accent")
        # Respect an explicit creative direction ahead of the seeded style choice.
        direction = {
            "editorial": {"ad_style": "editorial", "pair": "editorial"},
            "high-energy": {"ad_style": "bold-type", "pair": "heavy"},
            "minimal": {"ad_style": "minimal-frame"},
            "luxury": {"ad_style": "editorial", "pair_kind": "serif"},
            "bold": {"ad_style": "bold-type"},
            "playful": {"ad_style": "sticker"},
            "corporate": {"ad_style": "underline", "pair_kind": "sans"},
        }.get(kit.get("vibe"))
        return generate(client, kit["name"], website_kit=website_kit, named_colour=named_colour or accent, logo=logo, lock=direction)
    rec = load(username)
    if rec and rec.get("tokens", {}).get("v") == V:
        t = rec["tokens"]
        if named_colour and not rec.get("lock", {}).get("accent"):
            t = recolour(t, named_colour)
        return t
    if profile is None:
        try:
            from . import member_context; profile = member_context.profile(username)
        except Exception: profile = {}
    inp = _inputs(username, profile)
    kw = {"website_kit": website_kit or inp["website_kit"], "named_colour": inp["named_colour"], "logo": logo or inp["logo"]}
    if not persist: return generate(profile, brand, **kw)
    with _locked():
        rec = load(username)
        if rec and rec.get("tokens", {}).get("v") == V: return rec["tokens"]
        t = allocate(profile, brand, _others(username), **kw)
        _save(username, {"username_hash": _file(username).stem, "tokens": t, "lock": {}, "history": [], "inputs": {k: v for k, v in kw.items() if k != "website_kit"},
                         "brand": brand, "created": time.time(), "updated": time.time()})
    t = dict(t)
    return recolour(t, named_colour) if named_colour else t

def recolour(t, colour):
    """Same system, a different accent (palette rebuilt and AA-repaired)."""
    acc = NAMED.get(str(colour).lower()) if not _hexok(colour) else colour
    if not acc: return t
    seed = _h(t.get("accent_in", "") + str(t.get("nonce")))
    pal = palette(acc, t.get("family", "default"), t.get("tone", "neutral"), t.get("mode", "light"), t.get("harmony", "mono"), seed, "named")
    return {**t, **pal, "source": "named", "accent_in": acc}

def regenerate(username, tweak=None, profile=None, brand=""):
    """Member asked for a new look ('regenerate my design') or a tweak ('serif fonts', 'darker', 'make it green', 'new layout').
    Pins what they asked for, re-rolls the rest only on a full regenerate, stays clear of other members, keeps 5 earlier versions."""
    tweak = dict(tweak or {})
    if profile is None:
        try:
            from . import member_context; profile = member_context.profile(username)
        except Exception: profile = {}
    with _locked():
        rec = load(username) or {"tokens": None, "lock": {}, "history": [], "inputs": {}, "created": time.time()}
        cur = rec.get("tokens") or {}
        lock = {**(rec.get("lock") or {})}
        full = tweak.pop("regenerate", False)
        if not full and cur:   # a tweak keeps everything else exactly as it is
            for k in ("pair", "archetype", "hero", "cta", "surface", "ad_style", "mode"):
                lock.setdefault(k, cur.get(k))
            lock.setdefault("backdrop", backdrop_of(cur))
            if cur.get("source") in ("named",) and "accent" not in lock: lock["accent"] = cur.get("accent_in")
        for k, v in tweak.items():
            if k == "pair_kind": lock.pop("pair", None); lock["pair_kind"] = v
            elif k == "layout": [lock.pop(x, None) for x in ("archetype", "hero", "backdrop", "cta", "surface")]
            elif k == "fonts": lock.pop("pair", None); lock.pop("pair_kind", None)
            elif k == "colours": lock.pop("accent", None)
            else: lock[k] = v
        if full: lock = {k: v for k, v in lock.items() if k in tweak}
        inp = rec.get("inputs") or {}
        others = _others(username) + ([cur] if cur else [])
        start = (cur.get("nonce", 0) + 1) if cur else 0
        best = None
        for n in range(start, start + 48):
            t = generate(profile, brand or rec.get("brand") or "", named_colour=inp.get("named_colour"), logo=inp.get("logo"), nonce=n, lock=lock)
            pen = _clash(t, others) + (60 if cur and signature(t) == signature(cur) else 0)
            if best is None or pen < best[0]: best = (pen, t)
            if pen < 0.5: break
        t = best[1]
        hist = (rec.get("history") or []) + ([cur] if cur else [])
        lock.pop("pair_kind", None) if lock.get("pair") else None
        _save(username, {**rec, "tokens": t, "lock": {k: v for k, v in lock.items() if k in ("accent", "pair_kind", "mode")}, "history": hist[-5:], "updated": time.time()})
        return t

def undo(username):
    with _locked():
        rec = load(username)
        if not rec or not rec.get("history"): return None
        rec["tokens"] = rec["history"].pop(); rec["updated"] = time.time(); _save(username, rec); return rec["tokens"]

_TW = [(r"\b(?:new|fresh|different|another)\s+(?:look|design|style|theme)\b|\bre-?(?:generate|design|style|roll)\b[^.?!]{0,30}\b(?:design|look|style|theme|brand)", {"regenerate": True}),
       (r"\bserif\b(?! *-?less)", {"pair_kind": "serif"}), (r"\bsans(?:[- ]serif)?\b|\bmodern (?:font|type)", {"pair_kind": "sans"}),
       (r"\b(?:different|new|other|change(?: the)?)\s+fonts?\b", {"fonts": True}),
       (r"\b(?:dark(?:er)?|night|black background)\b(?! ?(?:blue|green|red))", {"mode": "dark"}), (r"\b(?:light(?:er)?|white background|brighter)\b(?! ?(?:blue|green))", {"mode": "light"}),
       (r"\b(?:different|new|change(?: the)?)\s+(?:layout|structure|section order)\b", {"layout": True}),
       (r"\b(?:different|new|change(?: the)?)\s+(?:colou?rs?|palette)\b", {"colours": True})]
def parse_tweak(text):
    """'give it a new look' / 'use serif fonts' / 'make it darker' / 'different layout' -> tweak dict; None if it isn't a design ask."""
    t = str(text or "").lower(); out = {}
    if not re.search(r"design|look|style|theme|font|serif|dark|light|layout|colou?r|palette|brand|white background|black background", t): return None
    for rx, v in _TW:
        if re.search(rx, t): out.update(v)
    if out.get("mode") == "light" and re.search(r"\bdark", t): out.pop("mode")
    return out or None

def describe(t):
    """One line a member can read: what their look is."""
    return (f"{PAIR[t['pair']][7]} ({FONTS[t['head_font']]} / {FONTS[t['body_font']]}), {t['mode']} {t['harmony']} palette on {t['accent']}, "
            f"{ARCH[t['archetype']][1].lower()}, {HEROES[t['hero']].lower()}, {CTAS[t['cta']].lower()} buttons")
