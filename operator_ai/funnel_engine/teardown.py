"""Structured teardown of a captured funnel (Appendix F5.5).
Deterministic first pass: DOM landmarks (section/header/footer blocks) + heading and feature rules label each section's
type, layout, elements and copy *framework*. A vision-LLM relabel pass can refine labels later (F5.5), but the engine
works without it. The teardown stores abstractions only (framework names, counts, tokens), never the competitor's
sentences; raw text goes to raw_text(), which callers keep in the tenant's internal capture file for originality checks."""
import re, time
from . import htmltree

ACTION = re.compile(r"^\s*(?:save|reserve|register|join|get|claim|book|apply|watch|start|grab|secure|yes|count me|i'?m in|sign me|send me|download)\b", re.I)
DATEISH = re.compile(r"\b(?:mon|tue|wed|thu|fri|sat|sun)[a-z]*\b|\b\d{1,2}(?::\d{2})?\s*(?:am|pm)\b|\b(?:gmt|bst|utc|[ecmp][sd]?t|cet)\b|\b\d{1,2}\s+(?:jan|feb|mar|apr|may|jun|jul|aug|sep|oct|nov|dec)", re.I)
TIMEFRAME = re.compile(r"\b(?:in|within|under)\s+\d+\s*(?:days?|weeks?|months?|minutes?|hours?)\b|\b\d+\s*(?:days?|weeks?|months?)\b", re.I)
FIGURE = re.compile(r"[$£€]\s?\d[\d,.]*\s*(?:k|m|million|thousand)?|\b\d[\d,.]*\s*(?:k|m)\b|\b\d{2,}%|\b\d[\d,]{2,}\b", re.I)
NAMED = re.compile(r"(?:™|®)|\b(?:system|method|framework|blueprint|protocol|formula|playbook)\b", re.I)
DISCLAIM = re.compile(r"not affiliated|not (?:a part of|endorsed by)|results (?:may )?vary|not financial advice|disclaimer|earnings", re.I)
ROMAN = re.compile(r"^\s*(?:[IVX]{1,4})\s*[.)·—-]\s+", re.I)

SECTION_TYPES = ("hero", "authority", "countdown", "learn", "host", "proof_dashboard", "proof_wall", "testimonial", "mechanism", "who_for", "faq",
                 "guarantee", "offer", "challenge_close", "final_cta", "disclaimer", "steps", "survey", "video", "progress", "content")

RULES = [  # (type, heading regex) checked in order after the structural rules
    ("faq", r"\bfaq\b|questions"),
    ("guarantee", r"guarantee|risk[- ]free"),
    ("who_for", r"who (?:this|it)(?:'s| is) for|for you if|not for you"),
    ("learn", r"walk (?:out|away)|you(?:'ll| will) (?:learn|discover|get|leave)|what you(?:'ll)? (?:get|learn)|inside the|on this (?:training|call|webinar)"),
    ("host", r"\bhost\b|meet (?:your|the)|about (?:me|your)|who(?:'s| is) (?:running|hosting|teaching)|your (?:guide|coach|trainer)"),
    ("mechanism", r"how (?:it|this) works|the (?:system|method|framework)"),
    ("proof", r"proof|results|receipts|wins|case stud|what (?:members|students|clients) "),
    ("offer", r"\bpricing\b|\bthe offer\b|what(?:'s| is) included"),
]


def _cta_nodes(root):
    out = []
    for n in root.iter():
        if n.tag not in ("a", "button"): continue
        if _inside(n, ("nav", "dialog")) or _inside_cls(n, ("modal",)): continue
        t = n.get_text()
        if ACTION.search(t) or re.search(r"\b(?:cta|btn-primary)\b", n.cls()):
            if n.attrs.get("type") == "submit": continue
            out.append(n)
    return out


def _inside(n, tags):
    p = n.parent
    while p is not None:
        if p.tag in tags: return True
        p = p.parent
    return False


def _inside_cls(n, words):
    p = n.parent
    while p is not None:
        if any(w in p.ident().lower() for w in words): return True
        p = p.parent
    return False


def _blocks(root):
    body = next((n for n in root.iter() if n.tag == "body"), root)
    out = []
    def walk(n):
        for c in n.children:
            if not isinstance(c, htmltree.Node): continue
            if c.tag in ("script", "style", "nav", "dialog") or "modal" in c.ident(): continue
            if c.tag in ("section", "header", "footer", "article"): out.append(c)
            else: walk(c)
    walk(body)
    return out


