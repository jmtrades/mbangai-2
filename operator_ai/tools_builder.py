"""'Build me a tool' (Viktor parity): a real hosted mini-app at /s/<slug>/app, made from deterministic, reviewed templates (ROI calculator,
ad budget / CPA planner, lead quiz, checklist, intake form, KPI tracker) with parameters read from the request. Served in a CSP sandbox
(opaque origin: no cookies, no API access, no network), so a tool page can never touch the workspace. Entries (quiz leads, intake
forms) go through the same /s/<slug>/submit store as funnels: kept in the owner's workspace only, nothing is emailed or sent.
No brand names, no income claims, no testimonials: the numbers a calculator shows are the visitor's own inputs."""
import html, json, re, secrets, time
from . import sites

# No form-action: inside the sandbox the page has an opaque origin, so 'self' would block its own submit. The only form target is our fixed /s/<slug>/submit.
TOOL_CSP = ("sandbox allow-scripts allow-forms; default-src 'none'; script-src 'unsafe-inline'; style-src 'unsafe-inline'; font-src 'self' data:; img-src data:; "
            "frame-ancestors 'self'; base-uri 'none'; connect-src 'none'")
KINDS = {"calories": "Calorie and macro calculator", "calc": "Calculator", "roi": "ROI calculator", "ads": "Ad budget planner", "quiz": "Lead quiz", "checklist": "Checklist", "intake": "Client intake form", "kpi": "KPI tracker", "custom": "Custom tracker", "form": "Form"}
ASK = re.compile(r"\b(?:build|make|create|give)\b(?:\s+me)?\s+(?:an?\s+|my\s+|the\s+)?(?:[\w£$%-]+\s+){0,4}?(calculator|quiz|checklist|check-list|tracker|intake form|"
                 r"onboarding form|application form|planner|mini[- ]?app|tool|web ?app)\b", re.I)
NOT_TOOL = re.compile(r"\b(?:funnel|landing page|sales page|vsl|webinar|ads? creative|script|email|deck)\b", re.I)

def detect(text):
    t = text or ""
    if re.search(r"\b(?:calculator|mini[- ]?app|planner)\b", t, re.I) and ASK.search(t) and lead_spec(t, ""):
        return "calc"
    if not ASK.search(t) or len(t) > 600: return None
    low = t.lower()
    if NOT_TOOL.search(low) and not re.search(r"calculator|quiz|checklist|tracker|planner", low): return None
    if re.search(r"calculator|planner", low) and named_inputs(t): return "calc"   # A2: the member listed their own inputs, so no fixed template stands in for them
    if "calculator" in low and _COST_PER.search(t): return "calc"   # v6 P2-6: "a calculator that shows my cost per booked call" works out that cost
    if re.search(r"\broi\b|return on|profit|break[- ]?even", low): return "roi"
    if re.search(r"\b(?:ad|ads|cpa|cpl|cost per|budget|roas)\b", low) and re.search(r"calculator|planner|tool", low): return "ads"
    if "quiz" in low or "assessment" in low or "scorecard" in low: return "quiz"
    if re.search(r"check-?list", low): return "checklist"
    if re.search(r"intake|onboarding form|application form|questionnaire", low): return "intake"
    if re.search(r"tracker|\btrack(?:s|ing)?\b|kpi|habit|log\b|progress", low):   # fix5: a tracker for anything but the daily leads/calls/sales log is built to their own columns
        return "kpi" if re.search(r"\bkpis?\b|\b(?:leads?|calls?|sales)\b[^.?!]{0,30}\b(?:leads?|calls?|sales)\b", low) and not re.search(r"client|customer|progress|column", low) else "custom"
    if re.search(r"calor|macro|tdee|\bbmr\b|kcal", low): return "calories"
    if "calculator" in low: return "calc"   # anything else gets a calculator designed for what was asked, not a generic ROI one
    return "checklist" if re.search(r"\bsteps?\b", low) else None

def _num(rx, t, default):
    m = re.search(rx, t, re.I)
    try: return float(m.group(1).replace(",", "")) if m else default
    except ValueError: return default

def params(kind, text):
    t = text or ""; cur = currency_for(t)
    p = {"currency": cur}
    price = _num(r"[£$€]\s?([\d,]+(?:\.\d+)?)", t, 0) or _num(r"(?:price|priced at|costs?|offer (?:is|at))\s+([\d,]+)", t, 0)
    if kind == "roi": p.update(price=price or 2000, close=_num(r"([\d.]+)\s?%\s*close", t, 20), calls=_num(r"(\d+)\s*(?:sales )?calls", t, 10))
    if kind == "ads": p.update(price=price or 2000, cpl=_num(r"cpl\s*(?:of|is|=)?\s*[£$€]?([\d.]+)", t, 15), close=_num(r"([\d.]+)\s?%\s*close", t, 20),
                               book=_num(r"([\d.]+)\s?%\s*(?:book|booking)", t, 15), show=_num(r"([\d.]+)\s?%\s*show", t, 70))
    if kind == "calories": p["goal"] = "lose" if re.search(r"\b(?:lose|loss|cut|fat)\b", t, re.I) else "gain" if re.search(r"\b(?:gain|bulk|muscle)\b", t, re.I) else "lose"
    if kind == "calc": p["spec"] = funnel_spec(t, cur) or lead_spec(t, cur) or cost_spec(t, cur) or calc_spec(t)
    if kind == "custom": p["spec"] = track_spec(t)
    if kind == "checklist":
        m = re.search(r":\s*(.+)$", t, re.S)
        items = [re.sub(r"^\s*(?:and\s+)?", "", x).strip(" .") for x in re.split(r"(?:,(?!\d{3}(?!\d))|[;\n])|\band\b", m.group(1))] if m else []
        p["items"] = [x[:120] for x in items if 2 < len(x)][:20] or ["Define the one offer you're selling this month", "Write the hook for your next three posts",
                                                                       "Book time for daily outreach", "Review last week's numbers", "Follow up with everyone who went quiet"]
    m = re.search(r"\b(?:called|named|titled)\s+[\"“']?([^\"”'\n]{3,60})", t, re.I) or re.search(r"\bfor\s+(?:my\s+)?([a-z0-9 &'-]{3,40}?)(?:\s+(?:at|priced|with|that|which)\b|[.,!?]|$)", t, re.I)
    p["for"] = sites._clean(m.group(1), 60) if m else ""
    return p

