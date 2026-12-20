"""Direct-response ad design system for the in-house ad builder (v2).

Layouts are modelled on the *structure* of the live winning Ad Library ads the researcher found (hook type, angle,
visual style), never their words or images. Imagery is the person's own uploads (logo, headshot, photos) when given,
otherwise abstract art and a product-style mockup of their own programme drawn locally in CSS/SVG. Never stock people
presented as customers, never proof, numbers or income claims. Brand colours come from their website when we can read it.
"""
import base64, colorsys, hashlib, html as _h, json, os, re, time
from collections import Counter
from pathlib import Path

LAYOUTS = ("mockup", "callout", "steps", "founder")
LAYOUT_NAMES = {"mockup": "Hook + programme mockup", "callout": "Pain call-out · old way vs new way",
                "steps": "3-step mechanism", "founder": "Founder note"}
DEFAULT = {"ink": "#101218", "paper": "#f6f3ec", "accent": "#ff5a1f", "accent2": "#ffc94d", "source": "default"}
E = lambda s: _h.escape(str(s or ""), quote=True)

def _cta_href(c):
    from . import cta_dest
    return cta_dest.html_href(explicit=(c or {}).get("cta_url") or (c or {}).get("url"))

# ---------------------------------------------------------------- colour
def _rgb(hx):
    hx = hx.lstrip("#")
    if len(hx) == 3: hx = "".join(ch * 2 for ch in hx)
    return tuple(int(hx[i:i + 2], 16) / 255 for i in (0, 2, 4))
def _hex(rgb): return "#" + "".join(f"{max(0, min(255, round(v * 255))):02x}" for v in rgb)
def lum(hx):
    f = lambda v: v / 12.92 if v <= 0.03928 else ((v + 0.055) / 1.055) ** 2.4
    r, g, b = (f(v) for v in _rgb(hx)); return 0.2126 * r + 0.7152 * g + 0.0722 * b
def contrast(a, b):
    la, lb = sorted((lum(a), lum(b)), reverse=True); return (la + 0.05) / (lb + 0.05)
def on(bg, ink="#101218"): return "#ffffff" if contrast(bg, "#ffffff") >= contrast(bg, ink) else ink
def shade(hx, l=None, s=None):
    h, ll, ss = colorsys.rgb_to_hls(*_rgb(hx)); return _hex(colorsys.hls_to_rgb(h, ll if l is None else l, ss if s is None else s))

_HEX = re.compile(r"#(?:[0-9a-fA-F]{6}|[0-9a-fA-F]{3})\b")
def brand_from_html(html, css=""):
    """Pick an accent (and a dark ink) from a page: theme-color / brand CSS variables first, then the most used saturated colour."""
    txt = (html or "") + "\n" + (css or "")
    pri = []
    m = re.search(r'<meta[^>]+name=["\']theme-color["\'][^>]+content=["\'](#[0-9a-fA-F]{3,6})', html or "", re.I) \
        or re.search(r'<meta[^>]+content=["\'](#[0-9a-fA-F]{3,6})["\'][^>]+name=["\']theme-color', html or "", re.I)
    if m: pri.append(m.group(1))
    pri += re.findall(r"--(?:brand|primary|accent|color-primary|main)[\w-]*\s*:\s*(#[0-9a-fA-F]{3,6})\b", txt, re.I)
    cnt = Counter(h.lower() if len(h) == 7 else "#" + "".join(c * 2 for c in h[1:]).lower() for h in _HEX.findall(txt))
    def sat(hx):
        h, l, s = colorsys.rgb_to_hls(*_rgb(hx)); return s >= 0.35 and 0.18 <= l <= 0.78
    cands = [c for c in pri if sat(c)] + [c for c, _ in cnt.most_common(40) if sat(c)]
    if not cands: return None
    acc = cands[0] if len(cands[0]) == 7 else _hex(_rgb(cands[0]))
    acc2 = next((c for c in cands[1:] if abs(colorsys.rgb_to_hls(*_rgb(c))[0] - colorsys.rgb_to_hls(*_rgb(acc))[0]) > 0.08), None)
    dark = next((c for c, _ in cnt.most_common(40) if lum(c) < 0.03), None)
    return {"accent": acc, "accent2": acc2 or shade(acc, l=0.72), "ink": dark or DEFAULT["ink"]}

def _kit_dir():
    from .agent_memory import scope_dir
    d = scope_dir("brand_kit"); d.mkdir(parents=True, exist_ok=True); return d

def site_colours(url, fetch=None, max_age=7 * 86400):
    """Brand colours from the person's own website (cached a week per workspace). Guarded GET only; None if unreadable."""
    url = (url or "").strip()
    if not url: return None
    if re.match(r"(?i)[a-z][a-z0-9+.\-]*:(?!\d)", url) and not re.match(r"(?i)https?://", url): return None   # file:, ftp:, data: ... are never fetched (review of 5f971863, item 12)
    if not re.match(r"(?i)https?://", url): url = "https://" + url
    p = _kit_dir() / "site_colours.json"
    try:
        c = json.loads(p.read_text())
        if c.get("url") == url and time.time() - c.get("at", 0) < max_age: return c.get("kit")
    except Exception: pass
    if fetch is None:
        if os.environ.get("OPERATOR_BRAND_FETCH", "1") == "0" or os.environ.get("PYTEST_CURRENT_TEST"): return None
        from . import browser_service as B
        def fetch(u):
            r = B._get(u, max_bytes=600_000, timeout=8); html = r.get("text") or ""
            css = ""
            for href in re.findall(r'<link[^>]+rel=["\']stylesheet["\'][^>]+href=["\']([^"\']+)', html, re.I)[:2]:
                try:
                    import urllib.parse as up; css += (B._get(up.urljoin(r.get("final_url") or u, href), max_bytes=400_000, timeout=6).get("text") or "")
                except Exception: pass
            return html, css
    kit = None
    try:
        html, css = fetch(url); kit = brand_from_html(html, css)
        if kit: kit["source"] = "website"
    except Exception: kit = None
    try: p.write_text(json.dumps({"url": url, "at": time.time(), "kit": kit}))
    except Exception: pass
    return kit

