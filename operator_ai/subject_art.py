"""Local, scalable illustrations of a training track, a dressing table or handmade pottery."""

from html import escape
from hashlib import sha256
import re


def scene(c):
    subject = " ".join([c["outline_brand"], c["headline"], c["sub"], *c["bullets"]])
    for name, pattern in [
        ("track", r"fitness|gym|workouts?|lifting|pilates|running|runners?|warm-up"),
        ("still", r"skin\w*|makeup|cosmetics?|serums?|beauty"),
        ("studio", r"ceramics?|stoneware|pottery|potters?|glazes?|kiln"),
    ]:
        if re.search(r"\b(?:" + pattern + r")\b", subject, re.I):
            return name
    return ""


def _track(seed, variant):
    # Perspective lane marks use a continuous course, never imply a measured data series.
    tilt = (-19, 16, -38)[variant]
    paths = "".join(
        f'<rect x="{i*38}" y="{i*38}" width="{1200-76*i}" height="{680-76*i}" rx="{340-38*i}" stroke-width="{3 if i!=seed%5+1 else 29}" opacity="{1 if i==seed%5+1 else .63}"/>'
        for i in range(8)
    )
    return f"""<svg class="trackart" viewBox="0 0 900 460" preserveAspectRatio="xMidYMid slice">
    <g transform="rotate({tilt},450,230) translate({-410 if variant==0 else 20}, {40-seed%110})" fill="none" stroke="currentColor">{paths}
    <path d="M485 0v264M508 0v264" stroke-width="5"/></g></svg>"""


def _shelf(seed, variant, clay):
    # No label, health claim, fabricated model or company logo on the illustrations.
    if clay:
        outlines = [
            "M-62 0L-62 87C-62 140 -138 128 -142 232Q-146 326 -83 390H83Q146 326 142 232C138 128 62 140 62 87L62 0Z",
            "M-160 0Q-152 148 -62 155L-62 177H62L62 155Q152 148 160 0Z",
            "M-127 0L-104 253Q-103 267 -70 267H70Q103 267 104 253L127 0Z",
        ]
        pieces = [
            f'<path d="{outlines[0]}" fill="url(#finish)"/><ellipse rx="62" ry="6" fill="var(--dark)"/>',
            f'<path d="{outlines[1]}" fill="url(#finish)"/><ellipse rx="160" ry="14" fill="var(--dark)"/>',
            f'<path d="M85 49C218 -22 188 179 88 188" fill="none" stroke="var(--pop)" stroke-width="26"/><path d="{outlines[2]}" fill="url(#finish)"/><ellipse rx="127" ry="12" fill="var(--dark)"/>',
        ]
    else:
        pieces = [
            '<rect x="-79" width="158" height="390" rx="25" fill="url(#finish)"/><rect x="-79" width="158" height="105" fill="url(#cap)" rx="8"/><path d="M-79 102H79" stroke="var(--dark)" stroke-width="4"/>',
            '<rect x="-139" y="5" width="278" height="172" rx="32" fill="url(#finish)"/><rect x="-139" width="278" height="62" rx="10" fill="url(#cap)"/>',
            '<rect x="-70" y="88" width="140" height="179" rx="27" fill="url(#finish)"/><rect x="-38" y="47" width="76" height="50" rx="4" fill="url(#cap)"/><rect x="-19" width="38" height="49" rx="14" fill="var(--dark)"/>',
        ]
    offsets = (390, 177, 267)
    order = ((0, 1), (0, 2), (2, 1))[variant]
    x = 345 + seed % 52
    objects = "".join(
        f'<g transform="translate({x+193*i} {435-offsets[j]})">{pieces[j]}</g>'
        for i, j in enumerate(order)
    )
    if clay:
        bowls = pieces[1]
        mug = pieces[2]
        if variant == 2:
            objects = "".join(
                f'<g transform="translate({450+i*4} {138+i*60})">{bowls}</g>'
                for i in range(3)
            )
        else:
            second = mug.replace("url(#finish)", "url(#cap)")
            objects = f'<g transform="translate(300 168)">{mug}</g><g transform="translate(621 168)">{second}</g>'
    return f"""<svg class="shelf" viewBox="0 0 900 480">
    <defs><linearGradient id="finish"><stop stop-color="var(--dark)"/><stop offset=".23" stop-color="var(--pop)"/>
    <stop offset=".78" stop-color="var(--pop)"/><stop offset="1" stop-color="var(--page)"/></linearGradient>
    <linearGradient id="cap"><stop stop-color="#968778"/><stop offset=".4" stop-color="#e5d6bd"/><stop offset=".74" stop-color="#fff6dc"/><stop offset="1" stop-color="#ac9981"/></linearGradient>
    <radialGradient id="base"><stop stop-color="var(--dark)" stop-opacity=".55"/><stop offset="1" stop-color="var(--dark)" stop-opacity="0"/></radialGradient>
    </defs><ellipse fill="url(#base)" cx="434" cy="435" rx="365" ry="34"/>{objects}</svg>"""