def _has_countdown(n):
    for x in n.iter():
        if re.search(r"countdown|timer|deadline", x.ident()): return True
    return bool(re.search(r"\b\d{1,2}\s*:\s*\d{2}\s*:\s*\d{2}\b", n.get_text()))


def _countdown_target(root):
    for x in root.iter():
        if re.search(r"countdown|timer", x.ident()):
            t = x.attrs.get("data-deadline") or x.attrs.get("data-target") or x.attrs.get("datetime") or ""
            if t: return {"fixed_target": True, "evergreen": False}
            if x.attrs.get("data-evergreen") or x.attrs.get("data-minutes"): return {"fixed_target": False, "evergreen": True}
    return {"fixed_target": False, "evergreen": False}


def _imgs(n):
    out = []
    for i in n.find_all("img"):
        alt = (i.attrs.get("alt") or "").lower(); c = i.ident()
        fig = i.parent if i.parent is not None and i.parent.tag == "figure" else None
        cap = fig.get_text().lower() if fig else ""
        if re.search(r"screenshot|dashboard|overview|stripe|payout|chat|message|search result", alt + " " + c + " " + cap): kind = "screenshot"
        elif re.search(r"logo", alt + c): kind = "logo"
        else: kind = "photo"
        out.append({"kind": kind, "third_party": bool(re.search(r"google|overview|search result|press|featured", alt + " " + cap + " " + c))})
    return out


def _heading(n):
    for t in ("h1", "h2", "h3"):
        h = n.find_all(t)
        if h: return h[0]
    return None


def _labels(n):
    return [x.get_text() for x in n.iter() if x is not n and re.search(r"\b(?:eyebrow|label|kicker|overline|chapter)\b", x.cls())]


def _layout(n, imgs):
    c = " ".join(x.cls() for x in n.iter())
    if "wall" in c or len(imgs) >= 6: return "wall"
    m = re.search(r"grid-(\d)", c)
    if m: return f"grid-{m.group(1)}"
    if "split" in c: return "split"
    if "band" in c: return "band"
    if n.find_all("ol", "ul") and not imgs: return "stack"
    return "centred"


def _bg(n, mode):
    c = n.cls() + " " + (n.attrs.get("style") or "").lower()
    if "url(" in c or "bg-image" in c: return "image"
    for k in ("accent", "light", "dark"):
        if re.search(rf"\b(?:bg-)?{k}\b", c): return k
    return mode


def _elements(n, typ, imgs, ctas, head):
    el = []
    labels = _labels(n)
    if any(DATEISH.search(l) for l in labels): el.append("eyebrow_date")
    if any(ROMAN.search(l) for l in labels): el.append("chapter_label")
    elif labels and "eyebrow_date" not in el: el.append("eyebrow")
    if head is not None:
        el.append(head.tag)
        if head.find_all("em", "span", "strong", "mark"): el.append("emph_phrase")
    paras = [p.get_text() for p in n.find_all("p")]
    if any(FIGURE.search(p) for p in paras[:3]): el.append("sub_specifics")
    if any(i["kind"] == "photo" for i in imgs): el.append("photo_stage")
    if any(i["kind"] == "screenshot" and i["third_party"] for i in imgs): el.append("third_party_screenshot")
    if any(i["kind"] == "screenshot" and not i["third_party"] for i in imgs): el.append("proof_screenshot")
    lis = n.find_all("li")
    if len(lis) >= 3 and typ != "steps": el.append("bullets")
    if _has_countdown(n): el.append("countdown")
    if ctas: el.append("cta")
    if any(re.search(r"micro|fine|small|note", x.cls()) or x.tag == "small" for x in n.iter() if x is not n): el.append("microcopy")
    if n.find_all("hr") or "divider" in " ".join(x.cls() for x in n.iter()): el.append("divider")
    if n.find_all("iframe", "video"): el.append("video")
    return el


def _framework(typ, n, head):
    h = head.get_text() if head is not None else ""
    sub = " ".join(p.get_text() for p in n.find_all("p")[:2])
    if typ == "hero":
        parts = ["outcome"]
        if FIGURE.search(h) or re.search(r"\b\d+\b", h): parts[0] = "outcome+number"
        if TIMEFRAME.search(h + " " + sub): parts.append("timeframe")
        if NAMED.search(h + " " + sub): parts.append("mechanism")
        if FIGURE.search(sub): parts.append("proof_figure")
        return "+".join(parts)
    return {"learn": "fascination_bullets_with_specifics" if len(n.find_all("li")) >= 3 else "benefit_list",
            "host": "credibility_story+proof_figure" if FIGURE.search(n.get_text()) else "credibility_story",
            "proof_dashboard": "raw_dashboard_screenshots+caption", "proof_wall": "dense_peer_wins_wall",
            "challenge_close": "identity_challenge+choice", "final_cta": "date+single_action", "disclaimer": "compliance_footer",
            "steps": "numbered_commitment_steps", "progress": "completion_progress_bar", "countdown": "real_event_countdown",
            "faq": "objection_qa", "guarantee": "risk_reversal", "who_for": "qualify_disqualify", "mechanism": "named_mechanism_explainer",
            "testimonial": "verified_testimonial", "offer": "offer_stack", "video": "video_embed", "survey": "short_survey"}.get(typ, "content")