# ---------------------------------------------------------------- the person's own images
_LOGO = re.compile(r"\blogo|wordmark|brand ?mark|icon\b", re.I)
_FACE = re.compile(r"head ?shot|portrait|selfie|profile|\bme\b|founder|face|smiling|a (?:man|woman|person)\b", re.I)
def _uri(path):
    ext = Path(path).suffix.lower().lstrip("."); mime = {"jpg": "jpeg"}.get(ext, ext)
    return f"data:image/{mime};base64," + base64.b64encode(Path(path).read_bytes()).decode()

def logo_tone(path):
    """'light' or 'dark': the average brightness of a logo's visible pixels, so it gets a contrasting chip when needed."""
    try:
        from PIL import Image
        im = Image.open(path).convert("RGBA"); im.thumbnail((96, 96))
        px = [(r, g, b) for r, g, b, a in im.getdata() if a > 128]
        if not px: return None
        if len(px) > 0.95 * im.width * im.height: return None   # opaque logo carries its own background
        l = sum(0.2126 * r + 0.7152 * g + 0.0722 * b for r, g, b in px) / len(px) / 255
        return "light" if l > 0.6 else "dark" if l < 0.4 else None
    except Exception: return None

def assets(user):
    """The newest logo / headshot / photo the person uploaded themselves (data URIs). Empty dict if none."""
    out = {}
    if not user: return out
    from . import brand_kit as BK
    subject, _ = BK.active_subject(user)
    try:   # upgrade round A: files the member put in their brand kit (and said what they are) come before the guess from chat uploads
        if BK.enabled():
            for a in BK.images(user if isinstance(user, str) else (user or {}).get("username"), subject):
                role = "logo" if a["role"] == "logo" else "headshot" if a["role"] == "headshot" else "photo" if a["role"] in ("photo", "product", "process", "setting") else None
                if role and role not in out and a.get("source") == "upload" and (a.get("bytes") or 0) <= 6_000_000:
                    fp = BK.asset_path(user if isinstance(user, str) else (user or {}).get("username"), a["id"])
                    if fp:
                        out[role] = _uri(fp)
                        if role == "logo": out["logo_tone"] = logo_tone(fp)
    except Exception: pass
    if subject != "me": return out
    try:
        from . import uploads as U
        d = U._dir(user); metas = []
        for j in sorted(d.glob("*.json"), key=lambda x: x.stat().st_mtime, reverse=True)[:40]:
            try: m = json.loads(j.read_text())
            except Exception: continue
            if m.get("kind") != "image" or (m.get("bytes") or 0) > 6_000_000: continue
            fp = U.file_path(user, m.get("id"))
            if fp and Path(fp).exists(): metas.append((m, fp))
        for m, fp in metas:
            name, text = m.get("name") or "", (m.get("text") or "")[:600]
            role = "logo" if _LOGO.search(name) or re.search(r"\blogo\b", text, re.I) else "headshot" if _FACE.search(name) or _FACE.search(text) else "photo"
            if role not in out:
                out[role] = _uri(fp)
                if role == "logo": out["logo_tone"] = logo_tone(fp)
    except Exception: return {}
    return out

def kit(user=None, profile=None, fetch=None):
    """Palette + images + business name for this person's ads."""
    prof = profile
    if prof is None:
        try:
            from . import member_context as _mc; prof = _mc.profile(user or "-")   # P9 #13
        except Exception: prof = {}
    from . import member_context
    k = dict(DEFAULT, client=bool(member_context.FOR_CLIENT.get()))
    site = site_colours(str(prof.get("website") or ""), fetch=fetch) if prof.get("website") else None
    if site: k.update({x: site[x] for x in ("accent", "accent2", "ink") if site.get(x)}); k["source"] = "website"
    k["name"] = str(prof.get("business_name") or "")[:40]
    k["images"] = assets(user)
    try:   # design-variety: the member's own design system (fonts, palette, ad style) so their ads match their pages and differ from others'
        un = (user or {}).get("username") if isinstance(user, dict) else (str(user) if user else "")
        if un:
            from . import design_system as DS
            t = DS.for_member(un, prof)
            k.update({"style": t.get("ad_style"), "head_font": t["head_font"], "body_font": t["body_font"], "head_weight": t["head_weight"], "font": DS.FONTS[t["head_font"]]})
            if k.get("source") != "website":
                dark = t.get("mode") == "dark"
                k.update({"accent": t["accent"], "accent2": t["accent2"], "ink": t["paper"] if dark else t["ink"], "paper": t["ink"] if dark else t["paper"], "source": "member"})
    except Exception: pass
    return k

_FONT_URI = {}
def _font_uri(fid):
    """Self-hosted OFL font as a data: URI (ads render from set_content, so no file or network fetch)."""
    if fid not in _FONT_URI:
        f = Path(__file__).parent / "static" / "fonts" / f"{fid}.woff2"
        _FONT_URI[fid] = ("data:font/woff2;base64," + base64.b64encode(f.read_bytes()).decode()) if re.fullmatch(r"[a-z0-9]+", fid or "") and f.is_file() else ""
    return _FONT_URI[fid]

