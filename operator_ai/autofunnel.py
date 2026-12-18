"""Autonomous funnel on an acquired domain (domains-v1).

run(user, brand, offer, niche, audience) does it all with no further prompting:
  domain_agent.acquire()  -> best available name, registered (SANDBOX registrar by default), sandbox DNS -> funnel host
  ground()                -> the funnel framework pulled from the course KB + SOPs (owner: cited; members: neutral, no names)
  sites.build()           -> the real funnel pages (VSL: watch/apply/confirm, webinar: register/confirm/replay/apply) in the house style
  attach + serve          -> live on staging at /d/<domain>/ and by Host header (sandbox), forms post into the workspace's lead pipeline
  bundle()                -> deployable static zip (HTML + netlify.toml + robots/sitemap), forms POST to the app's lead capture
  Netlify                 -> only ever as an approval card (publish_site area, gate 'post'); never auto-deployed.
Copy rules carried over from sites.py: AI-disclosed footer, no named people, no testimonials or income claims; the proof block is a clearly
marked placeholder."""
from __future__ import annotations
import io, json, re, time, zipfile
from . import config, domain_agent as da, name_scrub, sites, tenancy

PROOF_PLACEHOLDER = ('<section class="proof-ph" style="border:2px dashed #b45309;background:#fffbeb;padding:18px;border-radius:12px;margin:22px auto;max-width:760px">'
                     '<b>[Proof placeholder]</b> Add real, verified client results here before going live. No results, testimonials or earnings '
                     'figures have been written for you.</section>')
SANDBOX_BAR = ('<div style="background:#1e293b;color:#fde68a;font:600 13px system-ui;padding:8px 12px;text-align:center">SANDBOX DOMAIN: {d} '
               'was registered with the sandbox registrar (no money spent, not on the public internet). Staging preview.</div>')

QUERIES = {"vsl": ["VSL funnel structure video sales letter application page", "application funnel qualify book a call", "VSL hook problem mechanism offer"],
           "webinar": ["webinar funnel registration page show up rate", "webinar registration confirm page replay", "webinar pitch structure close"]}

def _is_owner(user):
    t = tenancy.current()
    return (not t or t.get("kind") == "owner") and (user or {}).get("role") in ("owner", None)

_FILLER = re.compile(r"\b(?:yeah|yo|bro|man|guys|um+|uh+|okay|ok|like|literally|gonna|wanna|kinda|right\?|you know|what's up|hey|lol|haha)\b", re.I)
def noise(text):
    """0 (clean written SOP prose) .. 1 (live Q&A chatter): filler-word density, question density and very short utterances."""
    t = text or ""; w = max(1, len(t.split()))
    filler = len(_FILLER.findall(t)) / w
    qs = t.count("?") / max(1, len(re.findall(r"[.!?]", t)))
    short = sum(len(x.split()) < 5 for x in re.split(r"[.!?\n]+", t) if x.strip()) / max(1, len([x for x in re.split(r"[.!?\n]+", t) if x.strip()]))
    return min(1.0, filler * 6 + qs * 0.4 + short * 0.4)
def source_of(path):
    p = str(path or "")
    if p.startswith(str(config.SOPS_DIR)): return "sop"
    if p.startswith(str(config.TRANSCRIPTS_DIR)) or p.startswith(str(config.COURSE_DIR) + "/"): return "course"
    return "kajabi"
SOURCE_WEIGHT = {"sop": 1.35, "course": 1.1, "kajabi": 0.8}   # clean written method first, live-call Q&A last
def rank_score(bm25, g):
    """Grounding rank: BM25 x source weight x (1 - noise penalty). Kajabi live-call chatter only wins when nothing cleaner matches."""
    q = 0.6 if g("quality") == "garbled" else 0.85 if g("quality") == "partial" else 1.0
    return float(bm25 or 0) * SOURCE_WEIGHT.get(source_of(g("path")), 0.8) * q * (1 - 0.6 * noise(g("text")))

