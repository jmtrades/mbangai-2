"""Publish a built funnel (sites.py) to the owner's own Netlify account, and point a custom domain at it.
publish = create the Netlify site once (POST /api/v1/sites), then a zip deploy (POST /sites/{id}/deploys, application/zip): gated "post".
domain  = PATCH /sites/{id} {custom_domain}: gated "post", returns the exact DNS records to add (we never touch the registrar).
Published forms keep their workspace capture endpoint. The 'drafted with AI' note stays."""
from .. import swallowed as _sw   # audit 596beae5 item 31: swallowed exceptions on outbound paths are logged
import io, json, re, time, zipfile
from .. import connections, settings, exec_hub as hub

F = connections.F
API = "https://api.netlify.com/api/v1"
LB_IP = "75.2.60.5"   # Netlify's documented apex load balancer
DOMAIN = re.compile(r"^(?=.{4,253}$)(?:[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?\.)+[a-z]{2,24}$")

def _t(c):
    j = hub.Http("publish_site", "live").req("GET", f"{API}/user", headers={"Authorization": f"Bearer {c['token']}"})
    if not isinstance(j, dict) or not j.get("id"): return False, "Netlify did not confirm the signed-in user."
    return True, "Netlify account readable"

connections.CONN.setdefault("netlify", dict(
    label="Netlify (publish funnels + custom domain)", rows=[], login="Your Netlify account",
    how="Netlify → User settings → Applications → Personal access tokens → New token. Paste it here. Custom domains: you add the DNS records we show you at your registrar.",
    fields=[F("token", "Personal access token")], test=_t))

def _H(c, ctx, extra=None): return {**({"Authorization": f"Bearer {c.get('token')}"} if ctx["mode"] == "live" else {}), **(extra or {})}
def _key(ctx, slug): return f"ex_netlify_site_{ctx['mode']}_{slug}"

def _site(slug):
    from .. import sites
    try: m = sites._meta(slug)
    except Exception: m = None
    if not m or m.get("tenant") != sites._tid(): raise hub.ExError("I can't find that funnel in this workspace.", "Build it first ('build my webinar funnel'), then publish.", "not_found")
    return m

def bundle(m, *, offline_forms=False):
    """Keep the complete site and form destination. Only standalone drafts without a live backend need host-side form handling."""
    from .. import sites
    src = zipfile.ZipFile(io.BytesIO(sites.zip_bytes(m))); out = io.BytesIO()
    with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as z:
        for n in src.namelist():
            if n.lower()=="readme.txt" or n.startswith(("/","\\")) or ".." in n.replace("\\","/").split("/"): continue
            if not n.lower().endswith(".html"):
                z.writestr(n,src.read(n))
                continue
            h = src.read(n).decode()
            page = n[:-5] if n != "index.html" else m["pages"][0]
            # perf1216 s5: the form tag may carry an id (the phone jump button points at it); keep whatever sits before method=
            if offline_forms: h = re.sub(r'<form class="card"((?: [a-z-]+="[^"]*")*?) method="(?:get|post)" action="([^"]*)">',
                       lambda mm, page=page: f'<form class="card"{mm.group(1)} method="post" action="{mm.group(2)}" name="{page}" data-netlify="true" netlify-honeypot="website"><input type="hidden" name="form-name" value="{page}">', h)
            from .. import sites as _sites; h = _sites.unpreview(h)
            z.writestr(n, h)
    return out.getvalue()

def _deploy(h, ctx, key, content, name=None):
    """Recover a stale binding once. Never create a second site after an ambiguous POST."""
    c = ctx["conn"]
    sid = settings.get(key,None)
    for attempt in range(2):
        existing = bool(sid)
        if not sid:
            j = h.req("POST", f"{API}/sites", headers=_H(c, ctx), json_body={"name": name} if name else {})
            sid = j.get("id")
            if not sid: raise hub.ExError("Site creation was not confirmed. Check the connection.")
            settings.put(key, sid, "agent")
        try:
            d = h.req("POST", f"{API}/sites/{sid}/deploys", headers=_H(c, ctx, {"Content-Type": "application/zip"}), data=content)
            return sid,d
        except hub.ExError as exc:
            if attempt or not existing or exc.code != 404: raise
            settings.put(key, None, "agent")
            sid=None


def run_publish(h, p, ctx):
    m = _site(p.get("slug"))
    name = re.sub(r"[^a-z0-9-]", "-", (p.get("name") or "").lower()).strip("-")[:50] or None
    standalone = (not m.get("published") and not m.get("submit_url") and not m.get("crm")
                  and not connections.get("ghl", "location_id"))
    zb = bundle(m, offline_forms=standalone)
    sid,d = _deploy(h,ctx,_key(ctx,m["slug"]),zb,name)
    url = d.get("ssl_url") or d.get("deploy_ssl_url") or d.get("url")
    return {"site_id": sid, "deploy_id": d.get("id"), "state": d.get("state"), "url": url, "pages": len(m["pages"]), "bytes": len(zb),
            "forms": "Form entries go to Forms in your Netlify dashboard." if standalone else "Form entries stay in your workspace."}

def goal_bundle(gid, expect):
    """Exactly the goal's approved files, re-hashed here: bytes that no longer match what was approved are refused, not published."""
    from .. import goal_engine as GE
    files, ch = GE.publish_manifest(gid)
    if ch != expect: raise hub.ExError("The pages changed after they were approved, so nothing was published.", "Approve the current pages.", "gate")
    out = io.BytesIO(); d = GE.artifact_dir(gid)
    with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as z:
        for n in sorted(files):
            z.writestr("index.html" if n == "register.html" else n, (d / n).read_bytes())
    return out.getvalue(), len(files)

def run_publish_files(h, p, ctx):
    zb, n = goal_bundle(p["goal"], p["content_hash"])
    key = _key(ctx,"goal-"+str(p["goal"]))
    sid,d = _deploy(h,ctx,key,zb)
    return {"site_id": sid, "deploy_id": d.get("id"), "state": d.get("state"), "url": d.get("ssl_url") or d.get("deploy_ssl_url") or d.get("url"), "pages": n, "bytes": len(zb), "content_hash": p["content_hash"]}

def dns_for(domain, sub):
    parts = domain.split(".")
    if len(parts) == 2: return [{"type": "A", "name": "@", "value": LB_IP}, {"type": "CNAME", "name": "www", "value": sub}]
    return [{"type": "CNAME", "name": ".".join(parts[:-2]), "value": sub}]

