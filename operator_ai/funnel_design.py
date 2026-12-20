"""funnelpro: the in-house "graphic designer". One design system per member, derived from their own brand and profile.

The generator itself lives in design_system.py (fonts, AA palettes, layout archetypes, ad styles, per-member persistence).
This module turns those tokens into the CSS layer + section order that goes on every rendered funnel / webinar / landing page:

design_for(profile, brand, website_kit=None, named_colour=None) -> tokens (pure, deterministic; for_member() is the persisted one)
css(tokens)   a CSS layer on top of sites.CSS / vslfunnel.XCSS: variables, self-hosted fonts, type scale, light/tinted/dark mode,
              hero style (split | split-rev | centred | band | poster | editorial | offset), backdrop (none | tint | band | accent |
              grid | dots | panel | glow), CTA style, section surfaces
apply(html, tokens)  injects the layer, sets body classes and reorders the movable sections (benefits / who / proof / questions /
              closing ask) to the member's archetype, so two members never get the same page skeleton. No JS, no third-party requests.
Rules: MB-CPY-0059 (one accent + ink/paper), MB-WEB-0075 (white space), MB-WEB-0103 (mobile-first, fast), STANDARDS S-P5..S-P7, S-X1/S-X2.
Every text colour the layer sets is a token that design_system.contrast_checks() verifies at WCAG AA."""
from __future__ import annotations
import re
from urllib.parse import quote
from . import ad_design as D
from . import design_system as DS

FONTS, FALLBACK, PAIRS = DS.FONTS, DS.FALLBACK, DS.PAIRS
family, tone_of, delta = DS.family, DS.tone_of, DS.delta

def design_for(profile=None, brand="", website_kit=None, named_colour=None):
    return DS.generate(profile, brand, website_kit=website_kit, named_colour=named_colour)

def _full(t):
    """Tokens from an older build (v1: no mode/cta/surface/accent_text) get safe defaults so old funnels still render."""
    if t.get("v") == DS.V: return t
    x = dict(t); x.setdefault("mode", "light"); x.setdefault("card", "#ffffff"); x.setdefault("accent_text", t.get("accent"))
    x.setdefault("band", t.get("ink")); x.setdefault("band_ink", "#ffffff"); x.setdefault("band_muted", "#e5e7eb")
    x.setdefault("band_accent", DS.ensure(t.get("accent", "#2f5bff"), t.get("ink", "#111827"))); x.setdefault("body_kind", "sans")
    x.setdefault("cta", "block"); x.setdefault("surface", "lines"); x.setdefault("archetype", None)
    if ">" not in str(x.get("order") or ""): x["order"] = None   # v1 'learn-first' / 'who-first' was never applied
    return x

def scale(t):
    b, r = t["base"], t["ratio"]
    return {"sm": round(b / r, 1), "body": b, "lg": round(b * r, 1), "h3": round(b * r ** 2, 1), "h2": round(b * r ** 3.2, 1), "h1": round(b * r ** 4.6, 1)}

def font_faces(t, base=""):
    out = []
    for f in dict.fromkeys([t["head_font"], t["body_font"]]):
        out.append(f'@font-face{{font-family:"{FONTS[f]}";src:url("{base}/fx/fonts/{f}.woff2") format("woff2");font-weight:300 900;font-display:swap}}')
    return "".join(out)

def _tick(colour):
    svg = (f"<svg xmlns='http://www.w3.org/2000/svg' viewBox='0 0 24 24'><path d='M6 12.5l4 4 8-9' fill='none' stroke='{colour}' "
           "stroke-width='2.6' stroke-linecap='round' stroke-linejoin='round'/></svg>")
    return 'url("data:image/svg+xml;utf8,' + quote(svg, safe="/:=' ") + '")'

