"""Swipe & adapt generation (Appendix F5.7). Renders a blueprint into the member's pages:
  * copy per section from the section's *framework* + the member's facts (one JSON LLM call per page, one retry for failing
    sections, deterministic fallback copy when the LLM is off), never the reference's sentences;
  * proof only from verified vault items (else the section is omitted and a to-do is added);
  * every figure on the page comes from the event, the vault or the member's profile (numbers() is the provenance map);
  * the countdown targets the member's real event start; replay text matches their setting;
  * thank-you page: progress framing, countdown, calendar steps (Google, Apple/ICS, Outlook), optional video, survey;
  * Lead/CompleteRegistration fire only after the server accepts the registration, never on visiting the thank-you page."""
import json, re
from functools import partial
from inspect import signature
from datetime import datetime, timedelta, timezone
from urllib.parse import quote
from . import sections as S
from .. import profile_funnel as PF
from ..funnel_qa import GUARANTEE_WORD

try:
    from zoneinfo import ZoneInfo
except Exception:  # pragma: no cover
    ZoneInfo = None

NUM = re.compile(r"\d[\d,]*(?:\.\d+)?")
SCARCITY = re.compile(r"\b(?:only\s+\w+\s+(?:spots?|seats?|places?)\s+left|(?:spots?|seats?|places?)\s+(?:left|remaining)|almost\s+full|closing\s+(?:soon|tonight)|last\s+chance|selling\s+out|limited\s+time)\b", re.I)
GUARANTEE = re.compile(GUARANTEE_WORD + r"|\bmoney[- ]back\b|\brisk[- ]free\b", re.I)
SENT = re.compile(r"(?<=[.!?])\s+")
FIELDS = {"hero": ("eyebrow", "h1_pre", "h1_em", "h1_post", "sub", "cta", "micro"), "learn": ("label", "h2", "bullets", "cta", "micro"),
          "host": ("label", "h2", "bio"), "proof_dashboard": ("label", "h2"), "proof_wall": ("h2",), "testimonial": ("h2",),
          "challenge_close": ("h2", "body", "cta", "micro"), "final_cta": ("label", "h2", "cta", "micro"), "faq": ("h2", "items"),
          "who_for": ("h2", "for", "not_for"), "mechanism": ("h2", "steps"), "content": ("h2", "body"), "progress": ("h1_pre", "h1_em", "sub"),
          "steps": ("h2", "items"), "survey": ("h2", "questions"), "countdown": ("label", "when"), "video": ("h2",), "offer": ("h2", "cta"), "guarantee": ("h2",)}
LOCKED = {"eyebrow", "micro", "when"}     # facts-derived fields the LLM may not rewrite (event line, replay policy)


def _env(n):
    from .. import oauth_connect
    return oauth_connect.env(n)


# ---------------------------------------------------------------- event, calendar, replay
def _tz(name):
    try: return ZoneInfo(name) if (ZoneInfo and name) else timezone.utc
    except Exception: return timezone.utc


def event_info(intake):
    ev = intake.get("event") or {}
    if not ev.get("start"): return None
    tz1 = _tz(ev.get("tz") or "Europe/London")
    st = datetime.fromisoformat(str(ev["start"]).replace("Z", "+00:00"))
    st = st.astimezone(tz1) if st.tzinfo else st.replace(tzinfo=tz1)
    mins = int(ev.get("minutes") or 60)
    def t(d): return d.strftime("%I:%M%p").lstrip("0").lower().replace(":00", ":00")
    parts = [f"{t(st)} {st.tzname()}"]
    if ev.get("tz2"):
        s2 = st.astimezone(_tz(ev["tz2"])); parts.append(f"{t(s2)} {s2.tzname()}")
    day = f"{st.strftime('%A')} {st.day} {st.strftime('%B')}"
    utc = st.astimezone(timezone.utc)
    return {"start": st, "utc": utc, "end_utc": utc + timedelta(minutes=mins), "minutes": mins, "line": f"{day} · {' / '.join(parts)}",
            "iso": utc.strftime("%Y-%m-%dT%H:%M:%SZ"), "replay": (ev.get("replay") or "none").lower(), "title": ev.get("title") or intake.get("event_title") or "Live training"}