def run_domain(h, p, ctx):
    dom = str(p.get("domain") or "").lower().strip().rstrip(".")
    dom = re.sub(r"^https?://", "", dom).split("/")[0]
    if not DOMAIN.match(dom): raise hub.ExError(f"'{dom}' doesn't look like a domain.", "Use something like yourbrand.com or join.yourbrand.com.", "invalid")
    m = _site(p.get("slug")); sid = settings.get(_key(ctx, m["slug"]), None)
    if not sid: raise hub.ExError("That funnel isn't published to Netlify yet.", "Say 'publish my funnel to Netlify' first.", "invalid")
    j = h.req("PATCH", f"{API}/sites/{sid}", headers=_H(ctx["conn"], ctx), json_body={"custom_domain": dom})
    sub = (j.get("default_domain") or f"{j.get('name') or sid}.netlify.app")
    if ctx["mode"] == "live":
        from .. import sites, domains
        sites.set_domain(m["slug"], {"name": dom, "mode": "netlify", "target": sub, "records": domains.records(dom, "netlify", sub), "status": "pending", "since": time.time()})
    return {"site_id": sid, "domain": dom, "dns": dns_for(dom, sub), "note": "Add these at your domain registrar. HTTPS is issued automatically once DNS resolves (can take up to 24h)."}

def verify_deploy(h, p, res, ctx):
    """Phase H, part 2: read the deploy back from Netlify before chat says the pages are published."""
    sid, did = str(res.get("site_id") or ""), str(res.get("deploy_id") or "")
    j = h.req("GET", f"{API}/sites/{sid}/deploys/{did}", headers=_H(ctx["conn"], ctx)) or {}
    if str(j.get("id") or "") != did or str(j.get("state") or "") == "error": raise hub.ExError("Netlify doesn't show that publish.", "Check the site in your Netlify dashboard.", "not_found")
    return {"link": j.get("ssl_url") or j.get("deploy_ssl_url") or res.get("url")}

def verify_domain(h, p, res, ctx):
    """Phase H, part 2: read the site back from Netlify and check the domain is set on it."""
    sid, dom = str(res.get("site_id") or ""), str(res.get("domain") or "")
    j = h.req("GET", f"{API}/sites/{sid}", headers=_H(ctx["conn"], ctx)) or {}
    if str(j.get("custom_domain") or "").lower() != dom.lower(): raise hub.ExError("Netlify doesn't show that domain on the site.", "Check Domain management in your Netlify dashboard.", "not_found")
    return {}

def practice(method, url, body):
    if method == "POST" and url.endswith("/sites"): return {"id": hub.fake_id("site"), "name": body.get("name") or "practice-site", "ssl_url": "https://practice-site.netlify.app"}
    if "/deploys" in url: return {"id": hub.fake_id("deploy"), "state": "uploaded", "ssl_url": "https://practice-site.netlify.app (practice, not published)"}
    if method == "PATCH": return {"name": "practice-site", "default_domain": "practice-site.netlify.app", "custom_domain": body.get("custom_domain")}
    return {}

hub.area("publish_site", "Netlify publishing", "netlify", {
    "publish": {"gate": "post", "run": run_publish, "verify": verify_deploy, "describe": lambda p: f"Publish '{p.get('title') or 'your funnel'}' publicly on Netlify"},
    "publish_files": {"gate": "post", "run": run_publish_files, "verify": verify_deploy, "describe": lambda p: f"Publish the approved goal pages (content {str(p.get('content_hash'))[:12]}) publicly on Netlify"},
    "domain": {"gate": "post", "run": run_domain, "verify": verify_domain, "describe": lambda p: f"Point {p.get('domain')} at '{p.get('title') or 'your funnel'}' on Netlify"},
}, practice, live_note="Publishes only to your Netlify account; DNS changes are yours to make at the registrar.", test=_t)

# ------------------------------------------------------------------ hosted pages: the one gate (audit 596beae5 item 1)
# Publishing on the workspace's own public link, any change to a page that is already live, and pointing a domain at it are 'post'
# actions like any other: proposed here, approved by the workspace owner's tap on the card, and only then run. sites.publish_hosted
# and the live-edit functions refuse to run outside sites.gate_open(), and the only place that opens it is this block.
def _as(p): return {"username": p.get("by") or "owner", "role": "owner"}   # ownership was checked when the card was made (sites.request_change)

def _gated(slug, fn):
    from .. import sites
    try:
        with sites.gate_open(slug): return fn()
    except hub.ExError: raise
    except ValueError as e: raise hub.ExError(str(e), "Fix that, then ask again and I'll show a fresh card.", "invalid")
    except Exception as e:
        if getattr(e, "status_code", None) == 404: raise hub.ExError("I can't find that page in this workspace any more, so nothing changed.", "Build it again, then publish.", "not_found")
        raise

def run_hosted_publish(h, p, ctx):
    from .. import sites
    m = _site(p.get("slug")); base = str(p.get("base") or "").rstrip("/")
    if not base: raise hub.ExError("This workspace has no public address set, so nothing was published.", "Set the public address, then ask again.", "setup")
    url = _gated(m["slug"], lambda: sites.publish_hosted(m["slug"], _as(p), base))
    return {"url": url, "pages": len(m["pages"]), "where": "hosted", "note": "Form entries land in your workspace; nothing is emailed."}

def run_hosted_edit(h, p, ctx):
    from .. import sites
    m = _site(p.get("slug"))
    pub, done = _gated(m["slug"], lambda: sites.edit(m["slug"], _as(p), dict(p.get("changes") or {})))
    return {"changed": done, "url": (pub.get("published") or {}).get("url")}

def run_hosted_customise(h, p, ctx):
    from .. import sites
    m = _site(p.get("slug"))
    pub = _gated(m["slug"], lambda: sites.customise(m["slug"], _as(p), p.get("instruction") or "", p.get("mode") or ""))
    return {"changed": ["page copy rewritten: " + str(p.get("instruction") or p.get("mode") or "")[:160]], "url": (pub.get("published") or {}).get("url")}

def run_hosted_restore(h, p, ctx):
    from .. import sites
    m = _site(p.get("slug"))
    pub = _gated(m["slug"], lambda: sites.restore(m["slug"], _as(p), int(p.get("index", -1))))
    return {"changed": ["earlier copy restored"], "url": (pub.get("published") or {}).get("url")}

def run_hosted_when(h, p, ctx):
    from .. import sites
    m = _site(p.get("slug"))
    pub = _gated(m["slug"], lambda: sites.set_when(m["slug"], _as(p), p.get("when") or {}))
    return {"changed": [f"date \u2192 {(pub.get('when') or {}).get('label')}"], "url": (pub.get("published") or {}).get("url")}