AD_STYLE_CSS = {   # per-member ad creative style (design_system.AD_STYLES); colours stay the AA-checked kit ones
    "bold-type": "h1{text-transform:uppercase;letter-spacing:-.005em!important}.btn{border-radius:6px}.cta{border-radius:10px}.pill{border-radius:4px;text-transform:uppercase;letter-spacing:.1em}",
    "editorial": "h1{font-weight:500!important;letter-spacing:-.02em!important}h1 em{font-style:italic}.btn{box-shadow:none;border-radius:4px}.cta{border-radius:6px}",
    "minimal-frame": ".ad:after{content:'';position:absolute;inset:26px;border:2px solid var(--accent);border-radius:4px;z-index:6;pointer-events:none;opacity:.6}.btn{box-shadow:none;border-radius:4px}",
    "sticker": "h1 em{background:var(--stk);color:var(--stk-ink)!important;padding:0 .14em;border-radius:.14em;box-decoration-break:clone;-webkit-box-decoration-break:clone}.pill{transform:rotate(-3deg)}",
    "soft-round": ".cta{border-radius:56px}.btn{border-radius:999px}.pill{border-radius:999px}.row,.player{border-radius:8cqw}",
    "underline": "h1 em{text-decoration:underline;text-decoration-thickness:.09em;text-underline-offset:.1em}.btn{border-radius:0;box-shadow:none;text-decoration:underline;text-underline-offset:.18em}",
}
def style_css(k):
    """The member's fonts + ad style as a CSS layer on top of the layout CSS."""
    if not (k.get("style") or k.get("head_font")): return ""
    out = []
    for role, fid in (("hf", k.get("head_font")), ("bf", k.get("body_font"))):
        u = _font_uri(fid) if fid else ""
        if u: out.append(f"@font-face{{font-family:'mb-{role}';src:url({u}) format('woff2');font-weight:300 900}}")
    if k.get("head_font"): out.append(f".ad h1,.ad h1 *,.ad h2,.ad h2 *,.fd .q,.fd .q *{{font-family:'mb-hf','Bricolage Grotesque',sans-serif!important;font-weight:{k.get('head_weight') or 800}}}")
    if k.get("body_font"): out.append(".ad :where(*:not(h1,h2,em,.q,.mark)){font-family:'mb-bf','DM Sans',sans-serif!important}")
    stk = next((x for x in (k.get("accent2"), shade(k.get("accent", "#ff5a1f"), l=.8)) if x and contrast(x, k.get("ink", "#101218")) >= 4.5), "#ffffff")
    out.append(f":root{{--stk:{stk};--stk-ink:{k.get('ink', '#101218')}}}" + AD_STYLE_CSS.get(k.get("style") or "", ""))
    return "".join(out)

# ---------------------------------------------------------------- research -> layout order
def research_order(res=None):
    """Rank the layouts by what the live winners in this market do (structure only). -> (order, note)."""
    if res is None:
        try:
            from . import ad_research; res = ad_research.latest()
        except Exception: res = None
    ws = [w for w in ((res or {}).get("winners") or []) if isinstance(w, dict) and w.get("structure")]
    score = Counter({"mockup": 1.0, "callout": 0.9, "steps": 0.8, "founder": 0.7})
    if not ws: return list(LAYOUTS), ""
    hooks, angles = Counter(), Counter()
    for w in ws:
        st = w["structure"]; ht, an, vs = st.get("hook_type", ""), st.get("angle", ""), st.get("visual_style", "")
        hooks[ht] += 1; angles[an] += 1
        if ht in ("question", "call-out", "contrarian") or an in ("pain / problem", "objection-busting"): score["callout"] += 2
        if ht in ("how-to", "list") or an == "mechanism / method": score["steps"] += 2
        if ht == "story" or "founder" in vs or "first-person" in vs: score["founder"] += 2
        if ht in ("offer-led", "bold statement") or an in ("direct offer", "aspiration / outcome") or "clean single image" in vs: score["mockup"] += 2
    order = [l for l, _ in score.most_common()]
    top = ", ".join(f"{n} {k}" for k, n in hooks.most_common(2) if k)
    return order, f"Layouts ranked on the structure of {len(ws)} live winning ads in your market ({top} hooks). Structure only, nothing copied."

# ---------------------------------------------------------------- art (all drawn locally)
def _grain(op=0.10):
    svg = ("<svg xmlns='http://www.w3.org/2000/svg' width='300' height='300'><filter id='n'><feTurbulence type='fractalNoise' baseFrequency='.9' numOctaves='2' stitchTiles='stitch'/>"
           "<feColorMatrix values='0 0 0 0 0  0 0 0 0 0  0 0 0 0 0  0 0 0 .55 0'/></filter><rect width='100%' height='100%' filter='url(%23n)'/></svg>")
    return f"<div class='grain' style=\"opacity:{op};background-image:url(&quot;data:image/svg+xml;utf8,{svg}&quot;)\"></div>"

def _mesh(k, dark=True):
    a, b = k["accent"], k["accent2"]; base = k["ink"] if dark else k["paper"]
    return (f"<div class='mesh' style=\"background:radial-gradient(60% 50% at 85% 10%, {a}cc 0%, transparent 60%),"
            f"radial-gradient(55% 45% at 5% 95%, {b}99 0%, transparent 65%),radial-gradient(40% 35% at 70% 80%, {shade(a, l=.35)}aa 0%, transparent 70%),{base}\"></div>"
            "<svg class='arcs' viewBox='0 0 100 100' preserveAspectRatio='xMidYMid slice'>"
            + "".join(f"<circle cx='92' cy='8' r='{r}' fill='none' stroke='rgba(255,255,255,{.10 if dark else .0})' stroke-width='.18'/>" for r in (14, 24, 34, 44, 54))
            + "</svg>" + _grain(0.14 if dark else 0.08))

def _mark(k, c, light=True):
    img = (k.get("images") or {}).get("logo")
    if img:
        tone = (k.get("images") or {}).get("logo_tone")   # 'light' logo needs a dark ground and vice versa
        chip = (tone == "light" and not light) or (tone == "dark" and light)
        bg = k["ink"] if tone == "light" else "#ffffff"
        return f"<div class='logo' style='{f'background:{bg};padding:12px 18px;border-radius:16px' if chip else ''}'><img src='{img}' alt=''></div>"
    name = brand_name(k, c)
    return f"<div class='word {'lt' if light else 'dk'}'><span class='dot'></span>{E(name)}</div>" if name else ""

GENERIC = re.compile(r"^\s*(?:the|our|my|your)?\s*(?:programme|program|course|offer|coaching|business|company|brand)?\s*$", re.I)

def brand_name(k, c):
    """The business name, else the offer name; never a placeholder like 'the programme'."""
    for x in (k.get("name"), c.get("offer")):
        if x and not GENERIC.match(str(x)): return str(x)
    return ""

