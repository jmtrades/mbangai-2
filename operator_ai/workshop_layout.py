"""Versioned compositions for new registration pages. No external graphics or tracking.

The content, consent controls, schedule, form target and publication policy
belong to the originating builder. Existing records have no workshop plan.
"""

from hashlib import sha256
from html import escape
import re


SUBJECTS = {
    "motion": r"fitness|workout|strength|running|pilates|athletes?|gym",
    "map": r"agency|agencies|sales team|lead gen\w*|prospecting|outreach|b2b",
    "space": r"real estate|property|architect\w*|interiors?|viewings?",
    "lab": r"traders?|trading|market replay|finance|journal|portfolio",
    "shelf": r"skincare|cosmetics?|serums?|beauty|makeup|skin care",
    "letter": r"founders?|leaders?|managers?|coaching|executive|mentors?|consultancy",
}
# The final two non-representational marks also suit subjects without a literal prop.
FAMILIES = {
    "motion": ("race", "border", "panel"),
    "map": ("atlas", "border", "desk"),
    "space": ("column", "panel", "atlas"),
    "lab": ("desk", "panel", "border"),
    "shelf": ("display", "atlas", "column"),
    "letter": ("folio", "column", "desk"),
    "orbit": ("border", "atlas", "display", "folio"),
    "weave": ("panel", "column", "race", "desk"),
}


def plan(copy, niche="", design=None):
    """Store choices only. Replaying an existing design never fetches a profile."""
    if not design:
        return None
    w = copy.get("web") or copy
    material = " ".join(
        str(v or "")
        for v in (
            niche,
            copy.get("who"),
            w.get("eyebrow"),
            w.get("headline"),
            w.get("sub"),
        )
    )
    digest = sha256((str(copy.get("brand")) + "\n" + material).encode()).digest()
    subject = next(
        (
            key
            for key, rx in SUBJECTS.items()
            if re.search(r"\b(?:" + rx + r")\b", material, re.I)
        ),
        None,
    )
    if not subject:
        subject = ("orbit", "weave")[digest[2] % 2]
    family = FAMILIES[subject]
    # Keep the most direct visual reading for most offers. Change the composition
    # within the subject when the typography and layout allow more room.
    index = 1 + digest[4] % (len(family) - 1) if digest[3] % 4 == 0 else 0
    # A centred signature suits a letter, while a front-facing product needs
    # a wide showcase. Never squeeze a short, punchy poster into a thin rail.
    primary = {
        "editorial": ("motion", "letter"),
        "centred": ("letter", "shelf"),
        "poster": ("motion", "map"),
        "split-rev": ("shelf", "map"),
    }
    if subject in primary.get(design.get("hero"), ()):
        index = 0
    return {
        "version": 1,
        "subject": subject,
        "family": family[index],
        "seed": digest[0],
    }


def _drawing(subject, seed):
    from .subject_art import _shelf

    if subject == "shelf":
        return _shelf(seed, seed % 3, False)
    if subject == "motion":
        track = "".join(
            f'<path d="M-30 {410-23*i}H195 Q{340-i*12} {410-23*i} {472-i*20} {160-i*12}T910 {60-22*i}" stroke-width="{20 if i==seed%6+1 else 4}"/>'
            for i in range(10)
        )
        art = track + '<path d="M85 167v277m32-277v277" stroke-width="7"/>'
    elif subject == "space":
        art = "".join(
            f'<path d="M{80+i*77} 410V{196+i*19}a{140-i*12} {140-i*12} 0 0 1 {280-i*24} 0V410"/>'
            for i in range(7)
        )
        art += '<path d="M32 410H886M80 440H820M450 374H840"/><circle cx="730" cy="136" r="65" fill="currentColor" opacity=".22"/>'
    elif subject == "map":
        x = 380 + seed % 90
        art = f'<path d="M100 240H{x}M{x} 240C620 240 525 80 752 80M{x} 240C620 240 525 400 752 400M{x} 240H752" stroke-dasharray="9 6"/>'
        for cx, cy, r in (
            (100, 240, 42),
            (x, 240, 78),
            (752, 80, 50),
            (752, 240, 50),
            (752, 400, 50),
        ):
            art += f'<circle cx="{cx}" cy="{cy}" r="{r}" fill="var(--canvas)"/><circle cx="{cx}" cy="{cy}" r="{r//3}" fill="currentColor"/>'
        art += f'<circle cx="{x}" cy="240" r="116" opacity=".25"/>'
    elif subject == "lab":
        # A blank time dial, never a chart of invented market movements.
        art = "".join(
            f'<path transform="rotate({i*6} 450 240)" d="M450 34v{38 if i%5==0 else 16}" stroke-width="{8 if i%5==0 else 3}"/>'
            for i in range(60)
        )
        art += '<circle cx="450" cy="240" r="132" stroke-dasharray="3 9"/><path d="M450 135V240L562 178" stroke-width="11"/><circle cx="450" cy="240" r="14" fill="currentColor"/>'
    elif subject == "letter":
        art = "".join(
            f'<rect x="{158+i*28}" y="{44+i*28}" width="485" height="305" rx="10" fill="var(--canvas)"/>'
            for i in range(5)
        )
        art += '<path d="M320 224H658M320 260H554M320 296H590M320 332H494"/><path d="M496 393q83-126 36-24t58 2q-34 72 35 12l54-6" stroke-linecap="round" stroke-width="7"/>'
    else:
        art = "".join(
            f'<ellipse cx="450" cy="240" rx="{145+i*14}" ry="{62+i*4}" transform="rotate({seed%35+i*(4 if subject=="weave" else 10)} 450 240)"/>'
            for i in range(15)
        )
    return (
        '<svg viewBox="0 0 900 480" aria-hidden="true" fill="none" stroke="currentColor" stroke-width="4">'
        + art
        + "</svg>"
    )