CALC_SYS = ("Design a simple web calculator for the request. Return JSON {\"title\": str (max 50 chars), \"sub\": str (one line), \"inputs\": [{\"id\": a-z identifier, \"label\": str, \"default\": number}], "
            "\"outputs\": [{\"label\": str, \"expr\": str, \"fmt\": \"number\"|\"money\"|\"percent\"|\"decimal\"}], \"note\": str}. 2-7 inputs, 1-5 outputs. expr uses ONLY input ids, numbers, + - * / ( ) "
            "and the functions min(a,b) max(a,b) round(a) pow(a,b). Formulas must be standard and correct for the domain. No health or income promises in the note.")
_TOK = re.compile(r"\s*(?:(\d+(?:\.\d+)?)|([a-z_][a-z0-9_]*)|([-+*/(),]))", re.I)

def _expr_ok(expr, ids):
    pos, depth = 0, 0
    while pos < len(expr):
        m = _TOK.match(expr, pos)
        if not m: return False
        if m.group(2) and m.group(2) not in ids and m.group(2) not in ("min", "max", "round", "pow"): return False
        if m.group(3) == "(": depth += 1
        if m.group(3) == ")": depth -= 1
        if depth < 0: return False
        pos = m.end()
    return depth == 0 and bool(expr.strip())

def lead_spec(text, cur):
    """Spend alone cannot predict leads. Make the missing unit cost an editable input."""
    if not (re.search(r"\b(?:spend|budget)\b", text, re.I) and re.search(r"\bleads?\b", text, re.I)):
        return None
    if re.search(r"\b(?:cost per booked|roas|revenue|profit|close rate|conversion rate|sales calls|clicks?|cpc)\b", text, re.I):
        return None
    niche = re.search(r"(?:\bfor (?:my |a |an |our )?|(?:build|create|make|design) (?:me )?(?:a |an )?)([\w &'-]{2,55}?)(?= (?:calculator|mini[- ]?app|with|that|using|where|to estimate)\b|[.,:;]|$)", text, re.I)
    name = sites._clean(niche[1], 55) if niche else ""
    name = re.sub(r"(?i)^(?:(?:custom |lead )?(?:calculator|mini[- ]?app) for (?:my |a |an |our )?)", "", name)
    return {"exact": True, "title": (name + " · " if name else "") + "Lead estimator",
            "sub": "Enter monthly spend and your cost per lead to estimate lead volume.",
            "inputs": [{"id":"spend","label":f"Monthly spend ({cur})","default":0},
                       {"id":"cpl","label":f"Cost per lead ({cur})","default":_num(r"(?:cpl|cost per lead)\s*(?:of|is|=|:)?\s*[£$€]?([\d.]+)", text, 0)}],
            "outputs": [{"label":"Estimated leads","expr":"spend / cpl","fmt":"number"}],
            "note": "Monthly spend divided by cost per lead. Enter a positive cost to calculate."}


def calc_spec(text):
    from . import llm
    try: out, _ = llm.chat(CALC_SYS, (text or "")[:600], json_mode=True, max_tokens=700, temperature=0.1)
    except Exception: out = {}
    ins = []
    for x in (out.get("inputs") or [])[:7]:
        i = re.sub(r"[^a-z0-9_]", "", str(x.get("id") or "").lower())[:24]
        if not i or i[0].isdigit() or i in ("min", "max", "round", "pow") or any(i == y["id"] for y in ins): continue
        try: dv = float(x.get("default") or 0)
        except (TypeError, ValueError): dv = 0
        ins.append({"id": i, "label": sites._clean(str(x.get("label") or i), 60), "default": dv})
    ids = {x["id"] for x in ins}; outs = []
    for o in (out.get("outputs") or [])[:5]:
        e = str(o.get("expr") or "")[:300]
        if _expr_ok(e, ids): outs.append({"label": sites._clean(str(o.get("label") or "Result"), 50), "expr": e, "fmt": o.get("fmt") if o.get("fmt") in ("number", "money", "percent", "decimal") else "number"})
    if not ins or not outs: return None
    return {"title": sites._clean(str(out.get("title") or ""), 50), "sub": sites._clean(str(out.get("sub") or ""), 120), "inputs": ins, "outputs": outs,
            "note": sites._clean(str(out.get("note") or ""), 200)}

# ---- a calculator built to the inputs the member named (A2) ----
# "an ROI calculator with monthly ad spend, CPL, booking rate, show rate, close rate and offer price -> monthly cash and ROAS" is a
# specification, not a keyword. Each named input becomes a field with the member's own label, and the results are the standard funnel
# arithmetic over exactly those fields. Nothing is asked of a model, so the page never shows inputs the member did not name.
_F_INPUTS = (
    ("spend", r"(?:(?:monthly|daily|weekly)\s+)?(?:ad|ads|media|marketing)\s*(?:spend|budget)", "Monthly ad spend", 3000, True),
    ("cpl", r"cpl|cost\s+per\s+lead", "Cost per lead (CPL)", 20, True),
    ("book", r"(?:call\s+)?book(?:ing|ed)?(?:[- ]call)?\s+rate|lead[- ]to[- ](?:call|booking)(?:\s+rate)?", "Booking rate (%)", 15, False),
    ("show", r"(?:call\s+)?show(?:[- ]?up)?\s+rate", "Show rate (%)", 70, False),
    ("close", r"clos(?:e|ing)\s+rate", "Close rate (%)", 20, False),
    ("price", r"offer\s+price|price\s+per\s+(?:client|customer|sale)|(?:average\s+)?(?:deal|order)\s+(?:size|value)|ticket\s+price|\baov\b", "Offer price", 3000, True),
    ("cost", r"(?:delivery|fulfil+ment)\s+costs?|cost\s+to\s+deliver|(?:monthly\s+)?overheads?", "Monthly cost to deliver", 0, True),
)
_F_SPLIT = re.compile(r"(?:\u2192|->|=>|\boutputs?\b|\bto\s+(?:show|calculate|project|work\s+out|give|get|see)\b|\b(?:and|that)\s+(?:shows?|calculates?|projects?|outputs?|works?\s+out)\b)", re.I)

