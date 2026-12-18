"""Compile a brief to a saved page structure. A visitor only receives local HTML and CSS.
A section can stand alone, share the opening, or sit beside another section.
Unknown suggestions from the writer are ignored. No executable model output.
"""

from __future__ import annotations

import hashlib
import random
import re
import secrets

from . import design_system as ds
from .funnel_studio import calculator, e

OPEN = {
    "split": "Side by side",
    "lead": "Headline first",
    "column": "Reading column",
    "rail": "Sticky introduction",
    "stage": "Full-width feature",
    "reverse": "Feature first",
    "spread": "Offset spread",
}
TREAT = {
    "rows": "Index",
    "type": "Type specimen",
    "steps": "Timeline",
    "columns": "Columns",
    "check": "Checklist",
    "stairs": "Stepped",
    "focus": "Spotlight",
    "spreadlist": "Lead and side notes",
    "sequence": "Numbered chapters",
    "runin": "Continuous reading",
}
NAMES = {
    "offer": "What’s included",
    "method": "How it works",
    "audience": "Who this is for",
    "faq": "Questions",
}
BLOCKS = {"offer": "bullets", "method": "how", "audience": "for_who"}
START = ["offer", "method", "audience", "faq"]
PROMPT = (
    " For a landing page add an optional composition_plan object. Design a journey around this particular buyer's "
    "first decision, objections, offer and the research. Pick an opening (split, lead, column, rail, stage, reverse, spread), "
    "an order (list of offer, method, audience, faq, each once) and a treatment for each of offer, method and audience "
    "(rows, type, steps, columns, check, stairs, focus, spreadlist, sequence, runin). For example, explain a technical process with steps. "
    "Use a checklist only for things a visitor can genuinely check. Plain labels only. Never include code."
)


def hint(raw):
    if not isinstance(raw, dict):
        return {}
    result = {
        k: raw[k]
        for k in ["opening", *BLOCKS]
        if isinstance(raw.get(k), str) and raw[k] in (OPEN if k == "opening" else TREAT)
    }
    order = raw.get("order")
    if (
        isinstance(order, list)
        and len(order) == 4
        and all(isinstance(k, str) for k in order)
        and set(order) == set(START)
    ):
        result["order"] = order
    return result


def automatic(ask):
    # These named journeys are still addressable, as are all existing published pages.
    if re.search(
        r"free.?form|bespoke layout|original layout|surprise me|build from scratch",
        ask,
        re.I,
    ):
        return True
    return not re.search(
        r"open letter|sales letter|long.form|manifesto|full.bleed|photo essay|photo led|lookbook|portfolio site|choose (?:a|your) path|guided choice|product finder|quiz funnel|(?:workshop|event) (?:programme|program|schedule)|course syllabus|agenda layout|product demo|software demo|interactive demo|comparison tool|editorial|poster|brutalist|minimal|swiss|magazine|luxury|journal|bold typography|index layout|directory|interactive calculator|calculator first|chat demo|conversation first|centered|centred|workbook|spotlight|curriculum first",
        ask,
        re.I,
    )


def initial(c, ask, report, seed=None):
    seed = seed or secrets.token_hex(12)
    plan = hint(c.pop("composition_plan", None))
    patterns = (report or {}).get("patterns") or []
    order = list(START)
    rng = random.Random("order:" + seed)
    rng.shuffle(order)
    lead = (
        "audience"
        if "comparison" in patterns
        else "method"
        if "process" in patterns
        else "offer"
        if "included" in patterns
        else "method"
        if c.get("experience") in ("learning", "practice") and rng.random() < 0.55
        else None
    )
    if lead:
        order.remove(lead)
        order.insert(0, lead)
    if order[0] == "faq":
        order.append(order.pop(0))
    order = plan.pop("order", order)
    for rx, key in [
        (r"questions first|faq first", "faq"),
        (r"process first|steps first", "method"),
        (r"audience first|who it.s for first", "audience"),
        (r"offer first", "offer"),
    ]:
        if re.search(rx, ask, re.I):
            order.remove(key)
            order.insert(0, key)
            break
    for rx, option in [
        (r"sticky|sidebar", "rail"),
        (r"side by side|split.screen", "split"),
        (r"reading column|single column", "column"),
        (r"big headline|headline first", "lead"),
        (r"feature first", "reverse"),
        (r"offset spread", "spread"),
        (r"full.width", "stage"),
    ]:
        if re.search(rx, ask, re.I):
            plan["opening"] = option
            break
    if re.search(r"checklist", ask, re.I):
        plan["audience"] = "check"
    if re.search(r"timeline", ask, re.I):
        plan["method"] = "steps"
    if re.search(r"calculator|time budget", ask, re.I) or "calculator" in patterns:
        plan["tool"] = "on"
    c.update(
        composition="freeform",
        sections=order,
        composition_seed=seed,
        composition_options=plan,
    )