def _classify(n, i, total, page_role, imgs, ctas, head, words):
    text = n.get_text().lower()
    htext = (head.get_text().lower() if head is not None else "") + " " + " ".join(_labels(n)).lower()
    if n.tag == "footer" or (DISCLAIM.search(text) and not ctas and i >= total - 2): return "disclaimer"
    if n.find_all("progress") or re.search(r"progress", " ".join(x.cls() for x in n.iter())) or re.search(r"\b\d{2}%\s*complete", text): return "progress"
    if page_role in ("confirm", "thank_you"):
        ol = n.find_all("ol")
        if (ol and len(ol[0].find_all("li")) >= 3) or re.search(r"\bsteps?\b", n.cls()) or re.search(r"step\s*1", text): return "steps"
        if n.find_all("form") or re.search(r"survey|quick question", htext): return "survey"
        if n.find_all("iframe", "video"): return "video"
        if _has_countdown(n): return "countdown"
    if i == 0 and n.find_all("h1"): return "hero"
    if n.find_all("blockquote") and not imgs: return "testimonial"
    for typ, rx in RULES:
        if re.search(rx, htext):
            if typ == "proof":
                many = len(imgs) >= 6 or re.search(r"wall|wins", n.cls() + " " + htext)
                return "proof_wall" if many else "proof_dashboard"
            return typ
    if ctas and (head is not None and head.get_text().strip().endswith("?") or re.search(r"\b(?:choice|decide|still|either)\b", htext)): return "challenge_close"
    if ctas and words <= 50 and i >= total - 3: return "final_cta"
    if _has_countdown(n) and words < 40: return "countdown"
    if n.find_all("iframe", "video"): return "video"
    return "content"


def _form(root):
    modal = None
    for n in root.iter():
        if n.tag == "dialog" or re.search(r"\bmodal\b", n.ident()):
            modal = n; break
    host = modal or next((n for n in root.iter() if n.tag == "form"), None)
    if host is None: return {"fields": [], "two_step_modal": False}
    fields = []
    for x in host.iter():
        if x.tag == "input" and (x.attrs.get("type") or "text").lower() in ("hidden", "submit", "button", "image", "reset"): continue
        if x.tag in ("input", "select", "textarea"):
            nm = (x.attrs.get("name") or x.attrs.get("id") or x.attrs.get("type") or x.tag).lower()
            for k, rx in (("first", r"first|fname|given"), ("last", r"last|lname|surname|family"), ("email", r"mail"), ("phone_cc", r"phone|tel|mobile"),
                          ("consent", r"consent|agree|gdpr|terms")):
                if re.search(rx, nm): nm = k; break
            fields.append(nm)
    return {"fields": fields, "two_step_modal": bool(modal and host.find_all("form", "input"))}


def _css(root):
    return "\n".join(_raw(n) for n in root.iter() if n.tag == "style")


def _raw(n): return " ".join(c for c in n.children if isinstance(c, str))


def _rule(css, sel):
    m = re.search(rf"(?:^|[}}\s,]){sel}\s*(?:,[^{{]*)?\{{([^}}]*)\}}", css, re.I)
    return m.group(1) if m else ""


def _prop(block, prop):
    m = re.search(rf"(?:^|;|\s){prop}\s*:\s*([^;]+)", block, re.I)
    return m.group(1).strip() if m else ""


def _hex_lum(h):
    h = h.strip().lstrip("#")
    if len(h) == 3: h = "".join(c * 2 for c in h)
    if not re.fullmatch(r"[0-9a-fA-F]{6}", h): return None
    r, g, b = (int(h[i:i + 2], 16) / 255 for i in (0, 2, 4))
    return 0.2126 * r + 0.7152 * g + 0.0722 * b


def _is_grey_gradient(v):
    cols = re.findall(r"#([0-9a-fA-F]{6}|[0-9a-fA-F]{3})\b", v)
    if len(cols) < 2: return False
    for c in cols:
        c = c if len(c) == 6 else "".join(x * 2 for x in c)
        r, g, b = (int(c[i:i + 2], 16) for i in (0, 2, 4))
        if max(r, g, b) - min(r, g, b) > 30: return False
    return True