def funnel_spec(text, cur="$"):
    """The calculator spec for a request that names at least three funnel inputs, else None."""
    t = text or ""
    m = _F_SPLIT.search(t)
    head, tail = (t[:m.start()], t[m.end():]) if m else (t, "")
    found = []
    for fid, rx, label, default, money in _F_INPUTS:
        hit = re.search(r"\b(?:" + rx + r")", head, re.I)
        if hit: found.append((hit.start(), fid, label, default, money))
    if len(found) < 3: return None
    found.sort()
    ids = [f[1] for f in found]
    ins = [{"id": fid, "label": label + (f" ({cur})" if money else ""), "default": float(default)} for _, fid, label, default, money in found]
    has = lambda *k: all(x in ids for x in k)
    outs, sales = [], None
    if has("spend", "cpl"):
        outs.append({"label": "Leads per month", "expr": "spend / cpl", "fmt": "number"}); stage = "(spend / cpl)"
        if "book" in ids:
            stage = f"({stage} * book / 100)"; outs.append({"label": "Booked calls", "expr": stage, "fmt": "number"})
        if "show" in ids:
            stage = f"({stage} * show / 100)"; outs.append({"label": "Calls that show", "expr": stage, "fmt": "number"})
        if "close" in ids:
            sales = f"({stage} * close / 100)"; outs.append({"label": "New clients per month", "expr": sales, "fmt": "decimal"})
    if not sales or "price" not in ids: return None   # without spend, cost per lead, a close rate and a price there is no cash figure to work out
    cash = f"({sales} * price)"
    outs.append({"label": "Projected monthly cash", "expr": cash, "fmt": "money"})
    outs.append({"label": "ROAS (cash \u00f7 ad spend)", "expr": f"{cash} / spend", "fmt": "decimal"})
    if "cost" in ids or re.search(r"\bprofit\b|after\s+(?:ad\s+)?(?:spend|costs?)", tail, re.I):
        outs.append({"label": "After ad spend" + (" and delivery" if "cost" in ids else ""), "expr": f"{cash} - spend" + (" - cost" if "cost" in ids else ""), "fmt": "money"})
    if re.search(r"\bcpa\b|cost\s+per\s+(?:client|customer|sale|acquisition)", t, re.I):
        outs.append({"label": "Cost per new client", "expr": f"spend / {sales}", "fmt": "money"})
    lead = [o for o in outs if o["fmt"] in ("number", "decimal") and "ROAS" not in o["label"]]
    keep = [o for o in outs if o not in lead]
    outs = lead[:max(0, 7 - len(keep))] + keep   # the figures the member asked for always make the page
    title = "Coaching funnel ROI calculator" if re.search(r"\bcoach", t, re.I) else "Funnel ROI calculator"
    return {"title": title, "sub": "Change any number and the results update instantly.", "inputs": ins, "outputs": outs,
            "note": "Worked out from the numbers you type, nothing else. A planning figure, not a forecast or a promise.", "exact": True}

_COST_PER = re.compile(r"\bcost\s+per\s+(?:booked\s+|sales\s+|qualified\s+)?(call|appointment|booking|show|client|customer|sale|lead)s?\b", re.I)

def cost_spec(text, cur="$"):
    """"My cost per booked call" from what the member can read off their ad account: spend, leads, calls booked, calls that showed, clients."""
    m = _COST_PER.search(text or "")
    if not m or _calories(text): return None
    want = m.group(1).lower(); want = {"appointment": "call", "booking": "call", "customer": "client", "sale": "client"}.get(want, want)
    ins = [("spend", f"Ad spend ({cur})", 1000), ("leads", "Leads", 50), ("calls", "Calls booked", 10), ("shows", "Calls that showed up", 7), ("clients", "New clients", 2)]
    outs = {"call": ("Cost per booked call", "spend / calls"), "lead": ("Cost per lead", "spend / leads"), "show": ("Cost per call that shows up", "spend / shows"), "client": ("Cost per new client", "spend / clients")}
    order = [want] + [k for k in ("lead", "call", "show", "client") if k != want]
    return {"title": f"{outs[want][0]} calculator", "sub": "Type the numbers from your ad account and your calendar. The results update as you type.",
            "inputs": [{"id": i, "label": l, "default": float(d)} for i, l, d in ins],
            "outputs": [{"label": outs[k][0], "expr": outs[k][1], "fmt": "money"} for k in order] + [{"label": "Leads that book a call (%)", "expr": "calls / leads * 100", "fmt": "percent"}],
            "note": "Worked out from the numbers you type, nothing else. Use the same dates for every number.", "exact": True}

def _calories(text): return bool(re.search(r"calor|macro|tdee|\bbmr\b|kcal", text or "", re.I))

def named_inputs(text):
    """True when the request spells out its own inputs ("with 6 inputs: ...", or three or more funnel metrics by name)."""
    t = text or ""
    if re.search(r"\b(?:\d+\s+)?(?:specific\s+|exact\s+)?(?:inputs?|fields?)\b\s*[:(]", t, re.I): return True
    head = t[:_F_SPLIT.search(t).start()] if _F_SPLIT.search(t) else t
    return sum(1 for _, rx, *_ in _F_INPUTS if re.search(r"\b(?:" + rx + r")", head, re.I)) >= 3

