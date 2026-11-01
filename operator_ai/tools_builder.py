"""'Build me a tool' (Viktor parity): a real hosted mini-app at /s/<slug>/app, made from deterministic, reviewed templates (ROI calculator,
ad budget / CPA planner, lead quiz, checklist, intake form, KPI tracker) with parameters read from the request. Served in a CSP sandbox
(opaque origin: no cookies, no API access, no network), so a tool page can never touch the workspace. Entries (quiz leads, intake
forms) go through the same /s/<slug>/submit store as funnels: kept in the owner's workspace only, nothing is emailed or sent.
No brand names, no income claims, no testimonials: the numbers a calculator shows are the visitor's own inputs."""
import html, json, re, secrets, time
from . import sites

# No form-action: inside the sandbox the page has an opaque origin, so 'self' would block its own submit. The only form target is our fixed /s/<slug>/submit.
TOOL_CSP = ("sandbox allow-scripts allow-forms; default-src 'none'; script-src 'unsafe-inline'; style-src 'unsafe-inline'; img-src data:; "
            "frame-ancestors 'self'; base-uri 'none'; connect-src 'none'")
KINDS = {"roi": "ROI calculator", "ads": "Ad budget planner", "quiz": "Lead quiz", "checklist": "Checklist", "intake": "Client intake form", "kpi": "KPI tracker"}
ASK = re.compile(r"\b(?:build|make|create|give)\b(?:\s+me)?\s+(?:an?\s+|my\s+|the\s+)?(?:[\w£$%-]+\s+){0,4}?(calculator|quiz|checklist|check-list|tracker|intake form|"
                 r"onboarding form|application form|planner|mini[- ]?app|tool|web ?app)\b", re.I)
NOT_TOOL = re.compile(r"\b(?:funnel|landing page|sales page|vsl|webinar|ads? creative|script|email|deck)\b", re.I)

def detect(text):
    t = text or ""
    if not ASK.search(t) or len(t) > 600: return None
    low = t.lower()
    if NOT_TOOL.search(low) and not re.search(r"calculator|quiz|checklist|tracker|planner", low): return None
    if re.search(r"\broi\b|return on|profit|break[- ]?even", low): return "roi"
    if re.search(r"\b(?:ad|ads|cpa|cpl|cost per|budget|roas)\b", low) and re.search(r"calculator|planner|tool", low): return "ads"
    if "quiz" in low or "assessment" in low or "scorecard" in low: return "quiz"
    if re.search(r"check-?list", low): return "checklist"
    if re.search(r"intake|onboarding form|application form|questionnaire", low): return "intake"
    if re.search(r"tracker|kpi|habit|log\b", low): return "kpi"
    if "calculator" in low: return "roi"
    return "checklist" if re.search(r"\bsteps?\b", low) else None

def _num(rx, t, default):
    m = re.search(rx, t, re.I)
    try: return float(m.group(1).replace(",", "")) if m else default
    except ValueError: return default

def params(kind, text):
    t = text or ""; cur = "£" if "£" in t else "$" if "$" in t else "€" if "€" in t else "£"
    p = {"currency": cur}
    price = _num(r"[£$€]\s?([\d,]+(?:\.\d+)?)", t, 0) or _num(r"(?:price|priced at|costs?|offer (?:is|at))\s+([\d,]+)", t, 0)
    if kind == "roi": p.update(price=price or 2000, close=_num(r"([\d.]+)\s?%\s*close", t, 20), calls=_num(r"(\d+)\s*(?:sales )?calls", t, 10))
    if kind == "ads": p.update(price=price or 2000, cpl=_num(r"cpl\s*(?:of|is|=)?\s*[£$€]?([\d.]+)", t, 15), close=_num(r"([\d.]+)\s?%\s*close", t, 20),
                               book=_num(r"([\d.]+)\s?%\s*(?:book|booking)", t, 15), show=_num(r"([\d.]+)\s?%\s*show", t, 70))
    if kind == "checklist":
        m = re.search(r":\s*(.+)$", t, re.S)
        items = [re.sub(r"^\s*(?:and\s+)?", "", x).strip(" .") for x in re.split(r"[,;\n]|\band\b", m.group(1))] if m else []
        p["items"] = [x[:120] for x in items if 2 < len(x)][:20] or ["Define the one offer you're selling this month", "Write the hook for your next three posts",
                                                                       "Book time for daily outreach", "Review last week's numbers", "Follow up with everyone who went quiet"]
    m = re.search(r"\b(?:called|named|titled)\s+[\"“']?([^\"”'\n]{3,60})", t, re.I) or re.search(r"\bfor\s+(?:my\s+)?([a-z0-9 &'-]{3,40}?)(?:\s+(?:at|priced|with|that|which)\b|[.,!?]|$)", t, re.I)
    p["for"] = sites._clean(m.group(1), 60) if m else ""
    return p

