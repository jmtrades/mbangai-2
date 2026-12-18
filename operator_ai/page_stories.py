"""Different visitor journeys, driven by one editable set of client facts."""
from .funnel_studio import BEHAVIOUR, calculator, e, panel
from .page_composer import MARKER, ORDERS


def _art(c):
    if c.get("photo"):
        return f'<img {MARKER} alt="{e(c.get("alt"))}" style="object-position:50% {int(c.get("focus",50))}%" />'
    # A custom typeset cover, never a fake product shot or a stock portrait.
    name = e(c["brand"])
    return f'<div class="book-art" aria-hidden="true"><div><b>{name}</b><span>{e(c["eyebrow"])}</span></div></div>'


def _list(items, counter):
    return "".join(f'<li><span>{counter}{i:02d}</span><strong>{e(t)}</strong></li>' for i,t in enumerate(items, 1))


def _blocks(c, fmt, skip=()):
    from .sites import _faq
    options = {
        "offer": ("What’s included", '<ol class="benefits">' + _list(c["bullets"], "") + '</ol>'),
        "method": ("Programme" if fmt == "agenda" else "How it works",
                   '<ol class="method">' + _list(c["how"], "Step ") + '</ol>'),
        "audience": ("Who this is for", '<ul class="audience">' + "".join(f'<li>{e(t)}</li>' for t in c["for_who"]) + '</ul>'),
        "faq": ("Questions", _faq(c)),
        "note": (c.get("note_title") or "", '<p class="note">' + e(c.get("note")) + '</p>'),
    }
    parts = []
    for k in c.get("sections") or ORDERS[fmt]:
        title, body = options[k]
        if k in skip or not body or not title:
            continue
        parts.append(f'<section id="part-{k}"><h2>{e(title)}</h2>{body}</section>')
    return "".join(parts)


