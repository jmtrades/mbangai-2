"""Section component library (Appendix F5.7): >= 3 production variants per section type, one token-driven CSS layer.
Variants differ in layout, not quality: every one is mobile-first, uses real spacing and type scale, takes real photos or
screenshots, and puts reveal motion behind prefers-reduced-motion. Proof renders only from verified vault items; a
countdown only targets a real event or deadline; nothing renders a placeholder block."""
import html as _html
from .. import funnel_design as FD

E = lambda s: _html.escape(str(s or ""), quote=True)
VARIANT_COUNT = 3


def css(bp):
    st, idt = bp["tokens"]["structure"], bp["tokens"]["identity"]
    p = idt["palette"]
    dark = st.get("mode") == "dark"
    hf, bf = FD.FONTS.get(idt["head_font"], "Inter"), FD.FONTS.get(idt["body_font"], "Inter")
    serif = idt["head_font"] in ("fraunces", "playfair", "lora")
    w = st.get("head_weight") or 800
    tr = st.get("tracking_em") if st.get("tracking_em") is not None else -0.02
    cont = st.get("container_px") or 1100
    pads = st.get("section_pad_px") or [72, 104]
    rad = st.get("radius_px") or 14
    lab = (st.get("label_style") or "11px/0.22em/upper").split("/")
    btn = st.get("button") or "solid"
    btn_bg = {"platinum-gradient": "linear-gradient(180deg,#fafafa 0%,#d4d4d8 100%)" if dark else f"linear-gradient(180deg,{p['accent']} 0%,{p['accent_deep']} 100%)",
              "gradient": f"linear-gradient(135deg,{p['accent']} 0%,{p['accent_deep']} 100%)"}.get(btn, p["accent"] if dark else p["accent_deep"])
    btn_ink = "#0b0b0c" if (dark and btn in ("platinum-gradient",)) else ("#0b0b0c" if dark else "#ffffff")
    emph = {"chrome-gradient-text": f"background-image:linear-gradient(180deg,{'#ffffff' if dark else '#18181b'} 0%,{'#a1a1aa' if dark else '#52525b'} 62%,{'#e4e4e7' if dark else '#27272a'} 100%);-webkit-background-clip:text;background-clip:text;color:transparent",
            "accent-gradient-text": f"background-image:linear-gradient(120deg,{p['accent']} 0%,{p['text']} 120%);-webkit-background-clip:text;background-clip:text;color:transparent",
            "duotone-gradient-text": f"background-image:linear-gradient(90deg,{p['accent']},{p['accent_deep']});-webkit-background-clip:text;background-clip:text;color:transparent",
            "chrome-underline": f"background-image:linear-gradient(90deg,{p['accent']},{p['accent']});background-size:100% .12em;background-repeat:no-repeat;background-position:0 92%",
            "highlight-marker": f"background:linear-gradient(180deg,transparent 58%,{p['accent']}55 58%)",
            "underline-sweep": f"background-image:linear-gradient(90deg,{p['accent']},{p['accent']});background-size:100% .08em;background-repeat:no-repeat;background-position:0 100%",
            "pill-highlight": f"background:{p['accent']}26;padding:0 .18em;border-radius:.2em",
            "solid-accent": f"color:{p['accent']}"}.get(bp.get("emphasis"), f"color:{p['accent']}")
    fonts = FD.font_faces({"head_font": idt["head_font"], "body_font": idt["body_font"]})
    return fonts + f""":root{{--bg:{p['bg']};--surface:{p['surface']};--ink:{p['text']};--muted:{p['muted']};--line:{p['line']};--acc:{p['accent']};--r:{rad}px;
--hf:"{hf}",{FD.FALLBACK['serif' if serif else 'sans']};--bf:"{bf}",{FD.FALLBACK['sans']};--padS:{pads[0]}px;--padL:{pads[-1]}px;--w:{cont}px}}
*{{box-sizing:border-box}}html{{-webkit-text-size-adjust:100%}}body{{margin:0;background:var(--bg);color:var(--ink);font:400 17px/1.6 var(--bf);overflow-x:hidden}}
img{{max-width:100%;height:auto;display:block}}a{{color:inherit}}
.wrap{{max-width:var(--w);margin:0 auto;padding:0 20px}}
.s{{padding:var(--padS) 0;border-top:1px solid var(--line)}}.s:first-of-type{{border-top:0}}
@media(min-width:900px){{.s{{padding:var(--padL) 0}}.wrap{{padding:0 32px}}}}
h1,h2,h3{{font-family:var(--hf);font-weight:{w};letter-spacing:{tr}em;line-height:1.06;margin:0 0 .5em}}
h1{{font-size:clamp(34px,7.2vw,68px)}}h2{{font-size:clamp(28px,4.6vw,46px)}}h3{{font-size:clamp(19px,2.4vw,23px);line-height:1.25}}
p{{margin:0 0 1em}}.muted{{color:var(--muted)}}
.label{{font-size:{lab[0]};letter-spacing:{lab[1] if len(lab) > 1 else '0.2em'};text-transform:uppercase;font-weight:600;color:var(--muted);margin:0 0 18px}}
.em{{{emph}}}
.btn{{display:inline-flex;align-items:center;justify-content:center;gap:.5em;min-height:56px;padding:16px 30px;border-radius:calc(var(--r) * .75);border:0;
background:{btn_bg};color:{btn_ink};font:700 17px/1.1 var(--bf);text-decoration:none;cursor:pointer;box-shadow:0 10px 30px -12px rgba(0,0,0,.45);width:100%;max-width:420px}}
@media(min-width:600px){{.btn{{width:auto}}}}
.btn:focus-visible{{outline:3px solid var(--acc);outline-offset:3px}}
.micro{{display:block;font-size:13px;color:var(--muted);margin-top:12px}}
.card{{background:var(--surface);border:1px solid var(--line);border-radius:var(--r);padding:24px}}
.grid{{display:grid;gap:18px}}@media(min-width:760px){{.g2{{grid-template-columns:1fr 1fr}}.g3{{grid-template-columns:repeat(3,1fr)}}.split{{display:grid;grid-template-columns:1.1fr .9fr;gap:56px;align-items:center}}}}
.center{{text-align:center}}.center .btn{{margin:0 auto}}
.cd{{display:flex;gap:10px;margin:22px 0}}.center .cd{{justify-content:center}}
.cd span{{min-width:64px;padding:12px 8px;border:1px solid var(--line);border-radius:12px;text-align:center;font:700 26px/1 var(--hf);background:var(--surface)}}
.cd small{{display:block;font:600 10px/1.6 var(--bf);letter-spacing:.18em;text-transform:uppercase;color:var(--muted)}}
.bul{{list-style:none;padding:0;margin:0 0 28px}}.bul li{{padding:14px 0 14px 34px;border-bottom:1px solid var(--line);position:relative}}
.bul li:before{{content:"";position:absolute;left:4px;top:23px;width:12px;height:12px;border-radius:50%;background:var(--acc)}}
.wall{{columns:1;column-gap:16px}}@media(min-width:700px){{.wall{{columns:3}}}}.wall figure{{break-inside:avoid;margin:0 0 16px}}
figure{{margin:0}}figcaption{{font-size:13px;color:var(--muted);margin-top:8px}}
.mono{{aspect-ratio:4/5;border-radius:var(--r);background:linear-gradient(160deg,var(--surface),var(--bg));display:grid;place-items:center;font:{w} 96px/1 var(--hf);color:var(--acc);border:1px solid var(--line)}}
.bar{{height:12px;border-radius:99px;background:var(--surface);border:1px solid var(--line);overflow:hidden}}.bar i{{display:block;height:100%;width:80%;background:var(--acc)}}
.steps{{counter-reset:st;list-style:none;padding:0}}.steps li{{counter-increment:st;padding:20px 0 20px 64px;position:relative;border-bottom:1px solid var(--line)}}
.steps li:before{{content:counter(st);position:absolute;left:0;top:16px;width:44px;height:44px;border-radius:50%;display:grid;place-items:center;background:var(--acc);color:var(--bg);font-weight:800}}
.cal a{{display:inline-block;margin:6px 8px 0 0;padding:10px 14px;min-height:44px;border:1px solid var(--line);border-radius:10px;text-decoration:none;font-size:15px}}
.foot{{font-size:13px;color:var(--muted);padding:40px 0 60px}}.foot a{{margin-right:14px}}
dialog{{border:0;border-radius:var(--r);padding:0;max-width:440px;width:calc(100% - 32px);background:var(--surface);color:var(--ink)}}dialog::backdrop{{background:rgba(0,0,0,.7)}}
.fm{{padding:clamp(18px,6vw,28px);display:grid;gap:12px;grid-template-columns:minmax(0,1fr);overflow-wrap:anywhere}}
.form-head{{display:flex;align-items:center;justify-content:space-between;gap:10px}}.form-head h3{{margin:0}}
.dismiss{{background:transparent;cursor:pointer;font:26px/1 var(--bf);color:inherit;border:1px solid var(--line);border-radius:50%;flex:none;width:44px;height:44px}}
.fm button:disabled{{cursor:wait;opacity:.7}}.fm input::placeholder{{color:var(--muted);opacity:1}}
.fm input{{min-width:0;min-height:50px;padding:12px 14px;border-radius:10px;border:1px solid var(--line);background:var(--bg);color:var(--ink);font:16px var(--bf)}}
.fm label.ck{{display:flex;gap:10px;font-size:13px;color:var(--muted);align-items:flex-start}}.fm label.ck input{{min-height:auto;margin-top:3px}}
.err{{color:var(--ink);font-size:14px;font-weight:600;margin:0}}.err:empty{{display:none}}
.wrap{{overflow-wrap:anywhere}}.split>*{{min-width:0}}
@media(prefers-reduced-motion:no-preference){{.rv.in{{animation:arrive .4s ease-out}}@keyframes arrive{{from{{transform:translateY(6px)}}to{{transform:none}}}}}}
.agenda{{padding:clamp(22px,3.8vw,48px);border-radius:var(--r);background:var(--surface);border:1px solid var(--line)}}
.agenda ol{{list-style:none;margin:24px 0 0;padding:0;counter-reset:part}}
.agenda li{{display:flex;gap:16px;align-items:baseline;border-top:1px solid var(--line);padding:18px 0;font:600 clamp(20px,2vw,28px)/1.16 var(--hf);letter-spacing:-.02em}}
.agenda li:before{{counter-increment:part;content:counter(part,decimal-leading-zero);color:var(--muted);font:500 13px/1 var(--bf)}}
@media(max-width:759px){{.agenda{{margin-top:28px}}.cd{{gap:5px}}.cd span{{flex:1;min-width:0;padding-inline:2px}}}}
.demo{{position:sticky;top:0;z-index:9;background:#b45309;color:#fff;text-align:center;font:700 13px/2.2 var(--bf);letter-spacing:.12em}}
dialog#register:target{{display:block;position:relative;margin:24px auto}}
"""