def _orb(k, tall=False, square=False):
    """Abstract hero art for when there's no photo: a lit glass sphere with orbit rings in the brand colours. No people."""
    a, b = k["accent"], k["accent2"]; top = 14 if tall else 6; size = 64 if tall else 50 if not square else 44
    return (f"<svg style='position:absolute;right:-8%;top:{top}%;width:{size + 30}%;z-index:1' viewBox='0 0 200 200'>"
            f"<defs><radialGradient id='g' cx='35%' cy='30%' r='75%'><stop offset='0' stop-color='#fff' stop-opacity='.95'/><stop offset='.18' stop-color='{b}'/>"
            f"<stop offset='.6' stop-color='{a}'/><stop offset='1' stop-color='{shade(a, l=.12)}'/></radialGradient>"
            f"<radialGradient id='h' cx='50%' cy='50%' r='50%'><stop offset='.6' stop-color='{a}' stop-opacity='.35'/><stop offset='1' stop-color='{a}' stop-opacity='0'/></radialGradient></defs>"
            f"<circle cx='100' cy='100' r='98' fill='url(#h)'/>"
            f"<ellipse cx='100' cy='100' rx='96' ry='30' fill='none' stroke='{b}' stroke-opacity='.45' stroke-width='.8' transform='rotate(-18 100 100)'/>"
            f"<circle cx='100' cy='100' r='58' fill='url(#g)'/>"
            f"<ellipse cx='100' cy='100' rx='80' ry='22' fill='none' stroke='#fff' stroke-opacity='.35' stroke-width='.6' transform='rotate(-18 100 100)' stroke-dasharray='120 400'/>"
            f"<circle cx='176' cy='78' r='4' fill='{b}'/></svg>")

def _phone(k, c):
    """A product-style mockup of their own programme: module list from their bullets. No numbers, no results, no people."""
    a = k["accent"]; rows = (c.get("steps") or [])[:3]
    items = "".join(f"<div class='row'><span class='ck' style='background:{a};color:{on(a)}'>✓</span><div><b>{E(s.get('t'))}</b><i>{E(s.get('d'))}</i></div></div>" for s in rows)
    return (f"<div class='device'><div class='frame'><div class='notch'></div><div class='scr'>"
            f"<div class='apphd'><span class='appdot' style='background:{a}'></span>{E(brand_name(k, c) or c.get('eyebrow') or '')}</div>"
            f"<div class='player' style='background:linear-gradient(135deg,{shade(a, l=.30)},{k['ink']})'><span class='play' style='background:{a};color:{on(a)}'>▶</span><em>Module 1</em></div>"
            f"{items}<div class='appbtn' style='background:{a};color:{on(a)}'>{E(c.get('cta'))}</div></div></div></div>")

def _short(t, n):
    t = str(t or "")
    return t if len(t) <= n else t[:n].rsplit(" ", 1)[0].rstrip(",;:-") + "…"

# ---------------------------------------------------------------- headline helpers
def _hl(c, cls="fit", mn=40, mx=170):
    words = (c.get("headline") or "").split(); hi = set((c.get("highlight") or "").lower().split())
    inner = " ".join(f"<em>{E(w)}</em>" if re.sub(r"\W", "", w.lower()) in {re.sub(r"\W", "", h) for h in hi} else E(w) for w in words)
    return f"<h1 class='{cls}' data-min='{mn}' data-max='{mx}'><span class='in'>{inner}</span></h1>"

CSS = """
*{box-sizing:border-box;margin:0;padding:0}html,body{width:var(--w);height:var(--h);overflow:hidden}
.ad{position:relative;width:var(--w);height:var(--h);overflow:hidden;font-family:'DM Sans','Inter',sans-serif;color:var(--ink);background:var(--paper)}
.mesh,.arcs,.grain,.photo,.shade{position:absolute;inset:0;width:100%;height:100%}.grain{mix-blend-mode:overlay;pointer-events:none;z-index:5}
.safe{position:absolute;inset:var(--pt) var(--px) var(--pb) var(--px);display:flex;flex-direction:column;z-index:3}
.fit{overflow:hidden;min-height:0}.fit .in{display:block;padding-bottom:.1em}
h1{font-family:'Bricolage Grotesque','Archivo Black',sans-serif;font-weight:800;letter-spacing:-.035em;line-height:1}
h1 em{font-style:normal;color:var(--hil);position:relative;white-space:nowrap}
.pill{align-self:flex-start;font:600 26px/1 'DM Sans';letter-spacing:.02em;padding:14px 22px;border-radius:999px}
.logo img{max-height:64px;max-width:260px;object-fit:contain;display:block}
.word{font:700 30px/1 'DM Sans';display:flex;align-items:center;gap:12px;letter-spacing:-.01em}.word .dot{width:16px;height:16px;border-radius:50%;background:var(--accent)}
.word.lt{color:#fff}.word.dk{color:var(--ink)}
.top{display:flex;justify-content:space-between;align-items:center;gap:20px}
.cta{display:flex;align-items:center;justify-content:space-between;gap:24px;border-radius:28px;padding:26px 30px}
.cta .o{font:700 30px/1.1 'DM Sans';letter-spacing:-.01em}.cta .o small{display:block;font:500 22px/1.3 'DM Sans';opacity:.75;margin-top:6px}
.btn{font:700 30px/1 'DM Sans';padding:24px 34px;border-radius:999px;white-space:nowrap;box-shadow:0 10px 30px rgba(0,0,0,.25)}
.btn:after{content:'  →'}
.sub{font:500 32px/1.35 'DM Sans';opacity:.88}
.disc{font:500 17px/1.2 'DM Sans';opacity:.55;letter-spacing:.02em}
/* phone mockup: sized by its own width (cqw) so it scales into any slot */
.device{position:relative;width:var(--pw);aspect-ratio:9/18.5;transform:rotate(-6deg);container-type:inline-size}
.frame{position:absolute;inset:0;border-radius:14cqw;background:#0b0c10;padding:4cqw;box-shadow:0 50px 90px rgba(0,0,0,.45),0 0 0 2px rgba(255,255,255,.08) inset}
.notch{position:absolute;top:6.5cqw;left:50%;transform:translateX(-50%);width:28%;height:7cqw;border-radius:5cqw;background:#000;z-index:2}
.scr{height:100%;border-radius:11cqw;background:#fbfaf7;overflow:hidden;padding:17cqw 5.5cqw 5.5cqw;display:flex;flex-direction:column;gap:3.8cqw;color:#14161c}
.apphd{font:700 6.8cqw/1.1 'DM Sans';display:flex;gap:2.5cqw;align-items:center}.appdot{width:3.5cqw;height:3.5cqw;border-radius:1cqw;flex:none}
.player{border-radius:5.5cqw;aspect-ratio:16/10;display:flex;align-items:center;justify-content:center;position:relative;flex:none}
.player em{position:absolute;left:4cqw;bottom:3cqw;font:600 4.6cqw 'DM Sans';color:#fff;font-style:normal;opacity:.85}
.play{width:15cqw;height:15cqw;border-radius:50%;display:flex;align-items:center;justify-content:center;font-size:6cqw;padding-left:1.2cqw}
.row{display:flex;gap:3cqw;align-items:flex-start;background:#fff;border-radius:4cqw;padding:3.5cqw;box-shadow:0 2px 8px rgba(0,0,0,.06)}
.row b{display:block;font:700 5.6cqw/1.2 'DM Sans'}.row i{display:block;font:400 4.4cqw/1.3 'DM Sans';font-style:normal;opacity:.62;margin-top:.8cqw}
.ck{flex:none;width:7cqw;height:7cqw;border-radius:2cqw;display:flex;align-items:center;justify-content:center;font:700 4cqw 'DM Sans'}
.appbtn{margin-top:auto;border-radius:3.5cqw;padding:4.5cqw;text-align:center;font:700 5.4cqw 'DM Sans'}
"""