def _hero_css(t, s):
    """Hero-variant rules. Webinar register pages use .hero2, VSL/landing use .hero: both must pick up the member's layout."""
    h = t["hero"]
    def sel(rest=""):
        r = rest or ""
        return f"body.v-{h} .hero{r},body.v-{h} .hero2{r}"
    left = (f"{sel(' .center')}{{text-align:left;margin-left:0}}{sel(' .center .check')}{{margin-left:0}}{sel(' .center .sub')}{{margin-left:0!important}}")
    if h == "band": return ""   # the dark band itself is the backdrop (_backdrop_css); the layout is the default split
    if h == "centred":
        return (f"{sel(' .grid')}{{grid-template-columns:1fr;max-width:760px;margin:0 auto;text-align:center}}{sel(' .sub')}{{margin:0 auto}}"
                f"{sel(' .trust')}{{justify-content:center}}{sel(' .card')},{sel(' form')}{{text-align:left}}")
    if h == "split-rev":
        return (f"@media(min-width:861px){{{sel(' .grid')}{{grid-template-columns:.85fr 1.15fr}}{sel(' .grid>:first-child')}{{order:2}}}}")
    if h == "poster":
        return (f"{sel(' .grid')}{{grid-template-columns:1fr;gap:40px}}{sel(' h1')}{{font-size:clamp(40px,7.4vw,{round(s['h1'] * 1.3)}px);line-height:.98;max-width:16ch}}"
                f"{sel(' .sub')}{{max-width:680px}}{sel(' .grid>:nth-child(2)')}{{max-width:640px}}" + left)
    if h == "editorial":
        return (f"{sel(' .wrap')}{{border-top:3px solid var(--ink);padding-top:36px}}@media(min-width:861px){{{sel(' .grid')}{{grid-template-columns:1.4fr .6fr;gap:64px}}}}"
                f"{sel(' .pill')}{{background:none;padding:0;color:var(--ink);letter-spacing:.14em}}{sel(' .pill i')}{{display:none}}"
                f"{sel(' h1 em')}{{font-style:italic;color:var(--accent-t)}}{sel(' .sub')}{{border-left:3px solid var(--acc);padding-left:16px}}" + left)
    if h == "offset":
        return (f"{sel()}{{background:var(--soft);border-radius:0 0 calc(var(--r) * 2 + 12px) calc(var(--r) * 2 + 12px);margin-bottom:24px}}"
                f"@media(min-width:861px){{{sel(' .grid>:nth-child(2)')}{{transform:translateY(48px)}}}}"
                f"{sel(' .card')}{{box-shadow:0 30px 60px -24px rgba(0,0,0,.35)}}")
    return ""

# Boxes that carry their own background: inside a coloured hero they keep the page's own text colours.
_BOXES = (".card", ".tile", ".steps div", "input", "textarea", "select", ".chap div", ".proof", ".opts label", ".bo", ".checks div", ".res a")

def _backdrop_css(t):
    """What sits behind the top of the page (design_system.BACKDROPS). The two coloured ones (band, accent) re-point the colour
    variables for everything inside the hero, so any text a template puts there is readable without a rule per element; boxes with
    their own background get the page's variables back. Every pair used is one contrast_checks() verifies."""
    b = DS.backdrop_of(t); bare = t.get("hero") == "editorial"   # the editorial hero sets its label as bare text: no pill behind it
    def sel(rest=""): return f"body.b-{b} .hero{rest},body.b-{b} .hero2{rest}"
    chip = f"{sel(' .check')}{{background:var(--card)}}" + ("" if bare else f"{sel(' .pill')}{{background:var(--card)}}")
    def scope(bg, ink, muted, acc_t, acc, acc_ink):
        line = f"color-mix(in srgb,{ink} 26%,{bg})"
        boxes = ",".join(sel(" " + x) for x in _BOXES)
        return (f"{sel()}{{--ink:{ink};--muted:{muted};--accent-t:{acc_t};--acc:{acc};--acc-ink:{acc_ink};--soft:{bg};--line:{line};background:{bg};color:{ink}}}"
                f"{boxes}{{--ink:{t['ink']};--muted:{t['muted']};--accent-t:{t['accent_text']};--acc:{t['accent']};--acc-ink:{t['on_accent']};"
                f"--soft:{t['soft']};--line:{t['line']}}}"
                + ("" if bare else f"{sel(' .pill')}{{background:transparent;border:1px solid {line}}}")
                + f"{sel(' .check')}{{background:transparent;border:2px solid currentColor}}"
                f"{sel(' .list div::before')}{{background-image:{_tick(acc_t)}}}")
    if b == "band": return scope(t["band"], t["band_ink"], t["band_muted"], t["band_accent"], t["accent"], t["on_accent"])
    if b == "accent": return scope(t["accent"], t["on_accent"], t["on_accent"], t["on_accent"], t["on_accent"], t["accent"])
    if b == "tint": return f"{sel()}{{background:var(--soft)}}" + chip
    if b == "grid":
        return (f"{sel()}{{background-image:linear-gradient(to bottom,transparent 35%,var(--bg)),linear-gradient(var(--line) 1px,transparent 1px),"
                "linear-gradient(90deg,var(--line) 1px,transparent 1px);background-size:auto,44px 44px,44px 44px}")
    if b == "dots":
        return (f"{sel()}{{background-image:linear-gradient(to bottom,transparent 35%,var(--bg)),"
                "radial-gradient(color-mix(in srgb,var(--ink) 18%,var(--bg)) 1.5px,transparent 1.7px);background-size:auto,22px 22px}")
    if b == "panel":
        two = "".join(f"body.b-panel.v-{h} .hero:has(.grid),body.b-panel.v-{h} .hero2:has(.grid){{background:linear-gradient(90deg,{g})}}"
                      for h, g in (("split", "var(--bg) 0 60%,var(--soft) 60%"), ("editorial", "var(--bg) 0 66%,var(--soft) 66%"),
                                   ("split-rev", "var(--soft) 0 40%,var(--bg) 40%")))
        return (f"{sel()}{{background:linear-gradient(180deg,var(--soft) 0 46%,var(--bg) 46%);border-top:4px solid var(--acc)}}"
                + chip + f"@media(min-width:861px){{{two}}}")
    if b == "glow":
        return (f"{sel()}{{background:radial-gradient(60% 90% at 100% 0%,var(--soft),transparent 72%),"
                "radial-gradient(48% 70% at 0% 100%,var(--soft),transparent 72%),var(--bg)}")
    return ""