def _cta(c, cls=""):
    return (f'<a class="btn {cls}" href="#register" data-open="register">{E(c.get("cta") or "Save my seat")} <span aria-hidden="true">→</span></a>'
            + (f'<span class="micro">{E(c["micro"])}</span>' if c.get("micro") else ""))


def _countdown(ctx):
    t = ctx.get("countdown_target")
    if not t: return ""
    return ('<div class="cd" data-countdown data-deadline="' + E(t) + '" role="timer" aria-label="Time until the session starts">'
            + "".join(f'<span><b data-u="{u}">--</b><small>{u}</small></span>' for u in ("days", "hrs", "min", "sec")) + "</div>")


def _emph(c):
    pre, em, post = c.get("h1_pre") or "", c.get("h1_em") or "", c.get("h1_post") or ""
    if not (pre or em or post): pre = c.get("h1") or ""
    return f'{E(pre)}{" " if pre and em else ""}<span class="em">{E(em)}</span>{" " if post else ""}{E(post)}' if em else E(pre + " " + post)


def _authority(ctx):
    a = ctx.get("authority")
    if not a: return ""
    return f'<figure class="card"><img src="{E(a["src"])}" alt="{E(a.get("alt") or "Third-party mention")}" loading="lazy"><figcaption>{E(a.get("caption"))}</figcaption></figure>'