def replay_text(ev):
    if not ev: return ""
    return {"none": "Live only. There is no replay.", "24h": "A replay is available for 24 hours afterwards.",
            "available": "A replay is sent to everyone who registers."}.get(ev["replay"], "Live only. There is no replay.")


def ics(ev, url="", org="MBang AI"):
    f = lambda d: d.strftime("%Y%m%dT%H%M%SZ")
    uid = f"{f(ev['utc'])}-{abs(hash(ev['title'])) % 10**8}@mbangai"
    return "\r\n".join(["BEGIN:VCALENDAR", "VERSION:2.0", f"PRODID:-//{org}//Funnel//EN", "BEGIN:VEVENT", f"UID:{uid}", f"DTSTAMP:{f(ev['utc'])}",
                        f"DTSTART:{f(ev['utc'])}", f"DTEND:{f(ev['end_utc'])}", f"SUMMARY:{ev['title']}", f"URL:{url}", "END:VEVENT", "END:VCALENDAR", ""])


def calendar_links(ev, url=""):
    f = lambda d: d.strftime("%Y%m%dT%H%M%SZ")
    g = (f"https://calendar.google.com/calendar/render?action=TEMPLATE&text={quote(ev['title'])}&dates={f(ev['utc'])}/{f(ev['end_utc'])}"
         f"&details={quote(url)}")
    o = (f"https://outlook.live.com/calendar/0/deeplink/compose?path=/calendar/action/compose&rru=addevent&subject={quote(ev['title'])}"
         f"&startdt={ev['utc'].strftime('%Y-%m-%dT%H:%M:%SZ')}&enddt={ev['end_utc'].strftime('%Y-%m-%dT%H:%M:%SZ')}&body={quote(url)}")
    return {"google": g, "outlook": o, "ics": "data:text/calendar;charset=utf-8," + quote(ics(ev, url))}


# ---------------------------------------------------------------- truth: number provenance
def _norm_num(n): return n.replace(",", "").rstrip(".")


def numbers(intake, member, ev, structural=()):
    """Every figure allowed on the page -> its source."""
    out = {}
    def add(text, src):
        for n in NUM.findall(str(text or "")): out.setdefault(_norm_num(n), src)
    if ev:
        add(ev["line"], "event"); add(ev["minutes"], "event")
    for k, v in PF.vault_numbers(member).items(): out.setdefault(k, f"vault:{v}")
    for k in ("timeframe", "price"):
        if intake.get(k): add(intake[k], f"profile:{k}")
    for n, src in (intake.get("result_numbers") or {}).items():
        if src: add(n, f"profile:{src}")
    for s in structural: add(s, "structure")
    return out


def page_numbers(html):
    """Visible figures on a rendered page (scripts, styles and attributes excluded)."""
    from . import htmltree
    root = htmltree.parse(html)
    body = next((n for n in root.iter() if n.tag == "body"), root)
    return [_norm_num(n) for n in NUM.findall(body.get_text())]


# ---------------------------------------------------------------- copy
def _facts(intake, ev):
    host = intake.get("host_name") or "your host"
    return {"brand": intake.get("brand") or "", "host": host, "audience": intake.get("audience") or intake.get("niche") or "business owners",
            "outcome": intake.get("outcome") or f"grow {intake.get('niche') or 'your business'} with a clear plan",
            "mechanism": intake.get("mechanism") or "", "offer": intake.get("offer") or "", "timeframe": intake.get("timeframe") or "",
            "event_line": ev["line"] if ev else "", "minutes": ev["minutes"] if ev else None, "replay": replay_text(ev),
            "learn_points": list(intake.get("learn_points") or [])[:6], "bio": intake.get("bio") or "", "niche": intake.get("niche") or ""}


