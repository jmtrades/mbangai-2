"""funnelpro: the in-house "graphic designer". One design system per member, derived from their own brand and profile.

design_for(profile, brand, website_kit=None) -> tokens:
  palette   accent from the member's site colours (ad_design.site_colours) or a named colour, else a niche-matched family picked
            stably by business name; ink/paper/soft tinted toward the accent hue; every text pair checked to WCAG AA (4.5:1)
  type      one of 6 heading/body pairings (self-hosted OFL woff2 under /fx/fonts, latin subset, ~20-60 KB each, font-display swap)
            matched to tone and niche; a modular type scale (1.2 / 1.25 / 1.333) by tone
  space     8-pt rhythm, section padding and radius by tone (sharp for finance/B2B, soft for wellness)
  layout    hero variant (split | centred | band) and section order variant, so two members never get the same page skeleton
css(tokens) -> a CSS layer that goes on top of sites.CSS / vslfunnel.XCSS (variables, fonts, scale, variants). No JS, no third-party requests.
Rules: MB-CPY-0059 (one accent + ink/paper), MB-WEB-0075 (white space), MB-WEB-0103 (mobile-first, fast), STANDARDS S-P5..S-P7, S-X1/S-X2."""
from __future__ import annotations
import colorsys, hashlib, re
from . import ad_design as D

FONTS = {"fraunces": "Fraunces", "spacegrotesk": "Space Grotesk", "playfair": "Playfair Display", "outfit": "Outfit", "intertight": "Inter Tight",
         "lora": "Lora", "inter": "Inter", "manrope": "Manrope", "plexsans": "IBM Plex Sans"}
FALLBACK = {"serif": 'Georgia,"Iowan Old Style","Times New Roman",serif', "sans": 'ui-sans-serif,system-ui,-apple-system,"Segoe UI",Roboto,Arial,sans-serif'}
# (id, heading font, heading kind, body font, heading weight, tracking em, label)
PAIRS = [("editorial", "fraunces", "serif", "inter", 650, -0.02, "Editorial serif + clean sans"),
         ("grotesk", "spacegrotesk", "sans", "inter", 700, -0.035, "Bold grotesk"),
         ("premium", "playfair", "serif", "manrope", 700, -0.01, "Premium display serif"),
         ("friendly", "outfit", "sans", "manrope", 700, -0.025, "Friendly geometric"),
         ("direct", "intertight", "sans", "inter", 800, -0.04, "Direct tight sans"),
         ("advisor", "lora", "serif", "plexsans", 650, -0.01, "Calm professional serif")]
FAMILIES = {   # niche word -> accent candidates (all pass AA on white as button fills after _fill())
    "fitness": ["#0f766e", "#c2410c", "#15803d", "#1d4ed8", "#be123c"], "health": ["#0f766e", "#15803d", "#0e7490", "#7c3aed"],
    "finance": ["#1e3a8a", "#0f4c5c", "#14532d", "#3730a3", "#7c2d12"], "b2b": ["#1e3a8a", "#0f4c5c", "#334155", "#4338ca"],
    "agency": ["#6d28d9", "#be185d", "#c2410c", "#0f766e"], "coach": ["#7e22ce", "#9a3412", "#0f766e", "#b91c1c", "#1d4ed8"],
    "property": ["#14532d", "#78350f", "#1e3a8a", "#0f4c5c"], "relationship": ["#be185d", "#9d174d", "#7e22ce", "#b45309"],
    "default": ["#1d4ed8", "#0f766e", "#7c3aed", "#c2410c", "#be123c", "#15803d", "#0e7490"]}
NICHE_MAP = [(r"fit|gym|weight|fat|nutrition|strength|body|run", "fitness"), (r"health|wellness|yoga|sleep|therap|mind", "health"),
             (r"financ|cfo|account|tax|wealth|invest|bookkeep|money", "finance"), (r"saas|b2b|software|consult|cyber|engineer|legal|law", "b2b"),
             (r"agency|marketing|ads|lead gen|seo|brand|content", "agency"), (r"property|real estate|realtor|landlord|mortgage|airbnb|rental", "property"),
             (r"dating|relationship|marriage|love", "relationship"), (r"coach|mentor|course|life|career|business", "coach")]
NAMED = {"blue": "#1d4ed8", "navy": "#1e3a8a", "green": "#15803d", "teal": "#0f766e", "red": "#b91c1c", "purple": "#7c3aed", "pink": "#be185d",
         "orange": "#c2410c", "gold": "#a16207", "black": "#111827", "brown": "#78350f"}

def _h(s): return int(hashlib.sha256(str(s or "").lower().strip().encode()).hexdigest()[:8], 16)
def family(niche):
    n = str(niche or "").lower()
    for rx, f in NICHE_MAP:
        if re.search(rx, n): return f
    return "default"

def _hls(hx):
    r, g, b = D._rgb(hx); return colorsys.rgb_to_hls(r, g, b)