def _photo(ctx, i=0):
    ph = (ctx.get("photos") or [])
    if len(ph) > i: return f'<img src="{E(ph[i])}" alt="{E(ctx.get("host_name") or "Host")}" style="border-radius:var(--r)" loading="lazy">'
    initials = "".join(w[0] for w in (ctx.get("host_name") or ctx.get("brand") or "M").split()[:2]).upper()
    return f'<div class="mono" aria-hidden="true">{E(initials)}</div>'


# ---- hero ----
def hero(c, v, ctx):
    eyebrow = f'<p class="label">{E(c.get("eyebrow"))}</p>' if c.get("eyebrow") else ""
    h1 = f"<h1>{_emph(c)}</h1>"
    sub = f'<p class="muted" style="font-size:clamp(17px,2.2vw,20px);max-width:640px{";margin:0 auto 1em" if v != 1 else ""}">{E(c.get("sub"))}</p>' if c.get("sub") else ""
    cd, auth = _countdown(ctx), _authority(ctx)
    if v == 1:   # split: copy left, authority or photo right
        side = auth or _photo(ctx)
        if ctx.get("agenda") and not auth and not ctx.get("photos"):
            rows = "".join(f"<li>{E(title)}</li>" for title in ctx["agenda"])
            side = f'<aside class="agenda"><p class="label">{E(ctx.get("brand") or "Workshop")} · Agenda</p><ol>{rows}</ol></aside>'
        return f'<header class="s"><div class="wrap split"><div>{eyebrow}{h1}{sub}{cd}{_cta(c)}</div><div class="rv">{side}</div></div></header>'
    if v == 2:   # band: centred copy, authority under the CTA
        return f'<header class="s center"><div class="wrap">{eyebrow}{h1}{sub}{cd}{_cta(c)}<div class="rv" style="max-width:720px;margin:48px auto 0">{auth}</div></div></header>'
    return f'<header class="s center"><div class="wrap">{eyebrow}{h1}{sub}<div class="rv" style="max-width:640px;margin:28px auto">{auth}</div>{cd}{_cta(c)}</div></header>'