def render(c, title, href):
    from .sites import _nw
    fmt = c["composition"]
    name, tag = e(c["brand"]), _nw(e(c["eyebrow"]))
    sub, label, last = _nw(e(c["sub"])), e(c["cta"]), _nw(e(c.get("apply_head") or c["headline"]))
    go = f'<a class="btn" href="{e(href)}">{label}<svg aria-hidden="true" width="19" height="19" viewBox="0 0 20 20" fill="none" stroke="currentColor" stroke-width="1.7"><path d="M3 17 16 4M4 4h12v12"/></svg></a>'
    if fmt == "freeform":
        from .freeform_page import render as compose
        body = compose(c, title, href, go)
        return f'<main id="start" class="sheet freeform" data-offer-experience="{e(c["experience"])}">{body}</main><script>{BEHAVIOUR}</script>'
    image = _art(c)
    blocks = _blocks(c, fmt)
    heading = f'<h1>{title}</h1>'
    if fmt == "atlas":
        body = f"""<div class="atlas-grid">
<div class="spread">{image}<a class="stamp" href="#start">{name}</a></div>
<div class="story"><div class="opening"><span class="label">{tag}</span>{heading}<p>{sub}</p>{go}</div>
{blocks}<div class="last"><h2>{last}</h2>{go}</div></div></div>"""
    elif fmt == "desk":
        tool = calculator(c["experience"])
        # The calculator and the simulated concierge are independently usable without a signup.
        if tool:
            instrument = tool.replace('<section id="planner">', '<div id="planner">').replace("</section>", "</div>")
            if c["experience"] == "appointments":
                instrument += '<div class="demo">' + panel(c, "appointments") + '</div>'
        else:
            instrument = '<div class="demo">' + panel(c, "service") + '</div>'
        body = f"""<div class="mast"><b>{name}</b>{go}</div><div class="bench">
<div class="caption"><span class="label">{tag}</span>{heading}<p>{sub}</p></div>
<div class="instrument">{instrument}</div></div>
<div class="desk-body">{'<figure>'+image+'</figure>' if c.get('photo') else ''}{blocks}<div class="last"><h2>{last}</h2>{go}</div></div>"""
    elif fmt == "letter":
        # A reading-first page with a single conversion ask and a restrained masthead.
        body = f"""<div class="correspondence"><div class="mast"><b>{name}</b><span>{tag}</span></div>
<div class="letter-heading">{heading}</div>
{'<figure>'+image+'</figure>' if c.get('photo') else ''}
<div class="reading"><p class="lede">{sub}</p>{blocks}<div class="signature"><h2>{last}</h2>{go}</div></div></div>"""
    elif fmt == "agenda":
        sections = c.get("sections") or ORDERS[fmt]
        jump = '<a href="#part-method">Programme ↓</a>' if "method" in sections else ""
        body = f"""<div class="event-top"><div class="mast"><b>{name}</b>{jump}</div>
<div class="big"><span class="label">{tag}</span>{heading}</div>
<div class="event-intro"><p>{sub}</p>{go}</div></div>
<div class="event-grid"><div>{blocks}</div>
<aside>{'<figure>'+image+'</figure>' if c.get('photo') else ''}{calculator(c["experience"]) if c['experience'] in ('learning','practice') else ''}<h2>{last}</h2>{go}</aside></div>"""
    else:
        # A self-selected route into the offer. Entries are the client's own audience descriptions.
        # No fit score or synthetic qualification is presented as a real decision.
        choices = []
        for i, text in enumerate(c["for_who"]):
            responses = c.get("responses") or c["bullets"]
            next_step = responses[i] if i < len(responses) else c["sub"]
            choices.append(f'<details name="choice"><summary>{e(text)}</summary><p>{e(next_step)}</p><a class="path-link" href="#next">See the next step ↓</a></details>')
        body = f"""<div class="mast"><b>{name}</b><span>{tag}</span></div>
<div class="fork"><div>{heading}<p>{sub}</p>{'<figure>'+image+'</figure>' if c.get('photo') else ''}</div>
<div class="choice"><h2>Which sounds like you?</h2>{"".join(choices)}</div></div>
<div class="guide">{_blocks(c,fmt,["audience"])}<div class="last" id="next"><h2>{last}</h2>{go}</div></div>"""
    return f'<main id="start" class="sheet {fmt}" data-offer-experience="{e(c["experience"])}">{body}</main><script>{BEHAVIOUR}</script>'