def _cta_css(t):
    c, r = t["cta"], t["radius"]
    base = ".btn,.navcta{transition:transform .15s ease,filter .15s ease}"
    if c == "pill": return base + ".btn,.navcta{border-radius:999px}"
    if c == "sharp": return base + ".btn,.navcta{border-radius:0;text-transform:uppercase;letter-spacing:.07em;font-size:15px}"
    if c == "outline":
        return base + (f".btn{{background:transparent;color:var(--accent-t);border:2px solid var(--accent-t);box-shadow:none;border-radius:{max(4, r - 2)}px}}"
                       ".btn:hover{background:var(--acc);color:var(--acc-ink);border-color:var(--acc)}"
                       ".band .btn,body.v-band .hero .btn,.player~.btn{background:var(--acc);color:var(--acc-ink);border-color:var(--acc)}")
    if c == "raised":
        return base + (f".btn{{border-radius:{max(6, r)}px;box-shadow:0 5px 0 color-mix(in srgb,var(--acc) 62%,#000),0 14px 24px -12px var(--acc)}}"
                       ".btn:hover{transform:translateY(-2px)}.btn:active{transform:translateY(3px);box-shadow:0 2px 0 color-mix(in srgb,var(--acc) 62%,#000)}")
    if c == "arrow": return base + '.btn,.navcta{border-radius:999px}.btn::after{content:" \\2192";margin-left:.35em}'
    return base + f".btn{{border-radius:{max(4, r - 2)}px}}"

def _surface_css(t):
    s, sp = t["surface"], t["space"]
    if s == "alt":
        return "section{border-top:0}section:nth-of-type(even){background:var(--soft)}section:nth-of-type(even) .tile{background:var(--card)}"
    if s == "cards":
        return (f"section{{border-top:0;padding:{sp * 3}px 0}}section>.wrap{{background:var(--card);border:1px solid var(--line);border-radius:calc(var(--r) + 6px);"
                f"padding-top:{sp * 6}px;padding-bottom:{sp * 6}px}}section .tile{{background:var(--bg)}}section:has(.band)>.wrap{{background:none;border:0;padding-top:0;padding-bottom:0}}"
                "@media(max-width:860px){section>.wrap{margin:0 12px;padding-top:28px;padding-bottom:28px}}")
    if s == "plain": return f"section{{border-top:0;padding:{sp * 12}px 0}}footer{{border-top:0}}"
    return ""