def title_for(kind, p):
    base = KINDS[kind]
    if not (p.get("for") and len(p["for"]) < 40): return base[:80]
    b = re.sub(r"\b(roi|kpi)\b", lambda m: m.group(1).upper(), base.lower())
    return f"{p['for'][:1].upper()}{p['for'][1:]} {b}"[:80]

def build(user, text, thread_id=None, kind=None):
    kind = kind or detect(text)
    if kind not in KINDS: raise ValueError("I can build calculators, quizzes, checklists, intake forms and trackers.")
    p = params(kind, text); title = sites._clean(title_for(kind, p), 80) or KINDS[kind]
    slug = secrets.token_hex(6); d = sites.root() / slug; d.mkdir(parents=True, exist_ok=False)
    meta = {"slug": slug, "kind": "tool", "tool": kind, "params": p, "title": title, "tenant": sites._tid(), "username": user["username"], "thread_id": thread_id,
            "created": time.time(), "pages": ["app", "thanks"], "copy": {"brand": ""}, "ai": False, "brand": ""}
    (d / "site.json").write_text(json.dumps(meta))
    return sites.public(meta)

# ---------------- rendering ----------------
E = html.escape
CSS = """*{box-sizing:border-box;margin:0}body{font:16px/1.55 -apple-system,BlinkMacSystemFont,'Segoe UI',Inter,Roboto,sans-serif;background:#0e0f13;color:#f2f0ea;
min-height:100vh;display:flex;justify-content:center;padding:40px 16px}.wrap{width:100%;max-width:640px}.eyebrow{font-size:11px;letter-spacing:.16em;text-transform:uppercase;color:#cfa14a;font-weight:700}
h1{font:600 32px/1.15 Georgia,'Times New Roman',serif;margin:8px 0 6px;letter-spacing:-.01em}.sub{color:#a8a59c;font-size:15px}.card{background:#17181e;border:1px solid #262830;border-radius:18px;padding:22px;margin-top:18px}
label{display:block;font-size:13px;color:#a8a59c;margin:12px 0 6px}input,select,textarea{width:100%;background:#0e0f13;border:1px solid #2c2e37;border-radius:12px;color:#f2f0ea;padding:12px 14px;font:inherit}
input:focus,select:focus,textarea:focus{outline:none;border-color:#cfa14a}.grid{display:grid;grid-template-columns:1fr 1fr;gap:0 14px}@media(max-width:520px){.grid{grid-template-columns:1fr}h1{font-size:26px}}
.btn{display:inline-block;margin-top:18px;background:#cfa14a;color:#14120d;border:0;border-radius:999px;padding:13px 22px;font-weight:700;font-size:15px;cursor:pointer}.btn.ghost{background:transparent;color:#f2f0ea;border:1px solid #2c2e37}
.tiles{display:grid;grid-template-columns:repeat(auto-fit,minmax(140px,1fr));gap:10px;margin-top:6px}.tile{background:#0e0f13;border-radius:14px;padding:14px}.tile p{font-size:12px;color:#a8a59c}.tile b{display:block;font:600 24px/1.2 Georgia,serif;margin-top:4px;font-variant-numeric:tabular-nums}
.foot{margin-top:26px;font-size:11.5px;color:#6f6c64;text-align:center}.item{display:flex;gap:12px;align-items:flex-start;padding:12px 0;border-top:1px solid #23252d;cursor:pointer}.item:first-child{border-top:0}
.box{flex:none;width:22px;height:22px;border-radius:7px;border:1.5px solid #3a3d48;display:grid;place-items:center;font-size:13px;margin-top:1px}.done .box{background:#cfa14a;border-color:#cfa14a;color:#14120d}.done span{color:#6f6c64;text-decoration:line-through}
.bar{height:6px;background:#23252d;border-radius:9px;overflow:hidden;margin-top:12px}.bar i{display:block;height:100%;background:#cfa14a;width:0;transition:width .3s}.opt{display:block;width:100%;text-align:left;margin-top:10px;background:#0e0f13;border:1px solid #2c2e37;border-radius:12px;color:#f2f0ea;padding:13px 15px;font:inherit;cursor:pointer}
.opt:hover{border-color:#cfa14a}table{width:100%;border-collapse:collapse;font-size:14px;margin-top:12px}td,th{text-align:left;padding:8px 6px;border-top:1px solid #23252d}th{color:#a8a59c;font-weight:500;font-size:12px}.muted{color:#a8a59c;font-size:13px}"""
FOOT = "Preview · anything you submit is stored privately for the page owner, nothing is emailed · built with AI"