def run_hosted_domain(h, p, ctx):
    """Forward-mode own domain: the page goes live on the public link if it isn't yet, and the forwarding target is recorded. The
    registrar change is the owner's to make; the records are in the result."""
    from .. import sites, domains
    m = _site(p.get("slug")); d = str(p.get("domain") or "").lower().strip()
    if not DOMAIN.match(d): raise hub.ExError(f"'{d}' doesn't look like a domain.", "Use something like yourbrand.com or join.yourbrand.com.", "invalid")
    url = (m.get("published") or {}).get("url") or run_hosted_publish(h, p, ctx)["url"]
    recs = domains.records(d, "forward", url)
    sites.set_domain(m["slug"], {"name": d, "mode": "forward", "target": url, "records": recs, "status": "pending", "since": time.time()})
    ok, why = domains.verify({"name": d, "mode": "forward", "target": url})
    if ok: sites.set_domain(m["slug"], {**sites._meta(m["slug"])["domain"], "status": "live", "detail": why, "checked": time.time()})
    return {"url": url, "domain": d, "dns": [{"type": r["type"], "name": r["host"], "value": r["value"]} for r in recs], "status": "live" if ok else "pending",
            "note": "At your registrar: Domain, then URL forwarding / redirect (permanent 301). It is checked every 10 minutes."}

def _what(p): return "; ".join(str(x) for x in (p.get("what") or []))[:200] or "the change you asked for"
hub.area("hosted_site", "Public link", None, {
    "publish": {"gate": "post", "run": run_hosted_publish, "no_verify": "This runs on MBang AI's own hosting, not at an outside provider: the page is saved and served from here, so there is no provider to read back from.", "describe": lambda p: f"Publish '{p.get('title') or 'your page'}' on your public link (anyone with the link can open it)"},
    "edit": {"gate": "post", "run": run_hosted_edit, "no_verify": "This runs on MBang AI's own hosting, not at an outside provider: the page is saved and served from here, so there is no provider to read back from.", "describe": lambda p: f"Change the LIVE page '{p.get('title') or 'your page'}': {_what(p)}"},
    "customise": {"gate": "post", "run": run_hosted_customise, "no_verify": "This runs on MBang AI's own hosting, not at an outside provider: the page is saved and served from here, so there is no provider to read back from.", "describe": lambda p: f"Rewrite the copy on the LIVE page '{p.get('title') or 'your page'}': {str(p.get('instruction') or p.get('mode') or '')[:160]}"},
    "restore": {"gate": "post", "run": run_hosted_restore, "no_verify": "This runs on MBang AI's own hosting, not at an outside provider: the page is saved and served from here, so there is no provider to read back from.", "describe": lambda p: f"Put an earlier copy version back on the LIVE page '{p.get('title') or 'your page'}'"},
    "when": {"gate": "post", "run": run_hosted_when, "no_verify": "This runs on MBang AI's own hosting, not at an outside provider: the page is saved and served from here, so there is no provider to read back from.", "describe": lambda p: f"Change the date on the LIVE page '{p.get('title') or 'your page'}' to {(p.get('when') or {}).get('label') or 'the new time'}"},
    "domain": {"gate": "post", "run": run_hosted_domain, "no_verify": "This runs on MBang AI's own hosting, not at an outside provider: the page is saved and served from here, so there is no provider to read back from.", "describe": lambda p: f"Point {p.get('domain')} at '{p.get('title') or 'your page'}' and put the page on your public link"},
}, lambda method, url, body: {}, live_note="Runs only after the workspace owner taps Approve. Nothing is emailed.", mode_fn=lambda: "live", hidden=True)

# ------------------------------------------------------------------ own-domain auto-verification (scheduler tick)
def tick(now):
    from .. import sites, domains
    n = 0
    for m in sites.pending_domains():
        d = m["domain"]
        if now - d.get("checked", 0) < 600: continue
        ok, why = domains.verify(d)
        d.update(checked=now, detail=why)
        if ok: d["status"] = "live"; n += 1
        elif now - d.get("since", now) > 72 * 3600: d["status"] = "stalled"
        sites.set_domain(m["slug"], d)
    return n
if tick not in hub.TICKS: hub.TICKS.append(tick)

# ------------------------------------------------------------------ chat
COLOR_WORDS = r"dark blue|light blue|dark green|blue|navy|sky|red|green|emerald|teal|purple|violet|pink|orange|gold|yellow|black|grey|gray|brown"
FIELD = {"headline": "headline", "title": "headline", "heading": "headline", "main headline": "headline", "subheadline": "sub", "sub-headline": "sub", "sub headline": "sub",
         "subtitle": "sub", "subheading": "sub", "sub": "sub", "button": "cta", "button text": "cta", "cta": "cta", "call to action": "cta", "brand": "brand",
         "business name": "brand", "name": "brand", "eyebrow": "eyebrow", "tagline": "eyebrow"}
R_FIELD = re.compile(r"\b(?:change|update|edit|rewrite|redo|swap|replace|tweak|improve|fix|shorten|make|set|punch up)\s+(?:the\s+|my\s+|its\s+)?(?:(?:registration\s+)?page'?s?\s+|funnel'?s?\s+|webinar'?s?\s+)?(?:(?:primary|big|top|first)\s+|main\s+(?=button|cta|call))?"
                     r"(main headline|headline|title|heading|sub-?headline|sub headline|subtitle|subheading|button text|button|cta|call to action|business name|brand|eyebrow|tagline)\b"
                     r"(?:\s+(?:to|so it says|to say|say|says|read|reads|as|into|with)\s*[:\-]?\s*[\"“'‘]?(.+?)[\"”'’]?\s*\.?$)?", re.I)
R_SAY = re.compile(r"\b(?:make|have|let)\s+(?:the\s+)?(?:(?:main|primary|big|top|first)\s+)?(headline|title|button|cta|subheadline|subtitle)\s+(?:say|read)\s+[\"“'‘]?(.+?)[\"”'’]?\s*\.?$", re.I)
R_ADDLINE = re.compile(r"\b(?:add|put|insert)\s+(?:a\s+|this\s+|one\s+)?(?:short\s+)?(?:line|sentence|tagline|strapline|subline|bit of text|text)\s+(?:that\s+says\s+)?(under|below|beneath|above|over)\s+(?:the\s+|my\s+)?(?:main\s+)?(?:headline|title|heading)"
                       r"\s*(?:saying|that says|reading|:|-)?\s*[\"“'‘](.+?)[\"”'’]\s*\.?$", re.I)