def css(t, base=""):
    """The design layer. Goes AFTER sites.CSS (+ vslfunnel.XCSS) so it wins; class names stay the same, so every template keeps working."""
    t = _full(t)
    s = scale(t); hf = f'"{FONTS[t["head_font"]]}",{FALLBACK[t["head_kind"]]}'; bf = f'"{FONTS[t["body_font"]]}",{FALLBACK[t.get("body_kind") or "sans"]}'
    r = t["radius"]; sp = t["space"]; h1min = max(32, round(s["h1"] * 0.62)); dark = t.get("mode") == "dark"
    return (font_faces(t, base) +
            f":root{{--acc:{t['accent']};--acc-ink:{t['on_accent']};--accent-t:{t['accent_text']};--soft:{t['soft']};--ink:{t['ink']};--muted:{t['muted']};"
            f"--bg:{t['paper']};--card:{t['card']};--line:{t['line']};--band:{t['band']};--band-ink:{t['band_ink']};--band-muted:{t['band_muted']};"
            f"--band-accent:{t['band_accent']};--r:{r}px;--hf:{hf};--bf:{bf}{';color-scheme:dark' if dark else ''}}}"
            f"body{{font-family:var(--bf);font-size:{s['body']}px;line-height:1.6;background:var(--bg);color:var(--ink)}}"
            f"h1,h2,h3,.mark{{font-family:var(--hf);font-weight:{t['head_weight']};letter-spacing:{t['tracking']}em}}"
            f"h1{{font-size:clamp({h1min}px,5.4vw,{s['h1']}px);line-height:1.06;text-wrap:balance}}h2{{font-size:clamp({max(24, round(s['h2'] * .72))}px,3.4vw,{s['h2']}px);line-height:1.14;text-wrap:balance}}"
            f"h3{{font-size:{s['lg']}px;line-height:1.3}}.sub{{font-size:{s['lg']}px;line-height:1.5;color:var(--muted)}}"
            f"section{{padding:{sp * 9}px 0;border-top-color:var(--line)}}.hero,.hero2{{padding:{sp * 10}px 0 {sp * 8}px}}"
            f".card,.tile,.band,.player,.bo,.proof,details,.steps div,.ph{{border-radius:var(--r)}}input,textarea,select{{border-radius:{max(4, r - 2)}px}}"
            f".card,.tile,.steps div{{background:var(--card);border-color:var(--line);color:var(--ink)}}input,textarea,select{{background:var(--card);color:var(--ink);border-color:var(--line)}}"
            f".btn{{min-height:52px;font-family:var(--bf);font-weight:700;letter-spacing:.005em;background:var(--acc);color:var(--acc-ink)}}"
            f"nav{{background:color-mix(in srgb,var(--bg) 92%,transparent);border-bottom-color:var(--line)}}.navcta{{background:var(--acc);color:var(--acc-ink)}}"
            f".pill{{text-transform:uppercase;letter-spacing:.08em;font-size:12px;font-weight:700;color:var(--accent-t);background:var(--soft)}}"
            f".n,h1 em,.trust span::before,summary::after,.check{{color:var(--accent-t)}}.dot{{border-radius:{min(r, 6)}px}}.check{{background:var(--soft)}}"
            f".card .hint,.fine,details p,footer,.trust{{color:var(--muted)}}footer{{border-top-color:var(--line)}}details{{border-bottom-color:var(--line)}}"
            f".list div::before{{background-color:var(--soft);background-image:{_tick(t['accent_text'])}}}"
            f".steps div::before{{background:var(--acc);color:var(--acc-ink)}}.band{{background:var(--band);color:var(--band-ink)}}.band h2{{color:var(--band-ink)}}"
            # boxes the VSL pages draw on white: in dark mode the page ink is light, so they take the card colours like .card does
            f".chap div,.proof,.opts label,.bo,.checks div,.res a{{background:var(--card);color:var(--ink);border-color:var(--line)}}"
            + _hero_css(t, s) + _backdrop_css(t) + _cta_css(t) + _surface_css(t)
            + ("nav .navcta{display:inline-flex;align-items:center;justify-content:center;min-height:44px}"
               "details{padding-block:10px}details>summary{min-height:44px;align-items:center}"
               ".workshop .work-label{font-size:16px;letter-spacing:.055em;overflow-wrap:anywhere}"
               if t.get("touch_targets") == 1 else "")
            + ".btn.jump{display:none}form.card{scroll-margin-top:84px}@media(max-width:860px){.btn.jump{display:block;margin-top:18px}}"
            + "@media(max-width:860px){.hero,.hero2{padding:32px 0 32px}section{padding:44px 0}h1{line-height:1.08}body.v-offset .hero .grid>:nth-child(2),body.v-offset .hero2 .grid>:nth-child(2){transform:none}}")

def body_class(t):
    t = _full(t)
    return " ".join(x for x in (f"v-{t['hero']}", f"b-{DS.backdrop_of(t)}", f"p-{t['pair']}", f"m-{t.get('mode', 'light')}", f"c-{t.get('cta', 'block')}",
                                f"s-{t.get('surface', 'lines')}", f"a-{t['archetype']}" if t.get("archetype") else "") if x)