def fallback(sec, f, bp):
    from ..sentence_copy import phrase, goal
    f = {**f,"audience":phrase(f.get("audience")), "outcome":goal(f.get("outcome"))}
    t = sec["type"]; mech = f["mechanism"]; chap = "chapter_label" in (sec.get("elements") or [])
    roman = {"learn": "I. ", "host": "II. ", "proof_dashboard": "III. "}.get(t, "") if chap else ""
    from ..teaching_example import lesson
    demo = lesson(f["offer"], mech, f["audience"], f["outcome"])
    if demo:
        host = f["host"] if f["host"] != "your host" else f["brand"]
        if t == "hero":
            meta = ["Free session", f"{f['minutes']} minutes" if f["minutes"] else "", f["replay"]]
            return {"eyebrow": f["event_line"] or demo.title, "h1_pre": "Your goal —", "h1_em": f["outcome"],
                    "h1_post": f"in {f['timeframe']}" if f["timeframe"] else "",
                    "sub": f"{demo.opening} A workshop for {f['audience']} using {mech}.",
                    "cta": "Save my seat", "micro": " · ".join(filter(None, meta)) + "."}
        if t == "learn":
            return {"label": roman + "What you'll learn", "h2": demo.question,
                    "bullets": f["learn_points"] or [line.split(". ")[0].rstrip(".") for _, _, line in demo.beats] + [demo.takeaway],
                    "cta": "Save my seat", "micro": demo.bring}
        if t == "host":
            return {"label": roman + "Session host", "h2": host or demo.title, "bio": [f["bio"] or f"A session on {mech} for {f['audience']}."]}
        if t == "mechanism":
            return {"h2": f"The method · {mech}", "steps": [(title, line.partition(". ")[2] or line) for title, _, line in demo.beats]}
        if t == "who_for":
            return {"h2": "Who this is for", "for": [f["audience"], demo.takeaway], "not_for": [demo.boundary]}
        if t == "faq":
            items = [("What should I bring?", demo.bring), ("What will we cover?", demo.takeaway)]
            if f["replay"]: items.append(("Will there be a replay?", f["replay"]))
            return {"h2": "Questions before the session", "items": items}
        if t == "challenge_close":
            return {"h2": f"Ready to try {mech}?", "body": [demo.bring], "cta": "Save my seat", "micro": f["replay"]}
        if t == "final_cta":
            return {"h2": demo.title, "label": f["event_line"] or "Free session",
                    "cta": "Save my seat", "micro": f["replay"] or demo.takeaway + "."}
    if t == "hero":
        return {"eyebrow": f["event_line"] or "Free training", "h1_pre": f"How {f['audience']} can", "h1_em": f["outcome"],
                "h1_post": (f"in {f['timeframe']}" if f["timeframe"] else "") + (f" with {mech}" if mech else ""),
                "sub": f"A free live training hosted by {f['host']}. Bring your questions; you'll leave with a plan you can use the same week.",
                "cta": "Save my seat", "micro": "No cost" + (f" · a {f['minutes']}-minute session" if f["minutes"] else "") + (f" · {f['replay']}" if f["replay"] else "")}
    if t == "learn":
        pts = f["learn_points"] or [x for x in [f"Where most {f['audience']} lose time, and the simple fix", f"The plan behind {mech}, step by step" if mech else "",
                                                 f"What to do first if you want to {f['outcome']}", f"How {f['audience']} can tell within a week whether it's working",
                                                 f"What {f['offer']} covers, and who it is not for" if f["offer"] else ""] if x][:4]
        return {"label": roman + "What you leave with", "h2": "Inside the training", "bullets": pts, "cta": "Save my seat", "micro": "Free. Live."}
    if t == "host":
        return {"label": roman + "Your host", "h2": f"Meet {f['host']}", "bio": [f["bio"] or f"{f['host']} runs {f['brand'] or 'the business'} and teaches what they use every week."]}
    if t == "proof_dashboard": return {"label": roman + "The proof", "h2": "Real results, unedited"}
    if t in ("proof_wall", "testimonial"): return {"h2": "What members have shared"}
    if t == "challenge_close":
        return {"h2": "Still working it out on your own?", "body": [f"You can keep guessing, or spend one hour on how {f['audience']} can {f['outcome']}" + (f" with {mech}" if mech else "") + "."],
                "cta": "Save my seat", "micro": "Free. No card needed."}
    if t == "final_cta": return {"label": "Live", "h2": f["event_line"] or "Join the free training", "cta": "Save my seat", "micro": f["replay"]}
    if t == "faq": return {"h2": "Questions", "items": [("Is it really free?", "Yes. No card needed."), ("Will there be a replay?", f["replay"] or "Check your email after you register.")]}
    if t == "who_for": return {"h2": "Who this is for", "for": [f"For {f['audience']} ready to act"], "not_for": ["You want a shortcut with no work"]}
    if t == "mechanism": return {"h2": f"How {mech or 'it'} works", "steps": [("Where you are", f"Why {f['audience']} get stuck before they {f['outcome']}."), ("What changes", f"How {mech} works, in order." if mech else "The steps, in order."),
                                                                     ("Your first week", f"The first step towards {f['outcome']}.")]}
    if t == "progress": return {"h1_pre": "You're registered.", "h1_em": "One more step", "sub": "Finish these quick steps so you don't miss it."}
    if t == "steps":
        return {"h2": "Finish these steps", "items": [{"h": "Add it to your calendar", "p": f["event_line"]},
                                                       {"h": "Check your inbox", "p": "Move our email to your main inbox so the link reaches you."},
                                                       {"h": "Join the community", "p": "Say hello and get the pre-work."}]}
    if t == "survey": return {"h2": "Two quick questions", "questions": ["What's the one thing you want from the session?", "What have you already tried?"]}
    if t == "countdown": return {"label": "Starts in", "when": f["event_line"]}
    if t == "video": return {"h2": "A quick message before the session"}
    return {"h2": f["outcome"].capitalize(), "body": []}


