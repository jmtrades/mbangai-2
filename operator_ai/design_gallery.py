"""Perfection round (16 Dec 2026), section 5: the owner's design gallery.

One request, built for six fictional DEMO businesses, shown side by side with the numbers:
  * a screenshot of each page at laptop and phone width;
  * the variety score of every pair (design_variety, bar 0.5) with its parts;
  * the quality checks of each page at 320, 390, 768 and 1440 px: no sideways scroll, no low-contrast text (WCAG AA), a button on the
    first phone screen, page weight.
Nothing here calls a model or the network, nothing is sent anywhere, and the fictional profiles carry a DEMO label in the owner view.

build(out_dir)          renders and measures, writes PNGs + gallery.json + index.html into out_dir, returns the summary
Routes (platform owner only; member workspaces cannot reach /api/owner/design-gallery at all):
  GET  /api/owner/design-gallery            the last summary, or {"built": false}
  POST /api/owner/design-gallery/build      builds it now (about a minute); one build at a time
  GET  /api/owner/design-gallery/page       the gallery page
  GET  /api/owner/design-gallery/file/{name}  one screenshot"""
from __future__ import annotations

import html
import json
import re
import threading
import time
from pathlib import Path
from tempfile import TemporaryDirectory
from typing import Annotated

from fastapi import APIRouter, Body, Depends, HTTPException, Request
from fastapi.responses import FileResponse, HTMLResponse

from . import auth, tenancy
from . import design_system as DS
from . import design_variety as DV
from .gallery_briefs import PROFILES

router = APIRouter()
PAGES = (("webinar", "register"), ("webinar", "confirm"), ("vsl", "watch"), ("vsl", "apply"))
WIDTHS = ((1440, 900), (768, 1024), (390, 844), (320, 800))
SHOT_WIDTHS = (1440, 390)                       # the two the variety score compares
MAX_BYTES = 1_500_000                           # page weight bar (section 5F)
ACTION_PAGES = {"register", "optin", "apply", "order", "watch"}   # pages whose job is one action; a thank-you page has none to put first
_NAME = re.compile(r"[a-z0-9][a-z0-9-]{0,80}\.png")
_LOCK = threading.Lock()


def root():
    from . import config
    d = Path(config.DATA_DIR) / "design_gallery"; d.mkdir(parents=True, exist_ok=True); return d


def _weight(h):
    """Bytes a visitor downloads for the page: the HTML plus the font files it names (pictures are inline or none)."""
    fonts = Path(__file__).parent / "static" / "fonts"
    n = len(h.encode("utf-8"))
    for f in set(re.findall(r'/fx/fonts/([a-z0-9]+)\.woff2', h)):
        p = fonts / f"{f}.woff2"
        if p.exists(): n += p.stat().st_size
    return n


# how much of the screen width the headline's column takes (1.0 = all of it); a phone layout that keeps two columns scores about 0.4
JS_H1 = "() => { const h = document.querySelector('h1'); return h ? Math.round(100 * h.getBoundingClientRect().width / innerWidth) / 100 : 1; }"


def problems(m, page=""):
    """What a page's measurements fail, in plain words. Empty when it passes."""
    out = []
    for w, r in sorted(m["widths"].items(), key=lambda kv: -int(kv[0])):
        if r["hscroll"]: out.append(f"scrolls sideways at {w}px")
        if r.get("small_taps"):
            n = len(r["small_taps"])
            out.append(f"{n} {'control' if n == 1 else 'controls'} below 44px at {w}px")
        if r["lowcontrast"]: out.append(f"{len(r['lowcontrast'])} low-contrast text at {w}px")
    phone = m["widths"].get("390") or {}
    if phone and phone.get("h1_share", 1) < 0.7: out.append("headline squeezed into a narrow column on a phone")
    if page in ACTION_PAGES and phone and phone.get("cta_top", 99999) > 844: out.append("no button on the first phone screen")
    if m["bytes"] > MAX_BYTES: out.append(f"page weighs {m['bytes'] // 1000} KB")
    return out