R_COLOR = re.compile(rf"\b(?:make|change|turn|switch|set|use|go|paint|do)\b[^.?!\n]{{0,40}}\b({COLOR_WORDS}|#[0-9a-f]{{6}})\b|\b({COLOR_WORDS}|#[0-9a-f]{{6}})\s+(?:theme|colou?rs?|accent|buttons?)\b", re.I)
R_VIDEO = re.compile(r"https?://\S*(?:youtube\.com|youtu\.be|vimeo\.com|loom\.com|wistia\.com|wi\.st)\S*", re.I)
R_PAY = re.compile(r"https://(?:buy|checkout|donate)\.stripe\.com/[\w/-]+", re.I)
R_PAYWANT = re.compile(r"\b(?:add|put|embed|attach|include|use|take|accept|collect)\b[^.?!\n]{0,40}\b(?:payment link|stripe link|order page|checkout|payments?|pay button|buy button)\b", re.I)
R_PUB = re.compile(r"\b(?:publish|deploy|host|put|push|launch)\b[^?!\n]{0,30}\b(?:funnel|landing page|webinar page|vsl page|site|pages?)\b[^?!\n]{0,40}(?:\bnetlify\b|\blive\b|\bonline\b|\bpublic\b|\bweb\b|\binternet\b)|"
                   r"\b(?:publish|deploy)\s+(?:my |the |this )?(?:funnel|site|landing page|webinar page|vsl page|pages?|vsl)\b|"
                   # PR2 review (item 10): 'publish the Five day challenge page' names a page: a publish ask, not a send
                   r"^\s*(?:please\s+|can you\s+|could you\s+)?(?:publish|deploy)\s+(?:my|the|our)\s+(?!(?:ads?|posts?|campaign|email|reel|video|tiktok|instagram|facebook)\b)[\w'’-]+(?:\s+[\w'’-]+){0,6}\s+(?:page|funnel|site|landing page)\b", re.I)
R_PUB_IT = re.compile(r"^\s*(?:ok(?:ay)?|great|cool|nice|perfect|now|right|yes|yep|good|lovely|sweet)?[,.!\s]*(?:(?:now|then|so)\s+)?(?:please\s+)?(?:publish|deploy|launch)\s+(?:it|this|that|them)\b|"
                      r"\b(?:make|put|take|push)\s+(?:it|this|that|them)\s+(?:live|public|online)\b|^\s*(?:now\s+)?go live\b|\bship it\b", re.I)
R_DOM_BUY = re.compile(r"\b(?:own|custom|my own|a proper|real|new)\s+domain\b|\b(?:buy|get|register|purchase|grab|find)\b[^?!\n]{0,20}\bdomain\b|\bdomain\b[^?!\n]{0,30}\b(?:available|free|taken|cost|price)\b|"
                       r"\bis\s+\S+\.[a-z]{2,}\S*\s+(?:available|free|taken)\b|\b(?:buy|register|get|grab|purchase)\s+\S+\.[a-z]{2,}\b", re.I)
R_DOM_SET = re.compile(r"\b(?:i(?:'ve| have)?\s*(?:just\s+)?(?:bought|purchased|registered|got|own))\b|\b(?:connect|point|use|set up|setup|add|attach|map|hook up)\b[^?!\n]{0,30}\b(?:custom )?domain\b|"
                       r"\b(?:connect|point|use|attach|map|hook up)\s+(?:my )?\S+\.[a-z]{2,}\S*\s+(?:to|for|on|with)\b|"
                       r"\b(?:on|to|at|under)\s+my\s+own\s+(?:custom\s+)?domain\b|\bmy\s+own\s+domain\s+(?:is\s+)?\S+\.[a-z]{2,}", re.I)   # F-144: 'publish it on my own domain x.example.com' connects the domain as typed
R_DOM_CHK = re.compile(r"\b(?:verify|check|test)\b[^?!\n]{0,20}\b(?:domain|dns)\b|\b(?:is|are)\s+(?:my\s+)?(?:domain|dns)\b[^?!\n]{0,20}\b(?:live|working|connected|set up|ready|done)\b|\bdomain status\b", re.I)
DOM_IN = re.compile(r"\b((?:[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?\.)+(?:com|co\.uk|org\.uk|uk|io|co|net|org|ai|app|dev|me|biz|info|online|site|store|shop|academy|coach|agency|pro|xyz|[a-z]{2}))\b", re.I)
SITE_WORD = re.compile(r"\b(?:funnel|page|pages|site|website|vsl|landing|webinar|webinar page|order page|registration page)\b", re.I)
R_BROAD = re.compile(r"\b(?:make|rewrite|change|tweak|punch up|tone down|redo|sharpen|customi[sz]e|improve)\s+(?:the|my|this|our)\s+(?:\w+\s+){0,2}?(?:pages?|site|website|page copy|funnel copy)\b", re.I)
OTHER_THING = re.compile(r"\b(?:ads?|ad copy|creative|campaign|email|newsletter|post|reel|tiktok|instagram|facebook|caption|script|deck|slide|sop|doc|document|invoice|dm|sequence)\b", re.I)

def _domain_in(t):
    m = DOM_IN.search(re.sub(r"\S+@\S+|https?://\S+", "", t or ""))
    return m.group(1).lower() if m else None

def site_is_latest(tid, user):
    """Is the newest thing made in this chat a funnel? Then 'publish it' / 'make it blue' mean the funnel, not the ads."""
    from .. import db, sites
    try:
        for r in db.q("SELECT meta FROM messages WHERE thread_id=? AND role='assistant' ORDER BY id DESC LIMIT 20", (tid,)):
            m = json.loads(r["meta"] or "{}")
            kinds = [e.get("kind") for e in m.get("events") or [] if e.get("t") == "card"]
            if any(k in ("site", "domain") for k in kinds): return True
            if any(e.get("t") == "card" and e.get("kind") == "ex_action" and (e.get("action") or {}).get("area") in ("hosted_site", "publish_site")
                   for e in m.get("events") or []): return True   # a publish / live-change card is about the page
            if m.get("deliverables") or any(k in ("creative", "creatives", "ads", "ex_action", "meta_launch", "video", "image") for k in kinds): return False
    except Exception: _sw.note("areas.publish_site.site_is_latest")
    try: return any(sites._meta(x["slug"]).get("thread_id") == tid for x in sites.mine(user)[:40])
    except Exception: _sw.note("areas.publish_site.site_is_latest"); return False

FIRST = []
def first(t, tid, user):
    """Called before the Meta router: funnel follow-ups win when the funnel is the newest thing in this chat."""
    if not FIRST: return None   # any role: it is their own funnel (Netlify stays owner/coach-only inside the tools)
    if not site_is_latest(tid, user):
        # a fresh chat: 'publish my funnel online' still means their newest funnel, if they have one
        if not (SITE_WORD.search(t) and re.search(r"\b(?:publish|live|online|domain|host)\b", t, re.I) and not re.search(r"\b(?:build|make|create|write|draft|plan|design|outline|sketch|map out|structure|brainstorm)\b", t, re.I)): return None
        from .. import sites
        try:
            if not sites.mine(user):
                if user.get("role") in ("owner", "coach"): return None   # the publish tool explains it in their words
                return {"action": "reply", "reply": "There's no funnel in your workspace yet, so there's nothing to publish. Say \"build me a VSL funnel for <your offer>\" (or a webinar funnel) "
                        "and I'll build the pages and put them on a live public link in one go."}, "funnel"
        except Exception: _sw.note("areas.publish_site.first"); return None
        from .. import sites as _s
        if _s.is_question(t): return None   # audit 596beae5 item 1: 'Is my landing page online yet?' is answered from state, never acted on
        fp = FIRST[0](t, tid, user)
        if fp: return fp
        if _s.asked_to_publish(t): return {"action": "tools", "say": "", "calls": [{"tool": "netlify_publish"}]}, "fast"   # an ask, not the words 'online' / 'live'
        return None
    from .. import sites as _s
    if _s.is_question(t) and not (R_DOM_CHK.search(t) or R_DOM_BUY.search(t)): return None
    return FIRST[0](t, tid, user)