def _strings(v):
    if isinstance(v, str): return [v]
    if isinstance(v, (list, tuple)): return [s for x in v for s in _strings(x)]
    if isinstance(v, dict): return [s for x in v.values() for s in _strings(x)]
    return []


def _ai_words():
    try:
        from ..rubrics import AI_WORDS
        return re.compile(r"\b(?:" + "|".join(re.escape(w) for w in AI_WORDS) + r")\b", re.I)
    except Exception:
        return None


def scrub(text, allowed, member, guarantee_ok=False, aiw=None):
    """Drop any sentence with an unlicensed figure, an unlicensed authority/results claim, fake scarcity, an unconfigured guarantee
    or AI-sounding filler. Returns the cleaned text ('' when nothing survives)."""
    keep = []
    for s in SENT.split(str(text or "").strip()):
        if not s: continue
        if any(_norm_num(n) not in allowed for n in NUM.findall(s)): continue
        if SCARCITY.search(s): continue
        if GUARANTEE.search(s) and not guarantee_ok: continue
        if not PF.authority_check(member, s)["ok"]: continue
        if aiw is not None and aiw.search(s): continue
        keep.append(s)
    return " ".join(keep).strip()


def _clean(copy, fb, allowed, member, guarantee_ok, aiw):
    out = {}
    for k, v in copy.items():
        if k in LOCKED: out[k] = fb.get(k, ""); continue
        if isinstance(v, str):
            c = scrub(v, allowed, member, guarantee_ok, aiw)
            out[k] = c or fb.get(k, "")
        elif isinstance(v, list):
            items = []
            for x in v:
                if isinstance(x, str):
                    c = scrub(x, allowed, member, guarantee_ok, aiw)
                    if c: items.append(c)
                elif isinstance(x, (list, tuple)) and all(isinstance(y, str) for y in x):
                    cs = [scrub(y, allowed, member, guarantee_ok, aiw) for y in x]
                    if all(cs): items.append(tuple(cs))
                elif isinstance(x, dict):
                    cs = {kk: scrub(vv, allowed, member, guarantee_ok, aiw) for kk, vv in x.items() if isinstance(vv, str)}
                    if all(cs.values()): items.append(cs)
            out[k] = items or fb.get(k, [])
        else:
            out[k] = fb.get(k)
    for k, v in fb.items(): out.setdefault(k, v)
    return out