def learn(c, v, ctx):
    lab = f'<p class="label">{E(c.get("label"))}</p>' if c.get("label") else ""
    items = [x for x in c.get("bullets") or [] if x][:6]
    if v == 1:
        lis = "".join(f'<div class="card rv"><h3>{E(x)}</h3></div>' for x in items)
        body = f'<div class="grid g2" style="margin-bottom:28px">{lis}</div>'
    elif v == 2:
        body = '<ol class="steps">' + "".join(f"<li>{E(x)}</li>" for x in items) + "</ol>"
    else:
        body = '<ul class="bul">' + "".join(f"<li>{E(x)}</li>" for x in items) + "</ul>"
    return f'<section class="s rv"><div class="wrap">{lab}<h2>{E(c.get("h2"))}</h2>{body}{_cta(c) if c.get("cta") else ""}</div></section>'


def host(c, v, ctx):
    lab = f'<p class="label">{E(c.get("label"))}</p>' if c.get("label") else ""
    txt = "".join(f"<p>{E(p)}</p>" for p in (c.get("bio") or [])[:3])
    if not ctx.get("photos"):
        return f'<section class="s rv"><div class="wrap center" style="max-width:760px">{lab}<h2>{E(c.get("h2"))}</h2>{txt}</div></section>'
    if v == 1: return f'<section class="s rv"><div class="wrap split"><div>{_photo(ctx)}</div><div>{lab}<h2>{E(c.get("h2"))}</h2>{txt}</div></div></section>'
    if v == 2: return f'<section class="s rv"><div class="wrap center" style="max-width:760px">{lab}<div style="max-width:260px;margin:0 auto 28px">{_photo(ctx)}</div><h2>{E(c.get("h2"))}</h2>{txt}</div></section>'
    return f'<section class="s rv"><div class="wrap split"><div>{lab}<h2>{E(c.get("h2"))}</h2>{txt}</div><div>{_photo(ctx)}</div></div></section>'


def _proof_fig(it, ctx):
    cap = E(it.get("caption"))
    if it.get("results_vary"): cap += ' <span class="muted">Results vary.</span>'
    src = it.get("file") or it.get("url")
    return f'<figure class="rv" data-proof="{E(it.get("id"))}"><img src="{E(src)}" alt="{E(it.get("caption") or "Result")}" loading="lazy" style="border-radius:calc(var(--r) * .6)"><figcaption>{cap}</figcaption></figure>'


def proof_dashboard(c, v, ctx):
    items = ctx.get("proof_items") or []
    if not items: return ""
    lab = f'<p class="label">{E(c.get("label"))}</p>' if c.get("label") else ""
    figs = "".join(_proof_fig(i, ctx) for i in items[:4])
    grid = {0: "grid g2", 1: "grid", 2: "grid g3"}[v]
    return f'<section class="s proof-dash"><div class="wrap">{lab}<h2>{E(c.get("h2"))}</h2><div class="{grid}">{figs}</div></div></section>'