CSS = """
body:has(.sheet) > nav{display:none}
.sheet{--pad:clamp(22px,6vw,100px);--rule:color-mix(in srgb,var(--ink) 23%,transparent);--quiet:color-mix(in srgb,var(--ink) 75%,var(--bg));width:100%;max-width:100%;font:400 17px/1.6 var(--bf,system-ui);color:var(--ink);background:var(--bg);overflow-wrap:anywhere}
.sheet *{box-sizing:border-box;min-width:0}
.sheet :is(div,h1,h2,figure,p,ul,ol,li,section,aside){margin:0;padding:0;max-width:none}
.sheet :is(h1,h2){font-family:var(--hf,serif);letter-spacing:-.044em;text-wrap:balance;color:inherit}
.sheet h1{font-size:clamp(44px,6.1vw,112px);line-height:1.01}
.sheet h2{font-size:clamp(27px,3.2vw,54px);line-height:1.11}
.sheet h1 em{font-style:inherit;color:inherit}
.sheet a{color:inherit;text-underline-offset:4px}
.sheet a.btn{display:inline-flex;width:fit-content;align-items:center;justify-content:space-between;gap:24px;font:650 16px/1.3 var(--bf,system-ui);min-height:52px;padding:14px 24px;max-width:100%;background:var(--acc);color:var(--acc-ink);border:1px solid transparent;text-decoration:none;border-radius:var(--r,6px);transition:filter .2s}
.sheet a.btn::after{content:none}.sheet a.btn svg{flex-shrink:0}
.sheet a.btn:hover{filter:brightness(1.08)}
.sheet :focus-visible{outline:3px solid currentColor;outline-offset:4px}
.sheet .label,.sheet li span{font:600 12px/1.5 var(--bf,system-ui);letter-spacing:.13em;text-transform:uppercase}
.sheet .mast,.sheet .last,.sheet .event-intro{display:flex;align-items:center;justify-content:space-between;gap:22px;flex-wrap:wrap}
.sheet .mast{border-bottom:1px solid var(--rule);padding:22px 0}
.sheet .mast b{font-size:clamp(20px,2vw,28px);letter-spacing:-.04em;font-weight:750}
.sheet .mast>span{font-size:14px}
.sheet .last,.sheet .signature{padding:65px 0}
.sheet .last h2{max-width:19ch}
.sheet p{font-size:clamp(18px,1.5vw,24px);line-height:1.52;color:inherit}
.sheet section{padding:clamp(32px,5vw,74px) 0;border-top:1px solid var(--rule);scroll-margin-top:18px}
.sheet section h2{margin-bottom:28px}
.sheet .note{white-space:pre-line}
.sheet li{list-style:none}
.sheet li strong{font-weight:530;line-height:1.45}
.sheet ol li{display:grid;grid-template-columns:max-content minmax(0,1fr);gap:24px;align-items:baseline;padding:19px 0}
.sheet ol li+li{border-top:1px solid var(--rule)}
.sheet li span{color:var(--accent-t,var(--ink))}
.sheet ul li{display:flex;gap:16px;padding:8px 0}
.sheet ul li::before{content:"";flex:none;width:9px;height:9px;background:var(--acc);border-radius:50%;margin-top:.6em}
.sheet details{margin:0;padding:18px 0;border:0;border-radius:0;background:none;box-shadow:none;border-top:1px solid var(--rule)}
.sheet summary{cursor:pointer;font:600 18px/1.4 var(--bf,system-ui);color:inherit}
.sheet details p{font-size:17px;margin-top:14px}
.sheet img,.sheet figure{display:block;width:100%;height:auto;object-fit:cover}
.sheet .book-art{height:100%;display:grid;place-items:center;background:var(--soft);padding:14%}
.sheet .book-art div{aspect-ratio:3/4;width:100%;padding:9%;display:flex;flex-direction:column;justify-content:space-between;transform:rotate(-8deg);background:var(--acc);color:var(--acc-ink);border-left:6px double;box-shadow:-6px 8px var(--card),-25px 29px 38px #0004}
.sheet .book-art b{font:600 clamp(36px,4vw,72px)/1 var(--hf,serif);letter-spacing:-.04em}
.sheet .book-art span{font:600 13px/1.5 var(--bf,system-ui);text-transform:uppercase;letter-spacing:.14em}
.atlas .atlas-grid{display:grid;grid-template-columns:50% 50%;align-items:start}
.atlas .spread{position:sticky;top:0;height:100svh;overflow:hidden}
.atlas .spread img{height:100%;object-fit:cover}
.atlas .stamp{position:absolute;left:6%;top:5%;max-width:88%;background:var(--bg);color:var(--ink);padding:8px 17px 12px;font:600 25px/1.2 var(--hf,serif);letter-spacing:-.04em;text-decoration:none}
.atlas .story{padding:0 var(--pad)}
.atlas .opening{min-height:92svh;display:flex;flex-direction:column;align-items:flex-start;justify-content:center;padding:70px 0;gap:30px}
.atlas h1{font-size:clamp(44px,5.55vw,110px);line-height:.99;letter-spacing:-.055em}
.atlas .opening p{max-width:38ch}
.atlas .method li{display:block}
.atlas .method li span{display:block;margin-bottom:9px}
.atlas .method li strong{font:450 clamp(22px,2vw,36px)/1.35 var(--hf,serif)}
.atlas .last{border-top:1px solid var(--rule)}
.desk .mast,.selector .mast{margin:0 var(--pad);border:0}
.desk .bench{padding:clamp(30px,4vw,75px) var(--pad) var(--pad);background:var(--band);color:var(--band-ink)}
.desk .caption{display:grid;grid-template-columns:1.65fr 1fr;column-gap:7vw;align-items:end;padding-bottom:52px}
.desk .caption .label{grid-column:1/-1;margin-bottom:22px}
.desk .caption h1{font-size:clamp(40px,5.2vw,94px)}
.sheet .instrument{display:grid;grid-template-columns:repeat(auto-fit,minmax(min(360px,100%),1fr));gap:1px;background:var(--rule);overflow:hidden;border:1px solid var(--rule);color:var(--ink)}
.sheet .instrument>div{padding:clamp(20px,3.3vw,54px);background:var(--bg)}
.sheet .calc{width:auto;padding:0;display:block}
.sheet .calc h2,.sheet .choice h2{font-size:clamp(25px,2.4vw,42px)}
.sheet .calc p{font-size:16px;margin:12px 0}
.sheet .calc small,.sheet .stage-body small{display:block;font-size:13px;color:var(--quiet);line-height:1.6}
.sheet .knobs{margin-top:20px}
.sheet .knobs label{display:grid;grid-template-columns:1fr 100px;gap:10px;align-items:center;font:550 15px/1.3 var(--bf,system-ui);color:inherit;padding:8px 0;margin:0;letter-spacing:normal}
.sheet .knobs input{margin:0;text-align:right;font-size:18px;background:var(--card);border:1px solid var(--rule);border-radius:5px;padding:10px;color:inherit}
.sheet progress{grid-column:1/-1;height:8px;width:100%;accent-color:var(--acc)}
.sheet output{display:block;padding-top:18px;margin-top:20px;border-top:1px solid var(--rule);font:650 clamp(24px,2.4vw,42px)/1.23 var(--hf,serif);letter-spacing:-.04em}
.sheet .stage-head,.sheet .paths{display:flex;gap:10px;align-items:center;flex-wrap:wrap}
.sheet .stage-head{justify-content:space-between;font-weight:700;border-bottom:1px solid var(--rule);padding-bottom:20px}
.sheet .demo button{font:600 14px/1.4 var(--bf,system-ui);width:auto;max-width:100%;margin:0;color:inherit;padding:10px 16px;background:transparent;border:1px solid var(--rule);border-radius:99px;cursor:pointer;min-height:44px;white-space:normal}
.sheet .demo button:is([aria-pressed=true],:hover){border-color:var(--acc);background:var(--acc);color:var(--acc-ink)}
.sheet .bubble,.sheet [data-reply]{padding:16px 20px;border-radius:20px;max-width:90%;margin:20px 0}
.sheet .bubble{margin-left:auto;background:var(--acc);color:var(--acc-ink);border-bottom-right-radius:0}
.sheet [data-reply]{background:var(--card);border:1px solid var(--rule);border-bottom-left-radius:0}
.sheet .paths{margin-top:10px}
.desk .desk-body,.selector .guide{padding:0 var(--pad)}
.desk-body figure{margin:45px 0;max-height:70svh;overflow:hidden}
.desk-body section{display:grid;grid-template-columns:1fr 1fr;gap:34px}
.letter .correspondence{max-width:1130px;margin:auto;padding:0 var(--pad)}
.letter .mast{border-bottom:4px double var(--ink);text-align:center;display:block;padding:32px 0 20px}
.letter .mast b{display:block;font:600 clamp(28px,4vw,60px)/1.1 var(--hf,serif)}
.letter .mast span{display:block;margin-top:10px;font-size:13px;letter-spacing:.1em;text-transform:uppercase}
.letter .letter-heading{padding:clamp(48px,7vw,105px) 0;text-align:center}
.letter h1{font-size:clamp(44px,6.4vw,99px);line-height:1.05;font-weight:500}
.letter .reading{max-width:670px;margin:auto;padding:45px 0}
.letter .lede{font:450 clamp(23px,2.1vw,33px)/1.5 var(--hf,serif);padding-bottom:42px}
.letter .lede:first-letter{font-size:3.35em;float:left;line-height:.9;padding-right:10px;color:var(--accent-t)}
.letter section{padding:32px 0}
.letter section h2,.letter .signature h2{font-size:clamp(30px,3vw,43px);margin-bottom:14px}
.letter ol li,.letter ul li{font:450 20px/1.6 var(--hf,serif);padding:12px 0;border:0;display:block}
.letter li span,.letter ul li::before{display:none}
.letter .signature{border-top:4px double var(--ink)}
.agenda .event-top{background:var(--acc);color:var(--acc-ink);padding:0 var(--pad)}
.agenda .mast{border-color:currentColor}
.agenda .big{padding:clamp(34px,5vw,90px) 0}
.agenda h1{font-size:clamp(51px,8.6vw,174px);font-weight:800;letter-spacing:-.058em;line-height:.95;margin-top:22px}
.agenda .event-intro{border-top:1px solid currentColor;padding:25px 0 38px}
.agenda .event-intro p{flex:1 1 50%;max-width:50ch}
.agenda .event-intro .btn{background:var(--acc-ink);color:var(--acc);border-color:currentColor}
.agenda .event-grid{display:grid;grid-template-columns:1.4fr 1fr;align-items:start;gap:var(--pad);padding:var(--pad)}
.agenda aside{padding:clamp(18px,3vw,45px);background:var(--card);border:1px solid var(--rule)}
.agenda aside figure{margin-bottom:24px}
.agenda aside>h2{font-size:30px;padding:30px 0 17px}
.agenda .method li{gap:22px;padding-block:25px}
.agenda .method strong{font:550 clamp(21px,2vw,32px)/1.3 var(--hf,serif);letter-spacing:-.025em}
.selector .fork{display:grid;grid-template-columns:1fr 1fr;gap:var(--pad);padding:var(--pad);align-items:start;border-top:1px solid var(--rule)}
.selector .fork p{margin:24px 0}
.selector .choice{border-top:4px solid var(--acc)}
.selector .choice h2{padding:25px 0 38px}
.selector .choice summary{font-size:clamp(19px,1.7vw,29px);line-height:1.28;letter-spacing:-.025em}
.selector .path-link{font-size:15px;font-weight:600}.selector .choice details[open]{padding:23px;background:var(--soft)}
.selector .guide .benefits{display:grid;grid-template-columns:repeat(auto-fit,minmax(min(240px,100%),1fr));gap:40px}
.selector .guide .benefits li{display:flex;flex-direction:column;padding:20px 0;border-top:1px solid var(--rule)}
.selector .guide .benefits span{font-size:32px;letter-spacing:-.04em}
.sheet[data-button=pill] .btn{border-radius:100px}
.sheet[data-button=sharp] .btn{border-radius:0;text-transform:uppercase;font-size:14px;letter-spacing:.06em}
.sheet[data-button=block] .btn{width:100%}
.sheet[data-button=outline] .btn{border-color:currentColor;background:transparent;color:inherit}
.sheet[data-button=raised] .btn{box-shadow:0 5px 0 var(--ink)}
@media(max-width:860px){
 .atlas .atlas-grid,.agenda .event-grid,.selector .fork,.desk-body section,.desk .caption{display:block}
 .atlas .spread{position:relative;height:56svh;min-height:340px}
 .atlas .opening{min-height:auto;padding:42px 0;gap:22px}
 .atlas .spread .book-art div{max-width:220px}
 .agenda .event-intro{display:grid}
 .selector .choice{margin-top:42px}
 .desk .caption h1,.desk .caption p{margin-top:20px}
 .desk .caption{padding-bottom:28px}
 .sheet .event-top h1{font-size:clamp(42px,10vw,82px)}
 .sheet .nw{white-space:normal}
 .desk .instrument{display:block}
 .desk .instrument>div+div{border-top:1px solid var(--rule)}
 .sheet .mast{gap:14px}
}
"""