def _llm_page(role, secs, f, bp, voice="", *, evidence=None):
    """One structured JSON call for the page. Returns {index: fields} or {} (LLM off, error or bad JSON)."""
    try:
        from .. import llm
        if not llm.available(): return {}
        spec = [{"i": i, "type": s["type"], "framework": s.get("framework"), "fields": list(FIELDS.get(s["type"], ("h2", "body"))),
                 "words": [int(s.get("word_target", 0) * 0.75), int(s.get("word_target", 0) * 1.25)] if s.get("word_target") else None} for i, s in enumerate(secs)]
        system = ("You write direct-response funnel copy for one member. Follow each section's framework and word range. Use ONLY the facts given: "
                  "no invented numbers, results, testimonials, guarantees, scarcity or names. British English. Return JSON {\"sections\":[{\"i\":0,\"fields\":{...}}]}.")
        user = json.dumps({"page": role, "facts": f, "voice_samples": voice[:1200], "sections": spec, "headline_formulas": bp.get("headline_formulas"),
                           "microcopy_style": bp.get("microcopy_style")})
        from .. import claim_check
        result = llm.chat(system, user, json_mode=True, temperature=0.5, max_tokens=2400)
        out = result[0] if isinstance(result, tuple) else result
        j = out if isinstance(out, dict) else json.loads(out)
        return {int(x["i"]): claim_check.generated(x["fields"], evidence or f, f)
                for x in j.get("sections") or [] if isinstance(x, dict) and "i" in x and isinstance(x.get("fields"), dict)}
    except Exception as exc:
        from .. import swallowed
        swallowed.note("funnel_engine.llm_page", exc)
        return {}


# ---------------------------------------------------------------- page assembly
_JS = """<script>
(function(){var d=document;
function tick(){d.querySelectorAll('[data-countdown]').forEach(function(el){var t=Date.parse(el.getAttribute('data-deadline'))-Date.now();if(t<0)t=0;
var v={days:Math.floor(t/864e5),hrs:Math.floor(t/36e5)%24,min:Math.floor(t/6e4)%60,sec:Math.floor(t/1e3)%60};
el.querySelectorAll('[data-u]').forEach(function(b){var n=v[b.getAttribute('data-u')];b.textContent=(n<10?'0':'')+n;});});}
tick();setInterval(tick,1000);
if('IntersectionObserver' in window){var io=new IntersectionObserver(function(es){es.forEach(function(e){if(e.isIntersecting){e.target.classList.add('in');io.unobserve(e.target);}});},{rootMargin:'0px 0px -8% 0px'});
d.querySelectorAll('.rv').forEach(function(x){io.observe(x);});}else{d.querySelectorAll('.rv').forEach(function(x){x.classList.add('in');});}
var dlg=d.getElementById('register');d.querySelectorAll('[data-open=register]').forEach(function(a){a.addEventListener('click',function(e){if(dlg&&dlg.showModal){e.preventDefault();dlg.showModal();}});});
var dismiss=dlg&&dlg.querySelector('[data-dismiss]');
if(dismiss){dismiss.addEventListener('click',function(){dlg.close();});}
var f=d.querySelector('form[data-register]');if(f){f.addEventListener('submit',function(e){e.preventDefault();
var submit=f.querySelector('button[type=submit]');if(submit.disabled)return;submit.disabled=true;f.setAttribute('aria-busy','true');
var er=f.querySelector('.err');er.textContent='';
fetch(f.getAttribute('action'),{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(Object.fromEntries(new FormData(f)))}).then(function(r){return r.json().then(function(j){return {r:r,j:j};});})
.then(function(x){if(x.r.ok&&x.j&&x.j.ok){/*CONVERSION*/location.href=x.j.next||f.getAttribute('data-next');}else{er.textContent=(x.j&&x.j.error)||'Please check your details and try again.';}})
.catch(function(){er.textContent='Something went wrong. Please try again.';})
.finally(function(){if(er.textContent){submit.disabled=false;f.removeAttribute('aria-busy');}});});}
})();</script>"""
CONVERSION = "if(window.fbq){fbq('track','Lead');fbq('track','CompleteRegistration');}if(window.dataLayer){dataLayer.push({event:'webinar_registration'});}"