def settings(c):
    seed = (
        c.get("composition_seed")
        or hashlib.sha256(str(c.get("headline")).encode()).hexdigest()[:24]
    )
    return {
        "seed": seed,
        "opening": "auto",
        "tool": "auto",
        **dict.fromkeys(BLOCKS, "auto"),
        **c.get("composition_options", {}),
    }


def validate(c, data):
    v = data.get("structure", settings(c))
    if not isinstance(v, dict) or not re.fullmatch(
        "[0-9a-f]{24}", str(v.get("seed", ""))
    ):
        raise ValueError("Choose a new arrangement.")
    opts = {}
    for k, choices in [
        ("opening", OPEN),
        ("tool", ("on", "off")),
        *[(k, TREAT) for k in BLOCKS],
    ]:
        choice = v.get(k, "auto")
        if choice != "auto":
            if not isinstance(choice, str) or choice not in choices:
                raise ValueError("Choose an available section style.")
            opts[k] = choice
    c.update(composition_seed=str(v["seed"]), composition_options=opts)


def compile_plan(c):
    """Draw distinct structural choices from independent axes, stable across preview, publish and export."""
    v = settings(c)
    rng = random.Random(v["seed"])

    def pick(k, options):
        return v[k] if v[k] in options else rng.choice(list(options))

    order = [
        k
        for k in c.get("sections") or START
        if k in (*START, "note") and (k != "faq" or c.get("faq"))
    ]
    modes = {}
    for key in order:
        if key in BLOCKS:
            options = list(TREAT)
            if key == "method":
                options += ["steps", "steps"]
            if key == "offer" and v[key] == "auto":
                options.remove("check")
            modes[key] = pick(key, options)
    opening = pick("opening", OPEN)
    photo = bool(c.get("photo"))
    tool = c.get("experience") in ("appointments", "practice", "learning") and (
        v["tool"] == "on" or (v["tool"] == "auto" and c["experience"] == "appointments")
    )
    feature = "photo" if photo else "tool" if tool else (order[0] if order else "")
    tie = None
    rest = [k for k in order if k != feature]
    if len(rest) >= 2 and opening != "rail" and rng.randrange(4):
        tie = rng.choice(rest[:-1])
    return dict(
        opening=opening,
        feature=feature,
        tool=tool,
        tie=tie,
        order=order,
        modes=modes,
        align=rng.choice(["start", "middle", "end"]),
        surface=rng.choice(["flat", "wash", "inverse", "line"]),
        width=rng.randrange(37, 61),
        measure=rng.randrange(12, 22),
        inset=rng.randrange(4, 10),
        scale=rng.randrange(52, 80),
        nav=rng.choice(["jump", "index", "bare"]),
        ending=rng.choice(["center", "edge", "band"]),
        faq=rng.choice(["inline", "columns", "expand"]),
        label=rng.choice(["count", "none", "small"]),
        rhythm=rng.randrange(40, 86),
    )


def typefaces(design, head, body):
    result = dict(design)
    for name, value in (("head", head), ("body", body)):
        if not value:
            continue
        if not isinstance(value, str) or value not in ds.FONTS:
            raise ValueError("Choose an installed typeface.")
        result[name + "_font"] = value
        result[name + "_kind"] = (
            "serif"
            if value
            in (
                "fraunces",
                "playfair",
                "lora",
                "sourceserif",
                "cormorant",
                "newsreader",
                "bitter",
                "dmserif",
            )
            else "sans"
        )
    return result