def content(c, subject, head, variant):
    seed = int.from_bytes(
        sha256((c["outline_brand"] + c["headline"]).encode()).digest()[:2], "big"
    )
    if subject == "track":
        from .design_system import PAIR

        art = _track(seed, variant)
        if variant == 2:
            return PAIR["heavy"][1], head + art + "<ul>" + "".join(
                f"<li>{escape(x)}</li>" for x in c["bullets"]
            ) + "</ul>"
        display_face = PAIR["heavy" if variant == 0 else "modern"][1]
        return display_face, head + art if not variant else art + head
    # The illustration must still demonstrate the right object on alternate exports.
    focus = c["headline"].casefold()
    prop = (
        2
        if "bowls" in focus or "untouched" in focus
        else 1
        if "glaze" in focus or "two bottles" in focus
        else 0
    )
    art = _shelf(seed, prop, subject == "studio")
    if variant == 1:
        return "manrope", '<div class="compare">' + art + head + "</div>"
    if variant == 2:
        return "lora", (head + art if subject == "studio" else art + head)
    return "newsreader", head + art


STYLES = """
.track .field{gap:3vw}
@media(min-aspect-ratio:1/2) and (max-aspect-ratio:2/3){.track .trackart{margin-left:-6.5vw}}
.trackart{display:block;flex:1 1 20vw;min-height:0;width:100vw;margin-left:-6.2vw;color:var(--pop)}
.track h1{text-transform:uppercase;letter-spacing:-.05em;font-size:9vw;font-weight:850;line-height:.96}
.track header,.studio header,.still header{border:0;padding:0}
.track.feature .trackart{color:var(--page);background:var(--pop)}
.track ul{display:flex;gap:3vw;font-size:3vw}
.track li{flex:1;border-top:.35vw solid;padding-top:1.7vw}
.track.founder,.still.founder,.studio.founder{color:var(--page);background:var(--dark)}
.track.founder .trackart{color:var(--page)}
.track.founder footer strong,.still.founder footer strong,.studio.founder footer strong{background:var(--page);color:var(--dark)}
.track.steps .trackart{background:var(--dark);color:var(--page)}
.track em svg,.still em svg,.studio em svg{display:none}
.still.feature,.studio.feature,.still.steps,.studio.steps{background:linear-gradient(140deg,var(--page) 30%,color-mix(in srgb,var(--pop) 16%,var(--page)) 68%,var(--page));color:var(--dark)}
.still.feature footer strong,.studio.feature footer strong{background:var(--dark);color:var(--page)}
.still.feature header,.studio.feature header,.still.founder header,.studio.founder header{align-self:center}
.still h1,.studio h1{line-height:1.01;font-size:9.8vw;letter-spacing:-.04em;text-align:center;font-weight:500}
.still h1 em,.studio h1 em{font-style:italic}
.shelf{align-self:center;width:100%;min-height:0;flex:1;max-height:72vw}
.compare{display:grid;grid-template-columns:1fr 1fr;align-items:center;gap:1vw}
.compare .shelf{height:46vw;width:66vw;margin-left:-12vw}
.compare h1{font-size:6.7vw;text-align:left;line-height:1.06;font-weight:700}
.still.steps .field,.studio.steps .field{border:1px solid;padding:4vw}
.still.steps .compare .shelf,.studio.steps .compare .shelf{margin-left:-15vw}
.studio.feature .field header{align-self:stretch;border-bottom:.18vw solid;padding-bottom:2vw}
.studio.feature .field h1{font-family:Body;text-align:left;font-size:8vw;font-weight:670;letter-spacing:-.05em}
.studio.feature .field h1 em{color:var(--edge)}
.studio.steps .compare{display:flex;flex-direction:column-reverse;gap:1.4vw}
.studio.steps .compare .shelf{margin:0;height:34vw;flex:none}
.studio.steps .compare h1{font-size:6.6vw;text-align:center}
.studio.founder .field h1{font-family:Body;font-weight:700;line-height:1;font-size:10vw}

.studio .shelf{filter:drop-shadow(-1.3vw 1vw .7vw #160f0925)}
@media(min-aspect-ratio:1/1){.still h1,.studio h1,.track h1{font-size:7.6vw}.compare h1{font-size:6.5vw}.track ul{font-size:2.6vw}}
"""
