"""Publish a built funnel (sites.py) to the owner's own Netlify account, and point a custom domain at it.
publish = create the Netlify site once (POST /api/v1/sites), then a zip deploy (POST /sites/{id}/deploys, application/zip): gated "post".
domain  = PATCH /sites/{id} {custom_domain}: gated "post", returns the exact DNS records to add (we never touch the registrar).
Forms become Netlify Forms (entries land in the owner's Netlify dashboard; nothing is emailed by us). The 'drafted with AI' note stays."""
import io, re, zipfile
from .. import connections, settings, exec_hub as hub

F = connections.F
API = "https://api.netlify.com/api/v1"
LB_IP = "75.2.60.5"   # Netlify's documented apex load balancer
DOMAIN = re.compile(r"^(?=.{4,253}$)(?:[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?\.)+[a-z]{2,24}$")

def _t(c):
    j = hub.Http("publish_site", "live").req("GET", f"{API}/user", headers={"Authorization": f"Bearer {c['token']}"})
    return True, f"Netlify account {j.get('email') or j.get('full_name') or ''} connected".strip()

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

def bundle(m):
    """The downloadable zip, adapted for hosting: Netlify Forms instead of dead GET forms, live footer (AI note kept), no README."""
    from .. import sites
    src = zipfile.ZipFile(io.BytesIO(sites.zip_bytes(m))); out = io.BytesIO()
    with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as z:
        for n in src.namelist():
            if not n.endswith(".html"): continue
            h = src.read(n).decode()
            page = n[:-5] if n != "index.html" else m["pages"][0]
            h = re.sub(r'<form class="card" method="(?:get|post)" action="([^"]*)">',
                       lambda mm: f'<form class="card" method="post" action="{mm.group(1)}" name="{page}" data-netlify="true" netlify-honeypot="website"><input type="hidden" name="form-name" value="{page}">', h)
            h = h.replace("Preview, not live · form entries stay in your workspace, nothing is emailed · page drafted with AI", "Page drafted with AI")
            z.writestr(n, h)
    return out.getvalue()

def run_publish(h, p, ctx):
    m = _site(p.get("slug")); c = ctx["conn"]
    sid = settings.get(_key(ctx, m["slug"]), None)
    if not sid:
        name = re.sub(r"[^a-z0-9-]", "-", (p.get("name") or "").lower()).strip("-")[:50] or None
        j = h.req("POST", f"{API}/sites", headers=_H(c, ctx), json_body={**({"name": name} if name else {})})
        sid = j.get("id"); settings.put(_key(ctx, m["slug"]), sid, "agent")
    zb = bundle(m)
    d = h.req("POST", f"{API}/sites/{sid}/deploys", headers=_H(c, ctx, {"Content-Type": "application/zip"}), data=zb)
    url = d.get("ssl_url") or d.get("deploy_ssl_url") or d.get("url")
    return {"site_id": sid, "deploy_id": d.get("id"), "state": d.get("state"), "url": url, "pages": len(m["pages"]), "bytes": len(zb),
            "forms": "Form entries go to Forms in your Netlify dashboard."}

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
    return {"site_id": sid, "domain": dom, "dns": dns_for(dom, sub), "note": "Add these at your domain registrar. HTTPS is issued automatically once DNS resolves (can take up to 24h)."}

def practice(method, url, body):
    if method == "POST" and url.endswith("/sites"): return {"id": hub.fake_id("site"), "name": body.get("name") or "practice-site", "ssl_url": "https://practice-site.netlify.app"}
    if "/deploys" in url: return {"id": hub.fake_id("deploy"), "state": "uploaded", "ssl_url": "https://practice-site.netlify.app (practice, not published)"}
    if method == "PATCH": return {"name": "practice-site", "default_domain": "practice-site.netlify.app", "custom_domain": body.get("custom_domain")}
    return {}

hub.area("publish_site", "Netlify publishing", "netlify", {
    "publish": {"gate": "post", "run": run_publish, "describe": lambda p: f"Publish '{p.get('title') or 'your funnel'}' publicly on Netlify"},
    "domain": {"gate": "post", "run": run_domain, "describe": lambda p: f"Point {p.get('domain')} at '{p.get('title') or 'your funnel'}' on Netlify"},
}, practice, live_note="Publishes only to your Netlify account; DNS changes are yours to make at the registrar.", test=_t)