def _cite_path(p):
    """The name an owner citation shows: store-relative, or just the file name when the file is outside the store view. Never a server path."""
    from pathlib import Path
    from . import knowledge_store
    return knowledge_store.display_path(p, outside_view=Path(p).name)

def ground(kind, owner=True, k=4):
    """Course KB + SOP grounding for the funnel. Owner view: cited (title, path:lines). Member view: neutral 'built-in guide' labels, names scrubbed."""
    out, seen = [], set()
    try:
        from . import index
        ix = index.get_index()
    except Exception as e:
        return [], f"knowledge base not available: {e}"
    from . import kb_sources as _kb
    roots = (str(config.TRANSCRIPTS_DIR), str(config.SOPS_DIR), str(config.COURSE_DIR) + "/", str(_kb.read_root() / "kajabi") + "/")
    roots = tuple(dict.fromkeys(roots))   # course transcripts (incl. the Kajabi course corpus) + SOPs only, never third-party reference material
    for q in QUERIES.get(kind, QUERIES["vsl"]):
        try: hits = ix.search(q, k=40)
        except Exception: hits = []
        ranked = []
        for h in hits:
            ch = h.get("chunk") if isinstance(h, dict) else h
            g = (lambda k, ch=ch: ch.get(k)) if isinstance(ch, dict) else (lambda k, ch=ch: getattr(ch, k, None))
            if not str(g("path") or "").startswith(roots): continue   # course transcripts + SOPs only
            ranked.append((rank_score(h.get("score", 0) if isinstance(h, dict) else 0, g), g))
        ranked.sort(key=lambda x: -x[0])
        per = 0
        for _, g in ranked:
            if g("id") in seen: continue
            seen.add(g("id")); per += 1
            txt = re.sub(r"\s+", " ", g("text") or "")[:260]
            row = {"query": q, "kind": g("kind"), "source": source_of(g("path")), "excerpt": txt}
            if owner: row.update(title=g("title"), path=_cite_path(g("path")), lines=f"{g('line_start')}-{g('line_end')}")
            else:
                from . import agent
                row.update(title=name_scrub.scrub(g("method_label") or "Built-in guide"), excerpt=name_scrub.scrub(agent.client_net(agent.safe(txt))))
            out.append(row)
            if len(out) >= 8: return out, "ok"
            if per >= 3: break
    return out, "ok" if out else "no matching course/SOP passages"

def pick_kind(offer, niche=""):
    return "webinar" if re.search(r"webinar|masterclass|live training|workshop|challenge", f"{offer} {niche}", re.I) else "vsl"

def brief(brand, offer, niche, audience, kind, grounding):
    """The document the funnel builder's copywriter reads: facts + a copy brief + the course framework, not finished copy.
    (Spot checks on 1 Nov showed a templated brief gets parroted word for word on every niche, so this gives the model the
    audience and the job, and leaves the words to it.) Structure follows the course framework (problem -> mechanism -> qualify -> call); no claims."""
    who = audience or (f"{niche} business owners" if niche else "the people this offer is for")
    flow = ("webinar: free registration page -> confirmation -> replay -> application for a call" if kind == "webinar"
            else "VSL: watch page (video + headline) -> short application -> confirmation")
    lines = [f"# {brand}: {offer or 'offer'}", "",
             f"- Brand: {brand}", f"- Offer: {offer or brand}", f"- Market: {niche or 'not given'}", f"- Audience: {who}", f"- Funnel: {flow}", "",
             "## Copy brief (write fresh, specific copy for this audience; do not copy these instructions onto the page)",
             f"- Headline: the specific result {who} want from {offer or brand}, in their own words. No hype, no numbers, no promises.",
             f"- Sub: the real problem {who} have today and why the usual fixes in {niche or 'this market'} don't stick.",
             f"- Bullets: 4 concrete things {who} learn or get, specific to {niche or 'their situation'} (name the actual topics, not 'a step-by-step plan').",
             f"- For who: 3 specific signs someone is a fit (their situation, not their mindset).",
             "- Application questions: 4 that qualify fit and readiness (situation, what they tried, goal, timing). No budget or income questions.",
             ("- The registration page offers a free live training; the application only comes after the replay." if kind == "webinar" else
              "- The application is short and the call is free with no obligation."),
             "- Proof: none is available yet. Do not write results, testimonials, client counts, guarantees or dates.", ""]
    if grounding:
        lines += ["## Framework notes (internal, from the course material; method only)"] + [f"- {name_scrub.scrub(g['excerpt'])[:200]}" for g in grounding[:4]]
    return "\n".join(lines)

