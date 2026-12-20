"""Editorial artwork for short exercises without a matching client photo library.

The artwork uses only the current brief's title, question, action and steps.
No made-up dashboard, quote, price, result, or borrowed brand assets.
"""

from html import escape
import re

from . import ad_design as design, verifier

STYLES = ("feature", "steps", "founder")


def usable(copy, kit):
    if not (
        kit.get("independent_artwork")
        and copy.get("outline_brand")
        and copy.get("grounded")
    ):
        return False
    bullets = copy.get("bullets", [])
    if len(bullets) != 3 or len(set(bullets)) != 3 or max(map(len, bullets)) > 40:
        return False
    fields = [copy.get(k, "") for k in ("headline", "sub", "cta", "outline_brand")]
    return all(
        isinstance(x, str) and x and len(x) <= n
        for x, n in zip(fields, (58, 90, 20, 40))
    ) and not any(
        verifier.inspect(x) or re.search(r"[<>]|\bDEMO\b", x, re.I)
        for x in [*fields, *bullets]
    )


def _theme(k, face):
    ink, paper, accent = (
        k.get(key) if design._HEX.fullmatch(str(k.get(key))) else design.DEFAULT[key]
        for key in ("ink", "paper", "accent")
    )
    if design.contrast(ink, paper) < 4.5:
        paper = design.on(ink, "#000000")
    on = design.on(accent, "#000000")
    accent_text = accent if design.contrast(accent, paper) >= 4.5 else ink
    return (
        f"@font-face{{font-family:Title;src:url({design._font_uri(face)});font-weight:100 900}}"
        f"@font-face{{font-family:Body;src:url({design._font_uri('intertight')});font-weight:100 900}}"
        f":root{{--dark:{ink};--page:{paper};--pop:{accent};--label:{on};--edge:{accent_text}}}"
    )