def _content(c, key, plan, narrow=False):
    from .sites import _nw

    if key == "photo":
        from .page_stories import _art

        return '<figure class="ff-image">' + _art(c) + "</figure>"
    if key == "tool":
        return '<div class="ff-tool">' + calculator(c["experience"]) + "</div>"
    title = NAMES.get(key, c.get("note_title") or "")
    mode = plan["modes"].get(key, "")
    if key == "faq":
        mode = plan["faq"]
        if mode == "expand":
            body = "".join(
                f'<div><h3>{e(r["q"])}</h3><p>{e(r["a"])}</p></div>' for r in c["faq"]
            )
        else:
            from .sites import _faq

            body = _faq(c)
    elif key == "note":
        body = '<p class="note">' + e(c.get("note")) + "</p>"
    else:
        items = []
        for i, t in enumerate(c[BLOCKS[key]], 1):
            text = _nw(e(t))
            if mode == "check":
                items.append(
                    f'<li><label><input type="checkbox"><span>{text}</span></label></li>'
                )
            else:
                counter = (
                    f"{i:02}"
                    if key == "method"
                    or plan["label"] == "count"
                    or mode in ("sequence", "runin")
                    else "—"
                    if plan["label"] == "small"
                    else ""
                )
                items.append(
                    f'<li><span aria-hidden="true">{counter}</span><strong>{text}</strong></li>'
                )
        tag = "ol" if key == "method" else "ul"
        body = f'<{tag}>{"".join(items)}</{tag}>'
    return (
        f'<section class="ff-block ff-{mode}{" narrow" if narrow else ""}" id="part-{key}">'
        f'<h2>{e(title)}</h2><div class="ff-body">{body}</div></section>'
    )


def render(c, title, href, go):
    from .sites import _nw

    p = compile_plan(c)
    order = list(p["order"])
    top = p["opening"]
    feature = p["feature"]
    tool = p["tool"]
    if not feature:
        top = "column"
    label = _nw(e(c["eyebrow"]))
    logo = f'<a class="ff-logo" href="#start">{e(c["brand"])}</a>'
    nav = ""
    if p["nav"] == "index":
        nav = "".join(
            f'<a href="#part-{key}">{e(NAMES.get(key,c.get("note_title")))}</a>'
            for key in order[:3]
        )
    elif p["nav"] == "jump" and order:
        key = order[0]
        nav = f'<a href="#part-{key}"><span>{e(NAMES.get(key,c.get("note_title")))}</span> ↓</a>'
    bar = f"<header>{logo}<div>{nav}</div></header>"
    lead = f'<div class="ff-titles"><span class="label">{label}</span><h1>{title}</h1></div>'
    intro = f'<div class="ff-action"><p>{_nw(e(c["sub"]))}</p>{go}</div>'
    small = top in ("rail", "split", "spread", "reverse")
    feature_html = _content(c, feature, p, small) if feature else ""
    if feature in order:
        order.remove(feature)
    if tool and feature != "tool":
        order.insert(min(len(order), 1), "tool")
    rows = []
    while order:
        k = order.pop(0)
        if order and k == p["tie"] and order[0] != "tool":
            rows.append(
                '<div class="ff-duo">'
                + _content(c, k, p, True)
                + _content(c, order.pop(0), p, True)
                + "</div>"
            )
        else:
            rows.append(_content(c, k, p, top == "rail"))
    end = f'<div class="ff-end {p["ending"]}"><h2>{_nw(e(c.get("apply_head") or c["headline"]))}</h2>{go}</div>'
    exhibit = (
        f'<div class="ff-exhibit {p["surface"]}">{feature_html}</div>'
        if feature_html
        else ""
    )
    if top == "rail":
        body = f'<div class="ff-rail"><div class="ff-intro">{lead}{intro}</div><div>{exhibit}{"".join(rows)}{end}</div></div>'
    else:
        if top == "lead":
            first = f'{lead}<div class="ff-pair">{intro}{exhibit}</div>'
        elif top == "stage":
            first = f'<div class="ff-pair">{lead}{intro}</div>{exhibit}'
        elif top == "column":
            first = f"{lead}{intro}{exhibit}"
        else:
            column = f'<div class="ff-intro">{lead}{intro}</div>'
            first = exhibit + column if top == "reverse" else column + exhibit
        body = f'<div class="ff-start ff-{top}">{first}</div>{"".join(rows)}{end}'
    props = f'--portion:{p["width"]}fr;--balance:{100-p["width"]}fr;--size:{p["scale"]/10}vw;--ch:{p["measure"]}ch;--inset:{p["inset"]}vw;--gap:{p["rhythm"]}px'
    return f'<div class="ff-frame ff-{p["align"]}" style="{props}">{bar}{body}</div>'


