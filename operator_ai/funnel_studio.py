"""Visitor experiences for new service, appointment and training offers.

Only the static behaviour below is executable. All business copy is escaped text.
The planner runs locally. It never sends inputs or changes the signup form.
"""
import base64
import hashlib
import html
import re


def profile(ask, copy):
    text = " ".join([str(ask), *(str(copy.get(k) or "") for k in ("brand", "headline", "sub")), *map(str, copy.get("bullets") or [])])
    if re.search(r"appointment sett|inbound leads|booking rate|book more calls|sales calls|lead response|lead conversion|missed calls|qualif(?:y|ied) leads|booked calls", text, re.I):
        return "appointments"
    if re.search(r"\b(fitness|workouts?|training sessions?|strength|running|mobility|marathon|pilates|exercise|yoga)\b", text, re.I):
        return "practice"
    if re.search(r"\b(workshops?|course|curriculum|learn|lessons?|classroom|bootcamp|students?)\b", text, re.I):
        return "learning"
    return "service"


BEHAVIOUR = """(()=>{
const root=document.querySelector('[data-offer-experience]');
if(!root)return;
const inputs=[...root.querySelectorAll('[data-number]')],out=root.querySelector('[data-estimate]');
function estimate(){
 const v=inputs.map(el=>el.valueAsNumber);
 inputs.forEach((el,i)=>{const meter=el.nextElementSibling;if(meter&&meter.tagName==="PROGRESS")meter.value=Number.isFinite(v[i])?v[i]:0;});
 if(v.some(x=>!Number.isFinite(x))||inputs.some(el=>!el.validity.valid)){out.textContent=out.dataset.invalid||'Check the numbers above.';return;}
 const [a,b,c]=v;
 if(root.dataset.offerExperience==='appointments'){
  const old=Math.round(a*b/100),next=Math.round(a*c/100);
  out.textContent=old+' → '+next+' '+(out.dataset.month||'bookings per month');
 }else{
  const mins=a*b,hours=Math.floor(mins/60);
  out.textContent=(hours?hours+' h ':'')+(mins%60||!hours?mins%60+' min ':'')+(out.dataset.week||'per week');
 }
}
if(out){inputs.forEach(el=>el.addEventListener('input',estimate));estimate();}
const choices=[...root.querySelectorAll('[data-focus]')],reply=root.querySelector('[data-reply]');
function answer(button){
 choices.forEach(el=>el.setAttribute('aria-pressed',String(el===button)));
 reply.textContent=button.dataset.answer;
}
choices.forEach(el=>el.addEventListener('click',()=>answer(el)));
const reset=root.querySelector('[data-reset]');
if(reset)reset.addEventListener('click',()=>{choices.forEach(el=>el.setAttribute('aria-pressed','false'));reply.textContent=reply.dataset.original;});
})();"""
HASH = base64.b64encode(hashlib.sha256(BEHAVIOUR.encode()).digest()).decode()


def page_headers(headers, doc):
    if '<script>' + BEHAVIOUR + '</script>' in doc:
        headers["Content-Security-Policy"] += f"; script-src 'sha256-{HASH}'"
    return headers