def _wrap(k, w, h, body, extra=""):
    tall, square = h / w > 1.6, abs(h - w) < 10
    hid = next((x for x in (k['accent'], k['accent2'], shade(k['accent'], l=.68)) if contrast(x, k['ink']) >= 4.2), '#ffffff')
    hil = next((x for x in (k['accent'], shade(k['accent'], l=.38)) if contrast(x, k['paper']) >= 3.2), k['ink'])
    pt, pb = (200, 330) if tall else (64, 64)
    v = (f"--w:{w}px;--h:{h}px;--pt:{pt}px;--pb:{pb}px;--px:{70 if not square else 64}px;--ink:{k['ink']};--paper:{k['paper']};"
         f"--accent:{k['accent']};--accent2:{k['accent2']};--hid:{hid};--hil:{hil};--pw:{460 if tall else 390 if not square else 370}px")
    return (f"<!doctype html><html><head><meta charset='utf-8'><style>:root{{{v}}}{CSS}{extra}{style_css(k)}</style></head>"
            f"<body><div class='ad {'tall' if tall else 'sq' if square else 'pt'}'>{body}</div></body></html>")

# ---------------------------------------------------------------- the four layouts
def tpl(layout, c, k, w, h):
    a, ink = k["accent"], k["ink"]; tall, square = h / w > 1.6, abs(h - w) < 10
    off = E(brand_name(k, c) or c.get('eyebrow') or '')
    sm = E(c.get('eyebrow') if brand_name(k, c) else _short(c.get('sub'), 60))   # no repeated line when the eyebrow stands in for the name   # CTA bar names the real business/offer, never a placeholder like 'the programme'
    if c.get("outline_brand") and sm == off: sm = ""
    disc = "<div class='disc'>Illustrative mockup of the programme</div>"
    href = _cta_href(c)
    cta = (f"<a class='cta' href='{E(href)}' style='background:rgba(255,255,255,.08);backdrop-filter:blur(6px);border:1px solid rgba(255,255,255,.14);text-decoration:none'>"
           f"<div class='o' style='color:#fff'>{off}<small>{sm}</small></div><div class='btn' style='background:{a};color:{on(a)}'>{E(c.get('cta'))}</div></a>")
    if layout == "mockup":
        extra = (".mk .grid{flex:1;display:grid;gap:30px;min-height:0}.mk h1{color:#fff;flex:1}.mk h1 em{color:var(--hid)}"
                 ".mk .pv{display:flex;justify-content:center;align-items:center;min-height:0;height:100%;padding:8px 0}"
                 ".mk .pv .device{height:100%;width:auto;max-width:100%}"
                 ".pt .mk .grid{grid-template-rows:minmax(0,33%) minmax(0,1fr)}.tall .mk .grid{grid-template-rows:minmax(0,34%) minmax(0,1fr)}"
                 ".sq .mk .grid{grid-template-columns:1.2fr .8fr;align-items:stretch}"
                 ".mk .txt{display:flex;flex-direction:column;gap:24px;min-height:0;height:100%}")
        pill = f"<div class='pill' style='background:{a};color:{on(a)}'>{E(c.get('eyebrow'))}</div>"
        txt = f"<div class='txt'>{pill}{_hl(c, mn=44, mx=150)}</div>"
        body = (_mesh(k) + f"<div class='safe mk' style='gap:30px'><div class='top'>{_mark(k, c)}</div>"
                f"<div class='grid'>{txt}<div class='pv'>{_phone(k, c)}</div></div>{cta}{disc.replace('<div', '<div style=color:#fff', 1)}</div>")
        return _wrap(k, w, h, body, extra)

    if layout == "callout":
        bad = (c.get("old_way") or [])[:3]; good = (c.get("bullets") or [])[:3]
        extra = (".co .hook{background:var(--accent);color:var(--on);margin:0 calc(-1*var(--px));padding:44px var(--px) 40px;transform:skewY(-2deg)}"
                 ".co .hook .in{transform:skewY(2deg)}.co .hook h2{font:400 1em/0.95 'Anton';text-transform:uppercase;letter-spacing:.005em}"
                 ".co .vs{flex:1;display:grid;grid-template-columns:1fr 1fr;gap:22px;min-height:0;margin-top:36px}.tall .co .vs{grid-template-columns:1fr;gap:18px}"
                 ".co .col{border-radius:28px;padding:30px 32px;display:flex;flex-direction:column;gap:22px;justify-content:center}"
                 ".co .col h3{font:700 24px/1 'DM Sans';letter-spacing:.12em;text-transform:uppercase;opacity:.7}"
                 ".co .li{display:flex;gap:16px;font:600 34px/1.2 'DM Sans';align-items:flex-start}.co .li span{flex:none;width:38px;height:38px;border-radius:50%;display:flex;align-items:center;justify-content:center;font:800 20px 'DM Sans';margin-top:2px}"
                 ".co .bad .li{text-decoration:line-through;text-decoration-thickness:3px;text-decoration-color:rgba(200,40,40,.7);opacity:.7}"
                 ".tall .co .li{font-size:40px}.tall .co .col{padding:36px}.sq .co .li{font-size:27px}.sq .co .col{padding:22px 26px;gap:14px}.sq .co .vs{margin-top:26px}.sq .co .cta{padding:18px 26px;margin-top:20px!important}.sq .co .top{margin-bottom:22px!important}.sq .co .li span{width:32px;height:32px}.co .sub{margin-top:14px}")
        cols = (f"<div class='col bad' style='background:#ece8de'><h3>The old way</h3>" + "".join(f"<div class='li'><span style='background:#d9d3c5'>✕</span>{E(x)}</div>" for x in bad) + "</div>"
                f"<div class='col good' style='background:{ink};color:#fff'><h3 style='color:{k['accent2']}'>The new way</h3>" + "".join(f"<div class='li'><span style='background:{a};color:{on(a)}'>✓</span>{E(x)}</div>" for x in good) + "</div>")
        ctab = (f"<a class='cta' href='{E(_cta_href(c))}' style='background:#fff;box-shadow:0 10px 40px rgba(0,0,0,.08);margin-top:28px;text-decoration:none;color:inherit'><div class='o'>{off}<small>{E(_short(c.get('sub'), 70))}</small></div>"
                f"<div class='btn' style='background:{ink};color:#fff'>{E(c.get('cta'))}</div></a>")
        body = (f"<div class='safe co' style='--on:{on(a)}'><div class='top' style='margin-bottom:34px'>{_mark(k, c, light=False)}</div>"
                f"<div class='hook fit' data-min='60' data-max='{150 if not tall else 160}' style='height:{250 if square else 380 if not tall else 520}px;flex:none'><div class='in'><h2>{E(c.get('pain'))}</h2></div></div>"
                f"<div class='vs'>{cols}</div>{ctab}</div>" + _grain(0.06))
        return _wrap(k, w, h, body, extra)

    if layout == "steps":
        st = (c.get("steps") or [])[:3]
        extra = (".sp{gap:30px}.sp h1{flex:1}.sp .steps{flex:none;display:flex;flex-direction:column;gap:18px}"
                 ".sp .st{display:grid;grid-template-columns:auto 1fr;gap:26px;align-items:center;background:#fff;border-radius:28px;padding:24px 30px;box-shadow:0 12px 40px rgba(16,18,24,.07)}"
                 ".sp .n{font:400 82px/1 'Anton';color:var(--accent);width:92px}.sp .st b{display:block;font:700 36px/1.1 'DM Sans';letter-spacing:-.01em}"
                 ".sp .st i{display:block;font:400 26px/1.3 'DM Sans';font-style:normal;opacity:.65;margin-top:6px}"
                 ".sp .bg{position:absolute;inset:0;background-image:linear-gradient(rgba(16,18,24,.05) 1px,transparent 1px),linear-gradient(90deg,rgba(16,18,24,.05) 1px,transparent 1px);background-size:54px 54px}"
                 ".sp .blob{position:absolute;width:70%;aspect-ratio:1;border-radius:50%;right:-25%;top:-18%;background:radial-gradient(circle,var(--accent2) 0%,transparent 65%);opacity:.55}"
                 ".sp .st>div{min-width:0}.sp .st b,.sp .st i{white-space:normal;overflow:visible;overflow-wrap:break-word}.sq .sp .st{padding:18px 26px}.sq .sp .n{font-size:64px;width:70px}.sq .sp .st b{font-size:30px}.sq .sp .st i{font-size:22px}")
        steps = "".join(f"<div class='st'><div class='n'>0{i + 1}</div><div><b>{E(s.get('t'))}</b><i>{E(s.get('d'))}</i></div></div>" for i, s in enumerate(st))
        ctab = (f"<a class='cta' href='{E(_cta_href(c))}' style='background:{ink};text-decoration:none'><div class='o' style='color:#fff'>{off}<small>{sm}</small></div>"
                f"<div class='btn' style='background:{a};color:{on(a)}'>{E(c.get('cta'))}</div></a>")
        body = (f"<div class='bg'></div><div class='blob'></div><div class='safe sp'><div class='top'>{_mark(k, c, light=False)}"
                f"<div class='pill' style='background:{ink};color:#fff;font-size:22px'>How it works</div></div>"
                f"{_hl(c, mn=44, mx=150)}<div class='steps'>{steps}</div>{ctab}</div>" + _grain(0.05))
        return _wrap(k, w, h, body, extra)

    # founder: their own photo / headshot if uploaded, else abstract art. Their own words, never a testimonial.
    img = (k.get("images") or {}).get("headshot") or (k.get("images") or {}).get("photo")
    if img:
        bg = (f"<img class='photo' src='{img}' style='object-fit:cover;object-position:50% 25%'>"
              f"<div class='shade' style='background:linear-gradient(180deg,rgba(0,0,0,.05) 0%,rgba(0,0,0,.15) 35%,{ink}f2 72%,{ink} 100%)'></div>")
    elif k.get("client"):
        # Keep an uploaded photograph centre stage. Without one, echo the
        # brand's poster artwork above the text instead of using a stock orb.
        tone = shade(a, l=.16)
        if k.get("style") == "bold-type":
            pattern = f"repeating-linear-gradient(115deg,{tone} 0 56px,{a} 56px 95px)"
        elif k.get("style") == "minimal-frame":
            pattern = f"repeating-linear-gradient(165deg,{tone} 0 25px,{a} 26px 29px)"
        else:
            pattern = f"repeating-radial-gradient(circle at 65% 20%,{tone} 0 78px,{a} 80px 100px)"
        bg = f"<div class='shade' style='background:linear-gradient(transparent 5%,{ink} 56%),{pattern}'></div>"
    else:
        bg = _mesh(k) + _orb(k, tall, square)
    extra = (".fd{justify-content:flex-end;gap:26px}.fd .q{font:400 1em/1.02 'DM Serif Display';color:#fff;letter-spacing:-.01em}.fd .q em{color:var(--hid);font-style:italic}"
             ".fd .mark{font:400 180px/0.6 'DM Serif Display';color:var(--accent);height:80px}.fd .by{font:600 26px 'DM Sans';color:#fff;opacity:.85;display:flex;gap:14px;align-items:center}"
             ".fd .by:before{content:'';width:46px;height:3px;background:var(--accent)}.fd .sub{color:#fff}")
    if k.get("client"):
        # Put a solid reading surface behind the words, clear of the art.
        extra += (".fd .q,.fd .sub,.fd .by,.fd .mark{background:var(--ink);padding:12px 20px;border-radius:12px}"
                  ".fd .q em{color:#fff}.fd .q{line-height:1.06;padding:0 20px}.fd .mark{display:none}"
                  ".fd .by{align-self:flex-start;opacity:1}.fd .sub{opacity:1}.fd .top{line-height:1.2}"
                  ".fd .cta{background:var(--ink)!important}.fd .word{line-height:1.2}")
    words = (c.get("headline") or "").split(); hi = {re.sub(r"\W", "", x) for x in (c.get("highlight") or "").lower().split()}
    q = " ".join(f"<em>{E(x)}</em>" if re.sub(r"\W", "", x.lower()) in hi else E(x) for x in words)
    nm = brand_name(k, c)
    by = f"A note from {E(nm)}" if nm else "A note on how it works"
    body = (bg + f"<div class='safe fd'><div class='top' style='margin-bottom:auto'>{_mark(k, c)}</div><div class='mark'>“</div>"
            f"<div class='q fit' data-min='48' data-max='{120 if not tall else 128}' style='flex:0 0 {30 if square else 34 if not tall else 30}%'><span class='in'>{q}</span></div>"
            f"<div class='by'>{by}</div><div class='sub' style='font-size:30px;max-width:92%'>{E(c.get('sub'))}</div>{cta}</div>" + _grain(0.10))
    return _wrap(k, w, h, body, extra)