def design_tokens(root):
    css = _css(root)
    vars_ = dict(re.findall(r"--([\w-]+)\s*:\s*([^;}]+)", css))
    res = lambda v: re.sub(r"var\(--([\w-]+)\)", lambda m: vars_.get(m.group(1), "").strip(), v or "").strip()
    body = _rule(css, "body"); h1 = _rule(css, "h1")
    bg = res(_prop(body, "background-color") or _prop(body, "background"))
    m = re.search(r"#[0-9a-fA-F]{3,6}\b", bg); lum = _hex_lum(m.group(0)) if m else None
    mode = "dark" if lum is not None and lum < 0.25 else "light"
    hf = res(_prop(h1, "font-family") or _prop(body, "font-family"))
    head_font = (re.split(r",", hf)[0].strip(" '\"") if hf else "") or "system"
    try: weight = int(re.search(r"\d{3}", res(_prop(h1, "font-weight")) or "").group(0))
    except AttributeError: weight = 700
    ls = res(_prop(h1, "letter-spacing")); tr = re.search(r"(-?[\d.]+)em", ls)
    emph = "solid-accent"
    for blk in re.findall(r"\{([^}]*)\}", css):
        if re.search(r"background-clip\s*:\s*text", blk, re.I):
            g = res(_prop(blk, "background-image") or _prop(blk, "background"))
            emph = "chrome-gradient-text" if _is_grey_gradient(g) else "gradient-text"; break
        if re.search(r"linear-gradient\([^)]*transparent\s*\d+%", blk): emph = "highlight-marker"
    btn = _rule(css, r"\.(?:btn|cta|button)[\w-]*") or _rule(css, "button")
    bb = res(_prop(btn, "background-image") or _prop(btn, "background"))
    button = "platinum-gradient" if "gradient" in bb and _is_grey_gradient(bb) else ("gradient" if "gradient" in bb else ("outline" if not bb or "transparent" in bb else "solid"))
    label = ""
    for blk in re.findall(r"\{([^}]*)\}", css):
        if re.search(r"text-transform\s*:\s*uppercase", blk) and "letter-spacing" in blk:
            fs = re.search(r"font-size\s*:\s*([\d.]+px)", blk); lsp = re.search(r"letter-spacing\s*:\s*([\d.]+em)", blk)
            if fs and lsp: label = f"{fs.group(1)}/{lsp.group(1)}/upper"; break
    cont = re.search(r"max-width\s*:\s*(\d{3,4})px", res(_rule(css, r"\.(?:container|wrap|inner)[\w-]*") or ""))
    pads = [int(x) for x in re.findall(r"(\d{2,3})px", _prop(_rule(css, "section"), "padding") or "")]
    rad = [int(x) for x in re.findall(r"border-radius\s*:\s*(\d+)px", res(css)) if int(x) < 48]   # pills and circles aren't the card radius
    imgs = _imgs(root)
    imagery = sorted({"real_photo" if i["kind"] == "photo" else "proof_screenshot" for i in imgs if i["kind"] != "logo"})
    motion = "reveal" if re.search(r"\.reveal|data-reveal|intersectionobserver", css + " " + " ".join(n.ident() for n in root.iter()), re.I) else "none"
    if motion == "reveal" and "prefers-reduced-motion" in css: motion = "reveal+reduced-motion"
    return {"mode": mode, "bg": m.group(0) if m else "", "accent_treatment": emph, "button": button, "head_font": head_font, "head_weight": weight,
            "tracking_em": float(tr.group(1)) if tr else 0.0, "label_style": label, "container_px": int(cont.group(1)) if cont else None,
            "section_pad_px": sorted(set(pads))[:2] or None, "radius_px": max(rad, default=0) or None, "imagery": imagery, "motion": motion}


def tracking(root):
    src = " ".join(n.attrs.get("src") or "" for n in root.iter() if n.tag == "script")
    code = " ".join(_raw(n) for n in root.iter() if n.tag == "script")
    ev = re.findall(r"fbq\(\s*['\"]track(?:Custom)?['\"]\s*,\s*['\"](\w+)", code) + re.findall(r"event['\"]?\s*:\s*['\"](\w+)", code)
    return {"meta_pixel": bool(re.search(r"connect\.facebook\.net|fbevents\.js|fbq\(\s*['\"]init", src + code)),
            "gtm": "googletagmanager.com/gtm" in src + code or "GTM-" in code, "ga": "gtag(" in code or "google-analytics" in src,
            "tiktok": "analytics.tiktok.com" in src + code, "hyros": "hyros" in (src + code).lower(), "custom_events": sorted(set(ev))}