def measure(pages, out_dir):
    """{name: html} -> {name: {"widths": {"1440": metrics, ...}, "bytes": n, "shots": [file, ...]}}, or None without a browser."""
    try:
        from playwright.sync_api import sync_playwright
        from .chrome_bin import path as chrome_path, quiet_args
        from .funnel_qa import JS_METRICS, render_offline
        chrome = chrome_path()
        if not chrome or not Path(chrome).exists(): return None
    except Exception:
        return None
    d = Path(out_dir); d.mkdir(parents=True, exist_ok=True); out = {}
    with sync_playwright() as p:
        b = p.chromium.launch(executable_path=chrome, args=quiet_args(offline_proxy=True))
        try:
            for name, h in pages.items():
                rec = {"widths": {}, "bytes": _weight(h), "shots": [], "png": []}
                for w, hh in WIDTHS:
                    pg = b.new_page(viewport={"width": w, "height": hh}, device_scale_factor=1)
                    render_offline(pg, h)
                    m = pg.evaluate(JS_METRICS)
                    rec["widths"][str(w)] = {"hscroll": bool(m["hscroll"]), "lowcontrast": m["lowcontrast"], "cta_top": m["cta_top"],
                                             "min_body_px": m["min_body_px"], "small_taps": m["small_taps"], "h1_share": pg.evaluate(JS_H1)}
                    if w in SHOT_WIDTHS:
                        png = pg.screenshot(full_page=False); (d / f"{name}-{w}.png").write_bytes(png)
                        rec["shots"].append(f"{name}-{w}.png"); rec["png"].append(png)
                    pg.close()
                out[name] = rec
        finally: b.close()
    return out


def pair_ok(pair, maximum=DV.MAX):
    """No weighted average can conceal missing measurements or repeated designs."""
    return all(pair["parts"].get(k) is not None and pair["parts"][k] < maximum
               for k in ("layout", "copy", "picture")) and pair["score"] < maximum


def build(out_dir=None, profiles=PROFILES):
    """Render, score and measure. Returns the summary that is also saved as gallery.json."""
    d = Path(out_dir) if out_dir else root()
    toks = DV.demo_tokens(profiles); res = {"built": True, "at": time.time(), "max": DV.MAX, "pictures": True, "profiles": [], "pages": []}
    for p in profiles:
        t = toks[p["username"]]
        res["profiles"].append({"username": p["username"], "business": p["business_name"], "niche": p["niche"], "accent": t["accent"], "paper": t["paper"],
                                "mode": t["mode"], "fonts": t["pair_label"], "hero": DS.HEROES[t["hero"]], "backdrop": DS.BACKDROPS[DS.backdrop_of(t)],
                                "order": DS.ARCH[t["archetype"]][1], "button": DS.CTAS[t["cta"]], "aa": DS.aa_ok(t)})
    for kind, page in PAGES:
        pages = DV.demo_pages(kind, page, toks, profiles)
        named = {f"{page}-{u}": h for u, h in pages.items()}
        meas = measure(named, d)
        if meas is None: res["pictures"] = False
        assets = {u: DV.asset(toks[u], DV.token_layout(toks[u]), h, (meas or {}).get(f"{page}-{u}", {}).get("png")) for u, h in pages.items()}
        m = DV.matrix(assets)
        m["ok"] = m["ok"] and all(pair_ok(q) for q in m["pairs"])
        res["pages"].append({"kind": kind, "page": page, "ok": m["ok"], "worst": m["worst"], "pairs": m["pairs"],
                             "members": {u: ({k: v for k, v in meas[f"{page}-{u}"].items() if k != "png"} | {"problems": problems(meas[f"{page}-{u}"], page)}
                                             if meas else {"widths": {}, "bytes": _weight(h), "shots": [], "problems": ["not rendered: no browser on this machine"]})
                                         for u, h in pages.items()}})
    res["ok"] = bool(res["pictures"]) and all(pg["ok"] and not any(mm["problems"] for mm in pg["members"].values()) for pg in res["pages"])
    (d / "gallery.json").write_bytes(json.dumps(res, indent=1).encode("utf-8"))
    (d / "index.html").write_bytes(page_html(res).encode("utf-8"))
    return res


def load():
    f = root() / "gallery.json"
    if not f.exists(): return {"built": False}
    try: return json.loads(f.read_bytes().decode("utf-8"))
    except Exception: return {"built": False}