def _page(title, eyebrow, sub, body, script=""):
    return (f"<!doctype html><html lang='en'><head><meta charset='utf-8'><meta name='viewport' content='width=device-width,initial-scale=1'><meta name='robots' content='noindex'>"
            f"<title>{E(title)}</title><style>{CSS}</style></head><body><div class='wrap'><p class='eyebrow'>{E(eyebrow)}</p><h1>{E(title)}</h1>"
            f"<p class='sub'>{E(sub)}</p>{body}<p class='foot'>{FOOT}</p></div>{('<script>' + script + '</script>') if script else ''}</body></html>")

def _j(v): return json.dumps(v).replace("<", "\\u003c").replace(">", "\\u003e").replace("&", "\\u0026")

def _form(fields, cta, page="app"):
    out = [f"<form class='card' method='post' action='/s/{{slug}}/submit'><input type='hidden' name='_page' value='{page}'>"
           "<input type='text' name='website' tabindex='-1' autocomplete='off' style='position:absolute;left:-9999px' aria-hidden='true'>"]
    for name, label, typ in fields:
        if typ == "textarea": out.append(f"<label for='{name}'>{E(label)}</label><textarea id='{name}' name='{name}' rows='3'></textarea>")
        elif isinstance(typ, list): out.append(f"<label for='{name}'>{E(label)}</label><select id='{name}' name='{name}'>" + "".join(f"<option>{E(o)}</option>" for o in typ) + "</select>")
        else: out.append(f"<label for='{name}'>{E(label)}</label><input id='{name}' name='{name}' type='{typ}'" + (" required" if name in ("email", "name") else "") + ">")
    out.append(f"<button class='btn' type='submit'>{E(cta)}</button></form>"); return "".join(out)