R_REG_ME = re.compile(r"\b(?:register|buy|purchase|grab|secure)\b[^.?!\n]{0,40}\bfor me\b|\b(?:register|buy|purchase)\s+(?:it|that|this|the domain|that domain)\b", re.I)
def pr_ok(f): return bool((f.get("price") or {}).get("registration"))

def chat(X):
    from .. import sites, domains, llm, oauth_connect

    def _pick(user, t, tid=None):
        kind = "vsl" if re.search(r"\bvsl\b", t, re.I) else "webinar" if re.search(r"\bwebinar\b", t, re.I) else None
        return sites.latest(user, tid, kind)

    def _thread_site(tid, user):
        try: return sites.latest(user, tid) if any(sites._meta(s["slug"]).get("thread_id") == tid for s in sites.mine(user)[:40]) else None
        except Exception: _sw.note("areas.publish_site._thread_site"); return None

    def _card(turn, s, label):
        turn.emit({"t": "card", "kind": "site", "site": s, "label": label})

    def _base(): return oauth_connect.public_base(None)

    def _ask(turn, sid, user, s, op, payload, label, tool):
        """The one way chat publishes or changes a live page: an approval card (kind 'post'). Nothing changes until the owner taps it."""
        try: a = sites.request_change(s["slug"], user, op, payload, thread_id=turn.tid)
        except hub.ExError as e:
            turn.step(sid, label=f"{label}: not queued", status="failed", detail=str(e)[:200]); turn.say(f"{e} {getattr(e, 'fix', '')}".strip())
            return {"tool": tool, "status": "failed", "final": True}
        if a["status"] == "awaiting":
            turn.step(sid, label=f"{label}: waiting for approval", status="done", detail=a["summary"]["text"][:200])
            X.action_card(turn, a, user)
            who = "Tap Approve" if hub.can_approve(user) else "The workspace owner needs to tap Approve (it's also in the approval queue)"
            turn.say(f"{a['summary']['text']}. {who} and I'll do it. Nothing has been sent or spent yet. "
                     + ("Nothing is public yet: it stays a private draft until then." if op in ("publish", "domain") and not sites.is_live(sites._meta(s["slug"]))
                        else "The live page is unchanged until then.")
                     + (" Netlify isn't connected, so it will be hosted here on your workspace's public link; connect Netlify any time and say 'publish it to Netlify' for your own hosting."
                        if op == "publish" and not hub.connected("publish_site") else ""))
        else:
            e = a.get("error") if isinstance(a.get("error"), dict) else {}
            turn.step(sid, label=f"{label}: stopped", status="failed", detail=str(e.get("message") or "")[:200]); X.action_card(turn, a, user)
            turn.say(f"{e.get('message') or 'It stopped, so nothing changed.'} {e.get('fix') or ''}".strip())
        return {"tool": tool, "status": a["status"], "queued": a["status"] == "awaiting", "action": a.get("id"), "final": True}

    def _none(turn, name):
        try: fn = sites.own_funnel_in_thread(turn.user, turn.tid) if isinstance(getattr(turn, "user", None), dict) else None
        except Exception: fn = None
        if fn:   # t984u live: this chat's page is a VSL / webinar funnel, which goes live from its own card
            turn.say(f"This chat's page is your funnel '{fn.get('title') or 'funnel'}'. It goes live from its own card: tap **Approve & go live** there, or say \"publish my funnel\". Nothing has changed yet.")
            return {"tool": name, "final": True}
        turn.say("There's no built funnel here yet. Say 'build me a VSL funnel' (or a webinar funnel) and I'll build the pages first.")
        return {"tool": name, "final": True}

    # ---- edits ----------------------------------------------------------------------------------------
    def _rewrite(field, c, hint):
        lim = {"headline": 90, "sub": 200, "cta": 28, "eyebrow": 40}.get(field, 90)
        try:
            j, _ = llm.chat("You rewrite one line of a sales page. Do exactly what the request asks (punchier = shorter, sharper, an active verb and the concrete result for who it is for). "
                            "Keep the same offer and audience as the current page, and never make the line vaguer or more generic than the current one. "
                            "Plain, specific, believable. No prices, income figures, guarantees, urgency or scarcity, no emojis. "
                            'Return JSON {"text": "..."}.',
                            json.dumps({"field": field, "current": c.get(field), "headline": c.get("headline"), "sub": c.get("sub"), "brand": c.get("brand"), "request": hint, "max_chars": lim}),
                            json_mode=True, max_tokens=120, temperature=0.7)
            v = (j or {}).get("text") if isinstance(j, dict) else None
            if v and v.strip() != (c.get(field) or "").strip(): return v.strip()[:lim]
        except Exception: _sw.note("areas.publish_site._rewrite")
        return None

    def parse_edit(t, c):
        ch = {}; t1 = t.strip()
        # fix3: "change the title to X and make the button say Y" is two edits; split clauses so X doesn't swallow the rest
        parts = re.split(r"\s*(?:,|;|\band\b|\bthen\b|\balso\b)\s+(?=(?:also\s+)?(?:make|change|set|update|have|let|swap|replace|rewrite|edit|add|put)\b)", t1, flags=re.I)
        for part in parts:   # t214: "add a line under the headline: 'Live, with Q&A'" goes above the existing subheadline, which is kept
            ma = R_ADDLINE.search(part.strip())
            if ma:
                line = ma.group(2).strip().rstrip(".")
                if ma.group(1).lower() in ("above", "over"): ch["eyebrow"] = line
                else: ch["sub"] = (line.rstrip(".!?") + ". " + c["sub"]) if c.get("sub") and line.lower() not in c["sub"].lower() else line
                ch["_added"] = (ma.group(1).lower(), line)
        ms = [m for part in parts for m in list(R_FIELD.finditer(part.strip())) + list(R_SAY.finditer(part.strip()))]
        for m in ms:
            f = FIELD.get(re.sub(r"\s+", " ", m.group(1).lower()).replace("sub-headline", "subheadline"), "headline")
            new = (m.group(2) or "").strip()
            if new and not re.match(r"^(?:something|better|shorter|punchier|more \w+|less \w+|clearer|bolder|stronger)\b", new, re.I): ch[f] = new
            elif f in ("headline", "sub", "cta", "eyebrow"):
                ch[f] = _rewrite(f, c, t1) or ch.get(f)
                if not ch[f]: ch.pop(f)
        mc = R_COLOR.search(t1)
        if mc:
            name = (mc.group(1) or mc.group(2)).lower()
            ch["accent"] = name if name.startswith("#") else sites.COLORS[name]; ch["accent_name"] = name
        try:   # design-variety: 'new look', 'serif fonts', 'make it darker', 'different layout' change the member's design system
            from .. import design_system as _DS
            tw = _DS.parse_tweak(t1)
            if tw and not (mc and set(tw) <= {"colours"}): ch["design"] = tw
        except Exception: _sw.note("publish_site.parse_tweak")
        mv = R_VIDEO.search(t1)
        if mv: ch["video"] = mv.group(0).rstrip(").,")
        elif re.search(r"\b(?:remove|delete|take out|drop)\b[^.?!\n]{0,20}\bvideo\b", t1, re.I): ch["video"] = ""
        mp = R_PAY.search(t1)
        if mp: ch["pay_url"] = mp.group(0)
        elif re.search(r"\b(?:remove|delete|take out|drop)\b[^.?!\n]{0,20}\b(?:payment link|order page|checkout)\b", t1, re.I): ch["pay_url"] = ""
        return ch

    def _latest_payment_link():
        for a in hub.recent("stripe_pay", 30):
            r = a.get("result") or {}
            if a["op"] == "link" and a["status"] == "done" and a["mode"] == "live" and str(r.get("url", "")).startswith("https://buy.stripe.com/"): return r
        return None

    def t_edit(turn, sid, c, user):
        s = sites.edit_target(user, turn.tid)
        if s and s["kind"] == "tool":
            turn.say("This page is a mini-app. I can't edit it with the page editor. Ask me to rebuild it with the new heading. Nothing changed.")
            return {"tool": "funnel_edit", "final": True}
        if not s or s["kind"] not in ("vsl", "webinar"): return _none(turn, "funnel_edit")
        m = sites._meta(s["slug"]); ch = parse_edit(turn.user_text, m["copy"])
        if "pay_url" not in ch and R_PAYWANT.search(turn.user_text):
            r = _latest_payment_link()
            if r: ch["pay_url"] = r["url"]
            else:
                turn.say("To take payment on the funnel I need a real Stripe payment link. Either paste one (it starts with https://buy.stripe.com/), "
                         "or say 'create a payment link for <product> at £<price>' once Stripe is connected and approved, and I'll put it on an order page. "
                         "The page itself never shows prices; Stripe's checkout does.")
                if not ch: return {"tool": "funnel_edit", "final": True}
        if not ch and len(turn.user_text.split()) >= 3 and sites.is_live(m):   # item 1: an AI rewrite of a live page waits for the tap too
            return _ask(turn, sid, user, s, "customise", {"instruction": turn.user_text[:800]}, "Live page rewrite", "funnel_edit")
        if not ch and len(turn.user_text.split()) >= 3:   # t208u: a broad instruction ('make the page more aggressive on the offer') rewrites the copy with the AI
            try:
                pub = sites.customise(s["slug"], user, turn.user_text)
                turn.step(sid, label="Funnel copy rewritten with AI", status="done", detail=turn.user_text[:200])
                _card(turn, pub, "Rewritten with your instruction. The earlier copy is kept; open the card to switch back.")
                return {"tool": "funnel_edit", "customised": True}
            except ValueError as e:
                if "AI" in str(e): turn.say(str(e)); return {"tool": "funnel_edit", "blocked": "ai_off", "final": True}
        if not ch:
            turn.say("Tell me what to change: 'change the headline to …', 'make the button say …', 'make it green', 'add my video https://youtu.be/…', or paste a Stripe payment link.")
            return {"tool": "funnel_edit", "final": True}
        added = ch.pop("_added", None)
        if sites.is_live(m):   # item 1: a live page never changes from a chat sentence. The change becomes a card for the owner's tap.
            what = [f"{ {'sub': 'subheadline', 'cta': 'button text', 'accent': 'main colour', 'pay_url': 'payment link', 'eyebrow': 'line above the headline', 'design': 'design'}.get(k, k)} \u2192 {str(ch.get('accent_name') if k == 'accent' else (', '.join(a if b is True else f'{a} {b}' for a, b in v.items()) if k == 'design' and isinstance(v, dict) else v))[:80] or 'removed'}"
                    for k, v in ch.items() if k != "accent_name"]
            return _ask(turn, sid, user, s, "edit", {"changes": ch, "what": what}, "Live page change", "funnel_edit")
        try: pub, done = sites.edit(s["slug"], user, ch)
        except ValueError as e:
            turn.step(sid, label="Funnel edit: not applied", status="failed", detail=str(e)[:200]); turn.say(str(e)); return {"tool": "funnel_edit", "final": True}
        if added:
            k = "eyebrow" if added[0] in ("above", "over") else "subheadline"
            done = [f"added a line {'above' if k == 'eyebrow' else 'under'} the headline: “{added[1]}”" if d.startswith(k + " →") else d for d in done]
        turn.step(sid, label="Funnel updated", status="done", detail="; ".join(done)[:200])
        _card(turn, pub, "Live: changes are already on the published link." if pub.get("published") else "Preview, not live. Say 'publish it' when you're happy.")
        net = " The Netlify copy updates when you say 'publish it' again." if settings.get(f"ex_netlify_site_live_{s['slug']}", None) else ""
        _dn = "; ".join(done); turn.say("Done: " + _dn + ("" if _dn.rstrip()[-2:-1] in ".!?" or _dn.rstrip()[-1:] in ".!?" else ".") + net)   # no '”.' after a quoted line that already ends in a full stop
        return {"tool": "funnel_edit", "status": "done", "final": True}

    # ---- publish ----------------------------------------------------------------------------------------
    def _state_line(s):
        m = sites._meta(s["slug"]); live = (m.get("published") or {}).get("url") if sites.is_live(m) else None
        wait = [a for a in hub.recent("hosted_site", 30) if a["status"] == "awaiting" and (a.get("payload") or {}).get("slug") == s["slug"] and a["op"] in ("publish", "domain")]
        if live: return f"Yes: '{s['title']}' is live at {live}"
        if wait: return f"No: '{s['title']}' is a private draft. Publishing is waiting for the workspace owner's tap on its approval card, so nobody outside the workspace can open it yet"
        return f"No: '{s['title']}' is a private draft that only your workspace can open. Say 'publish it' and I'll put it on an approval card"

    def _open_card_site(user, tid):
        """addendum-1 item 10: the page named on the publish card that is still waiting in THIS chat, else None. A typed 'publish it'
        answers that card's page; it never picks a different page while that card is open."""
        if not tid: return None
        try:
            from .. import db as _db
            for r in _db.q("SELECT id FROM ex_actions WHERE thread_id=? AND status='awaiting' AND op='publish' AND area IN ('hosted_site','publish_site') "
                           "ORDER BY created DESC LIMIT 3", (tid,)) or []:
                a = hub.public(r["id"])
                if not a or a["status"] != "awaiting": continue
                slug = (a.get("payload") or {}).get("slug")
                hit = next((x for x in sites.mine(user) if x["slug"] == slug), None)
                if hit: return hit
        except Exception: _sw.note("areas.publish_site._open_card_site")
        return None

    _GENERIC_TITLE = {"landing", "page", "pages", "funnel", "site", "website", "vsl", "webinar", "my", "the", "a", "an", "new", "untitled", "home", "draft"}

    def _named_site(user, t):
        """PR2 review (item 10): the page the member names in the message ('publish the Five day challenge page'), else None. It wins over
        the page on an open card. A title made only of generic words ('Landing page') is never taken as a name."""
        t = " " + re.sub(r"[^\w']+", " ", (t or "").lower().replace("’", "'")) + " "
        best, best_len = None, 0
        try: mine = sites.mine(user)[:60]
        except Exception: _sw.note("areas.publish_site._named_site"); return None
        for x in mine:
            title = " ".join(re.sub(r"[^\w']+", " ", str(x.get("title") or "").lower().replace("’", "'")).split())
            if not title: continue
            words = title.split()
            core = " ".join(w for w in words if w not in _GENERIC_TITLE)
            for cand in (title, core):
                if not cand or (cand == core and len(core.split()) < 2 and len(core) < 5): continue
                if all(w in _GENERIC_TITLE for w in cand.split()): continue
                if f" {cand} " in t and len(cand) > best_len: best, best_len = x, len(cand)
        return best

    def t_pub(turn, sid, c, user):
        s = _named_site(user, turn.user_text) or _open_card_site(user, turn.tid) or _pick(user, turn.user_text, turn.tid)
        if not s: return _none(turn, "netlify_publish")
        ut = turn.user_text or ""
        if sites.is_question(ut) or not (sites.asked_to_publish(ut) or R_PUB.search(ut) or R_PUB_IT.search(ut)):
            # audit 596beae5 item 1: a question, or a message that only describes something as 'online' / 'live', never publishes
            # (whatever the planner chose). It gets the page's real state.
            turn.step(sid, label="Checked the page", status="done", detail="nothing was published or changed")
            turn.say(_state_line(s) + ". Nothing was published or changed just now.")
            return {"tool": "netlify_publish", "status": "state", "final": True}
        if hub.connected("publish_site") and user.get("role") in ("owner", "coach") and not re.search(r"\b(?:here|in[- ]app|hosted|your link|your hosting)\b", turn.user_text, re.I):
            a = X.propose_and_report(turn, sid, user, "publish_site", "publish", {"slug": s["slug"], "title": s["title"]}, "Publish funnel",
                                     lambda a: f"Published to Netlify: {(a.get('result') or {}).get('url') or ''} {X.mode_line('publish_site')}".strip())
            return {"tool": "netlify_publish", "status": a["status"], "final": True}
        live = (sites._meta(s["slug"]).get("published") or {}).get("url")
        if live and sites.is_live(sites._meta(s["slug"])):   # already live: say so, change nothing
            turn.step(sid, label="Already live", status="done", detail=live)
            _card(turn, sites.public(sites._meta(s["slug"])), "Live on your workspace's public link.")
            turn.say(f"It's already live: {live}\nNothing changed just now.")
            return {"tool": "netlify_publish", "status": "already_live", "final": True}
        try: sites.pre_publish_check(s["slug"], user)
        except ValueError as e:
            turn.step(sid, label="Not ready to publish", status="failed", detail=str(e)[:200]); turn.say(str(e)); return {"tool": "netlify_publish", "status": "failed", "final": True}
        return _ask(turn, sid, user, s, "publish", {"base": (_base() or "").rstrip("/")}, "Publish", "netlify_publish")

    # ---- domains ----------------------------------------------------------------------------------------
    def t_dom(turn, sid, c, user):
        t = turn.user_text; s = _pick(user, t, turn.tid); d = _domain_in(t)
        if R_DOM_CHK.search(t) and not d:
            if not s or not (s.get("domain") or {}).get("name"): turn.say("There's no domain set up on a funnel yet. Say 'put it on my own domain' to find one."); return {"tool": "funnel_domain", "final": True}
            m = sites._meta(s["slug"]); dm = m["domain"]; ok, why = domains.verify(dm)
            dm.update(checked=time.time(), detail=why, status="live" if ok else dm.get("status", "pending")); sites.set_domain(s["slug"], dm)
            turn.step(sid, label=f"Checked {dm['name']}", status="done" if ok else "running", detail=why)
            _card(turn, sites.public(sites._meta(s["slug"])), why)
            turn.say((f"{dm['name']} is connected: " if ok else "Not yet: ") + why + ("" if ok else " I keep checking every 10 minutes and the card turns green when it's live."))
            return {"tool": "funnel_domain", "final": True}
        if d and R_DOM_SET.search(t) and not re.search(r"\b(?:available|buy|register|purchase|price|cost)\b", t, re.I):
            if not s: return _none(turn, "funnel_domain")
            if not X._owner_or_coach(turn, sid, user, "Custom domains") and sites._meta(s["slug"]).get("username") != user["username"]: return {"tool": "funnel_domain", "final": True}
            if hub.connected("publish_site") and settings.get(f"ex_netlify_site_live_{s['slug']}", None) and user.get("role") in ("owner", "coach"):
                a = X.propose_and_report(turn, sid, user, "publish_site", "domain", {"slug": s["slug"], "title": s["title"], "domain": d}, "Custom domain",
                                         lambda a: "Domain set on Netlify. Add the DNS records on the card at your registrar; I check them every 10 minutes and tell you when it's live.")
                return {"tool": "funnel_domain", "status": a["status"], "final": True}
            if not (s.get("published") or {}).get("url"):
                try: sites.pre_publish_check(s["slug"], user)
                except ValueError as e:
                    turn.step(sid, label="Not ready to publish", status="failed", detail=str(e)[:200]); turn.say(str(e)); return {"tool": "funnel_domain", "status": "failed", "final": True}
            r = _ask(turn, sid, user, s, "domain", {"domain": d, "base": (_base() or "").rstrip("/")}, f"Own domain {d}", "funnel_domain")
            if r.get("queued"):
                turn.say(f" Once it's approved the card shows the forwarding to set at the registrar where you bought {d}, and I check it every 10 minutes.")
            return r
        # search / price / checkout hand-off
        brand = (s or {}).get("brand") or (sites._meta(s["slug"])["copy"].get("brand") if s else "") or ""
        cands = [d] if d else domains.suggest(brand)
        if d and domains.norm(d): cands = [d] + [x for x in domains.suggest(d.split(".")[0])[:3] if x != d]
        turn.step(sid, label="Checking domains", status="running", detail=", ".join(cands[:6]))
        rows = domains.check_many(cands[:6])
        if not rows: turn.say("That doesn't look like a domain. Try 'is mybrand.com available?'."); return {"tool": "funnel_domain", "final": True}
        free = [r for r in rows if r["status"] == "available"]
        turn.step(sid, label="Domains checked", status="done", detail=f"{len(free)} of {len(rows)} available (registry RDAP lookup)")
        turn.emit({"t": "card", "kind": "domain", "rows": rows,
                   "note": "Availability from the registries' public RDAP lookup; prices from Porkbun's public list: Porkbun charges in US dollars; the £ figure is approximate at today's ECB rate (first year, other registrars differ). "
                           "You buy and pay at the registrar yourself; nothing is bought or charged from here."})
        if free and R_REG_ME.search(turn.user_text or "") and pr_ok(free[0]) and user.get("role") in ("owner", "coach"):
            # t214: "find it and register it for me": a purchase card behind the spend gate (always asks, exact price). Not connected -> says so, plus the buy link.
            f = free[0]; pr = f.get("price") or {}
            a = X.propose_and_report(turn, sid + "r", user, "domain_registrar", "register",
                                     {"domain": f["domain"], "price": pr.get("registration"), "renewal": pr.get("renewal"), "currency": pr.get("currency") or "USD",
                                      "slug": (s or {}).get("slug")}, f"Buy {f['domain']}")
            if a.get("status") != "awaiting":
                turn.say(f"\n\nSo nothing has been bought. {f['domain']} is free right now" + domains.say_price(pr) + f": you can buy it yourself here: {f['checkout'][0]['url']} "
                         f"(you pay Porkbun directly). Or connect Porkbun (API keys) and I'll put the purchase in your approval queue at the exact price, bought only when you tap Approve. "
                         f"Once it's yours, say 'I bought {f['domain']}' and I'll connect it to your funnel.")
            return {"tool": "funnel_domain", "status": a.get("status"), "final": True}
        if free:
            f = free[0]; pr = f.get("price") or {}
            turn.say(f"{f['domain']} is available" + domains.say_price(pr) +
                     f". Buy it here: {f['checkout'][0]['url']}\nYou pay the registrar directly; I don't buy anything. When it's yours, say 'I bought {f['domain']}' and I'll give you the exact settings and check them until it's live.")
        elif all(r["status"] == "unknown" for r in rows):   # fix5: registry lookup timed out: say so, never "none are free"
            turn.say(f"The domain registry lookup didn't answer in time, so I can't confirm {rows[0]['domain']} is free right now. You can check and buy it here: {rows[0]['checkout'][0]['url']} "
                     "(you pay the registrar directly; I don't buy anything), or ask me again in a minute.")
        else:
            turn.say("None of those are free. Give me another name to check, e.g. 'is getyourbrand.com available?'.")
        return {"tool": "funnel_domain", "status": "checked", "final": True}

    def fast(t, tid, user):
        if re.search(r"\b(?:how do i|how to|what is|what's a|explain|why)\b", t, re.I) and "?" in t and not R_DOM_BUY.search(t): return None
        ts = site_is_latest(tid, user)
        # fix3: "find a domain AND build/put my funnel on it" is the sandbox domain+funnel build (domain_registrar), not a bare availability lookup
        from .domain_registrar import R_AUTO
        if R_AUTO.search(t) and (not ts or re.search(r"\b(?:sandbox|build|create|make|new funnel)\b", t, re.I)): return None
        d = _domain_in(t)
        if (R_DOM_CHK.search(t) or R_DOM_BUY.search(t) or (d and R_DOM_SET.search(t)) or (re.search(r"\bdomain\b", t, re.I) and (ts or SITE_WORD.search(t)))) and not re.search(r"\bemail domain|sending domain|dkim|spf\b", t, re.I):
            return {"action": "tools", "say": "", "calls": [{"tool": "funnel_domain"}]}, "fast"
        # fix5: 'here is my Loom walkthrough, review the funnel' is a video REVIEW (agent_ops.video_review), not 'embed this video on the page'
        if R_VIDEO.search(t) and re.search(r"\b(?:review|critique|feedback|rate|score|tear|grade|what'?s wrong|improve)\b", R_VIDEO.sub(" ", t), re.I) \
                and not re.search(r"\b(?:embed|swap|replace|put|add|use|change)\b[^.?!\n]{0,40}\b(?:video|loom|vsl|this|it|link)\b[^.?!\n]{0,40}\b(?:on|into|in|to)\b", t, re.I): return None
        about_site = SITE_WORD.search(t) or (ts and not OTHER_THING.search(t))
        if about_site and (R_PUB.search(t) or R_PUB_IT.search(t)) and not re.search(r"\b(?:ads?|posts?|campaign|reel|tiktok|instagram|facebook)\b", t, re.I):
            return {"action": "tools", "say": "", "calls": [{"tool": "netlify_publish"}]}, "fast"
        if about_site and (R_FIELD.search(t) or R_SAY.search(t) or R_COLOR.search(t) or R_VIDEO.search(t) or R_PAY.search(t) or R_PAYWANT.search(t)) and not re.search(r"\b(?:build|create|make me|draft)\s+(?:me\s+)?(?:a|an|another|new)\b", t, re.I):
            return {"action": "tools", "say": "", "calls": [{"tool": "funnel_edit"}]}, "fast"
        if about_site and re.search(r"\b(?:make|change|give|use|switch|try|re-?generate|re-?design|re-?style|new|different|fresh|another)\b", t, re.I) \
                and not re.search(r"\b(?:build|create|make me|draft)\s+(?:me\s+)?(?:a|an|another|new)\s+(?:funnel|page|site|landing|webinar)\b", t, re.I):
            from .. import design_system as _DS   # design-variety: 'give my funnel a new look', 'use serif fonts', 'make the page darker'
            if _DS.parse_tweak(t): return {"action": "tools", "say": "", "calls": [{"tool": "funnel_edit"}]}, "fast"
        if ts and R_BROAD.search(t) and not OTHER_THING.search(t):   # "make the page more aggressive on the offer": an AI rewrite of the funnel's copy
            return {"action": "tools", "say": "", "calls": [{"tool": "funnel_edit"}]}, "fast"
    FIRST[:] = [fast]
    X.add_area_chat({"netlify_publish": t_pub, "funnel_domain": t_dom, "netlify_domain": t_dom, "funnel_edit": t_edit}, "Funnel publishing", fast,
                    "- funnel_edit: change the latest built funnel (headline, subheadline, button text, colour, design: new look / serif or sans fonts / dark or light / different layout, embed a video, add a Stripe payment link order page). args: none\n"
                    "- netlify_publish: publish the latest built funnel (Netlify if connected, else the workspace's public link) and return the live URL. args: none\n"
                    "- funnel_domain: own domain for the funnel: check availability+price and give a registrar checkout link, or after purchase give the DNS settings and verify them. args: none")