def page_html(res, base="/api/owner/design-gallery/file/"):
    e = lambda s: html.escape(str(s if s is not None else ""), quote=True)
    when = time.strftime("%d %b %Y %H:%M UTC", time.gmtime(res.get("at") or 0))
    out = ['<!doctype html><html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">',
           "<title>Design gallery (owner)</title><style>",
           "body{font:15px/1.5 system-ui,-apple-system,'Segoe UI',Roboto,sans-serif;margin:0;background:#f6f7f9;color:#111827}main{max-width:1500px;margin:0 auto;padding:24px}",
           "h1{font-size:24px;margin:0 0 4px}h2{font-size:19px;margin:32px 0 10px}p.s{color:#4b5563;margin:0 0 16px}",
           ".row{display:grid;grid-template-columns:repeat(auto-fit,minmax(min(228px,100%),1fr));gap:14px}.c{background:#fff;border:1px solid #e5e7eb;border-radius:10px;padding:12px}",
           ".c img{width:100%;height:auto;border:1px solid #e5e7eb;border-radius:6px;display:block}.c img.m{width:38%;margin-top:8px}.c b{display:block;margin-bottom:6px}",
           ".sw{display:inline-block;width:14px;height:14px;border-radius:3px;border:1px solid #d1d5db;vertical-align:-2px;margin-right:4px}",
           "table{border-collapse:collapse;background:#fff;border:1px solid #e5e7eb;border-radius:10px;font-size:14px}td,th{padding:6px 10px;border-bottom:1px solid #eef0f3;text-align:left}",
           ".ok{color:#166534;font-weight:600}.bad{color:#b91c1c;font-weight:600}small{color:#4b5563}</style></head><body><main>",
           f"<h1>Design gallery</h1><p class=\"s\">The same request built for {len(res.get('profiles') or [])} fictional DEMO businesses. Built {e(when)}. "
           f"Each pair must score under {e(res.get('max'))} for picture, layout, copy and overall similarity. "
           + ("" if res.get("pictures") else "<span class=\"bad\">No browser on this machine: pictures were not compared.</span> ")
           + (f"<span class=\"ok\">All checks pass.</span>" if res.get("ok") else "<span class=\"bad\">Some checks fail: see below.</span>") + "</p>",
           "<h2>Business designs</h2><table><tr><th>Business</th><th>Colours</th><th>Mode</th><th>Fonts</th><th>Top of page</th><th>Backdrop</th><th>Order</th><th>Button</th><th>Contrast (AA)</th></tr>"]
    for p in res.get("profiles") or []:
        out.append(f"<tr><td>{e(p['business'])}<br><small>{e(p['niche'])}</small></td><td><span class=\"sw\" style=\"background:{e(p['accent'])}\"></span>{e(p['accent'])} "
                   f"<span class=\"sw\" style=\"background:{e(p['paper'])}\"></span>{e(p['paper'])}</td><td>{e(p['mode'])}</td><td>{e(p['fonts'])}</td><td>{e(p['hero'])}</td>"
                   f"<td>{e(p['backdrop'])}</td><td>{e(p['order'])}</td><td>{e(p['button'])}</td><td class=\"{'ok' if p['aa'] else 'bad'}\">{'pass' if p['aa'] else 'fail'}</td></tr>")
    out.append("</table>")
    names = {p["username"]: p["business"] for p in res.get("profiles") or []}
    for pg in res.get("pages") or []:
        w = pg.get("worst") or {}
        out.append(f"<h2>{e(pg['kind'])}: {e(pg['page'])} page <span class=\"{'ok' if pg['ok'] else 'bad'}\">closest pair {e(w.get('score'))}</span></h2><div class=\"row\">")
        for u, m in pg["members"].items():
            def img(s, business=names.get(u, u), page=pg["page"]):
                cls = ' class="m"' if s.endswith("-390.png") else ""; wide = s.rsplit("-", 1)[1][:-4]
                return f'<img{cls} loading="lazy" src="{e(base + s)}" alt="{e(business)}, {e(page)} page at {e(wide)} pixels wide">'
            imgs = "".join(img(s) for s in m["shots"])
            probs = "".join(f"<div class=\"bad\">{e(x)}</div>" for x in m["problems"]) or "<div class=\"ok\">Width, contrast, first-screen button and weight pass</div>"
            out.append(f"<div class=\"c\"><b>{e(names.get(u, u))}</b>{imgs}<small>{m['bytes'] // 1000} KB with fonts</small>{probs}</div>")
        out.append("</div><table style=\"margin-top:14px\"><tr><th>Pair</th><th>Score</th><th>Picture</th><th>Palette</th><th>Type</th><th>Layout</th><th>Copy</th></tr>")
        for q in sorted(pg["pairs"], key=lambda q: -q["score"]):
            pr = q["parts"]; f = lambda v: "not measured" if v is None else f"{v:.2f}"
            out.append(f"<tr><td>{e(names.get(q['a'], q['a']))} and {e(names.get(q['b'], q['b']))}</td><td class=\"{'ok' if pair_ok(q, res.get('max', 0.5)) else 'bad'}\">{q['score']:.3f}</td>"
                       f"<td>{f(pr['picture'])}</td><td>{f(pr['palette'])}</td><td>{f(pr['type'])}</td><td>{f(pr['layout'])}</td><td>{f(pr['copy'])}</td></tr>")
        out.append("</table>")
    out.append("</main></body></html>")
    return "".join(out)