# A hand-drawn underline and folded sheets, assembled as actual vector elements.
SWASH = """<svg aria-hidden="true" viewBox="0 0 400 40" preserveAspectRatio="none"><path fill="currentColor" d="M1 23 Q134 -6 399 11 L383 18 Q194 8 28 33 L38 25 Z"/></svg>"""
CLIP = """<svg class="clip" viewBox="0 0 74 200"><defs><linearGradient id="metal"><stop stop-color="#7f817d"/><stop offset=".25" stop-color="#ededed"/><stop offset=".62" stop-color="#aaa8a3"/><stop offset="1" stop-color="#555758"/></linearGradient></defs><path fill="none" stroke="url(#metal)" stroke-width="10" stroke-linecap="round" d="M12 42V158C12 199 63 199 63 158V32C63 1 27 1 27 31V142C27 161 46 161 46 142V52"/></svg>"""
BASE = """
*{margin:0;padding:0;box-sizing:border-box}
html,body{width:100%;height:100%;overflow:hidden;font:500 3.3vw/1.2 Body,sans-serif;color:var(--dark);background:var(--page)}
.ad{position:relative;width:100%;height:100%;overflow:hidden}
.field{position:absolute;inset:6.2vw;display:flex;flex-direction:column;justify-content:space-between;gap:3vw}
@media(min-aspect-ratio:1/2) and (max-aspect-ratio:2/3){.field{inset:17vw 7.5vw 30vw 6.5vw}}
header,footer{display:flex;align-items:center;justify-content:space-between;gap:3vw}
header{font-size:3vw;font-weight:720;letter-spacing:-.02em}
.name{display:flex;align-items:center;gap:1.5vw}
.name:before{content:"";display:block;width:2.6vw;height:2.6vw;flex-shrink:0;transform:rotate(-19deg);background:repeating-linear-gradient(90deg,currentColor 0 .32vw,transparent .32vw .58vw)}
.tag{font:600 2.2vw Body;letter-spacing:.14em;text-transform:uppercase}
h1{font:700 10vw/.97 Title;letter-spacing:-.044em;text-wrap:balance}
h1 em{position:relative;font-weight:inherit;font-style:normal;white-space:nowrap}
em svg{position:absolute;width:106%;height:.32em;left:-.04em;bottom:-.16em;color:var(--pop)}
footer{font-size:3.45vw;letter-spacing:-.015em}
footer p{max-width:59vw;text-wrap:pretty}
footer strong{display:block;flex-shrink:0;font:bold 3vw Body;padding:2.1vw 2.6vw;border-radius:4vw;background:var(--pop);color:var(--label)}
li{list-style:none}
.sheet{position:relative;box-shadow:0 .4vw .6vw #0002,0 3vw 5vw #0002,inset 0 0 0 .08vw #0001;background:linear-gradient(125deg,#fff,#f8f6eb);color:#1a1e22}
.clip{position:absolute;filter:drop-shadow(.25vw .4vw .28vw #0005);width:5.5vw;top:-4.2vw;right:6vw;transform:rotate(8deg)}
.pad{width:88%;margin:0 auto;position:relative;transform:rotate(-4deg)}
.pad:before{content:"";position:absolute;inset:0;transform:rotate(9deg) translate(1vw,0);background:var(--pop);box-shadow:0 1vw 3vw #0003}
.pad .sheet{padding:4vw 5vw 3vw}
.pad li{display:flex;align-items:center;border-bottom:.15vw solid #b4c1ca;padding:1.5vw 0;font-size:3.6vw;line-height:1.12;gap:2.4vw;letter-spacing:-.02em}
.pad li:before{content:"";display:block;width:2.7vw;height:2.7vw;border:.22vw solid currentColor;border-radius:.4vw;flex-shrink:0}
.pad li:last-child{border:0}
.feature{background:radial-gradient(ellipse at 80% 55%,#ffffff12,transparent 70%),var(--dark);color:var(--page)}
.feature header{border-bottom:.15vw solid;padding-bottom:2.4vw}
.feature h1{font-weight:550;letter-spacing:-.045em}
.feature h1 em svg{color:currentColor}
.feature footer strong{background:var(--page);color:var(--dark)}
.steps{background:var(--page)}
.steps h1{font-size:9vw;color:var(--dark);font-weight:800}
.steps em{color:var(--edge)}
.steps em svg{display:none}
.steps .folders{padding-top:4.2vw;filter:drop-shadow(0 1.4vw 1.2vw #0002)}
.folder{position:relative;padding:2.1vw 3vw 4.2vw;display:flex;align-items:center;border-radius:1.2vw;box-shadow:0 -.6vw 1.3vw #0002;gap:4vw}
.folder:before{content:"";position:absolute;height:3vw;top:-2.6vw;width:23vw;left:2vw;border-radius:1.1vw 1.1vw 0 0;background:inherit;transform:skew(24deg)}
.folder b{font:520 2.9vw Body;letter-spacing:.12em}
.folder:first-child{background:var(--dark);color:var(--page)}
.folder:nth-child(2){background:var(--pop);color:var(--label)}
.folder:nth-child(2):before{left:31vw}
.folder:last-child{background:#fffcf3;color:#1d2523;padding-bottom:2.2vw}
.folder:last-child:before{left:60vw}
.founder{background:repeating-linear-gradient(90deg,#00000008 0 .08vw,transparent .08vw 4vw),repeating-linear-gradient(#00000008 0 .08vw,transparent .08vw 4vw),var(--page)}
.founder .receipt{padding:5.5vw 4.8vw;width:91%;align-self:center;transform:rotate(2.5deg)}
.receipt:before,.receipt:after{content:"";position:absolute;left:0;width:100%;height:1vw;background:linear-gradient(45deg,transparent 50%,#fcfaf3 50%) 0 0/2vw 1vw,linear-gradient(-45deg,transparent 50%,#fcfaf3 50%) 0 0/2vw 1vw;bottom:-.9vw}
.receipt:before{top:-.9vw;transform:rotate(180deg)}
.receipt h1{font-size:9vw;font-weight:630;line-height:1;letter-spacing:-.055em}
.receipt ol{border-block:.22vw dashed #928e85;padding:2vw 0;margin:4vw 0;display:grid;gap:1.3vw}
.receipt li{display:flex;gap:1.4vw;align-items:center;justify-content:space-between;font-size:3.45vw}
.receipt li:after{content:"";width:9vw;border-bottom:.2vw solid #292925;align-self:end}
.bars{height:4.4vw;width:57%;margin:auto;background:repeating-linear-gradient(90deg,#242321 0 .16vw,transparent .16vw .5vw,#242321 .5vw .9vw,transparent .9vw 1vw,#242321 1vw 1.8vw,transparent 1.8vw 2.1vw)}
@media(min-aspect-ratio:1/1){.field{gap:2vw}.feature h1{font-size:8.6vw}.steps h1{font-size:8.3vw}.receipt h1{font-size:7vw}.founder .receipt{padding:3vw 4vw}.pad li{padding:1.1vw 0}}
"""


def _words(line):
    return " ".join(f'<span class="w">{escape(word)}</span>' for word in line.split())


def _headline(copy):
    before, _, last = copy["headline"].rpartition(" ")
    return f"<h1>{_words(before)} <em>{_words(last)}{SWASH}</em></h1>"


def _paper(points, cls="pad"):
    return (
        f'<div class="{cls}"><div class="sheet">{CLIP}<ol>'
        + "".join(f"<li>{escape(s)}</li>" for s in points)
        + "</ol></div></div>"
    )