def proof_wall(c, v, ctx):
    items = ctx.get("proof_items") or []
    if not items: return ""
    figs = "".join(_proof_fig(i, ctx) for i in items)
    wrap = {0: "wall", 1: "grid g3", 2: "grid g2"}[v]
    return f'<section class="s proof-wall"><div class="wrap"><h2 class="{"center" if v == 1 else ""}">{E(c.get("h2"))}</h2><div class="{wrap}">{figs}</div></div></section>'


testimonial = proof_wall


def challenge_close(c, v, ctx):
    body = "".join(f"<p>{E(p)}</p>" for p in (c.get("body") or [])[:3])
    if v == 1: return f'<section class="s rv"><div class="wrap split"><h2>{E(c.get("h2"))}</h2><div>{body}{_cta(c)}</div></div></section>'
    if v == 2: return f'<section class="s rv"><div class="wrap"><div class="card" style="padding:clamp(28px,5vw,64px)"><h2>{E(c.get("h2"))}</h2>{body}{_cta(c)}</div></div></section>'
    return f'<section class="s rv center"><div class="wrap" style="max-width:780px"><h2>{E(c.get("h2"))}</h2>{body}{_cta(c)}</div></section>'


def final_cta(c, v, ctx):
    cd = _countdown(ctx) if v == 1 else ""
    inner = f'<p class="label">{E(c.get("label"))}</p>' if c.get("label") else ""
    inner += f'<h2>{E(c.get("h2"))}</h2>{cd}{_cta(c)}'
    if v == 2: return f'<section class="s"><div class="wrap"><div class="card center" style="padding:clamp(32px,6vw,72px)">{inner}</div></div></section>'
    return f'<section class="s center"><div class="wrap">{inner}</div></section>'


def disclaimer(c, v, ctx):
    links = "".join(f'<a href="{E(u)}">{E(t)}</a>' for t, u in (ctx.get("legal_links") or []))
    lines = "".join(f"<p>{E(x)}</p>" for x in c.get("lines") or [])
    return f'<footer class="foot"><div class="wrap">{lines}<p>{links}</p></div></footer>'


def faq(c, v, ctx):
    qa = "".join(f'<details class="card" style="margin-bottom:{12 if v != 2 else 0}px"><summary><h3 style="display:inline">{E(q)}</h3></summary><p style="margin-top:12px">{E(a)}</p></details>'
                 for q, a in (c.get("items") or [])[:8])
    if v == 2: qa = f'<div class="grid g2">{qa}</div>'
    return f'<section class="s"><div class="wrap" style="max-width:{760 if v == 0 else 1100}px"><h2>{E(c.get("h2"))}</h2>{qa}</div></section>'


def who_for(c, v, ctx):
    yes = "".join(f"<li>{E(x)}</li>" for x in c.get("for") or [])
    no = "".join(f"<li>{E(x)}</li>" for x in c.get("not_for") or [])
    cols = f'<div class="card"><h3>For you if</h3><ul class="bul">{yes}</ul></div><div class="card"><h3>Not for you if</h3><ul class="bul">{no}</ul></div>'
    if v == 1: return f'<section class="s rv"><div class="wrap split"><h2>{E(c.get("h2"))}</h2><div class="grid">{cols}</div></div></section>'
    return f'<section class="s rv"><div class="wrap{" center" if v == 2 else ""}"><h2>{E(c.get("h2"))}</h2><div class="grid {"g2" if v == 0 else ""}">{cols}</div></div></section>'


def mechanism(c, v, ctx):
    st = "".join(f'<div class="card rv"><h3>{E(a)}</h3><p class="muted">{E(b)}</p></div>' for a, b in (c.get("steps") or [])[:4])
    return f'<section class="s"><div class="wrap"><h2>{E(c.get("h2"))}</h2><div class="grid {["g3", "g2", ""][v]}">{st}</div></div></section>'


def guarantee(c, v, ctx):
    if not ctx.get("guarantee"): return ""      # only a real, configured guarantee
    return f'<section class="s center"><div class="wrap" style="max-width:720px"><h2>{E(c.get("h2"))}</h2><p>{E(ctx["guarantee"])}</p></div></section>'