def currency_for(text):
    """The symbol the member typed, else the one their profile or workspace uses, else the dollar sign."""
    t = text or ""
    for s in ("£", "$", "€"):
        if s in t: return s
    try:
        from . import member_context as _mc
        s = _mc.symbol(_mc.workspace_offer_currency())
        if s: return s
    except Exception:
        pass
    return "$"

def title_for(kind, p):
    if kind == "custom" and (p.get("spec") or {}).get("title"): return p["spec"]["title"]
    if kind == "calc" and (p.get("spec") or {}).get("title"): return p["spec"]["title"]
    base = KINDS[kind]
    if not (p.get("for") and len(p["for"]) < 40): return base[:80]
    b = re.sub(r"\b(roi|kpi)\b", lambda m: m.group(1).upper(), base.lower())
    return f"{p['for'][:1].upper()}{p['for'][1:]} {b}"[:80]

def _llm_on():
    from . import llm
    try: return bool(llm.available())
    except Exception: return False

def build(user, text, thread_id=None, kind=None, spec=None, title=None):
    kind = kind or detect(text)
    if kind not in KINDS: raise ValueError("I can build calculators, quizzes, checklists, intake forms and trackers.")
    if kind == "form" and not spec: raise ValueError("A form needs its questions.")
    p = params(kind if kind != "form" else "intake", text) if not (spec and kind in ("custom", "form")) else {"currency": currency_for(text), "for": ""}
    if spec and kind == "custom": p["spec"] = _clean_spec(spec) or default_spec(text)
    if kind == "form": p["form"] = _clean_form(spec)
    if kind == "calc" and not p.get("spec"): raise ValueError("I couldn't design that calculator. Tell me the inputs and what it should work out, e.g. \"a pricing calculator: hours, hourly rate, margin\".")
    title = sites._clean(title or (p["form"]["title"] if kind == "form" else title_for(kind, p)), 80) or KINDS[kind]
    slug = secrets.token_hex(6); d = sites.root() / slug; d.mkdir(parents=True, exist_ok=False)
    from . import member_context
    meta = {"slug": slug, "kind": "tool", "for_client": member_context.FOR_CLIENT.get(), "tool": kind, "params": p, "title": title, "tenant": sites._tid(), "username": user["username"], "thread_id": thread_id,
            "created": time.time(), "pages": ["app", "thanks"], "copy": {"brand": ""}, "ai": False, "brand": "",
            "ai_spec": bool(kind in ("calc", "custom", "track") and p.get("spec") and not (p.get("spec") or {}).get("exact") and _llm_on())}
    (d / "site.json").write_text(json.dumps(meta))
    return {**sites.public(meta), **({"spec": p["spec"]} if kind in ("custom", "calc") and p.get("spec") else {})}

def _clean_form(sp):
    """t215u: a hosted form built to the questions a system needs (onboarding portal, referral page, feedback survey). Fixed field types only."""
    fs, used = [], set()
    for f in (sp or {}).get("fields") or []:
        fid = re.sub(r"[^a-z0-9_]", "", str(f.get("id") or "").lower())[:30]
        if not fid or fid in used or fid.startswith("_") or fid == "website": continue
        t = f.get("type"); t = [sites._clean(str(o), 60) for o in t][:10] if isinstance(t, list) else t if t in ("text", "email", "textarea", "tel", "date", "number") else "text"
        fs.append({"id": fid, "label": sites._clean(str(f.get("label") or fid), 120), "type": t}); used.add(fid)
    return {"title": sites._clean(str(sp.get("title") or "Form"), 80), "sub": sites._clean(str(sp.get("sub") or ""), 160), "fields": fs[:14],
            "cta": sites._clean(str(sp.get("cta") or "Submit"), 40), "leads": bool(sp.get("leads"))}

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