CSS = """
.freeform .ff-frame{max-width:1900px;margin:auto;padding:0 max(22px,var(--inset));--space:clamp(30px,6vw,var(--gap))}
.ff-frame header,.ff-frame header>div,.ff-frame .ff-end{display:flex;align-items:center;justify-content:space-between;gap:1.3rem;flex-wrap:wrap}
.ff-frame header{padding:1.2rem 0;border-bottom:1px solid var(--rule)}
.ff-frame header a{display:inline-block;color:inherit;text-decoration:none;line-height:1.18;padding-block:.45rem}
.ff-frame .ff-logo{font:740 clamp(20px,1.85vw,32px)/1.03 var(--hf);letter-spacing:-.04em}
.ff-frame header>div{font-size:15px;gap:clamp(16px,2vw,36px)}
.ff-frame header a:hover{text-decoration:underline;text-underline-offset:.3em}
.ff-frame .ff-start{padding:var(--space) 0}
.ff-frame .ff-titles .label{display:block;color:var(--accent-t,var(--ink));margin-bottom:1.35rem}
.ff-frame .ff-titles h1{max-width:var(--ch);font-size:clamp(42px,var(--size),119px);line-height:1.03;letter-spacing:-.049em;text-wrap:balance}
.ff-frame .ff-intro h1{font-size:clamp(40px,calc(var(--size)*.78),96px)}
.ff-frame .ff-action p{font:400 clamp(18px,1.48vw,25px)/1.48 var(--bf);max-width:42ch}
.ff-frame .ff-action a.btn,.ff-frame .ff-intro .ff-action{margin-top:clamp(20px,2.35vw,37px)}
.ff-frame .ff-end{border-top:1px solid var(--rule);padding-block:var(--space);margin-bottom:var(--space)}
.ff-frame .ff-end h2{max-width:18ch}
.ff-frame .ff-end.band,.ff-frame .ff-exhibit.inverse:not(:has(figure)){background:var(--band);color:var(--band-ink);--rule:color-mix(in srgb,var(--band-ink) 32%,transparent);--accent-t:var(--band-accent)}
.ff-frame .ff-end.band{padding:clamp(24px,5vw,80px)}
.ff-frame .ff-end.center{flex-direction:column;text-align:center;gap:2rem}
.ff-frame .ff-pair,.ff-frame .ff-rail,.ff-frame :is(.ff-split,.ff-reverse,.ff-spread),.ff-frame .ff-duo{display:grid;grid-template-columns:minmax(0,var(--portion)) minmax(0,var(--balance));gap:clamp(26px,5vw,86px);align-items:start}
.ff-frame .ff-pair{grid-template-columns:minmax(0,3fr) minmax(0,4fr)}
.ff-frame .ff-stage .ff-pair{grid-template-columns:minmax(0,7fr) minmax(0,4fr);align-items:end}
.ff-frame .ff-stage .ff-exhibit,.ff-frame .ff-lead .ff-pair,.ff-frame .ff-column .ff-exhibit{margin-top:var(--space)}
.ff-frame .ff-column .ff-action{max-width:51ch;margin-top:28px}
.ff-frame .ff-rail{padding-top:var(--space)}
.ff-frame .ff-rail .ff-intro{position:sticky;top:32px;padding-bottom:var(--space)}
.ff-frame .ff-rail .ff-exhibit{margin-bottom:var(--space)}
.ff-frame .ff-spread .ff-exhibit{margin-top:clamp(40px,11vw,174px)}
.ff-frame .ff-exhibit:has(.ff-block,.ff-tool):not(.flat){padding:clamp(22px,3vw,60px)}
.ff-frame .ff-exhibit.line:not(:has(figure)){border:1px solid var(--rule)}
.ff-frame .ff-exhibit.wash{background:color-mix(in srgb,var(--ink) 6%,var(--bg))}
.ff-frame .ff-image img{aspect-ratio:5/6;max-height:75svh;width:100%;object-fit:cover}
.ff-frame :is(.ff-stage,.ff-column) .ff-image img{aspect-ratio:2.2/1}
.ff-frame .ff-block,.ff-frame .ff-tool{padding-block:var(--space);border-top:1px solid var(--rule);background:transparent}
.ff-frame .ff-exhibit>.ff-block,.ff-frame .ff-exhibit>.ff-tool,.ff-frame #planner{padding:0;border:0;background:transparent}
.ff-frame h2{font-size:clamp(29px,3.4vw,62px);max-width:24ch}
.ff-frame .narrow h2,.ff-frame #planner h2{font-size:clamp(24px,2.3vw,42px);margin-bottom:1.1rem}
.ff-frame .ff-body{font-size:clamp(18px,1.65vw,32px);line-height:1.34;letter-spacing:-.018em}
.ff-frame .narrow .ff-body{font-size:clamp(17px,1.28vw,23px)}
.ff-frame .ff-body li{display:flex;gap:1rem;align-items:baseline;padding-block:1rem;border-top:1px solid var(--rule)}
.ff-frame .ff-body li>span{letter-spacing:0;text-transform:none;font-variant-numeric:tabular-nums}
.ff-frame .ff-body li span:empty{display:none}
.ff-frame .ff-body :is(p,h3){font-size:clamp(16px,1.26vw,23px);line-height:1.48;color:inherit;letter-spacing:0}
.ff-frame .ff-body details{text-align:start}
.ff-frame .ff-body details :is(summary,p){color:inherit}
.ff-frame .ff-body details p,.ff-frame .ff-body h3{margin-top:12px}
.ff-frame .ff-body .note{font:400 clamp(22px,2.1vw,40px)/1.42 var(--hf);max-width:42ch}
.ff-frame .ff-type li strong{font:500 clamp(23px,2.2vw,41px)/1.2 var(--hf);letter-spacing:-.025em}
.ff-frame .ff-steps li{position:relative;padding:0 0 1.5rem;padding-inline-start:1.6rem;border-top:0;border-inline-start:1px solid var(--rule)}
.ff-frame .ff-steps li::before{content:"";position:absolute;inset-inline-start:-5px;top:.46em;width:9px;height:9px;border-radius:100%;background:currentColor}
.ff-frame .ff-steps li:last-child{border-color:transparent;padding-bottom:0}
.ff-frame .ff-focus li:first-child strong{font:550 1.38em/1.18 var(--hf)}
.ff-frame .ff-focus li:not(:first-child){font-size:.86em}
.ff-frame .ff-check li label{display:flex;gap:1rem;cursor:pointer;align-items:flex-start}
.ff-frame .ff-body .ff-check label span, .ff-frame .ff-check .ff-body li label span{font:500 1em/1.45 var(--bf)}
.ff-frame .ff-check input{flex:0 0 20px;appearance:auto;width:20px;height:20px;margin:.14em 0;accent-color:var(--accent-t)}
.ff-frame .ff-check input:checked+span{text-decoration:line-through}
.ff-frame .ff-sequence li{align-items:flex-start;gap:clamp(16px,2.5vw,46px);padding-block:1.4rem}
.ff-frame .ff-sequence li>span{font:400 clamp(32px,4vw,74px)/.96 var(--hf);letter-spacing:-.045em;color:var(--accent-t,currentColor)}
.ff-frame .ff-sequence li strong{max-width:40ch}
.ff-frame .ff-runin .ff-body{line-height:1.66}
.ff-frame .ff-runin li{display:inline;padding:0;border:none}
.ff-frame .ff-runin li>span{font-size:.72em;vertical-align:super;margin-inline-end:.45rem}
.ff-frame .ff-runin li:not(:first-child)::before{content:"";margin-inline-start:.9em}
.ff-frame .ff-runin li strong{font:450 clamp(21px,2.15vw,38px)/1.48 var(--hf)}
.ff-frame .ff-spreadlist li:first-child{flex-direction:column;gap:.4rem}
.ff-frame .ff-spreadlist li:first-child strong{font:500 clamp(23px,2.4vw,48px)/1.21 var(--hf)}
.ff-frame .ff-stairs li:nth-child(2){margin-inline-start:9%}
.ff-frame .ff-stairs li:nth-child(n+3){margin-inline-start:18%}
.ff-frame #planner .calc{display:grid;gap:26px}
.ff-frame #planner :is(small,p,label){display:block;font:400 16px/1.45 var(--bf);color:inherit}
.ff-frame #planner small{margin-top:.65em;font-size:14px}
.ff-frame #planner .knobs{display:grid;gap:1rem}
.ff-frame #planner input{display:block;color:inherit;background:transparent;border:1px solid var(--rule);border-radius:0;padding:.55rem .8rem;width:100%;font-size:18px;margin-top:.45rem}
.ff-frame #planner progress{width:100%;height:6px;accent-color:currentColor}
.ff-frame #planner output{border-top:1px solid var(--rule);padding-top:.85rem;font:600 clamp(22px,2.1vw,38px)/1.1 var(--hf)}
@media(min-width:861px){
.ff-frame.ff-middle :is(.ff-split,.ff-reverse,.ff-pair){align-items:center}
.ff-frame.ff-end :is(.ff-split,.ff-reverse,.ff-pair){align-items:end}
.ff-frame.ff-middle :is(.ff-lead,.ff-column) .ff-titles,.ff-frame.ff-middle .ff-column .ff-action{text-align:center}
.ff-frame.ff-middle :is(.ff-lead,.ff-column) h1,.ff-frame.ff-middle .ff-column .ff-action{margin-inline:auto}
.ff-frame.ff-end :is(.ff-lead,.ff-column) .ff-titles,.ff-frame.ff-end .ff-column .ff-action{margin-inline-start:auto;text-align:end}
.ff-frame.ff-end :is(.ff-lead,.ff-column) h1{margin-inline-start:auto}
.ff-frame .ff-columns:not(.narrow) :is(ul,ol),.ff-frame .ff-columns:not(.narrow)#part-faq .ff-body{display:grid;grid-template-columns:repeat(auto-fit,minmax(min(100%,225px),1fr));gap:1.6rem}
.ff-frame .ff-spreadlist:not(.narrow) :is(ul,ol){display:grid;grid-template-columns:minmax(0,1.25fr) minmax(0,1fr);column-gap:5vw}
.ff-frame .ff-spreadlist:not(.narrow) li:first-child{grid-row:1/span 2}
.ff-frame .ff-spreadlist:not(.narrow) li:not(:first-child){grid-column:2}
.ff-frame .ff-block:not(.narrow,.ff-columns,.ff-type,.ff-focus,.ff-spreadlist,.ff-runin){display:grid;grid-template-columns:minmax(0,4fr) minmax(0,7fr);gap:3vw}
.ff-frame .ff-column{padding-inline:9%}
}
@media(max-width:860px){
.freeform .ff-frame{padding-inline:clamp(20px,5vw,36px)}
.ff-frame header{gap:.3rem}
.ff-frame header>div{display:none}
.ff-frame .ff-pair,.ff-frame .ff-rail,.ff-frame :is(.ff-split,.ff-reverse,.ff-spread),.ff-frame .ff-duo{grid-template-columns:minmax(0,1fr);gap:0}
.ff-frame .ff-rail .ff-intro{position:static;padding:0}
.ff-frame .ff-reverse .ff-intro{order:-1}
.ff-frame .ff-action{margin-top:1.25rem}
.ff-frame .ff-titles h1{font-size:clamp(38px,10.4vw,66px)}
.ff-frame .ff-start .ff-exhibit,.ff-frame .ff-rail .ff-exhibit{margin-top:2.25rem}
.ff-frame .ff-image img,.ff-frame :is(.ff-stage,.ff-column) .ff-image img{aspect-ratio:5/4}
.ff-frame .ff-end{align-items:flex-start;flex-direction:column}
.ff-frame .ff-end.center{align-items:center}
.ff-frame :is(p,li,summary){overflow-wrap:anywhere}
.ff-frame .ff-lead .ff-pair{margin-top:0}
}
"""