def run(user, brand, offer="", niche="", audience="", kind=None, registrar=None, checker=None, thread_id=None, price_lookup=True):
    t0 = time.time(); tid = sites._tid(); kind = kind or pick_kind(offer, niche)
    acq = da.acquire(brand, offer, niche, tenant=tid, username=(user or {}).get("username"), user=user, registrar=registrar, checker=checker,
                     thread_id=thread_id, price_lookup=price_lookup)
    if not acq.get("ok"): return {"ok": False, "stage": "domain", **acq}
    d = acq["domain"]; owner = _is_owner(user)
    g, gnote = ground(kind, owner=owner)
    md = brief(brand, offer, niche, audience, kind, g)
    lock = {k: v for k, v in (("brand", brand), ("offer", offer)) if v}
    site = sites.build(kind, user, md, title=f"{brand}: {offer}".strip(": ")[:80], thread_id=thread_id, lock=lock, ask=f"for {brand}")
    slug = site["slug"]
    m = sites._meta(slug); m["domain_funnel"] = {"domain": d, "sandbox": acq["sandbox"], "brand": brand, "offer": offer, "niche": niche,
                                                "grounding": g if owner else [{"title": x["title"]} for x in g], "built": time.time()}
    with sites._LOCK: (sites.root() / slug / "site.json").write_text(json.dumps(m))
    if acq["registration"].get("status") == "registered": da.attach(d, slug)
    da.event(d, "funnel_built", f"{kind} {slug} grounded on {len(g)} passages")
    return {"ok": True, "domain": d, "sandbox": acq["sandbox"], "kind": kind, "slug": slug, "pages": m["pages"], "acquisition": acq,
            "grounding": g, "grounding_note": gnote, "urls": {p: f"/d/{d}/{p}" for p in m["pages"]}, "bundle": f"/api/mbang/domains/{d}/bundle",
            "netlify": "Ask me to publish it to Netlify: that files an approval card first (nothing deploys on its own).", "seconds": round(time.time() - t0, 1)}

# ------------------------------------------------------------------ serving + bundle
def page_html(m, page, act, sandbox_bar=True, draft=True):
    h = sites.finish(m, sites.render(m["kind"], page, m["copy"], act))
    if draft and not m.get("published") and page == m["pages"][0] and "proof-ph" not in h:
        h = h.replace("<footer", PROOF_PLACEHOLDER + "<footer", 1) if "<footer" in h else h.replace("</body>", PROOF_PLACEHOLDER + "</body>", 1)
    if sandbox_bar and (m.get("domain_funnel") or {}).get("sandbox"):
        h = re.sub(r"(<body[^>]*>)", lambda x: x.group(1) + SANDBOX_BAR.format(d=m["domain_funnel"]["domain"]), h, count=1)
    return h