def _render_raw(m, page):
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
    if k == "calories":
        body = ("<div class='card'><div class='grid'><div><label for='sex'>Sex</label><select id='sex'><option value='m'>Male</option><option value='f'>Female</option></select></div>"
                "<div><label for='age'>Age</label><input id='age' type='number' min='14' max='100' value='40'></div>"
                "<div><label for='wt'>Weight (kg)</label><input id='wt' type='number' min='30' max='300' step='0.5' value='90'></div>"
                "<div><label for='ht'>Height (cm)</label><input id='ht' type='number' min='120' max='230' value='178'></div>"
                "<div><label for='act'>Activity</label><select id='act'><option value='1.2'>Desk job, little exercise</option><option value='1.375' selected>Light: 1-3 workouts a week</option>"
                "<option value='1.55'>Moderate: 3-5 workouts a week</option><option value='1.725'>Very active: 6-7 a week</option></select></div>"
                f"<div><label for='goal'>Goal</label><select id='goal'><option value='lose'{' selected' if p.get('goal') != 'gain' else ''}>Lose fat (about 0.5 kg a week)</option><option value='keep'>Maintain</option>"
                f"<option value='gain'{' selected' if p.get('goal') == 'gain' else ''}>Build muscle (slow gain)</option></select></div></div></div>"
                "<div class='card'><div class='tiles'><div class='tile'><p>Daily calories</p><b id='o1'>-</b></div><div class='tile'><p>Protein</p><b id='o2'>-</b></div>"
                "<div class='tile'><p>Fat</p><b id='o3'>-</b></div><div class='tile'><p>Carbs</p><b id='o4'>-</b></div><div class='tile'><p>Maintenance</p><b id='o5'>-</b></div></div>"
                "<p class='muted' style='margin-top:12px'>Mifflin-St Jeor estimate. A starting point, not medical advice: adjust after two weeks based on your scale and energy, and check with your GP if you have a health condition.</p></div>")
        js = ("function v(i){return parseFloat(document.getElementById(i).value)||0}function go(){var b=10*v('wt')+6.25*v('ht')-5*v('age')+(document.getElementById('sex').value==='m'?5:-161),"
              "m=b*v('act'),g=document.getElementById('goal').value,k=Math.max(1200,g==='lose'?m-500:g==='gain'?m+250:m),pr=2*v('wt'),ft=k*0.25/9,cb=Math.max(0,(k-pr*4-ft*9)/4);"
              "document.getElementById('o1').textContent=Math.round(k).toLocaleString()+' kcal';document.getElementById('o2').textContent=Math.round(pr)+' g';"
              "document.getElementById('o3').textContent=Math.round(ft)+' g';document.getElementById('o4').textContent=Math.round(cb)+' g';document.getElementById('o5').textContent=Math.round(m).toLocaleString()+' kcal'}"
              "document.querySelectorAll('input,select').forEach(function(x){x.addEventListener('input',go);x.addEventListener('change',go)});go()")
        return _page(t, "Calculator", "Your daily calories and macros in ten seconds. Change anything and it updates.", body, js)
    if k == "calc" and p.get("spec"):
        sp = p["spec"]
        ins = "".join(f"<div><label for='i_{x['id']}'>{E(x['label'])}</label><input id='i_{x['id']}' data-k='{x['id']}' type='number' step='any' value='{x['default']:g}'></div>" for x in sp["inputs"])
        outs = "".join(f"<div class='tile'><p>{E(o['label'])}</p><b id='o{i}'>-</b></div>" for i, o in enumerate(sp["outputs"]))
        body = (f"<div class='card'><div class='grid'>{ins}</div></div><div class='card'><div class='tiles'>{outs}</div>"
                f"<p class='muted' style='margin-top:12px'>{E(sp.get('note') or 'Uses only the numbers you type.')}</p></div>")
        js = (f"var O={_j(sp['outputs'])},C={_j(cur)};"
              "function P(s,V){var i=0;function sp(){while(s[i]===' ')i++}function num(){sp();var m=/^\\d+(\\.\\d+)?/.exec(s.slice(i));if(m){i+=m[0].length;return parseFloat(m[0])}"
              "var w=/^[a-z_][a-z0-9_]*/i.exec(s.slice(i));if(w){i+=w[0].length;sp();if(s[i]==='('){i++;var a=[ex()];sp();while(s[i]===','){i++;a.push(ex());sp()}i++;"
              "return w[0]==='min'?Math.min.apply(0,a):w[0]==='max'?Math.max.apply(0,a):w[0]==='round'?Math.round(a[0]):w[0]==='pow'?Math.pow(a[0],a[1]):NaN}return V[w[0]]||0}"
              "if(s[i]==='('){i++;var r=ex();sp();i++;return r}if(s[i]==='-'){i++;return -num()}return NaN}"
              "function te(){var r=num();sp();while(s[i]==='*'||s[i]==='/'){var o=s[i++],b=num();r=o==='*'?r*b:r/b;sp()}return r}"
              "function ex(){var r=te();sp();while(s[i]==='+'||s[i]==='-'){var o=s[i++],b=te();r=o==='+'?r+b:r-b;sp()}return r}return ex()}"
              "function F(n,f){if(!isFinite(n))return '-';return f==='money'?C+Math.round(n).toLocaleString():f==='percent'?(Math.round(n*10)/10)+'%':f==='decimal'?(Math.round(n*100)/100).toLocaleString():Math.round(n).toLocaleString()}"
              "function go(){var V={};document.querySelectorAll('[data-k]').forEach(function(x){V[x.dataset.k]=parseFloat(x.value)||0});O.forEach(function(o,i){document.getElementById('o'+i).textContent=F(P(o.expr,V),o.fmt)})}"
              "document.querySelectorAll('input').forEach(function(x){x.addEventListener('input',go)});go()")
        return _page(t, "Calculator", sp.get("sub") or "Change any number and the results update instantly.", body, js)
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
    if k == "custom": return _render_custom(m, t)
    if k == "form":
        fm = (m.get("params") or {}).get("form") or {"fields": [], "cta": "Submit", "sub": ""}
        return _page(t, "Form", fm.get("sub") or "", _form([(f["id"], f["label"], f["type"]) for f in fm["fields"]], fm.get("cta") or "Submit"))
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

TEMPLATE_FOOT = ""   # v5 P2-2: a visitor is never told how the page was put together
def render(m, page):
    """build1: the footer only says 'built with AI' when AI actually designed the tool (an AI calculator/custom/tracker spec); fixed templates
    (ROI, quiz, checklist, intake form) and AI-off / sample builds say they came from a template."""
    h = _render_raw(m, page)
    ai = m.get("ai_spec") if "ai_spec" in m else m.get("tool") in ("calc", "custom")   # tools built before build1: AI-specced kinds keep the old line
    return h if ai else h.replace("nothing is emailed · built with AI", "nothing is emailed" + TEMPLATE_FOOT)

def html_for(m, page): return render(m, page).replace("/s/{slug}/submit", f"/s/{m['slug']}/submit")

# ---------------- fix5: custom trackers (built to the member's own columns, editable by chat) ----------------
TYPES = ("text", "longtext", "number", "date", "select", "check")
TRACK_SYS = ("Design a simple web tracker table for the request. Return JSON {\"title\": str (max 50 chars), \"sub\": str (one line, what it tracks), "
             "\"columns\": [{\"id\": a-z0-9_ identifier, \"label\": str, \"type\": \"text\"|\"longtext\"|\"number\"|\"date\"|\"select\"|\"check\", \"options\": [str] (select only)}], "
             "\"due\": id of the date column that makes a row overdue when it has passed, or \"\", \"done\": id of a select/check column that marks a row finished, or \"\", "
             "\"done_values\": [option values that mean finished]}. 3-10 columns, the first column names what each row is about (e.g. the client). "
             "Use only what a small business owner would type by hand. No health or income promises, no brand names.")