# ------------------------------------------------------------------ section order
_SEC = re.compile(r"<section\b[^>]*>.*?</section>", re.S)
def section_kind(s):
    if 'class="band"' in s: return "band"
    if "data-proof" in s or 'class="proof' in s or "Real results" in s or "Results across" in s: return "proof"
    if "<details" in s: return "faq"
    if "Who this is for" in s or "This is for you if" in s: return "who"
    if 'class="cols"' in s or "What you&#39;ll learn" in s or "What you&#39;ll get" in s: return "learn"
    return None

def reorder(html_doc, order):
    """Reorder the movable sections (benefits / who / proof / faq / closing ask) of the first run of consecutive sections to the
    member's archetype. Sections we don't recognise (sales letter, offer, forms, video) never move; nothing is added or removed."""
    if not order: return html_doc
    secs = list(_SEC.finditer(html_doc))
    if len(secs) < 2: return html_doc
    run = [secs[0]]
    for m in secs[1:]:
        if html_doc[run[-1].end():m.start()].strip() == "": run.append(m)
        elif len(run) < 2: run = [m]
        else: break
    if len(run) < 2: return html_doc
    blocks = [m.group(0) for m in run]
    if any(b.count("<section") > 1 for b in blocks): return html_doc   # nested sections: leave it alone
    kinds = [section_kind(b) for b in blocks]
    movable = [i for i, k in enumerate(kinds) if k]
    rank = {k: n for n, k in enumerate(order)}
    picked = sorted((blocks[i] for i in movable), key=lambda b: rank.get(section_kind(b), 99))
    out = list(blocks)
    for slot, b in zip(movable, picked): out[slot] = b
    return html_doc[:run[0].start()] + "".join(out) + html_doc[run[-1].end():]

_HERO = re.compile(r'<header class="hero2?"[^>]*>.*?</header>', re.S)
_HFORM = re.compile(r'<form class="card"([^>]*)>')
_HBTN = re.compile(r'<button class="btn" type="submit">(.*?)</button>', re.S)
def jump_button(html_doc):
    """On a phone the form sits under the headline, so its button is off the first screen. This puts a button with the same words
    under the promise line that jumps to the form. It shows at phone and tablet width only (the CSS layer hides it on a laptop,
    where the form is beside the headline). Pages without a form in the hero are returned unchanged."""
    m = _HERO.search(html_doc)
    if not m: return html_doc
    hero = m.group(0); f = _HFORM.search(hero); b = _HBTN.search(hero); s = hero.find('<p class="sub"')
    if not f or not b or s < 0 or s > f.start() or 'class="btn jump"' in hero: return html_doc
    got = re.search(r'\sid="([^"]+)"', f.group(1)); fid = got.group(1) if got else "form"
    end = hero.find("</p>", s) + 4
    hero = hero[:end] + f'<a class="btn jump" href="#{fid}">{b.group(1)}</a>' + hero[end:]
    if not got: hero = hero.replace(f.group(0), f'<form class="card" id="form"{f.group(1)}>', 1)
    return html_doc[:m.start()] + hero + html_doc[m.end():]

def apply(html_doc, t, base=""):
    """Put the design layer on any rendered funnel page (sites.render / vslfunnel.render_page output)."""
    if not t: return html_doc
    t = _full(t)
    h = jump_button(html_doc).replace("</head>", f"<style>{css(t, base)}</style></head>", 1)
    h = re.sub(r"<body(?:\s+class=\"([^\"]*)\")?>", lambda m: f'<body class="{(m.group(1) + " ") if m.group(1) else ""}{body_class(t)}">', h, count=1)
    if 'class="sheet ' in h: return h   # authored section sequence is part of the preview
    o = t.get("order")
    return reorder(h, o.split(">") if isinstance(o, str) and ">" in o else (o if isinstance(o, list) else None))

def ad_kit(t, brand="", images=None):
    """The same brand on the ads (ad_design kit format), so the ad and the page look like one business (S-P1, S-AD7)."""
    t = _full(t)
    h, l, s = DS._hls(t["accent"])
    ink = t["ink"] if t.get("mode") != "dark" else t["paper"]; paper = t["paper"] if t.get("mode") != "dark" else t["ink"]
    a2 = DS.ensure(DS._from_hls((h + 0.08) % 1, 0.62, min(1, s + 0.1)), ink)   # second accent sits on the dark ground in the ads: AA on it
    return {**D.DEFAULT, "ink": ink, "paper": paper, "accent": t["accent"], "accent2": a2,
            "source": "funnelpro", "name": (brand or "")[:40], "images": images or {}, "font": FONTS[t["head_font"]],
            "head_font": t["head_font"], "body_font": t["body_font"], "head_weight": t["head_weight"], "style": t.get("ad_style") or "bold-type"}