def _pixel(px):
    if not px or not re.fullmatch(r"\d{6,20}", str(px)): return ""
    return ("<script>!function(f,b,e,v,n,t,s){if(f.fbq)return;n=f.fbq=function(){n.callMethod?n.callMethod.apply(n,arguments):n.queue.push(arguments)};"
            "if(!f._fbq)f._fbq=n;n.push=n;n.loaded=!0;n.version='2.0';n.queue=[];t=b.createElement(e);t.async=!0;t.src=v;s=b.getElementsByTagName(e)[0];"
            f"s.parentNode.insertBefore(t,s)}}(window,document,'script','https://connect.facebook.net/en_US/fbevents.js');fbq('init','{px}');fbq('track','PageView');</script>")


def _gtm(g):
    if not g or not re.fullmatch(r"GTM-[A-Z0-9]{4,10}", str(g)): return ""
    return (f"<script>(function(w,d,s,l,i){{w[l]=w[l]||[];w[l].push({{'gtm.start':new Date().getTime(),event:'gtm.js'}});var f=d.getElementsByTagName(s)[0],"
            f"j=d.createElement(s);j.async=true;j.src='https://www.googletagmanager.com/gtm.js?id='+i;f.parentNode.insertBefore(j,f);}})(window,document,'script','dataLayer','{g}');</script>")


_BTN = "flex:1 1 120px;min-height:44px;padding:8px 14px;border:1px solid currentColor;border-radius:10px;background:transparent;color:inherit;font:inherit;font-weight:600;cursor:pointer"


def _consented(tags):
    """Launch C1.5: ad tags (Meta pixel, GTM) never load until the visitor chooses Allow; No thanks is just as easy, and the choice
    (localStorage mbai_trk) can be changed from the footer. No tags -> no banner. The loaders are the inner JS of _pixel/_gtm."""
    if not tags: return ""
    js = "".join(t[len("<script>"):-len("</script>")] for t in tags if t.startswith("<script>") and t.endswith("</script>"))
    return ('<div id="mbai-consent" role="region" aria-label="Ad measurement choice" hidden style="position:fixed;left:0;right:0;bottom:0;z-index:50;'
            'background:#fff;color:#111;border-top:1px solid #ccc;padding:10px 16px"><div style="display:flex;flex-wrap:wrap;gap:8px;align-items:center;max-width:720px;margin:0 auto;font-size:14px">'
            '<span style="flex:1 1 100%">This page would like to use ad measurement (Meta pixel / Google Tag Manager). It stays off unless you allow it. '
            '<a href="/cookies">Cookie policy</a></span>'
            f'<button type="button" data-trk="1" style="{_BTN}">Allow</button><button type="button" data-trk="0" style="{_BTN}">No thanks</button></div></div>'
            '<script>(function(){var K="mbai_trk",b=document.getElementById("mbai-consent");function load(){' + js + '}'
            'function get(){try{return localStorage.getItem(K)}catch(e){return null}}function set(v){try{localStorage.setItem(K,v)}catch(e){}}'
            'var v=get();if(v==="1"){load()}else if(v!=="0"){b.hidden=false}'
            'b.addEventListener("click",function(e){var t=e.target.closest("[data-trk]");if(!t)return;set(t.getAttribute("data-trk"));b.hidden=true;if(t.getAttribute("data-trk")==="1")load();});'
            'document.addEventListener("click",function(e){if(e.target.closest("[data-trk-change]")){e.preventDefault();b.hidden=false;}});})();</script>')