def client_layouts(order, note):
    """Map the reference's structure to designs that require no assumed product or comparison."""
    if not note:
        return ["feature", "steps", "founder"]
    return list(dict.fromkeys([x if x in ("steps", "founder") else "feature" for x in order] + ["feature", "steps", "founder"]))


def lead_layout(copy, kit, order, note="", previous=()):
    """Market evidence leads. Otherwise prefer the client's own visual material.
    Only rotate for a repeat of the same offer in the same client workspace."""
    if not kit.get("client") and not copy.get("outline_brand"):
        return order[len(previous) % len(order)]
    photos = kit.get("images") or {}
    choices = client_layouts(order, note)
    if not note and photos.get("headshot") and not photos.get("photo"):
        choices = ["founder", "feature", "steps"]
    recent = [p for p in previous if (p.get("copy") or {}).get("offer") == copy.get("offer")]
    return choices[len(recent) % len(choices)]


def feature(c, k, w, h):
    """Brand-led artwork. Prefer an actual uploaded product, otherwise draw a print
    from the brand palette. All lettering is typeset separately from the artwork."""
    import math
    from hashlib import sha256
    seed = int(sha256((k.get("name", "") + c["headline"]).encode()).hexdigest()[:8], 16)
    bold = k.get("style") in ("bold-type", "sticker")
    quiet = k.get("style") == "minimal-frame"
    photo = (k.get("images") or {}).get("photo")
    a = k["accent"]
    paper = "#131416" if bold else k["paper"]
    ink = on(paper)
    colour = a if contrast(a, paper) >= 4.5 else shade(a, l=.74 if bold else .31)
    if contrast(colour, paper) < 4.5: colour = ink
    if photo:
        art = f"<img alt='' src='{E(photo)}' style='width:100%;height:100%;object-fit:cover'>"
    elif bold:
        # A broken rhythm, repeated independently of the text grid.
        bars = []
        for i in range(38):
            size = 42 + 270 * abs(math.sin(i * .28 + seed % 18) * math.cos(i * .12))
            bars.append(f"<rect x='{i * 27}' y='{(340-size)/2:.2f}' width='18' height='{size:.2f}' fill='{a if i % 8 else ink}'/>")
        art = "<svg viewBox='0 0 1000 340' preserveAspectRatio='none'>" + "".join(bars) + "</svg>"
    elif quiet:
        lines = "".join(f"<path d='M {x} 0 v340 M 0 {x} h1000'/>" for x in range(0, 1001, 40))
        blocks = "".join(f"<rect x='{i*145}' y='{i*15}' width='{390-i*10}' height='{310-i*12}'/>" for i in range(5))
        art = (f"<svg viewBox='0 0 1000 340' preserveAspectRatio='xMidYMid slice'><g fill='none' stroke='{a}'>"
               f"<g opacity='.18'>{lines}</g><g stroke-width='3' transform='rotate(-{6+seed%15} 500 170)'>{blocks}</g></g></svg>")
    else:
        circles = "".join(f"<circle cx='{180+i*213}' cy='170' r='{170+seed%40}' fill='{shade(a,l=.28+.15*i)}'/>" for i in range(4))
        art = (f"<svg viewBox='0 0 1000 340' preserveAspectRatio='xMidYMid slice'><rect width='1000' height='340' fill='{shade(a,l=.89)}'/>"
               f"<g style='mix-blend-mode:multiply'>{circles}</g></svg>")
    extra = f"""
    .ad{{background:{paper};color:{ink}}}.feature{{gap:3%}}
    .feature .top{{padding-bottom:22px;border-bottom:2px solid currentColor}}
    .feature .aud{{max-width:45%;font-size:25px;text-align:right;overflow-wrap:anywhere}}
    .feature .visual{{height:32%;overflow:hidden;flex:none}}.visual svg,.visual img{{display:block;width:100%;height:100%}}
    .feature h1{{flex:1;line-height:1.02;text-wrap:balance;overflow-wrap:normal;word-break:normal}}
    .feature h1 em{{color:{colour};white-space:normal}}
    .feature footer{{display:flex;gap:36px;align-items:center;justify-content:space-between}}
    .feature .sub{{font-size:34px;text-wrap:pretty;overflow-wrap:anywhere}}
    .feature .btn{{overflow-wrap:anywhere;background:{a};color:{on(a)};box-shadow:none;max-width:43%;flex:none;white-space:normal;text-align:center}}
    .tall .feature .visual{{height:37%}}.feature .word{{color:{ink};overflow-wrap:anywhere}}
    """
    if c.get("sequence"):
        index, total = c["sequence"]
        # Alternate emphasis with the client's own palette and design style.
        reverse = index % 2 == 0 if bold else index % 2 == 1
        background = a if reverse else paper
        fg = on(background)
        bars = "".join(f"<i style='opacity:{1 if i <= index else .28}'></i>" for i in range(1, total + 1))
        extra += f"""
        .ad{{background:{background};color:{fg}}}
        .point .word{{color:{fg};overflow-wrap:anywhere}}
        .point .top{{border-bottom:2px solid currentColor;padding-bottom:26px}}
        .point .index{{font:700 38px/1 'DM Sans';white-space:nowrap}}
        .point .ticks{{display:flex;gap:15px;margin-top:32px}}
        .point .ticks i{{height:12px;flex:1;background:currentColor}}
        .point h1{{flex:1;display:grid;grid-template-columns:minmax(0,1fr);align-items:center;line-height:1.05;
          overflow-wrap:normal;word-break:normal;text-wrap:balance;text-align:{'right' if quiet and reverse else 'left'}}}
        .point footer{{display:flex;align-items:center;justify-content:space-between;gap:35px;font-size:36px;overflow-wrap:anywhere}}
        .point svg{{flex:none}}
        """
        arrow = "<svg width='98' height='60' viewBox='0 0 98 60'><path d='M0 30H92M65 3L92 30L65 57' stroke='currentColor' stroke-width='6' fill='none'/></svg>"
        if bold:
            # The waveform is part of the same system as the opening frame.
            extra += ".point .visual{height:17%;margin-bottom:46px}.point .ticks{margin-bottom:24px}"
            motif = f"<div class='visual'>{art}</div>"
        elif quiet:
            extra += ".point .visual{width:38%;height:19%;align-self:flex-end;margin:56px 0 8px}.point .ticks{display:none}"
            motif = f"<div class='visual'>{art}</div>"
        else:
            extra += ".point .visual{height:15%;width:32%;border-radius:50%;margin:36px 0}.point .ticks{display:none}"
            motif = f"<div class='visual'>{art}</div>"
        if reverse and not photo:
            # Keep the artwork distinct from an accent-colour background.
            extra += ".point .visual{background:var(--paper);padding:12px}"
        opening = motif if not bold else ""
        close = motif if bold else ""
        body = (f"<div class='safe point'><div class='top'>{_mark(k, c, fg == '#ffffff')}<span class='index'>{index:02} / {total:02}</span></div>"
                f"<div class='ticks'>{bars}</div>{opening}{_hl(c, mn=28, mx=190)}{close}<footer><span>{E(c['sub'])}</span>{arrow}</footer></div>")
        return _wrap(k, w, h, body + _grain(.04), extra)
    if c.get("closing"):
        extra += ".feature .visual{height:21%}.feature .btn{font-size:40px}.feature footer{border-top:2px solid currentColor;padding-top:30px}"
    title = _hl(c, mn=26, mx=164)
    frame = f"<div class='visual'>{art}</div>"
    action = f"<a class='btn' href='{E(_cta_href(c))}'>{E(c['cta'])}</a>" if c.get("cta") else ""
    audience = "" if c.get("outline_brand") and c["eyebrow"] == brand_name(k,c) else E(c["eyebrow"])
    body = (f"<div class='safe feature'><div class='top'>{_mark(k, c, bold)}<div class='aud'>{audience}</div></div>"
            + (title + frame if bold or photo else frame + title)
            + f"<footer><div class='sub'>{E(c['sub'])}</div>{action}</footer></div>")
    return _wrap(k, w, h, body + _grain(.05), extra)