REVISE_SYS = ("You edit a tracker's column design. You get the current design JSON and the owner's instruction. Return the full new design JSON in the same shape "
              "(title, sub, columns, due, done, done_values). Keep every existing column and id unless the instruction removes or renames it. "
              "If the instruction asks to colour or flag overdue/late rows, set \"due\" to the date column that decides it (add a date column such as 'Due date' if none fits). "
              "If it asks to highlight finished rows, set \"done\" and \"done_values\". Max 12 columns.")

def _cid(x, used):
    i = re.sub(r"[^a-z0-9_]", "", re.sub(r"[\s-]+", "_", str(x or "").lower()))[:24].strip("_") or "col"
    if i[0].isdigit(): i = "c_" + i
    if i in ("website", "_page", "_who"): i = "f_" + i
    j, k = i, 2
    while j in used: j = f"{i}_{k}"; k += 1
    used.add(j); return j

def _clean_spec(out, prev=None):
    if not isinstance(out, dict): return None
    used, cols = set(), []
    for c in (out.get("columns") or [])[:12]:
        if not isinstance(c, dict): continue
        lab = sites._clean(str(c.get("label") or c.get("id") or ""), 40)
        if not lab: continue
        t = c.get("type") if c.get("type") in TYPES else "text"
        col = {"id": _cid(c.get("id") or lab, used), "label": lab, "type": t}
        if t == "select":
            ops = [sites._clean(str(o), 40) for o in (c.get("options") or []) if str(o).strip()][:12]
            if len(ops) < 2: col["type"] = "text"
            else: col["options"] = ops
        cols.append(col)
    if len(cols) < 2: return None
    ids = {c["id"] for c in cols}
    due = out.get("due") if out.get("due") in ids and next(c for c in cols if c["id"] == out.get("due"))["type"] == "date" else ""
    done = out.get("done") if out.get("done") in ids else ""
    dv = [sites._clean(str(v), 40) for v in (out.get("done_values") or []) if str(v).strip()][:6] if done else []
    return {"title": sites._clean(str(out.get("title") or (prev or {}).get("title") or ""), 50) or "Tracker", "sub": sites._clean(str(out.get("sub") or (prev or {}).get("sub") or ""), 140),
            "columns": cols, "due": due, "done": done, "done_values": dv}

def default_spec(text=""):
    low = (text or "").lower()
    who = "Client" if re.search(r"client|customer|member|student|patient", low) else "Item"
    return _clean_spec({"title": f"{who} progress tracker", "sub": f"One row per {who.lower()} per week: where they are, what's next and when.",
                        "columns": [{"id": "who", "label": who, "type": "text"}, {"id": "week", "label": "Week", "type": "number"},
                                    {"id": "status", "label": "Status", "type": "select", "options": ["On track", "Behind", "Needs a call", "Done"]},
                                    {"id": "progress", "label": "Progress this week", "type": "longtext"}, {"id": "next_check_in", "label": "Next check-in", "type": "date"}],
                        "due": "next_check_in", "done": "status", "done_values": ["Done"]})

def track_spec(text):
    from . import llm
    try:
        out, _ = llm.chat(TRACK_SYS, (text or "")[:600], json_mode=True, max_tokens=800, temperature=0.1)
        sp = _clean_spec(out)
    except Exception: sp = None
    return sp or default_spec(text)

ADD_COL = re.compile(r"\badd\s+(?:a\s+|an\s+|another\s+)?(?:new\s+)?(?:column|field)\s+(?:for|called|named|titled)?\s*[\"“‘']?([^\"”’'\n,.;]{2,40}?)[\"”’']?(?=\s+(?:to|on|in|and|column)\b|[,.;]|$)", re.I)
OVERDUE = re.compile(r"\b(?:overdue|late|past\s+due|missed)\b", re.I)

def _rules_revise(sp, instr):
    sp = json.loads(json.dumps(sp)); used = {c["id"] for c in sp["columns"]}; did = []
    for m in ADD_COL.finditer(instr or ""):
        lab = sites._clean(m.group(1).strip(), 40)
        if lab and not any(c["label"].lower() == lab.lower() for c in sp["columns"]) and len(sp["columns"]) < 12:
            t = "date" if re.search(r"\bdate|due|deadline|when\b", lab, re.I) else "number" if re.search(r"\b(?:kg|lbs?|score|count|number|weight|£|\$)\b", lab, re.I) else "text"
            sp["columns"].append({"id": _cid(lab, used), "label": lab[:1].upper() + lab[1:], "type": t}); did.append(lab)
    if OVERDUE.search(instr or "") and not sp.get("due"):
        d = next((c for c in sp["columns"] if c["type"] == "date"), None)
        if not d:
            d = {"id": _cid("due_date", used), "label": "Due date", "type": "date"}; sp["columns"].append(d)
        sp["due"] = d["id"]; did.append("overdue")
    return sp if did else None

def kpi_as_spec(p):
    return _clean_spec({"title": "KPI tracker", "sub": "Log each day and watch the ratios.", "columns": [{"id": "date", "label": "Date", "type": "date"}, {"id": "leads", "label": "Leads", "type": "number"},
                        {"id": "calls", "label": "Calls booked", "type": "number"}, {"id": "sales", "label": "Sales", "type": "number"}]})

RENAME_COL = re.compile(r"\brename\s+(?:the\s+)?(?:column\s+)?[\"“‘']?([^\"”’'\n]{2,40}?)[\"”’']?\s+(?:column\s+)?to\s+[\"“‘']?([^\"”’'\n,.;]{2,40}?)[\"”’']?(?=\s+(?:and|column)\b|[,.;]|$)", re.I)
NO_COLOUR = re.compile(r"\b(?:remove|drop|delete|turn off|switch off|stop|get rid of|no more|without)\b[^.\n]{0,30}\b(?:colou?r(?:ing)?|red|highlight\w*|overdue)\b", re.I)

