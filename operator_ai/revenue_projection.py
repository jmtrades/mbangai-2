"""Second-generation projection. Old URLs keep the saved version of their design."""

import html
import json

LAYOUT = """
.wrap{max-width:1120px;padding-block:clamp(22px,6vh,78px)}
.eyebrow{display:flex;align-items:center;gap:.8em;letter-spacing:.16em;font-size:12px}
.eyebrow:before{content:"";width:25px;height:23px;flex-shrink:0;background:linear-gradient(90deg,currentColor 25%,transparent 25% 37%,currentColor 37% 62%,transparent 62% 75%,currentColor 75%);clip-path:polygon(0 65%,37% 65%,37% 32%,75% 32%,75% 0,100% 0,100% 100%,0 100%)}
h1{font-size:clamp(32px,5vw,58px);margin:17px 0 8px}
main{grid-template-columns:minmax(300px,2fr) minmax(0,3fr);gap:16px;margin:32px 0 18px}
section,fieldset{border-radius:22px;padding:clamp(18px,3vw,34px)}
fieldset{gap:18px;align-content:space-between}
section{display:flex;flex-direction:column;background:linear-gradient(154deg,var(--card) 28%,var(--soft));font-variant-numeric:tabular-nums}
.row,figcaption{display:flex;align-items:center;justify-content:space-between;gap:12px}
button,select{font:inherit;font-size:14px;cursor:pointer;color:var(--ink);background:var(--card);padding:6px 10px;border:1px solid var(--muted);border-radius:9px;min-height:44px}
button{border:0;background:transparent;color:var(--accent_text);text-decoration:underline;text-underline-offset:4px}
button:hover{background:var(--soft)}
:focus-visible{outline:3px solid var(--accent_text);outline-offset:3px}
label{font-weight:550;color:var(--ink);font-size:14px}
input[type=number],select{font-size:17px;color:var(--ink);background:var(--paper);font-weight:500;min-width:0;margin:7px 0 0;border-radius:10px;padding:10px 12px}
select{width:100%;min-height:46px}
input[aria-invalid=true]{outline:2px dotted currentColor}
#o0{font-size:clamp(37px,5vw,66px);font-weight:650;margin-top:6px;letter-spacing:-.04em}
#equation{min-height:1.6em;font-size:14px}
figure{position:relative;margin:24px 0;flex:1;display:flex;flex-direction:column;justify-content:flex-end}
.plot{position:relative;margin:0 0 10px;border-bottom:1px solid var(--line);background:repeating-linear-gradient(to top,transparent 0 calc(25% - 1px),var(--line) calc(25% - 1px) 25%)}
svg{height:134px}
#empty{position:absolute;inset:0;display:grid;place-content:center;text-align:center;background:var(--soft);padding:15px;font-size:14px;border-radius:10px}
#empty[hidden]{display:none}
figcaption{font-size:14px;margin:0}
#amount{color:var(--ink)}
input[type=range]{margin:0;padding:0;border:0;min-height:32px;accent-color:var(--accent_text);cursor:pointer;background:transparent}
.scale{display:flex;justify-content:space-between;color:var(--muted);font-size:12px}
.grid{padding-top:20px;gap:20px}
.grid>div{display:flex;flex-direction:column;justify-content:space-between}.grid b{margin-top:6px;letter-spacing:-.025em}
details{font-size:14px;color:var(--muted);max-width:75ch}
summary{color:var(--ink);cursor:pointer;min-height:44px;padding:10px 0;font-weight:600}
.foot{margin-top:18px;text-align:start}
@media(max-width:760px){main{grid-template-columns:1fr;margin-top:18px}fieldset{gap:10px}
h1{margin-top:11px}.sub{font-size:14px}.grid{gap:10px}.muted{font-size:12px}figure{margin:18px 0}svg{height:98px}}
@media print{button,input[type=range]{display:none}main{grid-template-columns:1fr 1fr}}
"""