def headline_formula(h1_text, sub=""):
    parts = []
    if FIGURE.search(h1_text) or re.search(r"\b\d+\b", h1_text): parts.append("[specific outcome+number]")
    else: parts.append("[specific outcome]")
    if TIMEFRAME.search(h1_text): parts.append("in [timeframe]")
    if NAMED.search(h1_text + " " + sub): parts.append("using [named system]")
    if FIGURE.search(sub): parts.append("behind [proof figure]")
    return " ".join(parts)


def page(html, role="register"):
    root = htmltree.parse(html)
    blocks = _blocks(root)
    all_ctas = _cta_nodes(root)
    secs = []
    for i, n in enumerate(blocks):
        imgs = _imgs(n); head = _heading(n)
        ctas = [c for c in all_ctas if _within(c, n)]
        words = len(n.get_text().split())
        typ = _classify(n, i, len(blocks), role, imgs, ctas, head, words)
        el = _elements(n, typ, imgs, ctas, head)
        s = {"type": typ, "order": i + 1, "layout": _layout(n, imgs), "bg": None, "copy_framework": _framework(typ, n, head), "elements": el,
             "cta": {"label_pattern": _cta_pattern(ctas), "count_in_section": len(ctas)}, "word_count": words}
        if typ == "hero":
            s["parts"] = [p for p, ok in (("authority", "third_party_screenshot" in el), ("countdown", "countdown" in el)) if ok]
        secs.append((n, s))
    tokens = design_tokens(root)
    for n, s in secs: s["bg"] = _bg(n, tokens["mode"])
    rp = re.search(r"no (?:guaranteed )?replay|replay (?:is )?not guaranteed|may not (?:be|send) a replay", root.get_text(), re.I)
    rp2 = re.search(r"replay (?:available|sent|will be)", root.get_text(), re.I)
    return {"role": role, "sections": [s for _, s in secs], "cta_total": len(all_ctas), "form": _form(root),
            "urgency": {"countdown_to_real_event": _countdown_target(root)["fixed_target"], "evergreen_timer": _countdown_target(root)["evergreen"],
                        "replay_policy": "no guaranteed replay" if rp else ("replay available" if rp2 else "not stated")},
            "_tokens": tokens, "_tracking": tracking(root),
            "_h1": next((h.get_text() for h in root.iter() if h.tag == "h1"), ""), "_sub": _sub_after_h1(root)}


def _sub_after_h1(root):
    seen = False
    for n in root.iter():
        if n.tag == "h1": seen = True
        elif seen and n.tag == "p": return n.get_text()
    return ""


def _within(c, n):
    p = c
    while p is not None:
        if p is n: return True
        p = p.parent
    return False


def _cta_pattern(ctas):
    if not ctas: return ""
    t = ctas[0].get_text()
    verb = (ACTION.search(t).group(0).strip().title() if ACTION.search(t) else "Action")
    return f"{verb} [object]" + (" →" if "→" in t or "->" in t else "")


def teardown(pages, ref_id, source_url="", evidence=None):
    """pages: [{"role": "register"|"confirm"|..., "html": "..."}] -> Teardown dict (F5.5 schema)."""
    out_pages, tokens, track, formulas = [], None, {}, []
    for p in pages:
        pg = page(p.get("html") or "", p.get("role") or "register")
        if tokens is None: tokens = pg["_tokens"]
        for k, v in pg["_tracking"].items():
            track[k] = sorted(set(track.get(k, [])) | set(v)) if isinstance(v, list) else (track.get(k) or v)
        if pg["role"] == "register" and pg["_h1"]: formulas.append(headline_formula(pg["_h1"], pg["_sub"]))
        out_pages.append({k: v for k, v in pg.items() if not k.startswith("_")})
    return {"ref_id": ref_id, "source_url": source_url, "captured_at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()), "evidence": evidence or {},
            "pages": out_pages, "design_tokens": tokens or {}, "tracking": track, "headline_formulas": formulas}


def sequence(page_td):
    """Flatten a page into the comparable type sequence; hero parts expand as hero(+authority,+countdown)."""
    return [s["type"] for s in page_td["sections"]]


def raw_text(html):
    """Section texts for the tenant-internal capture file (originality checks only; never served or stored in the teardown)."""
    root = htmltree.parse(html)
    return [n.get_text() for n in _blocks(root)]