def _enforce(old, new, instr):
    """fix6 t214: the parts of an edit the member spelled out are applied exactly: a rename keeps the column (same id and place, so rows keep their data);
    'remove the colour rule' really switches overdue colouring off."""
    new = json.loads(json.dumps(new or old))
    for m in RENAME_COL.finditer(instr or ""):
        a, b = m.group(1).strip().lower(), sites._clean(m.group(2).strip(), 40)
        oc = next((c for c in old["columns"] if c["label"].lower() == a), None)
        if not oc or not b: continue
        nb = next((c for c in new["columns"] if c["label"].lower() == b.lower()), None)
        cols = [c for c in new["columns"] if c["label"].lower() != a and c is not nb]
        keep = {**oc, "label": b[:1].upper() + b[1:] if b[:1].islower() else b}
        pos = min(next((i for i, c in enumerate(old["columns"]) if c["id"] == oc["id"]), len(cols)), len(cols))
        cols.insert(pos, keep); new["columns"] = cols
        if nb and new.get("due") == nb["id"]: new["due"] = oc["id"]
    if NO_COLOUR.search(instr or "") and not re.search(r"\b(?:colou?r|highlight|flag|shade)\b[^.\n]{0,30}\b(?:overdue|late)\b[^.\n]{0,10}\bred\b", re.sub(NO_COLOUR, "", instr or ""), re.I):
        new["due"] = ""
    return new

def revise(user, slug, instr):
    """Change a built tracker by instruction, in place (same link). Returns (public(meta), changes list). ValueError when it can't be changed that way."""
    m = sites._own(slug, user)
    if m.get("kind") != "tool": raise ValueError("That isn't a tool.")
    if m.get("tool") not in ("custom", "kpi"): raise ValueError("I can rebuild that tool with your change, but columns can only be added to trackers. Ask me to build it again with the change.")
    p = m.get("params") or {}; old = p.get("spec") if m.get("tool") == "custom" else kpi_as_spec(p)
    new = None
    from . import llm
    try:
        if llm.available() or llm._proxied():
            out, _ = llm.chat(REVISE_SYS, f"CURRENT DESIGN: {json.dumps(old)}\n\nINSTRUCTION: {(instr or '')[:600]}", json_mode=True, max_tokens=900, temperature=0.1)
            new = _clean_spec(out, old)
    except Exception: new = None
    if RENAME_COL.search(instr or "") or NO_COLOUR.search(instr or ""): new = _enforce(old, new, instr)
    if new and new == old: new = None
    new = new or _rules_revise(old, instr)
    if not new: raise ValueError("I couldn't tell what to change on the tracker. Say it like \"add a column for next action\" or \"colour overdue rows red\".")
    if OVERDUE.search(instr or "") and not new.get("due") and not NO_COLOUR.search(instr or ""):
        new = _rules_revise(new, "overdue") or new
    byid = {c["id"]: c["label"] for c in old["columns"]}; nid = {c["id"]: c["label"] for c in new["columns"]}
    ren = {i for i in byid if i in nid and byid[i] != nid[i]}
    oc = {byid[i] for i in byid if i not in ren}; nc = {nid[i] for i in nid if i not in ren}
    changes = [f"renamed column “{byid[i]}” to “{nid[i]}” (its entries are kept)" for i in byid if i in ren] + \
              [f"added column “{x}”" for x in [c["label"] for c in new["columns"] if c["id"] not in ren] if x not in oc] + [f"removed column “{x}”" for x in oc - nc]
    if old.get("due") and not new.get("due"): changes.append("overdue rows no longer turn red")
    if new.get("due") and (new["due"] != old.get("due") or (OVERDUE.search(instr or "") and not NO_COLOUR.search(instr or ""))):
        changes.append("rows turn red once “" + next(c["label"] for c in new["columns"] if c["id"] == new["due"]) + "” has passed (unless they're marked done)")
    if new.get("title") != old.get("title"): changes.append(f"renamed to “{new['title']}”")
    if not changes: changes = ["updated the layout"]
    vs = list(m.get("versions") or []); vs.append({"at": time.time(), "instruction": sites._clean(instr or "", 200), "spec": old, "tool": m.get("tool")})
    m.update(tool="custom", params={**p, "spec": new}, title=new["title"] if new.get("title") and new["title"] != "KPI tracker" else m["title"], versions=vs[-10:], last_instruction=sites._clean(instr or "", 200))
    with sites._LOCK: (sites.root() / slug / "site.json").write_text(json.dumps(m))
    return sites.public(m), changes