# ------------------------------------------------------------------ routes (platform owner only)
def _owner(request: Request):
    u = auth.current(request)
    if not u: raise HTTPException(401, "Sign in first")
    if tenancy.is_client() or u.get("role") != "owner": raise HTTPException(403, "Owner only")
    return u


@router.get("/api/owner/design-gallery")
def api_state(u=Depends(_owner)):
    return {**load(), "building": _LOCK.locked()}


@router.post("/api/owner/design-gallery/build")
def api_build(u=Depends(_owner), options: Annotated[dict | None, Body()] = None):
    if options:
        raise HTTPException(422, "The gallery uses the saved examples. Start a build without extra fields.")
    if not _LOCK.acquire(blocking=False): raise HTTPException(409, "A build is already running")
    try:
        target = root()
        # Keep the last gallery readable while taking all of the screenshots.
        # Move complete files on the same volume, publishing the summary last.
        with TemporaryDirectory(dir=target, prefix=".gallery-") as folder:
            stage = Path(folder)
            try:
                res = build(out_dir=stage)
            except Exception as exc:
                if not isinstance(exc, OSError) and not type(exc).__module__.startswith("playwright."):
                    raise
                raise HTTPException(503, "The gallery could not finish rendering. Please retry shortly.") from None
            if not res["pictures"]:
                raise HTTPException(503, "The gallery needs a working browser. Please retry shortly.")
            for shot in stage.glob("*.png"):
                shot.replace(target / shot.name)
            (stage / "index.html").replace(target / "index.html")
            (stage / "gallery.json").replace(target / "gallery.json")
    except OSError:
        raise HTTPException(503, "The gallery could not be saved. Please retry shortly.") from None
    finally: _LOCK.release()
    return {"built": True, "ok": res["ok"], "pictures": res["pictures"], "pages": [{"page": p["page"], "ok": p["ok"], "worst": (p["worst"] or {}).get("score")} for p in res["pages"]]}


@router.get("/api/owner/design-gallery/page")
def api_page(u=Depends(_owner)):
    res = load()
    if not res.get("built"):
        return HTMLResponse("<!doctype html><title>Design gallery (owner)</title><p style=\"font:16px system-ui;margin:40px\">Not built yet. "
                            "Send POST /api/owner/design-gallery/build while signed in as the owner, then reload.</p>")
    return HTMLResponse(page_html(res), headers={"Cache-Control": "no-store", "X-Robots-Tag": "noindex"})


@router.get("/api/owner/design-gallery/file/{name}")
def api_file(name: str, u=Depends(_owner)):
    if not _NAME.fullmatch(name): raise HTTPException(404, "Not found")
    d = root().resolve(); f = (d / name).resolve()
    if f.parent != d or not f.is_file(): raise HTTPException(404, "Not found")
    return FileResponse(str(f), media_type="image/png", headers={"Cache-Control": "no-store"})