# ------------------------------------------------------------------ chat
def chat(X):
    R_PUB = re.compile(r"\b(?:publish|deploy|host|put|push|launch)\b[^?!\n]{0,30}\b(?:funnel|landing page|webinar page|vsl page|site|pages?)\b[^?!\n]{0,40}(?:\bnetlify\b|\blive\b|\bonline\b|\bpublic\b|\bweb\b)|"
                       r"\b(?:publish|deploy)\s+(?:my |the )?(?:funnel|site|landing page|webinar page|vsl page)\b", re.I)
    R_DOM = re.compile(r"\b(?:connect|point|use|set up|setup|add|attach|map)\b[^?!\n]{0,30}\b(?:custom )?domain\b|\bdomain\b[^?!\n]{0,20}\b(?:to|for|on)\b[^?!\n]{0,20}\b(?:funnel|site|page)|\b(?:connect|point|use|attach|map)\s+(?:my )?\S+\.[a-z]{2,}\S*\s+(?:to|for|on|with)\s+(?:my |the )?(?:funnel|site|landing page|webinar page|vsl page|pages?)\b", re.I)
    DOM_IN = re.compile(r"\b((?:[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?\.)+(?:com|co\.uk|uk|io|co|net|org|ai|app|dev|me|biz|info|online|site|store|shop|[a-z]{2}))\b", re.I)

    def _pick(user, t):
        from .. import sites
        mine = sites.mine(user)
        kind = "vsl" if re.search(r"\bvsl\b", t, re.I) else "webinar" if re.search(r"\bwebinar\b", t, re.I) else None
        mine = [s for s in mine if not kind or s["kind"] == kind]
        return mine[0] if mine else None

    def t_pub(turn, sid, c, user):
        if not X._owner_or_coach(turn, sid, user, "Publishing funnels"): return {"tool": "netlify_publish", "final": True}
        s = _pick(user, turn.user_text)
        if not s: turn.say("There's no built funnel to publish yet. Say 'build my webinar funnel' first, then 'publish my funnel to Netlify'."); return {"tool": "netlify_publish", "final": True}
        a = X.propose_and_report(turn, sid, user, "publish_site", "publish", {"slug": s["slug"], "title": s["title"]}, "Publish funnel",
                                 lambda a: f"Published under your standing permission. {X.mode_line('publish_site')}")
        return {"tool": "netlify_publish", "status": a["status"], "final": True}

    def t_dom(turn, sid, c, user):
        if not X._owner_or_coach(turn, sid, user, "Custom domains"): return {"tool": "netlify_domain", "final": True}
        m = DOM_IN.search(re.sub(r"\S+@\S+", "", turn.user_text)); s = _pick(user, turn.user_text)
        if not m: turn.say("Which domain? e.g. 'connect join.yourbrand.com to my funnel'."); return {"tool": "netlify_domain", "final": True}
        if not s: turn.say("Build and publish a funnel first, then I'll connect the domain."); return {"tool": "netlify_domain", "final": True}
        a = X.propose_and_report(turn, sid, user, "publish_site", "domain", {"slug": s["slug"], "title": s["title"], "domain": m.group(1).lower()}, "Custom domain",
                                 lambda a: f"Domain set under your standing permission. {X.mode_line('publish_site')}")
        return {"tool": "netlify_domain", "status": a["status"], "final": True}

    def fast(t, tid, user):
        if re.search(r"\b(?:what|how|why|should|can i|explain)\b", t, re.I) and "?" in t: return None
        if R_DOM.search(t) and DOM_IN.search(re.sub(r"\S+@\S+", "", t)): return {"action": "tools", "say": "", "calls": [{"tool": "netlify_domain"}]}, "fast"
        if R_PUB.search(t) and not re.search(r"\b(?:ads?|posts?|campaign|reel|tiktok|instagram|facebook)\b", t, re.I): return {"action": "tools", "say": "", "calls": [{"tool": "netlify_publish"}]}, "fast"
    X.add_area_chat({"netlify_publish": t_pub, "netlify_domain": t_dom}, "Netlify publishing", fast,
                    "- netlify_publish: publish the latest built funnel to the owner's Netlify (one-tap). args: none\n- netlify_domain: point a custom domain at the published funnel (one-tap). args: none")