def _render_custom(m, t):
    sp = (m.get("params") or {}).get("spec") or default_spec()
    cols = sp["columns"]; fields = []
    for c in cols:
        i, lab, ty = E(c["id"]), E(c["label"]), c["type"]
        if ty == "longtext": fields.append(f"<div style='grid-column:1/-1'><label for='f_{i}'>{lab}</label><textarea id='f_{i}' rows='2'></textarea></div>")
        elif ty == "select": fields.append(f"<div><label for='f_{i}'>{lab}</label><select id='f_{i}'>" + "".join(f"<option>{E(o)}</option>" for o in c["options"]) + "</select></div>")
        elif ty == "check": fields.append(f"<div><label for='f_{i}'>{lab}</label><select id='f_{i}'><option>No</option><option>Yes</option></select></div>")
        else: fields.append(f"<div><label for='f_{i}'>{lab}</label><input id='f_{i}' type='{'number' if ty == 'number' else 'date' if ty == 'date' else 'text'}'></div>")
    due_lab = next((c["label"] for c in cols if c["id"] == sp.get("due")), "")
    body = ("<div class='card'><div class='grid'>" + "".join(fields) + "</div><button class='btn' type='button' id='add'>Add row</button> "
            "<button class='btn ghost' type='button' id='cancel' style='display:none'>Cancel edit</button></div>"
            "<div class='card'><div class='tiles'><div class='tile'><p>Rows</p><b id='tn'>0</b></div>" + (f"<div class='tile'><p>{E(cols[0]['label'])}s</p><b id='tw'>0</b></div>") +
            ("<div class='tile'><p>Overdue</p><b id='to'>0</b></div>" if due_lab else "") + "</div>"
            "<label for='q'>Filter</label><input id='q' type='text' placeholder='Type to filter rows'>"
            "<div style='overflow-x:auto'><table><thead><tr>" + "".join(f"<th>{E(c['label'])}</th>" for c in cols) + "<th></th></tr></thead><tbody id='rows'></tbody></table></div>"
            + (f"<p class='muted' style='margin-top:8px'><span style='display:inline-block;width:10px;height:10px;border-radius:3px;background:#7a2323;margin-right:6px'></span>Red rows: “{E(due_lab)}” has passed and the row isn't marked done.</p>" if due_lab else "") +
            "<label for='csv'>Your rows as CSV (copy to keep a copy, or paste a saved CSV and press Load)</label><textarea id='csv' rows='4'></textarea>"
            "<button class='btn ghost' type='button' id='load'>Load CSV</button><p class='muted' style='margin-top:8px' id='keep'>This open page keeps rows while it's open. Copy the CSV to save them, or ask for sign-in on this tool so rows are saved to your account.</p></div>")
    js = (f"var S={_j(sp)};var R=[];var ed=-1;var C=S.columns;"
          "function g(i){return document.getElementById('f_'+i)}"
          "function today(){var d=new Date();return d.getFullYear()+'-'+('0'+(d.getMonth()+1)).slice(-2)+'-'+('0'+d.getDate()).slice(-2)}"
          "function over(r){if(!S.due)return false;var i=C.findIndex(function(c){return c.id==S.due});var v=r[i];if(!v||v>=today())return false;"
          "if(S.done){var j=C.findIndex(function(c){return c.id==S.done});var dv=(S.done_values&&S.done_values.length)?S.done_values:['Done','Yes'];if(dv.indexOf(r[j])>=0)return false}return true}"
          "function q(s){s=String(s==null?'':s);return /[\",\\n]/.test(s)?'\"'+s.replace(/\"/g,'\"\"')+'\"':s}"
          "function draw(){var tb=document.getElementById('rows');tb.innerHTML='';var f=(document.getElementById('q').value||'').toLowerCase();var od=0,who={};"
          "R.forEach(function(r,k){var o=over(r);if(o)od++;who[r[0]]=1;if(f&&r.join(' ').toLowerCase().indexOf(f)<0)return;var tr=document.createElement('tr');if(o){tr.style.background='#7a2323';tr.style.color='#fff'}"
          "r.forEach(function(x){var td=document.createElement('td');td.textContent=x;tr.appendChild(td)});var td=document.createElement('td');td.style.whiteSpace='nowrap';"
          "var e=document.createElement('button');e.className='opt';e.style.cssText='display:inline;width:auto;margin:0 4px 0 0;padding:4px 10px';e.textContent='Edit';e.onclick=function(){ed=k;C.forEach(function(c,j){g(c.id).value=r[j]});document.getElementById('add').textContent='Save changes';document.getElementById('cancel').style.display='inline-block'};"
          "var d=document.createElement('button');d.className='opt';d.style.cssText='display:inline;width:auto;margin:0;padding:4px 10px';d.textContent='Delete';d.onclick=function(){R.splice(k,1);draw()};"
          "td.appendChild(e);td.appendChild(d);tr.appendChild(td);tb.appendChild(tr)});"
          "document.getElementById('tn').textContent=R.length;document.getElementById('tw').textContent=Object.keys(who).filter(function(x){return x}).length;var t=document.getElementById('to');if(t)t.textContent=od;"
          "document.getElementById('csv').value=[C.map(function(c){return q(c.label)}).join(',')].concat(R.map(function(r){return r.map(q).join(',')})).join('\\n')}"
          "function reset(){ed=-1;C.forEach(function(c){var x=g(c.id);if(x.tagName=='SELECT')x.selectedIndex=0;else x.value=''});document.getElementById('add').textContent='Add row';document.getElementById('cancel').style.display='none'}"
          "document.getElementById('add').onclick=function(){var r=C.map(function(c){return (g(c.id).value||'').trim()});if(!r.some(function(x){return x}))return;if(ed>=0)R[ed]=r;else R.push(r);reset();draw()};"
          "document.getElementById('cancel').onclick=function(){reset()};document.getElementById('q').oninput=draw;"
          "function parse(s){var out=[],row=[],f='',i=0,qq=false;for(;i<s.length;i++){var ch=s[i];if(qq){if(ch=='\"'){if(s[i+1]=='\"'){f+='\"';i++}else qq=false}else f+=ch}else if(ch=='\"')qq=true;else if(ch==','){row.push(f);f=''}else if(ch=='\\n'){row.push(f);out.push(row);row=[];f=''}else if(ch!='\\r')f+=ch}row.push(f);out.push(row);return out}"
          "document.getElementById('load').onclick=function(){var x=parse(document.getElementById('csv').value||'');if(x.length&&x[0].join(',')==C.map(function(c){return c.label}).join(','))x.shift();"
          "R=x.filter(function(r){return r.some(function(v){return v.trim()})}).map(function(r){return C.map(function(c,j){return (r[j]||'').trim()})});draw()};draw()")
    return _page(t, "Tracker", sp.get("sub") or "Add a row each week and keep everyone moving.", body, js)