def _form(bp, ctx):
    labels = {"first": ("first_name", "First name", "text", "given-name"), "last": ("last_name", "Last name", "text", "family-name"),
              "email": ("email", "Email", "email", "email"), "phone_cc": ("phone", "Phone (with country code)", "tel", "tel")}
    fields = [f for f in (bp["pages"][0].get("form") or {}).get("fields") or ["first", "email"] if f in labels] or ["first", "email"]
    if "email" not in fields: fields.append("email")
    ins = "".join(f'<input name="{labels[f][0]}" type="{labels[f][2]}" autocomplete="{labels[f][3]}" placeholder="{labels[f][1]}" aria-label="{labels[f][1]}" required>' for f in fields)
    consent = '<label class="ck"><input type="checkbox" name="consent" value="1" required><span>Email me the link and reminders. Unsubscribe any time.</span></label>'
    return (f'<dialog id="register" aria-label="Register"><form class="fm" method="post" action="{S.E(ctx.get("register_action") or "register")}" data-register '
            f'data-next="{S.E(ctx.get("confirm_url") or "confirm")}"><div class="form-head"><h3>Free registration · {S.E(ctx.get("brand") or "Training")}</h3><button type="button" class="dismiss" aria-label="Close registration" data-dismiss>×</button></div>{ins}{consent}<p class="err" role="alert"></p>'
            f'<button class="btn" type="submit">Reserve my seat</button></form></dialog>')


def _doc(title, body, bp, ctx, role):
    demo = '<div class="demo">DEMO · sample content · cannot be published</div>' if ctx.get("demo") else ""
    from .. import sites as _sites
    ai = '<p class="muted" style="font-size:12px">Page drafted with AI.</p>' if _sites.ai_footer_on() else ""
    js = _JS.replace("/*CONVERSION*/", CONVERSION) if role == "register" else _JS.replace("/*CONVERSION*/", "")
    if role == "register": body += _form(bp, ctx)
    tags = [t for t in (_pixel(ctx.get("meta_pixel_id")), _gtm(ctx.get("gtm_id"))) if t]
    if tags: ai += '<p class="muted" style="font-size:12px"><button type="button" data-trk-change>Ad measurement choice</button></p>'
    body = body.replace("</footer>", ai + "</footer>", 1) if ai else body
    return (f'<!doctype html><html lang="en-GB"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">'
            f'<title>{S.E(title)}</title><meta name="generator" content="MBang AI (AI-assisted)"><style>{S.css(bp)}</style>'
            f'</head><body data-role="{role}">{demo}{body}{js}{_consented(tags)}</body></html>')


def _ctx(intake, member, bp, ev):
    proof = []
    for p in PF.vault_verified(member, ("screenshot", "metric", "quote", "testimonial_video")):
        if p.get("file") or p.get("url"): proof.append(p)
    press = next(iter(PF.vault_verified(member, ("press",))), None)
    auth = {"src": press.get("file") or press.get("url"), "caption": press.get("caption"), "alt": press.get("caption")} if press else None
    url = intake.get("public_url") or ""
    return {"countdown_target": ev["iso"] if ev else (intake.get("deadline") or None), "proof_items": proof, "authority": auth,
            "photos": list(intake.get("photos") or []), "host_name": intake.get("host_name"), "brand": intake.get("brand"),
            "calendar": calendar_links(ev, url) if ev else {}, "community_url": intake.get("community_url"), "video_url": intake.get("confirmation_video"),
            "legal_links": [("Privacy", intake.get("privacy_url") or "/privacy"), ("Terms", intake.get("terms_url") or "/terms")],
            "guarantee": intake.get("guarantee"), "offer_items": intake.get("offer_items"), "demo": bool(intake.get("demo")),
            "meta_pixel_id": intake.get("meta_pixel_id"), "gtm_id": intake.get("gtm_id"), "register_action": intake.get("register_action"),
            "confirm_url": intake.get("confirm_url"), "survey_action": intake.get("survey_action")}