CSS = """
.studio{--edge:color-mix(in srgb,var(--ink) 16%,transparent);--sheet:var(--bg,#fff);--shade:color-mix(in srgb,var(--acc) 7%,var(--sheet));color:var(--ink);overflow-wrap:anywhere}
.studio *{box-sizing:border-box;min-width:0}
.studio .lead-in{position:relative;isolation:isolate;background:linear-gradient(165deg,var(--sheet) 18%,var(--shade));padding:clamp(40px,7.2vw,110px) 0;overflow:hidden}
.studio .contour{position:absolute;z-index:-1;inset:auto 0 -8% 0;width:100%;height:63%;pointer-events:none;color:var(--acc);opacity:.24}
.studio .intro{display:grid;grid-template-columns:1.12fr .88fr;gap:clamp(28px,6vw,95px);align-items:center}
.studio .tag{display:flex;gap:12px;align-items:center;font:700 12px/1.5 system-ui,sans-serif;text-transform:uppercase;letter-spacing:.105em}
.studio .tag::before{content:"";width:25px;flex-shrink:0;border-top:2px solid var(--acc)}
.studio h1{font-size:clamp(40px,5vw,82px);line-height:1.04;letter-spacing:-.047em;text-wrap:balance;margin:22px 0 20px;max-width:20ch}
.studio .intro p{font-size:clamp(17px,1.4vw,21px);line-height:1.58;max-width:55ch;color:inherit;margin:0}
.studio .btn{display:inline-flex;width:auto;max-width:100%;align-items:center;justify-content:center;min-height:49px;white-space:normal;text-align:center;line-height:1.35;margin-top:26px}
.studio .stage{background:var(--sheet);color:var(--ink);border-radius:24px;border:1px solid var(--edge);box-shadow:0 0 0 8px color-mix(in srgb,var(--sheet) 50%,transparent),0 30px 70px -32px color-mix(in srgb,var(--acc) 50%,transparent);overflow:hidden}
.studio .stage-head,.studio .stage-body{padding:clamp(18px,2.3vw,32px)}
.studio .stage-head{display:flex;align-items:center;justify-content:space-between;gap:12px;border-bottom:1px solid var(--edge);font-size:15px;font-weight:700}
.studio .stage-head button,.studio .paths button{font:inherit;line-height:1.4;color:var(--ink);background:var(--sheet);padding:10px 15px;width:auto;min-height:44px;cursor:pointer;border-radius:100px;border:1px solid var(--edge);margin:0;box-shadow:none}
.studio .stage-head button{font-size:13px;flex-shrink:0}
.studio .stage button:is(:hover,[aria-pressed=true]){background:var(--shade);border-color:var(--acc)}
.studio :focus-visible{outline:3px solid var(--ink);outline-offset:3px}
.studio .paths{display:flex;flex-wrap:wrap;gap:9px;font:600 14px/1.4 system-ui,sans-serif;margin-top:22px}
.studio .bubble,.studio [data-reply]{font-size:16px;line-height:1.55;padding:14px 17px;border-radius:17px;background:var(--shade);max-width:90%}
.studio .bubble{margin:0 0 18px auto;border-bottom-right-radius:4px}
.studio [data-reply]{border:1px solid var(--edge);background:var(--sheet);border-bottom-left-radius:4px}
.studio .stage small,.studio .calc small{display:block;font-size:13px;line-height:1.5;margin-top:20px}
.studio .calc{display:grid;grid-template-columns:1fr 1fr;gap:clamp(24px,6vw,86px);align-items:center}
.studio .calc .knobs{display:grid;gap:15px}
.studio .knobs label{font:600 14px/1.35 system-ui;color:inherit;display:flex;align-items:center;justify-content:space-between;gap:14px;margin:0;letter-spacing:normal}
.studio .knobs input{width:92px;flex-shrink:0;border:1px solid var(--edge);background:var(--sheet);color:var(--ink);text-align:right;padding:10px;font-size:17px;margin:0;border-radius:9px}
.studio output{display:block;font-size:clamp(23px,2.4vw,36px);letter-spacing:-.04em;line-height:1.2;padding-top:20px;border-top:1px solid var(--edge);font-weight:700}
.studio section{scroll-margin-top:80px}
.studio .stage details{border-bottom:1px solid var(--edge);padding:14px 0;margin:0}
.studio .stage summary{cursor:pointer;font-weight:600}
.studio .stage details:last-child{border:0}
.studio .stage details p{font-size:16px;margin-top:12px}
.studio .links{display:flex;gap:18px;flex-wrap:wrap;margin-top:20px;font-size:14px}
.studio .links a{color:inherit;text-underline-offset:5px}
.studio[data-offer-experience=practice] .stage{border-radius:4px 48px 4px 4px}
.studio[data-offer-experience=learning] .stage{transform:rotate(-1deg);box-shadow:8px 8px 0 var(--acc);border-radius:8px}
@media(min-width:901px){.studio[data-offer-experience=learning] .intro{grid-template-columns:.87fr 1.13fr}.studio[data-offer-experience=learning] .stage{grid-row:1;grid-column:1}.studio[data-offer-experience=service] .stage{border-radius:6px}}
@media(max-width:900px){.studio .intro,.studio .calc{grid-template-columns:minmax(0,1fr)}.studio .stage{margin:5px 6px}.studio .lead-in{padding:48px 0}.studio .intro .btn{width:100%}.studio h1{font-size:clamp(37px,8.3vw,62px)}}
@media(max-width:430px){.studio .stage-head,.studio .stage-body{padding:16px}.studio .bubble,.studio [data-reply]{max-width:100%;font-size:15px}}
"""


def e(value):
    return html.escape(str(value or ""), quote=True)