def _from_hls(h, l, s): return D._hex(colorsys.hls_to_rgb(h, max(0, min(1, l)), max(0, min(1, s))))
def _fill(hx, on="#ffffff", need=4.6):
    """Darken (or lighten) the accent until text `on` it passes AA. Keeps the hue: the member's colour, just usable."""
    h, l, s = _hls(hx)
    for _ in range(40):
        c = _from_hls(h, l, s)
        if D.contrast(c, on) >= need: return c
        l += -0.025 if D.lum(on) > 0.5 else 0.025
    return "#111827" if D.lum(on) > 0.5 else "#ffffff"
def delta(a, b):
    """Perceptual-ish colour distance (CIE76 on Lab), used by the personalisation tests (S-X1: > 20 = clearly different)."""
    def lab(hx):
        rgb = [((v + 0.055) / 1.055) ** 2.4 if v > 0.04045 else v / 12.92 for v in D._rgb(hx)]
        x = (rgb[0] * .4124 + rgb[1] * .3576 + rgb[2] * .1805) / .95047; y = rgb[0] * .2126 + rgb[1] * .7152 + rgb[2] * .0722
        z = (rgb[0] * .0193 + rgb[1] * .1192 + rgb[2] * .9505) / 1.08883
        f = lambda t: t ** (1 / 3) if t > 0.008856 else 7.787 * t + 16 / 116
        return 116 * f(y) - 16, 500 * (f(x) - f(y)), 200 * (f(y) - f(z))
    p, q = lab(a), lab(b); return sum((i - j) ** 2 for i, j in zip(p, q)) ** .5

def tone_of(profile):
    t = str((profile or {}).get("tone") or "").lower()
    if re.search(r"blunt|direct|no[- ]nonsense|bold|punchy|aggressive", t): return "direct"
    if re.search(r"warm|kind|caring|gentle|friendly|empath", t): return "warm"
    if re.search(r"play|fun|cheeky|light", t): return "playful"
    if re.search(r"calm|professional|formal|expert|authorit|premium|luxury", t): return "pro"
    return "neutral"

def design_for(profile=None, brand="", website_kit=None, named_colour=None):
    p = profile or {}; fam = family(p.get("niche") or p.get("offer")); tone = tone_of(p)
    seed = _h(brand or p.get("business_name") or p.get("offer") or "member")
    src = "niche"
    if named_colour and str(named_colour).lower() in NAMED: acc0, src = NAMED[str(named_colour).lower()], "named"
    elif named_colour and re.fullmatch(r"#[0-9a-fA-F]{6}", str(named_colour)): acc0, src = str(named_colour), "named"
    elif website_kit and website_kit.get("source") == "website" and website_kit.get("accent"): acc0, src = website_kit["accent"], "website"
    else: acc0 = FAMILIES[fam][seed % len(FAMILIES[fam])]
    acc = _fill(acc0)
    h, l, s = _hls(acc)
    ink = _from_hls(h, 0.09, min(s, 0.35)); muted = _from_hls(h, 0.36, min(s, 0.14))
    if D.contrast(muted, "#ffffff") < 5.0: muted = _from_hls(h, 0.30, min(s, 0.14))
    warm_paper = tone in ("warm", "playful") or fam in ("health", "relationship", "coach")
    paper = _from_hls(h, 0.975, 0.35 if warm_paper else 0.18); soft = _from_hls(h, 0.94, min(0.6, s)); line = _from_hls(h, 0.89, min(s, 0.2))
    pref = {"direct": ["direct", "grotesk"], "warm": ["editorial", "friendly"], "playful": ["friendly", "grotesk"], "pro": ["advisor", "premium"],
            "neutral": ["editorial", "grotesk", "advisor", "friendly", "direct", "premium"]}[tone]
    if fam in ("finance", "b2b") and tone == "neutral": pref = ["advisor", "premium", "grotesk"]
    if fam == "fitness" and tone == "neutral": pref = ["direct", "grotesk", "friendly"]
    pair = next(x for x in PAIRS if x[0] == pref[(seed >> 3) % len(pref)])
    ratio = {"direct": 1.333, "playful": 1.3, "warm": 1.25, "pro": 1.2, "neutral": 1.25}[tone]
    radius = 4 if fam in ("finance", "b2b") or tone == "pro" else (18 if fam in ("health", "relationship") or tone in ("warm", "playful") else 10)
    hero = ["split", "centred", "band"][(seed >> 6) % 3]
    if fam in ("finance", "b2b") and hero == "band": hero = "split"
    order = ["learn-first", "who-first"][(seed >> 9) % 2]
    return {"v": 1, "family": fam, "tone": tone, "source": src, "accent": acc, "accent_in": acc0, "ink": ink, "muted": muted, "paper": paper, "soft": soft,
            "line": line, "on_accent": "#ffffff", "pair": pair[0], "pair_label": pair[6], "head_font": pair[1], "head_kind": pair[2], "body_font": pair[3],
            "head_weight": pair[4], "tracking": pair[5], "ratio": ratio, "base": 17, "radius": radius, "hero": hero, "order": order, "space": 8}

def scale(t):
    b, r = t["base"], t["ratio"]
    return {"sm": round(b / r, 1), "body": b, "lg": round(b * r, 1), "h3": round(b * r ** 2, 1), "h2": round(b * r ** 3.2, 1), "h1": round(b * r ** 4.6, 1)}