def photo_story(kit, *, used=()):
    """Select a product, process detail and location from uploaded brand assets."""
    roles = {"question": "product", "demonstration": "process", "invitation": "setting"}
    allowed = {"photo", "headshot", *roles.values()}
    originals, seen = [], set()
    # Explicit assignments take priority, even when a generic copy was uploaded later.
    for a in sorted(kit.get("images") or [], key=lambda a: a.get("role") not in roles.values()):
        if not a.get("own") or a.get("role") not in allowed or min(a.get("w") or 0, a.get("h") or 0) < 600:
            continue
        try:
            with Path(a.get("path") or "").open("rb") as file:
                digest = hashlib.file_digest(file, "sha256").digest()
        except OSError:
            continue
        if digest not in seen:
            originals.append(a)
            seen.add(digest)
    def fresh(a):
        return Path(a["path"]).name not in used

    # Prioritise an unused take of the same subject. Keep explicitly assigned
    # roles and deduplicate before ranking so a re-upload is still the same shot.
    originals.sort(key=fresh, reverse=True)
    photos = [a["path"] for a in originals]
    visual = {}
    for angle, role in roles.items():
        assigned = next((a["path"] for a in originals if a["role"] == role), None)
        if assigned:
            visual[angle] = assigned
    # Only infer missing assignments. Reserve each labelled picture for its intended shot.
    for angle in ("question", "invitation", "demonstration"):
        if angle in visual:
            continue
        available = [a for a in originals if a["path"] not in visual.values()]
        if not available:
            continue
        if angle == "question":
            pick = max(available, key=lambda a: (a["role"] == "product", fresh(a), a["w"] * a["h"]))
        elif angle == "invitation":
            pick = max(available, key=lambda a: (fresh(a), a["w"] / a["h"]))
        else:
            pick = available[0]
        visual[angle] = pick["path"]
    return photos, visual