def contour(c):
    key = int(hashlib.sha256(str(c["brand"]).encode()).hexdigest()[:6], 16)
    high, low = 75 + key % 90, 230 + (key // 17) % 120
    paths = "".join(f'<path d="M-10 {low+i*3}C325 {high-i*5} 590 {low+i*7} 820 {high+i*3}S1090 {low-i*6} 1420 {90+i*4}"/>' for i in range(38))
    return f'<svg class="contour" aria-hidden="true" viewBox="0 0 1400 400" fill="none" stroke="currentColor" stroke-width="1.1" preserveAspectRatio="none">{paths}</svg>'


def calculator(mode):
    if mode == "service":
        return ""
    if mode == "appointments":
        heading = "How many calls could you book?"
        info = "Compare two booking rates using your own numbers. The example assumes the same lead volume each month."
        fields = [("Monthly leads", 200, 1000000), ("Current booking rate (%)", 10, 100), ("Target booking rate (%)", 15, 100)]
        caveat = "An illustration based on your inputs. Attendance and sales are separate."
    else:
        action = "practice" if mode == "practice" else "study"
        heading = f"How much {action} time fits your week?"
        info = "Start with an ordinary week. Adjust the number and length of sessions until the time fits your calendar."
        fields = [("Sessions each week", 3, 21), ("Minutes per session", 25, 480)]
        caveat = "This is your time budget. You can adjust it as your routine changes."
    controls = "".join(f'<label>{label}<input type="number" inputmode="numeric" value="{value}" min="0" max="{maximum}" required data-number></label>'
                       for label, value, maximum in fields)
    if mode == "appointments":
        for rate in (10, 15):
            before = f'value="{rate}" min="0" max="100" required data-number></label>'
            controls = controls.replace(before, before[:-8] + f'<progress class="stick" aria-hidden="true" max="100" value="{rate}"></progress></label>')
    return f"""<section id="planner"><div class="wrap calc"><div><h2>{heading}</h2><p>{info}</p><small>{caveat}</small></div>
<div class="knobs">{controls}<output data-estimate aria-live="polite">Enable JavaScript to calculate your estimate.</output></div></div></section>"""


def panel(c, mode):
    if mode == "appointments":
        answer = "Thanks for getting in touch. What would you like to know before choosing a time?"
        choices = [("What’s included?", (c.get("bullets") or [c["sub"]])[0]),
                   ("How do I start?", (c.get("how") or [c["cta"]])[0])]
        if c.get("faq") and c["faq"][0].get("a"):
            choices.append((c["faq"][0]["q"], c["faq"][0]["a"]))
        buttons = "".join(f'<button type="button" data-focus data-answer="{e(a)}" aria-pressed="false">{e(q)}</button>' for q, a in choices[:3])
        return f"""<div class="stage-head"><span>{e(c['brand'])} · Sample chat</span><button type="button" data-reset>Restart</button></div>
<div class="stage-body"><div class="bubble">I just sent an enquiry.</div><div data-reply aria-live="polite" data-original="{e(answer)}">{e(answer)}</div>
<small>Try a reply</small><div class="paths">{buttons}</div></div>"""
    label = {"practice": "Your training plan", "learning": "Explore the lessons", "service": "Explore the process"}[mode]
    items = c.get("how") or c.get("bullets") or [c["sub"]]
    rows = "".join(f'<details name="path"{" open" if not i else ""}><summary>{i+1:02d} &nbsp; {e(x)}</summary><p>{e(b)}</p></details>'
                   for i, (x, b) in enumerate(zip(items[:3], (c.get("bullets") or [c["sub"]])[:3])))
    return f'<div class="stage-head">{label}</div><div class="stage-body">{rows}</div>'


LAYOUTS = ("dialogue", "folio", "poster", "fieldbook", "planner", "spotlight", "index")


def compose(c, ask, design, report, seed, previous=None):
    """Choose the composition once per build. Refreshes, exports and published links all agree."""
    mode = c["experience"]
    patterns = report.get("patterns", [])[:4]
    key = int(hashlib.sha256(f"{seed}|{c.get('brand')}|{ask}|{patterns}".encode()).hexdigest()[:16], 16)
    choices = {
        "appointments": ["dialogue", "planner", "spotlight"],
        "learning": ["fieldbook", "folio", "index", "poster"],
        "practice": ["poster", "planner", "spotlight", "index"],
        "service": ["spotlight", "folio", "index", "poster", "fieldbook"],
    }[mode]
    if mode != "service" and "calculator" in patterns:
        choices = ["planner"]
    elif "lessons" in patterns and mode == "learning":
        choices = ["fieldbook", "index"]
    elif "walkthrough" in patterns and mode == "appointments":
        choices = ["dialogue"]
    for rx, layout in [(r"magazine|editorial|luxury|journal", "folio"), (r"poster|brutalist|oversized|bold typography", "poster"),
                       (r"minimal|directory|index layout|swiss", "index"), (r"interactive calculator|calculator first", "planner"),
                       (r"workbook|notebook|curriculum first", "fieldbook"), (r"chat demo|conversation first", "dialogue"),
                       (r"centered|centred|spotlight", "spotlight")]:
        if re.search(rx, ask, re.I) and not (layout == "planner" and mode == "service"):
            choices = [layout]
            break
    if len(choices) > 1 and design:
        preferred = {"editorial": "folio", "poster": "poster", "centred": "spotlight", "offset": "fieldbook"}.get(design.get("hero"))
        if preferred in choices:
            choices = [*choices, preferred]
    if previous:
        choices = [k for k in choices if k != previous] or [k for k in LAYOUTS if k not in (previous, "planner")]
    c["composition"] = choices[key % len(choices)]
    c["ornament"] = ("wave", "orbits", "rays", "plain", "steps")[(key >> 8) % 5]
    if re.search(r"minimal|no pattern|plain background", ask, re.I):
        c["ornament"] = "plain"
    if re.search(r"waves?|contour", ask, re.I):
        c["ornament"] = "wave"
    c["flow"] = (key >> 12) % 3
    c["emphasis"] = "questions" if "questions" in patterns else "included"


def ornament(c):
    shape = c.get("ornament", "wave")
    if shape == "wave":
        return contour(c)
    if shape == "plain":
        return ""
    if shape == "orbits":
        paths = "".join(f'<ellipse cx="990" cy="260" rx="{190+i*6}" ry="{104+i*6}" transform="rotate({i*4} 990 260)"/>' for i in range(30))
    elif shape == "steps":
        paths = "".join(f'<path d="M{i*52} 420v-{35+(i*47)%245}h48V420"/>' for i in range(28))
    else:
        paths = "".join(f'<path d="M820 420 L{i*48-800} -140"/>' for i in range(74))
    return f'<svg class="contour" aria-hidden="true" viewBox="0 0 1400 400" fill="none" stroke="currentColor" preserveAspectRatio="none">{paths}</svg>'


CSS += """
nav .wrap{min-width:0;gap:12px;flex-wrap:wrap;height:auto;padding-block:10px}
nav .mark,nav .navcta{overflow-wrap:anywhere;max-width:100%;white-space:normal;line-height:1.3}
.studio[data-layout=planner] .stage section#planner{padding:0}
.studio .band .n{color:inherit;opacity:.86}
.studio .lead-in .btn{padding-inline:22px}
.studio[data-layout=folio] .intro{display:block}
.studio[data-layout=folio] .stage{margin-top:52px;border:0;border-radius:0;border-top:2px solid var(--ink);box-shadow:none;transform:none}
.studio[data-layout=folio] .stage-head{padding-inline:0}
.studio[data-layout=folio] .stage-body{padding-inline:0}
.studio[data-layout=folio] .intro h1{font-size:clamp(46px,6.6vw,106px);max-width:22ch}
.studio[data-layout=folio] .intro h1:after{content:"";display:block;width:1.2em;border-bottom:4px solid var(--acc);margin-top:.38em}
.studio[data-layout=poster] .intro,.studio[data-layout=spotlight] .intro{display:block}
.studio[data-layout=poster] .intro h1{font-size:clamp(48px,7.3vw,110px);line-height:.99;text-transform:uppercase;max-width:21ch}
.studio[data-layout=poster] .stage,.studio[data-layout=spotlight] .stage{transform:none;margin-top:52px}
.studio[data-layout=poster] .stage{border-radius:0;box-shadow:-10px 10px 0 var(--acc)}
.studio[data-layout=spotlight] .intro>div:first-child{text-align:center;max-width:840px;margin:auto}
.studio[data-layout=spotlight] .intro :is(h1,p){margin-inline:auto}
.studio[data-layout=spotlight] :is(.links,.tag){justify-content:center}
.studio[data-layout=spotlight] .stage{max-width:744px;margin-inline:auto}
.studio[data-layout=index] .intro{align-items:start}
.studio[data-layout=index] .stage{border-radius:0;box-shadow:none;transform:none;background:transparent;border:0;border-top:3px solid var(--ink)}
.studio[data-layout=index] :is(.stage-head,.stage-body){padding-inline:0}
.studio[data-layout=index] .tile{background:none!important;box-shadow:none!important;border:0!important;border-top:1px solid var(--ink)!important;border-radius:0!important;padding-inline:0}
.studio[data-layout=fieldbook] .stage{background:repeating-linear-gradient(transparent 0 31px,var(--edge) 31px 32px),var(--sheet);border-radius:10px;box-shadow:6px 6px 0 var(--acc);border-left:12px double var(--acc)}
.studio[data-layout=fieldbook] .stage details{background:var(--sheet);padding:14px}
.studio[data-layout=planner] .calc{display:block;padding:clamp(17px,2vw,29px);width:auto;max-width:none;margin:0}
.studio[data-layout=planner] .calc h2{font-size:clamp(26px,3vw,40px);margin-bottom:12px}
.studio[data-layout=planner] .calc .knobs{margin-top:24px}
.studio[data-layout=planner] .calc>div>p{font-size:16px}
.studio .process{margin-inline:auto;max-width:760px}
.studio .process .stage{transform:none}
.studio .process .stage-body,.studio .process .stage-head{padding-inline:clamp(17px,2vw,32px)}
.studio .knobs label:has(.stick){display:grid;grid-template-columns:1fr 92px;gap:7px 14px}.studio .stick{grid-column:1/-1;display:block;max-width:100%;width:100%;height:9px;accent-color:var(--acc);margin:0}
@media(min-width:901px){
 .studio[data-layout=fieldbook] .intro{grid-template-columns:.9fr 1.1fr}
 .studio[data-layout=fieldbook] .stage{grid-row:1;grid-column:1}
 .studio[data-layout=folio] .intro>div:first-child{display:grid;grid-template-columns:1.35fr 1fr;column-gap:60px;align-items:start;justify-items:start}
 .studio[data-layout=folio] :is(.tag,.links){grid-column:1/-1}
 .studio[data-layout=folio] .intro h1{grid-row:2/4}
 .studio[data-layout=folio] .intro p{margin-top:30px}
 .studio[data-layout=poster] .intro .stage-body:has(details){display:grid;grid-template-columns:repeat(3,1fr);gap:38px}
 .studio[data-layout=index] .cols{display:block}
 .studio[data-layout=index] .tile{display:grid;grid-template-columns:15% 1fr;align-items:baseline;font-size:clamp(19px,2vw,30px)}
 .studio[data-layout=spotlight] .cols{grid-template-columns:repeat(3,minmax(0,1fr))}
}
@media(max-width:480px){.studio .links{gap:12px}.studio .links a{min-height:32px}.studio .wrap{max-width:100%}}
"""


def landing(c, title_html, href, faq, learn, who):
    from .sites import _nw
    mode = c["experience"]
    calc = calculator(mode)
    jump = '<a href="#planner">Try the calculator</a>' if calc else ""
    cta = f'<a class="btn" href="{e(href)}">{e(c["cta"])}</a>'
    questions = f'<section id="questions"><div class="wrap"><h2>Questions</h2>{faq}</div></section>' if faq else ""
    faq_link = '<a href="#questions">Questions</a>' if questions else ""
    layout = c.get("composition") or ("fieldbook" if mode == "learning" else "dialogue")
    stage = panel(c, mode)
    if layout == "planner" and calc:
        stage, calc = calc, f'<section><div class="wrap process"><div class="stage">{stage}</div></div></section>'
    intro = f"""<header class="lead-in" id="top">{ornament(c)}
<div class="wrap intro"><div><span class="tag">{e(c['eyebrow'])}</span><h1>{title_html}</h1><p>{_nw(e(c['sub']))}</p>{cta}
<div class="links"><a href="#included">What’s included</a>{jump if layout != 'planner' else ''}{faq_link}</div></div>
<div class="stage">{stage}</div></div></header>"""
    outcomes = f'<section id="included"><div class="wrap"><h2>What you&#39;ll get</h2><div class="cols">{learn}</div></div></section>'
    fit = f'<section><div class="wrap"><h2>Who this is for</h2><div class="list">{who}</div></div></section>'
    close = f'<section><div class="wrap"><div class="band"><h2>{_nw(e(c.get("apply_head") or c["headline"]))}</h2>{cta}</div></div></section>'
    sections = [[outcomes, calc, fit], [calc, fit, outcomes], [fit, outcomes, calc]][c.get("flow", 0)]
    sections.insert(1 if c.get("emphasis") == "questions" else 3, questions)
    return f'<main class="studio" data-layout="{e(layout)}" data-offer-experience="{e(mode)}">{intro}{"".join(sections)}{close}</main><script>{BEHAVIOUR}</script>'