def bundle(m, app_base, publish_gate=None):
    """Deployable static bundle: index.html (= first page) + one .html per page, forms POST to the app's lead capture.
    Package 55: robots / canonical / sitemap only agree on 'index' behind the publishing gate (publish_gate=True, or the site already
    published through its approval path). Until then the pages keep their noindex meta, robots.txt disallows and there is no sitemap:
    a sitemap that lists noindex pages is a contradiction crawlers resolve against you, and a sandbox domain is not a live site."""
    d = (m.get("domain_funnel") or {}).get("domain") or m["slug"]; buf = io.BytesIO(); app_base = app_base.rstrip("/")
    gate = bool(m.get("published")) if publish_gate is None else bool(publish_gate)
    from . import local_seo
    paths = [f"/{p}.html" for p in m["pages"]]
    pol = local_seo.production_policy(d, paths, gate)
    act = lambda p: f"{app_base}/s/{m['slug']}/submit" if p == "submit" else f"{p}.html"
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as z:
        for i, p in enumerate(m["pages"]):
            h = local_seo.apply_indexability(page_html(m, p, act, sandbox_bar=False, draft=not gate and bool((m.get("domain_funnel") or {}).get("sandbox"))), pol["canonical"].get(f"/{p}.html"), gate)
            z.writestr(f"{p}.html", h)
            if i == 0: z.writestr("index.html", h)
        z.writestr("robots.txt", pol["robots"])
        if pol["sitemap"]: z.writestr("sitemap.xml", pol["sitemap"])
        z.writestr("netlify.toml", '[build]\n  publish = "."\n\n[[headers]]\n  for = "/*"\n  [headers.values]\n    X-Frame-Options = "DENY"\n')
        z.writestr("README.txt", f"Funnel for {d} ({m['kind']}). Pages drafted with AI; review every line before going live.\n"
                   f"Forms POST to {app_base}/s/{m['slug']}/submit (your workspace lead pipeline).\n"
                   "Use only verified client results with permission.\n"
                   + ("Indexing: pages are noindex, robots.txt disallows and there is no sitemap until you approve publishing (then all three switch together).\n" if not gate else
                      "Indexing: approved for publishing; pages carry index + canonical, robots.txt allows and sitemap.xml lists the same URLs.\n")
                   + ("SANDBOX domain: not registered for real. Buy it (approval card) or use your own before deploying.\n" if (m.get('domain_funnel') or {}).get('sandbox') else ""))
    return buf.getvalue()

# ------------------------------------------------------------------ lead capture (called from sites.site_submit)
def capture_lead(m, page, fields, answers):
    """Every funnel form submission also lands in the workspace's lead pipeline (leads table), in the site's own tenant DB."""
    from . import db
    name = (fields.get("name") or fields.get("first_name") or fields.get("full_name") or "").strip()[:120] or None
    email = (fields.get("email") or "").strip()[:200] or None
    if not (name or email): return None
    src = f"funnel:{((m.get('domain_funnel') or {}).get('domain') or m['slug'])}" + (" (sandbox domain)" if (m.get("domain_funnel") or {}).get("sandbox") else "")
    msg = "; ".join(f"{k}: {v}" for k, v in fields.items() if k not in ("name", "email", "first_name", "full_name") and v)[:2000]
    def ins():
        r = db.x("INSERT INTO leads(name,email,source,message,answers,status,created,demo) VALUES(?,?,?,?,?,'new',?,0)",
                 (name, email, src[:120], msg, json.dumps(answers or []), time.time()))
        from . import funnel_delivery
        funnel_delivery.capture(m, r)
        if m.get("username"):   # t214: the page's owner gets a bell ping in the app for every new lead / booking request (in-app only, nothing leaves the app)
            try:
                from . import notifications
                notifications.add(m["username"], f"New lead from your {'booking' if re.search(r'book', str(page), re.I) else str(page) or 'funnel'} page: {name or email}", "#/leads", kind="lead")
            except Exception: pass
        try:   # t215u: the lead joins the member's follow-up system (step 1 drafted into the approval queue, nothing sent)
            from . import growth_systems
            growth_systems.on_new_lead(r, name, email, (fields.get("phone") or "")[:30], src[:120])
        except Exception: pass
        try:   # Auto-dial: an explicit call-consent tick (or "call me") is recorded with its source; never fails the form
            from . import auto_dial
            where = "webinar:" + str(m["webinar"]) if m.get("webinar") else src[:80]
            auto_dial.capture(fields, "booking" if (fields.get("when") or re.search(r"book", str(page), re.I)) else "form", where)
        except Exception: pass
        return r
    tid = m.get("tenant") or "main"; cur = tenancy.current()
    if cur and cur.get("id") == tid: return ins()
    try:
        with tenancy.use(tid): return ins()
    except Exception:
        return ins() if tid == "main" else None