def render(m, page):
    k, p, t = m.get("tool"), m.get("params") or {}, m["title"]; cur = p.get("currency") or "£"
    if page == "thanks":
        return _page("Thanks, that's in", "Received", "Your answers were saved. You can close this page.", "<div class='card'><p class='muted'>Nothing else to do here.</p></div>")
    if k == "roi":
        body = (f"<div class='card'><div class='grid'><div><label>Price per client ({E(cur)})</label><input id='price' type='number' min='0' value='{p.get('price', 2000):g}'></div>"
                f"<div><label>Sales calls per month</label><input id='calls' type='number' min='0' value='{p.get('calls', 10):g}'></div>"
                f"<div><label>Close rate (%)</label><input id='close' type='number' min='0' max='100' value='{p.get('close', 20):g}'></div>"
                f"<div><label>Monthly cost to deliver ({E(cur)})</label><input id='cost' type='number' min='0' value='0'></div></div></div>"
                "<div class='card'><div class='tiles'><div class='tile'><p>New clients / month</p><b id='o1'>-</b></div><div class='tile'><p>Revenue / month</p><b id='o2'>-</b></div>"
                "<div class='tile'><p>After costs</p><b id='o3'>-</b></div><div class='tile'><p>Per sales call</p><b id='o4'>-</b></div></div>"
                "<p class='muted' style='margin-top:12px'>Uses only the numbers you type. Not a prediction or a promise.</p></div>")
        js = (f"var C={_j(cur)};function f(n){{return C+Math.round(n).toLocaleString()}}function v(i){{return Math.max(0,parseFloat(document.getElementById(i).value)||0)}}"
              "function go(){var cl=v('calls')*Math.min(100,v('close'))/100,r=cl*v('price');document.getElementById('o1').textContent=cl.toFixed(1);"
              "document.getElementById('o2').textContent=f(r);document.getElementById('o3').textContent=f(r-v('cost'));document.getElementById('o4').textContent=v('calls')?f(r/v('calls')):'-'}"
              "document.querySelectorAll('input').forEach(function(x){x.addEventListener('input',go)});go()")
        return _page(t, "Calculator", "Change any number and the results update instantly.", body, js)
    if k == "ads":
        body = (f"<div class='card'><div class='grid'><div><label>Target new clients / month</label><input id='goal' type='number' min='0' value='4'></div>"
                f"<div><label>Price per client ({E(cur)})</label><input id='price' type='number' min='0' value='{p.get('price', 2000):g}'></div>"
                f"<div><label>Cost per lead ({E(cur)})</label><input id='cpl' type='number' min='0' step='0.5' value='{p.get('cpl', 15):g}'></div>"
                f"<div><label>Lead to booked call (%)</label><input id='book' type='number' min='0' max='100' value='{p.get('book', 15):g}'></div>"
                f"<div><label>Show rate (%)</label><input id='show' type='number' min='0' max='100' value='{p.get('show', 70):g}'></div>"
                f"<div><label>Close rate (%)</label><input id='close' type='number' min='0' max='100' value='{p.get('close', 20):g}'></div></div></div>"
                "<div class='card'><div class='tiles'><div class='tile'><p>Leads needed</p><b id='o1'>-</b></div><div class='tile'><p>Calls to book</p><b id='o2'>-</b></div>"
                "<div class='tile'><p>Ad budget / month</p><b id='o3'>-</b></div><div class='tile'><p>Cost per client</p><b id='o4'>-</b></div><div class='tile'><p>Return on ad spend</p><b id='o5'>-</b></div></div>"
                "<p class='muted' style='margin-top:12px'>A planning sheet built from your inputs. Real results depend on your ads and offer.</p></div>")
        js = (f"var C={_j(cur)};function f(n){{return isFinite(n)?C+Math.round(n).toLocaleString():'-'}}function v(i){{return Math.max(0,parseFloat(document.getElementById(i).value)||0)}}"
              "function go(){var c=v('close')/100,s=v('show')/100,b=v('book')/100,calls=c?v('goal')/c:Infinity,booked=s?calls/s:Infinity,leads=b?booked/b:Infinity,bud=leads*v('cpl');"
              "document.getElementById('o1').textContent=isFinite(leads)?Math.ceil(leads):'-';document.getElementById('o2').textContent=isFinite(booked)?Math.ceil(booked):'-';"
              "document.getElementById('o3').textContent=f(bud);document.getElementById('o4').textContent=v('goal')?f(bud/v('goal')):'-';"
              "document.getElementById('o5').textContent=bud&&isFinite(bud)?(v('goal')*v('price')/bud).toFixed(1)+'x':'-'}"
              "document.querySelectorAll('input').forEach(function(x){x.addEventListener('input',go)});go()")
        return _page(t, "Planner", "Work backwards from the clients you want to the budget you need.", body, js)
    if k == "checklist":
        items = "".join(f"<div class='item' data-i='{i}'><div class='box'></div><span>{E(x)}</span></div>" for i, x in enumerate(p.get("items") or []))
        body = f"<div class='card'><div class='bar'><i id='bar'></i></div><p class='muted' id='cnt' style='margin-top:8px'></p><div style='margin-top:8px'>{items}</div></div>"
        js = ("var xs=document.querySelectorAll('.item');function up(){var d=document.querySelectorAll('.item.done').length;document.getElementById('bar').style.width=(xs.length?d/xs.length*100:0)+'%';"
              "document.getElementById('cnt').textContent=d+' of '+xs.length+' done'}xs.forEach(function(x){x.addEventListener('click',function(){x.classList.toggle('done');"
              "x.querySelector('.box').textContent=x.classList.contains('done')?'\\u2713':'';up()})});up()")
        return _page(t, "Checklist", "Tick each one off as you go.", body, js)
    if k == "quiz":
        qs = [("How do most of your clients find you right now?", ["Referrals only", "Posting and hoping", "A mix, but nothing predictable", "A system I can switch on"]),
              ("How many sales conversations do you have in a typical week?", ["None", "1 to 2", "3 to 5", "6 or more"]),
              ("How clear is your offer: who it's for and the result?", ["Not clear yet", "Somewhat", "Mostly", "Crystal clear"]),
              ("Do you know your numbers (cost per lead, close rate)?", ["No idea", "Rough guess", "For some channels", "Yes, every week"]),
              ("What's holding you back most?", ["Not enough leads", "Leads don't book", "Calls don't close", "No time to deliver"])]
        body = ("<div class='card' id='quiz'><div class='bar'><i id='bar'></i></div><p class='muted' id='qn' style='margin-top:10px'></p><h2 id='q' style='font:600 21px/1.3 Georgia,serif;margin-top:6px'></h2><div id='opts'></div></div>"
                "<div id='res' style='display:none'><div class='card'><p class='eyebrow'>Your result</p><h2 id='rt' style='font:600 24px/1.25 Georgia,serif;margin-top:6px'></h2><p class='sub' id='rd' style='margin-top:8px'></p></div>"
                + _form([("name", "First name", "text"), ("email", "Email", "email")], "Send me my next steps").replace("</form>", "<input type='hidden' name='score' id='score'><input type='hidden' name='answers' id='ans'></form>") + "</div>")
        js = (f"var Q={_j(qs)},i=0,s=0,A=[];function show(){{if(i>=Q.length)return done();document.getElementById('bar').style.width=(i/Q.length*100)+'%';"
              "document.getElementById('qn').textContent='Question '+(i+1)+' of '+Q.length;document.getElementById('q').textContent=Q[i][0];var o=document.getElementById('opts');o.innerHTML='';"
              "Q[i][1].forEach(function(t,j){var b=document.createElement('button');b.className='opt';b.type='button';b.textContent=t;b.onclick=function(){s+=j;A.push(t);i++;show()};o.appendChild(b)})}"
              "function done(){document.getElementById('quiz').style.display='none';document.getElementById('res').style.display='block';var p=Math.round(s/(Q.length*3)*100),r=p>=70?"
              "['Ready to scale','The foundations are there. The next step is making it predictable and adding volume.']:p>=40?['Building momentum','Some pieces work. Tighten the weakest link before adding spend.']:"
              "['Foundations first','Start with a clear offer and one reliable way to start conversations.'];document.getElementById('rt').textContent=r[0]+' ('+p+'/100)';"
              "document.getElementById('rd').textContent=r[1];document.getElementById('score').value=p;document.getElementById('ans').value=A.join(' | ')}show()")
        return _page(t, "Quiz", "Five quick questions. About a minute.", body, js)
    if k == "intake":
        body = _form([("name", "Your name", "text"), ("email", "Email", "email"), ("business", "Business name", "text"), ("website", "Website or social link", "text"),
                      ("revenue", "Monthly revenue right now", ["Prefer not to say", "Under 5k", "5k to 20k", "20k to 50k", "50k+"]),
                      ("goal", "What do you want from working together?", "textarea"), ("challenge", "Biggest challenge right now", "textarea")], "Submit")
        body = body.replace("name='website' type='text'", "name='site' type='text'").replace("for='website'", "for='site'").replace("id='website'", "id='site'")
        return _page(t, "Intake form", "A few questions so the first call is useful.", body)
    if k == "kpi":
        body = ("<div class='card'><div class='grid'><div><label>Date</label><input id='d' type='date'></div><div><label>Leads</label><input id='l' type='number' min='0'></div>"
                "<div><label>Calls booked</label><input id='c' type='number' min='0'></div><div><label>Sales</label><input id='s' type='number' min='0'></div></div>"
                "<button class='btn' type='button' id='add'>Add day</button></div><div class='card'><div class='tiles'><div class='tile'><p>Leads</p><b id='tl'>0</b></div>"
                "<div class='tile'><p>Calls</p><b id='tc'>0</b></div><div class='tile'><p>Sales</p><b id='ts'>0</b></div><div class='tile'><p>Lead to call</p><b id='tr'>-</b></div></div>"
                "<table><thead><tr><th>Date</th><th>Leads</th><th>Calls</th><th>Sales</th></tr></thead><tbody id='rows'></tbody></table>"
                "<label>Copy as CSV</label><textarea id='csv' rows='3' readonly></textarea><p class='muted' style='margin-top:8px'>Kept on this page only while it's open: copy the CSV to save it.</p></div>")
        js = ("var R=[];function n(i){return Math.max(0,parseInt(document.getElementById(i).value)||0)}document.getElementById('d').valueAsDate=new Date();"
              "document.getElementById('add').onclick=function(){R.push([document.getElementById('d').value||'-',n('l'),n('c'),n('s')]);draw()};"
              "function draw(){var tb=document.getElementById('rows');tb.innerHTML='';var t=[0,0,0];R.forEach(function(r){var tr=document.createElement('tr');r.forEach(function(x){var td=document.createElement('td');td.textContent=x;tr.appendChild(td)});tb.appendChild(tr);t[0]+=r[1];t[1]+=r[2];t[2]+=r[3]});"
              "document.getElementById('tl').textContent=t[0];document.getElementById('tc').textContent=t[1];document.getElementById('ts').textContent=t[2];"
              "document.getElementById('tr').textContent=t[0]?Math.round(t[1]/t[0]*100)+'%':'-';document.getElementById('csv').value='date,leads,calls,sales\\n'+R.map(function(r){return r.join(',')}).join('\\n')}")
        return _page(t, "Tracker", "Log each day and watch the ratios.", body, js)
    return _page(t, "Tool", "", "<div class='card'><p class='muted'>This tool isn't available.</p></div>")

def html_for(m, page): return render(m, page).replace("/s/{slug}/submit", f"/s/{m['slug']}/submit")