def hero(config, *, eyebrow, headline, sub, form, cta, anchor, intro=""):
    """All text arguments are plain text. Only trusted builder fragments supply form and intro."""
    if (
        not isinstance(config, dict)
        or config.get("version") != 1
        or anchor not in ("register", "top")
    ):
        return ""
    subject, layout, seed = (config.get(k) for k in ("subject", "family", "seed"))
    if (
        not isinstance(subject, str)
        or layout not in FAMILIES.get(subject, ())
        or type(seed) != int
        or not 0 <= seed <= 255
    ):
        return ""
    title = f'<div class="work-title"><p class="work-label">{escape(eyebrow)}</p><h1>{escape(headline)}</h1></div>'
    jump = f'<a class="btn work-jump" href="#{anchor}">{escape(cta)}</a>'
    desc = f'<div class="work-info"><p class="sub">{escape(sub)}</p>{jump}{intro}</div>'
    art = f'<div class="work-art" aria-hidden="true">{_drawing(subject,seed)}</div>'
    # The detailed webinar form supplies its own anchor.
    box = (
        '<div class="work-form"'
        + (' id="top"' if anchor == "top" else "")
        + ">"
        + form
        + "</div>"
    )
    if layout in ("column", "folio"):
        main = title + '<div class="work-columns">' + art + desc + "</div>"
    elif layout in ("desk", "panel"):
        main = '<div class="work-mast">' + art + title + "</div>" + desc
    elif layout == "atlas":
        main = title + art + desc
    else:
        main = title + desc + art
    return f'<header class="workshop ws-{layout}" data-subject="{subject}"><div class="work-wrap"><div class="work-main">{main}</div>{box}</div></header>'


def finish(doc):
    if '<header class="workshop ws-' not in doc:
        return doc
    return doc.replace("</head>", f"<style>{CSS}</style></head>", 1)