def font_faces(t, base=""):
    out = []
    for f in dict.fromkeys([t["head_font"], t["body_font"]]):
        out.append(f'@font-face{{font-family:"{FONTS[f]}";src:url("{base}/fx/fonts/{f}.woff2") format("woff2");font-weight:300 900;font-display:swap}}')
    return "".join(out)

def css(t, base=""):
    """The design layer. Goes AFTER sites.CSS (+ vslfunnel.XCSS) so it wins; class names stay the same, so every template keeps working."""
    s = scale(t); hf = f'"{FONTS[t["head_font"]]}",{FALLBACK[t["head_kind"]]}'; bf = f'"{FONTS[t["body_font"]]}",{FALLBACK["sans"]}'
    r = t["radius"]; sp = t["space"]; h1min = max(32, round(s["h1"] * 0.62))
    band = t["hero"] == "band"
    return (font_faces(t, base) +
            f":root{{--acc:{t['accent']};--acc-ink:{t['on_accent']};--soft:{t['soft']};--ink:{t['ink']};--muted:{t['muted']};--bg:{t['paper']};--line:{t['line']};"
            f"--r:{r}px;--hf:{hf};--bf:{bf}}}"
            f"body{{font-family:var(--bf);font-size:{s['body']}px;line-height:1.6;background:var(--bg);color:var(--ink)}}"
            f"h1,h2,h3,.mark{{font-family:var(--hf);font-weight:{t['head_weight']};letter-spacing:{t['tracking']}em}}"
            f"h1{{font-size:clamp({h1min}px,5.4vw,{s['h1']}px);line-height:1.06;text-wrap:balance}}h2{{font-size:clamp({max(24, round(s['h2'] * .72))}px,3.4vw,{s['h2']}px);line-height:1.14;text-wrap:balance}}"
            f"h3{{font-size:{s['lg']}px;line-height:1.3}}.sub{{font-size:{s['lg']}px;line-height:1.5}}"
            f"section{{padding:{sp * 9}px 0}}.hero,.hero2{{padding:{sp * 10}px 0 {sp * 8}px}}"
            f".card,.tile,.band,.player,.bo,.proof,details,.steps div,.ph{{border-radius:var(--r)}}.btn,input,textarea,select{{border-radius:{max(4, r - 2)}px}}"
            f".btn{{min-height:52px;font-family:var(--bf);font-weight:700;letter-spacing:.005em;box-shadow:0 1px 0 rgba(0,0,0,.08),0 8px 20px -10px {t['accent']}}}"
            f"nav{{background:color-mix(in srgb,var(--bg) 92%,transparent)}}.navcta{{background:var(--ink);border-radius:{max(4, r - 2)}px}}"
            f".pill{{text-transform:uppercase;letter-spacing:.08em;font-size:12px;font-weight:700}}"
            f".n{{color:var(--acc)}}.dot{{border-radius:{min(r, 6)}px}}"
            + (f"body.v-band .hero{{background:var(--ink);color:#fff}}body.v-band .hero h1,body.v-band .hero .mark{{color:#fff}}body.v-band .hero .sub,body.v-band .hero .trust{{color:rgba(255,255,255,.82)}}"
               f"body.v-band .hero .pill{{background:rgba(255,255,255,.1);color:#fff}}body.v-band .hero h1 em{{color:{_fill(t['accent'], t['ink'], 4.6) if D.contrast(t['accent'], t['ink']) < 4.6 else t['accent']}}}"
               f"body.v-band .hero .card{{color:var(--ink)}}" if band else "")
            + ("body.v-centred .hero .grid{grid-template-columns:1fr;max-width:760px;margin:0 auto;text-align:center}body.v-centred .hero .sub{margin:0 auto}"
               "body.v-centred .hero .trust{justify-content:center}body.v-centred .hero .card{text-align:left}" if t["hero"] == "centred" else "")
            + "@media(max-width:860px){.hero,.hero2{padding:32px 0 32px}section{padding:44px 0}h1{line-height:1.08}}")

def body_class(t): return f"v-{t['hero']} p-{t['pair']}"

def apply(html_doc, t, base=""):
    """Put the design layer on any rendered funnel page (sites.render / vslfunnel.render_page output)."""
    if not t: return html_doc
    h = html_doc.replace("</head>", f"<style>{css(t, base)}</style></head>", 1)
    return re.sub(r"<body(?:\s+class=\"([^\"]*)\")?>", lambda m: f'<body class="{(m.group(1) + " ") if m.group(1) else ""}{body_class(t)}">', h, count=1)

def ad_kit(t, brand="", images=None):
    """The same brand on the ads (ad_design kit format), so the ad and the page look like one business (S-P1, S-AD7)."""
    h, l, s = _hls(t["accent"])
    return {**D.DEFAULT, "ink": t["ink"], "paper": t["paper"], "accent": t["accent"], "accent2": _from_hls((h + 0.08) % 1, 0.62, min(1, s + 0.1)),
            "source": "funnelpro", "name": (brand or "")[:40], "images": images or {}, "font": FONTS[t["head_font"]]}