def render(page, title, brand, spec, currency, css):
    n = spec["months"]
    e = html.escape
    fields = "".join(
        f'<label for="i_{key}">{e(x["label"])}{suffix}'
        f'<input type="number" id="i_{key}" value="{float(x["default"]):g}" min="0" '
        f'inputmode="{"numeric" if key=="wins" else "decimal"}" step="{"1" if key=="wins" else "0.01"}" required aria-describedby="error"></label>'
        for x, key, suffix in zip(
            spec["inputs"],
            ("current", "fee", "wins"),
            (f" ({e(currency)})", f" ({e(currency)})", ""),
        )
    )
    titles = [e(v["label"]) for v in spec["outputs"]]
    chart = "".join(
        f'<rect x="{i*14+1}" y="100" rx="1" width="12" height="0" fill="currentColor"/>'
        for i in range(n)
    )
    body = f"""<main><fieldset aria-labelledby="heading">
<div class="row"><h2 id="heading">Your assumptions</h2><button id="reset" type="button">Reset</button></div>
{fields}
<label for="model">How each new client pays
<select id="model"><option value="once">One payment</option><option value="monthly">Every month</option></select></label>
<p role="alert" id="error"></p></fieldset>
<section aria-labelledby="projection"><h2 id="projection">{titles[0]}</h2>
<strong id="o0" aria-live="polite"></strong><p id="equation" class="muted"></p>
<figure>
<div class="plot"><svg viewBox="0 0 {n*14} 100" preserveAspectRatio="none" aria-hidden="true">{chart}</svg>
<p id="empty">Enter a client fee and the number of new clients to see your projection.</p></div>
<figcaption><label for="month" id="picked"></label><b id="amount"></b></figcaption>
<input type="range" min="1" max="{n}" value="{n}" id="month" aria-label="Inspect added revenue by month"{' disabled' if n==1 else ''}>
<div class="scale"><span>Start</span><span>Month {n}</span></div></figure>
<div class="grid"><div><span class="muted">{titles[1]}</span><b id="o1"></b></div>
<div><span class="muted">{titles[2]}</span><b id="o2"></b></div></div></section></main>
<details><summary>How the projection works</summary>
<p id="explain"></p><p>Current monthly revenue stays flat throughout. This illustration excludes churn, refunds, taxes and costs. It does not predict results.</p></details>"""
    script = (
        "const currency="
        + json.dumps(currency).replace("<", "\\u003c")
        + ";"
        + f"const months={n};const added=(fee,wins)=>fee*wins*{n};"
        + INTERACTION
    )
    return page(
        title, brand or "Revenue planning", spec["sub"], body, script, css=css + LAYOUT
    )


INTERACTION = """
const get=id=>document.getElementById(id);
const inputs=['i_current','i_fee','i_wins'].map(get);
const bars=Array.from(document.querySelectorAll('svg rect'));
const fmt=cents=>currency+(cents/100).toLocaleString('en-US',{maximumFractionDigits:2,minimumFractionDigits:cents%100?2:0});
const month=get('month'),mode=get('model');
function inspect(){
  const i=month.valueAsNumber;
  const amount=bars[i-1].dataset.amount||'—';
  get('picked').textContent='Added by month '+i;
  get('amount').textContent=amount;
  month.setAttribute('aria-valuetext','Month '+i+', '+amount+' added');
  bars.forEach((bar,index)=>bar.setAttribute('opacity',index===i-1?1:index<i?0.62:0.22));
}
function calculate(){
  const [base,price,clients]=inputs.map(x=>x.valueAsNumber);
  // Integer minor units avoid cumulative floating point drift.
  const current=Math.round(base*100),fee=Math.round(price*100),wins=clients;
  const monthly=mode.value==='monthly';
  const multiple=m=>monthly?m*(m+1)/2:m;
  const addedCents=monthly?fee*wins*multiple(months):added(fee,wins);
  const pace=current*months,total=pace+addedCents;
  inputs.forEach(x=>x.setAttribute('aria-invalid',String(!x.validity.valid)));
  const valid=inputs.every(x=>x.validity.valid) && Number.isSafeInteger(wins)
    && [current,fee,total].every(n=>Number.isSafeInteger(n)&&n<=1e15);
  get('error').textContent=valid?'':'Use positive amounts or zero, up to two decimal places, and a whole number of clients. Reduce very large amounts.';
  [addedCents,pace,total].forEach((n,i)=>get('o'+i).textContent=valid?fmt(n):'—');
  const payments=wins*multiple(months);
  get('equation').textContent=valid && addedCents>0?fmt(fee)+' × '+payments.toLocaleString('en-US')+(payments===1?' payment':' payments'):'';
  get('explain').textContent=monthly?'Each new client pays every month from their start date. The first group pays for the full period and the last group pays once.':'Each new client pays once. Multiply the fee by the new clients per month and then by the number of months.';
  get('empty').hidden=valid&&addedCents>0;
  get('empty').textContent=valid?'Enter a client fee and the number of new clients to see your projection.':'Check the highlighted inputs.';
  month.disabled=!(valid&&addedCents>0&&months>1);
  bars.forEach((bar,i)=>{
    const amount=valid?fee*wins*multiple(i+1):0;
    const h=amount>0?100*amount/addedCents:0;
    bar.setAttribute('height',h);bar.setAttribute('y',100-h);
    bar.dataset.amount=valid?fmt(amount):'';
  });
  inspect();
}
inputs.forEach(x=>x.addEventListener('input',calculate));
mode.addEventListener('change',calculate);
month.addEventListener('input',inspect);
bars.forEach((bar,i)=>bar.addEventListener('click',()=>{
  if(!month.disabled){month.value=String(i+1);inspect()}
}));
get('reset').addEventListener('click',()=>{
  inputs.forEach(x=>x.value=x.defaultValue);
  mode.value='once';month.value=String(months);calculate();inputs[0].focus();
});
calculate();
"""