def offer(c, v, ctx):
    if not ctx.get("offer_items"): return ""
    lis = "".join(f"<li>{E(x)}</li>" for x in ctx["offer_items"])
    return f'<section class="s"><div class="wrap"><h2>{E(c.get("h2"))}</h2><ul class="bul">{lis}</ul>{_cta(c) if c.get("cta") else ""}</div></section>'


def video(c, v, ctx):
    u = ctx.get("video_url")
    if not u: return ""                          # hidden until the member supplies one
    return f'<section class="s"><div class="wrap" style="max-width:900px"><div style="position:relative;aspect-ratio:16/9"><iframe src="{E(u)}" title="{E(c.get("h2") or "Video")}" style="position:absolute;inset:0;width:100%;height:100%;border:0;border-radius:var(--r)" allow="autoplay; fullscreen" loading="lazy"></iframe></div></div></section>'


def countdown(c, v, ctx):
    cd = _countdown(ctx)
    if not cd: return ""
    return f'<section class="s center"><div class="wrap"><p class="label">{E(c.get("label") or "Starts in")}</p>{cd}<p class="muted">{E(c.get("when"))}</p></div></section>'


def steps(c, v, ctx):
    cal = ctx.get("calendar") or {}
    links = "".join(f'<a href="{E(u)}" data-cal="{k}">{E(t)}</a>' for k, t, u in (("google", "Google", cal.get("google")), ("apple", "Apple / iCal", cal.get("ics")),
                                                                                  ("outlook", "Outlook", cal.get("outlook"))) if u)
    items = list(c.get("items") or [])
    out = []
    for i, it in enumerate(items):
        extra = f'<div class="cal">{links}</div>' if i == 0 and links else ""
        if i == 2 and ctx.get("community_url"): extra = f'<div class="cal"><a href="{E(ctx["community_url"])}">Open the group</a></div>'
        out.append(f"<li><h3>{E(it.get('h'))}</h3><p class='muted'>{E(it.get('p'))}</p>{extra}</li>")
    ol = f'<ol class="steps">{"".join(out)}</ol>'
    if v == 2: return f'<section class="s"><div class="wrap" style="max-width:820px"><div class="card"><h2>{E(c.get("h2"))}</h2>{ol}</div></div></section>'
    return f'<section class="s"><div class="wrap{" center" if v == 1 else ""}" style="max-width:{760 if v == 0 else 960}px"><h2>{E(c.get("h2"))}</h2>{ol}</div></section>'


def progress(c, v, ctx):
    return f'<header class="s center"><div class="wrap" style="max-width:720px"><div class="bar progress" role="progressbar" aria-valuenow="80" aria-valuemin="0" aria-valuemax="100"><i></i></div><h1 style="margin-top:28px">{_emph(c)}</h1><p class="muted">{E(c.get("sub"))}</p></div></header>'


def survey(c, v, ctx):
    qs = "".join(f'<label style="display:grid;gap:8px"><span>{E(q)}</span><input name="q{i}" maxlength="300"></label>' for i, q in enumerate((c.get("questions") or [])[:2]))
    return f'<section class="s"><div class="wrap" style="max-width:640px"><h2>{E(c.get("h2"))}</h2><form class="fm card" method="post" action="{E(ctx.get("survey_action") or "survey")}" data-survey>{qs}<button class="btn" type="submit">Send</button></form></div></section>'


def content(c, v, ctx):
    return f'<section class="s rv"><div class="wrap" style="max-width:760px"><h2>{E(c.get("h2"))}</h2>{"".join(f"<p>{E(p)}</p>" for p in c.get("body") or [])}</div></section>'


def authority(c, v, ctx):
    a = _authority(ctx)
    return f'<section class="s"><div class="wrap" style="max-width:760px">{a}</div></section>' if a else ""


RENDER = {k: globals()[k] for k in ("hero", "learn", "host", "proof_dashboard", "proof_wall", "testimonial", "challenge_close", "final_cta", "disclaimer", "faq",
                                    "who_for", "mechanism", "guarantee", "offer", "video", "countdown", "steps", "progress", "survey", "content", "authority")}


def render(sec, copy, ctx):
    fn = RENDER.get(sec["type"], content)
    return fn(copy or {}, int(sec.get("variant") or 0) % VARIANT_COUNT, ctx)