def disclaimer_lines(intake):
    lines = ["Independent of Meta and Google. Neither company endorses this site.", "Results vary. Examples are not typical. Outcomes depend on your effort and circumstances."]
    if re.search(r"trad|forex|crypto|invest|stock|financ|property", f"{intake.get('niche')} {intake.get('offer')}", re.I):
        lines.append("Nothing here is financial advice. Capital is at risk.")
    if intake.get("legal_name"): lines.append(f"© {intake['legal_name']}")
    return lines


def build(bp, intake, member=None, use_llm=True):
    member = member or {"proof": intake.get("proof") or []}
    ev = event_info(intake)
    f = _facts(intake, ev)
    ctx = _ctx(intake, member, bp, ev)
    if not ctx["photos"] and not ctx["authority"]:
        from ..teaching_example import lesson
        plan = lesson(f["offer"], f["mechanism"], f["audience"], f["outcome"])
        if plan:
            ctx["agenda"] = [heading for heading, _, _ in plan.beats]
    allowed = numbers(intake, member, ev, structural=("3",))
    evidence = (intake, member, ctx.get("proof_items"), allowed)
    # Bind once for the first pass and retries. Older page writers accept only
    # the five page arguments. Never retry a model call to diagnose its signature.
    write_page = _llm_page
    if use_llm:
        try:
            signature(write_page).bind_partial(evidence=evidence)
        except TypeError:
            pass
        else:
            write_page = partial(write_page, evidence=evidence)
    aiw = _ai_words()
    pages, copies, todos = {}, {}, list(bp.get("todos") or [])
    for pg in bp["pages"]:
        role = pg["role"]
        secs = [s for s in pg["sections"] if not s.get("omitted")]
        llm_copy = write_page(role, secs, f, bp, intake.get("voice_samples") or "") if use_llm else {}
        bad = [i for i, s in enumerate(secs) if i in llm_copy and not _valid(s, llm_copy[i])]
        if bad and use_llm:
            retry = write_page(role, [secs[i] for i in bad], f, bp, intake.get("voice_samples") or "")
            for j, i in enumerate(bad): llm_copy[i] = retry.get(j) or {}
        html, cp = [], []
        for i, s in enumerate(secs):
            fb = fallback(s, f, bp)
            if s["type"] == "disclaimer": fb = {"lines": disclaimer_lines(intake)}
            gok = bool(intake.get("guarantee"))
            fb = _clean(fb, {k: v for k, v in fb.items() if k in LOCKED}, allowed, member, gok, aiw)   # member-typed facts are scrubbed too
            c = _clean(llm_copy[i], fb, allowed, member, gok, aiw) if llm_copy.get(i) else fb
            part = S.render(s, c, ctx)
            if part: html.append(part); cp.append({"type": s["type"], "variant": s.get("variant"), "copy": c})
        title = (f["outcome"] if role == "register" else "You're registered")[:70]
        pages[role] = _doc(title, "".join(html), bp, ctx, role)
        copies[role] = cp
    if not ctx["proof_items"] and "Add 3 real results to unlock the proof wall." not in todos: todos.append("Add 3 real results to unlock the proof wall.")
    return {"pages": pages, "copy": copies, "numbers": allowed, "todos": todos, "ics": ics(ev, intake.get("public_url") or "") if ev else "",
            "event": {"iso": ev["iso"], "line": ev["line"], "replay": ev["replay"]} if ev else None, "demo": bool(intake.get("demo"))}


def _valid(sec, fields):
    need = FIELDS.get(sec["type"], ())
    return isinstance(fields, dict) and all(k in fields for k in need if k not in LOCKED and k not in ("label", "micro", "cta"))