def artwork(c, k, layout):
    title, sub, cta, brand = (
        escape(c[key]) for key in ("headline", "sub", "cta", "outline_brand")
    )
    steps = c["bullets"]
    head = _headline(c)
    from . import subject_art

    subject = subject_art.scene(c)
    if subject:
        face, content = subject_art.content(c, subject, head, STYLES.index(layout))
    elif layout == "steps":
        face = "intertight"
        content = (
            head
            + '<ol class="folders">'
            + "".join(
                f'<li class="folder"><b>0{i}</b>{escape(text)}</li>'
                for i, text in enumerate(steps, 1)
            )
            + "</ol>"
        )
    elif layout == "founder":
        face = "spacegrotesk"
        content = (
            '<div class="receipt sheet">'
            + head
            + "<ol>"
            + "".join(f"<li>{escape(s)}</li>" for s in steps)
            + '</ol><div class="bars"></div></div>'
        )
    else:
        face = "newsreader"
        content = head + _paper(steps)
    css = _theme(k, face) + BASE + (subject_art.STYLES if subject else "")
    return f"""<!doctype html><meta charset="utf-8"><title>{title}</title><style>{css}</style>
    <div class="ad {layout} {subject}"><div class="field"><header><div class="name">{brand}</div></header>
    {content}<footer><p>{sub}</p><strong>{cta} ↗</strong></footer></div></div>"""


def fits(page):
    """If words or artwork collide, let the existing full renderer lay them out."""
    return page.evaluate("""async () => {
      await document.fonts.ready;
      const field=document.querySelector('.field'),box=field.getBoundingClientRect();
      const children=Array.from(field.children).map(x=>x.getBoundingClientRect());
      return children.every((r,i)=>r.left>=0 && r.right<=innerWidth+1 && r.bottom<=box.bottom+1
        && (!i || children[i-1].bottom<=r.top+1))
        && Array.from(field.querySelectorAll('h1,li,p,strong,header')).every(x=>x.scrollWidth<=x.clientWidth+1)
    }""")


def film(c, k, dur):
    """Use the same spoken lines for the captions, visual beats and optional audio."""
    brand, cta = escape(c["outline_brand"]), escape(c["cta"])
    steps = c["bullets"]
    scene_end = dur * 0.78
    marks = [0, dur * 0.24, dur * 0.42, dur * 0.60, scene_end, dur * 0.90, dur]
    caps = [
        (a, b, t)
        for a, b, t in zip(
            marks, marks[1:], (c["headline"], *steps, c["outline_brand"], c["cta"])
        )
    ]
    css = (
        _theme(k, "newsreader")
        + BASE
        + """
.field{justify-content:center;gap:10vw;perspective:180vw}
.field .pad{width:94%}
.pad .sheet{padding:5vw 6vw 6vw}
.pad li{font-size:4.7vw;padding:2vw 0;position:relative}
.pad li svg{position:absolute;width:5vw;height:5vw;left:-.8vw;top:calc(50% - 3vw);stroke:#235a43;stroke-linecap:round;fill:none;stroke-width:5}
h1{text-align:center;font-size:10.5vw}
.w{display:inline-block;white-space:nowrap}.ln{min-width:0;flex:1;display:block}
header{justify-content:center;font-size:4vw}
.reveal{position:absolute;inset:0;background:var(--page);color:var(--dark);display:grid;place-content:center;text-align:center;padding:12vw;gap:8vw}
.reveal strong{font:560 9vw/1.08 Title}
.reveal span{justify-self:center;background:var(--dark);color:var(--page);border-radius:12vw;padding:3vw 6vw;font-size:5vw}
@keyframes land{0%{transform:translate(6vw,80vh) rotate(16deg) rotateX(16deg)}72%{transform:translateY(-1vw) rotate(-5deg)}100%{transform:rotate(-4deg)}}
@keyframes appear{0%{opacity:0;transform:translateY(1vw)}100%{opacity:1;transform:none}}
@keyframes tick{from{stroke-dashoffset:90}to{stroke-dashoffset:0}}
@keyframes lift{from{transform:translateY(100%)}to{transform:translateY(0)}}
@keyframes grow{from{transform:scale(.96)}to{transform:scale(1.02)}}
"""
    )
    rows = ""
    for i, item in enumerate(steps, 1):
        rows += f"""<li style="animation:appear .32s ease {marks[i]:.3f}s both"><svg viewBox="0 0 44 44"><path d="M5 20L16 32 Q23 20 39 6" stroke-dasharray="90" style="animation:tick .36s ease {marks[i]+.45:.3f}s both"/></svg><span class="ln">{_words(item)}</span></li>"""
    doc = f"""<!doctype html><meta charset="utf-8"><style>{css}</style><div class="ad feature">
    <div class="field"><header><div class="name">{brand}</div></header><div style="animation:grow {scene_end:g}s ease both">{_headline(c)}</div>
    <div class="pad" style="animation:land .6s ease {marks[1]-.48:.3f}s both"><div class="sheet">{CLIP}<ol>{rows}</ol></div></div></div>
    <div class="reveal" style="animation:lift .42s ease {scene_end-.26:.3f}s both"><strong>{brand}</strong><span style="animation:appear .28s ease {marks[5]:.3f}s both">{cta} ↗</span></div></div>"""
    return doc, caps