CSS = """
.workshop{--canvas:var(--bg);--dark:var(--ink);--page:var(--card);--pop:var(--acc);background:var(--canvas);color:var(--ink);overflow-wrap:anywhere}
.work-wrap{width:min(calc(100% - 72px),1220px);margin:auto;display:grid;grid-template-columns:minmax(0,1.3fr) minmax(335px,.86fr);gap:clamp(32px,6vw,102px);padding:clamp(42px,5vw,80px) 0;align-items:start}
.work-main,.work-form,.work-info,.work-title{min-width:0}
.work-title h1{font-size:clamp(39px,5vw,76px);line-height:1.02;letter-spacing:-.047em;text-wrap:balance;max-width:19ch;color:inherit}
.work-label{font-size:12px;font-weight:700;letter-spacing:.105em;text-transform:uppercase;margin-bottom:23px;line-height:1.6}
.work-info .sub{color:inherit;max-width:48ch;font-size:clamp(17px,1.48vw,22px);line-height:1.52;margin:24px 0 0;text-wrap:pretty}
.work-info .fine{color:inherit;text-align:start}
.work-art{display:grid;place-items:center;overflow:hidden;position:relative;color:var(--accent-t,var(--ink));margin:26px 0 0}
.work-art svg{display:block;width:100%;height:clamp(174px,17vw,252px)}
.workshop .btn.work-jump{display:none}
.work-form{align-self:center;text-align:left;color:var(--ink)}
.work-form,.workshop #register{scroll-margin-top:95px}
.workshop~.sticky{background:var(--bg)}
.work-form form{background:var(--card);color:var(--ink);margin:0}
.work-form input:not([type=checkbox]):not([type=hidden]){max-width:100%;font-size:16px}
.work-form .btn{margin-bottom:0;min-height:48px}
.ws-race .work-main{background:var(--acc);color:var(--acc-ink);padding:clamp(24px,4vw,60px) clamp(24px,4vw,60px) 0;overflow:hidden}
.ws-race .work-art{margin-inline:-6vw;color:inherit}
.ws-race .work-art svg{transform:scale(1.3);transform-origin:top}
.ws-race h1{font-weight:850;max-width:16ch}
.ws-race .work-info .btn.work-jump{background:var(--acc-ink);color:var(--acc)}
.ws-race .work-info .wr-when{background:var(--card);color:var(--ink)}
.ws-atlas .work-art,.ws-desk .work-art{background:radial-gradient(var(--line) .95px, transparent 1px) 0 0/15px 15px}
.ws-atlas .work-art{border:1px solid var(--line)}
.ws-atlas{background:var(--soft)}
.ws-atlas .work-art{--canvas:var(--acc);background:radial-gradient(color-mix(in srgb,var(--acc-ink) 25%,transparent) .95px,transparent 1px) 0 0/15px 15px,var(--acc);color:var(--acc-ink)}
.ws-atlas .work-title h1{max-width:17ch}
.ws-atlas .work-wrap{grid-template-columns:minmax(320px,.86fr) minmax(0,1.25fr)}
.ws-atlas .work-main{grid-area:1/2}
.ws-atlas .work-form{grid-area:1/1}
.ws-column .work-title,.ws-folio .work-title{border-top:2px solid currentColor;padding-top:16px}
.ws-column h1,.ws-folio h1{font-weight:530;line-height:1.07}
.ws-column .work-art{background:var(--soft);--canvas:var(--soft);border-radius:50% 50% 0 0;padding-top:17px;margin-top:32px}
.ws-folio .work-columns{display:flex;flex-direction:column-reverse}
.ws-folio{background:var(--ink)}
.ws-folio .work-wrap{max-width:1090px;align-items:center}
.ws-folio .work-main,.ws-folio .work-art{color:var(--bg)}
.ws-folio .work-label{margin:0 0 34px}
.ws-folio .work-title h1{font-size:clamp(44px,5.5vw,88px);font-style:italic}
.ws-folio .work-info .wr-when{background:var(--bg);color:var(--ink)}
.ws-folio .work-form{padding:18px;border:1px solid color-mix(in srgb,var(--bg) 36%,transparent)}
.ws-folio .work-main{--canvas:var(--ink)}
.ws-folio .work-form .wr-card{background:var(--card)}
.ws-folio .work-main{border-inline-start:1px solid var(--line);padding-inline-start:32px}
.ws-folio .work-art{transform:rotate(-6deg)}
.ws-desk{background:var(--soft);--canvas:var(--soft)}
.ws-desk .work-mast{display:flex;flex-direction:column;align-items:flex-start}
.ws-desk .work-art{width:100%;margin:0 0 26px;border:1px solid var(--line);color:var(--ink)}
.ws-desk .work-label{font-family:ui-monospace,monospace;letter-spacing:.07em}
.ws-desk h1{font-size:clamp(39px,4.3vw,65px)}
.ws-display .work-main{text-align:center}
.ws-display h1{margin-inline:auto;font-weight:520}
.ws-display .work-info p{margin-inline:auto}
.ws-display .work-art{background:linear-gradient(165deg,var(--bg),var(--soft));padding-block:24px}
.ws-display .work-art svg{filter:drop-shadow(-9px 10px 6px #0001)}
.ws-panel .work-art{color:var(--acc-ink);--canvas:var(--acc);background:var(--canvas);margin:0 0 26px;border-radius:24px}
.ws-border .work-wrap{border:1px solid var(--line);padding:42px;gap:48px}
.ws-border{padding:40px 0}
.ws-border .work-label{border-left:4px solid var(--acc);padding-left:10px}
@media(max-width:900px){
 .workshop .work-wrap{display:flex;flex-direction:column;gap:26px;width:min(670px,100% - 34px);padding:26px 0}
 .work-main,.work-form{width:100%}
 .workshop .work-main,.workshop .work-mast,.workshop .work-columns{display:contents}
 .workshop .work-title{order:1}
 .workshop .work-info{order:2}
 .workshop .work-art{order:3;width:100%;margin:0}
 .workshop .work-art svg{height:145px}
 .workshop .work-form{order:4}
 .workshop .work-title h1{font-size:clamp(34px,8vw,50px);max-width:none}
 .workshop .work-label{margin-bottom:14px;font-size:11px}
 .workshop .work-info .sub{margin:0}
 .workshop .btn.work-jump{display:block;margin:22px auto 0;max-width:420px;min-height:48px}
 .ws-folio .work-title{margin-top:12px}
 .ws-folio .work-title h1{font-size:clamp(41px,10vw,64px)}
 .ws-folio .work-form{padding:0;border:0}
 .ws-folio .work-art{height:114px;transform:none}
 .ws-folio .work-art svg{height:114px}
 .ws-folio .work-info .btn.work-jump{background:var(--bg);color:var(--ink)}
 .ws-atlas .work-art{order:1;height:106px}
 .ws-atlas .work-art svg{height:100%}
 .ws-race{background:var(--acc)}
 .ws-race .work-info,.ws-race .work-art{color:var(--acc-ink)}
 .ws-race .work-form{color:var(--ink)}
 .ws-border{padding:0}
 .ws-border .work-wrap{border:0}
 .ws-display .work-art{padding-block:4px}
}
"""
