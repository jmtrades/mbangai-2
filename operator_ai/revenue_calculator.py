"""Projection UI for newly built scenarios. The arithmetic uses only explicit, editable assumptions."""

import html
import json

from . import design_system as design, funnel_design


def style_for(username, profile, brand):
    """Only store the presentation choices used by the page, never the member profile."""
    try:
        tokens = design.for_member(username, profile, brand, persist=False)
    except Exception:
        tokens = design.generate(profile, brand)
    return dict(
        version=2,
        **{k: tokens[k] for k in ("head_font", "body_font", "accent", "mode")},
    )


def _styles(style):
    # All CSS is reconstructed from local fonts and validated colour values.
    fonts = {k: style.get(k) for k in ("head_font", "body_font")}
    if not all(v in design.FONTS for v in fonts.values()):
        fonts = design.generate()
    accent = style.get("accent")
    if not design._hexok(accent):
        accent = "#105649"
    mode = style.get("mode") if style.get("mode") in design.MODES else "light"
    light = design.generate(lock={"mode": mode, "accent": accent})
    dark = design.generate(lock={"mode": "dark", "accent": accent})

    def variables(p):
        keys = ("ink", "paper", "card", "line", "soft", "muted", "accent_text")
        return ":root{" + "".join(f"--{k}:{p[k]};" for k in keys) + "}"

    return (
        funnel_design.font_faces(fonts)
        + variables(light)
        + "@media(prefers-color-scheme:dark){"
        + variables(dark)
        + "}"
        + f'body{{font-family:"{design.FONTS[fonts["body_font"]]}",system-ui,sans-serif}}'
        + f'h1,#o0{{font-family:"{design.FONTS[fonts["head_font"]]}",system-ui,sans-serif}}'
        + CSS
    )


CSS = """
*{box-sizing:border-box;margin:0}body{background:var(--paper);color:var(--ink);line-height:1.5}
.wrap{max-width:980px;margin:auto;padding:clamp(22px,6vw,70px) clamp(16px,4vw,42px);overflow-wrap:anywhere}
.eyebrow{font-size:13px;letter-spacing:.12em;font-weight:700;text-transform:uppercase;color:var(--accent_text)}
h1{font-size:clamp(30px,5.3vw,56px);line-height:1.08;letter-spacing:-.034em;margin:10px 0}
.sub,.foot,.muted,label,figcaption{color:var(--muted)}
main{display:grid;grid-template-columns:4fr 6fr;gap:20px;margin:26px 0}
section,fieldset{min-width:0;padding:clamp(16px,3vw,30px);background:var(--card);border:1px solid var(--line);border-radius:18px}
fieldset{display:grid;gap:17px;align-content:start}h2{font-size:16px;font-weight:650}
label{font-size:14px;display:block}
input{font:inherit;display:block;width:100%;background:var(--paper);color:var(--ink);font-variant-numeric:tabular-nums;
border:1px solid var(--muted);border-radius:8px;font-size:18px;min-height:46px;padding:9px 12px;margin:5px 0 0}
input:focus{outline:3px solid var(--accent_text);outline-offset:2px}
.muted,.foot,figcaption{font-size:13px}.foot{text-align:center}
#o0{font-size:clamp(36px,5vw,54px);letter-spacing:-.04em;line-height:1.15;color:var(--accent_text)}
.grid{display:grid;grid-template-columns:repeat(2,minmax(0,1fr));gap:12px;border-top:1px solid var(--line);padding-top:16px}
.grid b{font-size:clamp(18px,3vw,23px);display:block;font-variant-numeric:tabular-nums}
figure{margin:12px 0 18px}svg{display:block;color:var(--accent_text);width:100%;height:115px}
figcaption{display:flex;justify-content:space-between;margin:6px 0}p[role=alert]:empty{display:none}
@media(max-width:680px){main{grid-template-columns:1fr;gap:14px;margin-top:18px}fieldset{gap:10px}svg{height:78px}}
"""


def render(page, title, brand, spec, currency, style):
    n = int(spec["months"])
    if not 1 <= n <= 60:
        raise ValueError("Choose between one and sixty months.")
    if style.get("version") == 2:
        from . import revenue_projection

        return revenue_projection.render(
            page, title, brand, {**spec, "months": n}, currency, _styles(style)
        )
    e = html.escape
    fields = "".join(
        f'<label for="i_{key}">{e(x["label"])}{suffix}'
        f'<input type="number" id="i_{key}" value="{float(x["default"]):g}" min="0" '
        f'step="{"1" if key == "wins" else "any"}" required></label>'
        for x, key, suffix in zip(
            spec["inputs"],
            ("current", "fee", "wins"),
            (f" ({e(currency)})", f" ({e(currency)})", ""),
        )
    )
    labels = [e(x["label"]) for x in spec["outputs"]]
    chart = "".join(
        f'<rect x="{i*12+1}" y="100" width="10" height="0" rx="1" fill="currentColor"/>'
        for i in range(n)
    )
    body = f"""<main><fieldset aria-labelledby="inputs"><h2 id="inputs">Your assumptions</h2>
{fields}<p role="alert" id="error"></p><p class="muted">{e(spec["note"])}</p></fieldset>
<section aria-live="polite" aria-atomic="true"><h2>{labels[0]}</h2><strong id="o0"></strong>
<figure><svg viewBox="0 0 {n*12} 100" preserveAspectRatio="none" aria-hidden="true">{chart}</svg>
<figcaption><span>Month 1</span><span>Cumulative increase</span><span>Month {n}</span></figcaption></figure>
<div class="grid"><div><span class="muted">{labels[1]}</span><b id="o1"></b></div>
<div><span class="muted">{labels[2]}</span><b id="o2"></b></div></div></section></main>"""
    script = (
        "const currency="
        + json.dumps(currency).replace("<", "\\u003c")
        + ";"
        + f"const months={n};const added=(fee,wins)=>fee*wins*{n};"
        + SCRIPT
    )
    return page(
        title,
        brand or "Revenue planning",
        spec["sub"],
        body,
        script,
        css=_styles(style),
    )


SCRIPT = """
const el=id=>document.getElementById(id);
const inputs=Array.from(document.querySelectorAll('input'));
const bars=Array.from(document.querySelectorAll('rect'));
const format=n=>currency+n.toLocaleString('en-US',{maximumFractionDigits:2});
function update(){
  const [current,fee,wins]=inputs.map(x=>x.valueAsNumber);
  const extra=added(fee,wins), baseline=current*months, total=baseline+extra;
  const valid=inputs.every(x=>x.validity.valid) && Number.isSafeInteger(wins) &&
              Number.isFinite(total) && total<=Number.MAX_SAFE_INTEGER/100;
  el('error').textContent=valid?'':'Use non-negative amounts and a whole number of clients within the calculation range.';
  [extra,baseline,total].forEach((n,i)=>{el('o'+i).textContent=valid?format(n):'—'});
  bars.forEach((bar,i)=>{
    const amount=valid?fee*wins*(i+1):0;
    const h=amount>0?100*(i+1)/months:0;
    bar.setAttribute('height',h);bar.setAttribute('y',100-h);
    bar.setAttribute('opacity',0.45+0.55*(i+1)/months);
    bar.setAttribute('data-amount',valid?format(amount):'');
  });
}
inputs.forEach(input=>input.addEventListener('input',update));update();
"""
