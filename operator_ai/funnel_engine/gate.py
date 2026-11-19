"""Quality gate (Appendix F5.9). Runs on every build and every member edit, before the member sees the result.
  1 structure   section sequence similarity >= 0.75 vs the primary (omitted proof and SOP additions allowed), CTAs within ±1, form steps equal
  2 visual      vision rubric (mean >= 8, no item < 7) when a vision model is available + automatic token checks within ±15%
  3 standards   existing funnel_qa checks (run by the caller on rendered pages)
  4 originality no 8-word run (5 in H1/H2) shared with reference text, no competitor names/domains, no reused reference image
  5 distinct    composite similarity < 0.80 against every other funnel on the platform with the same reference or niche
  6 truth       every figure traced, countdown == real event/deadline, no proof section without verified items, claim scrubs
Blocking layers: 1, 4, 5, 6 (and 2 when it was actually scored). The result is stored with the site and summarised for the member."""
import io, math, re
from . import teardown as T, htmltree
from .generate import page_numbers, SCARCITY, GUARANTEE

SEQ_MIN = 0.75
DISTINCT_MAX = 0.80
TOL = 0.15
RUBRIC = ("hierarchy", "spacing_rhythm", "type_contrast", "premium", "imagery", "mobile_finish")
EXEMPT_DROP = {"proof_dashboard", "proof_wall", "testimonial"}
SOP_ADD = {"video", "survey", "disclaimer", "progress", "steps", "countdown"}


# ---------------------------------------------------------------- 1. structure
def lev(a, b):
    prev = list(range(len(b) + 1))
    for i, x in enumerate(a, 1):
        cur = [i]
        for j, y in enumerate(b, 1):
            cur.append(min(prev[j] + 1, cur[j - 1] + 1, prev[j - 1] + (x != y)))
        prev = cur
    return prev[-1]


def seq_similarity(gen, ref, omitted=(), added=()):
    """Normalised Levenshtein similarity after removing allowed deviations (proof the member doesn't have yet, SOP additions)."""
    ref2 = [t for t in ref if t not in set(omitted)]
    gen2 = [t for t in gen if t not in set(added) or t in ref]
    n = max(len(ref2), len(gen2)) or 1
    return round(1 - lev(gen2, ref2) / n, 3)


def structure(gen_html, ref_page, bp_page, role="register"):
    g = T.page(gen_html, role)
    gs, rs = T.sequence(g), [s["type"] for s in ref_page.get("sections") or []]
    omitted = [s["type"] for s in bp_page.get("sections") or [] if s.get("omitted")]
    added = [s["type"] for s in bp_page.get("sections") or [] if s.get("source") != "reference"]
    sim = seq_similarity(gs, rs, omitted, added)
    cta_ref = ref_page.get("cta_total") or 0
    out = {"similarity": sim, "sequence": gs, "cta": g["cta_total"], "cta_ref": cta_ref, "problems": []}
    if sim < SEQ_MIN: out["problems"].append(f"section order drifted from the reference (similarity {sim} < {SEQ_MIN})")
    if role == "register" and abs(g["cta_total"] - cta_ref) > 1: out["problems"].append(f"{g['cta_total']} calls to action vs {cta_ref} in the reference")
    rf, gf = ref_page.get("form") or {}, g["form"]
    if role == "register" and bool(rf.get("two_step_modal")) != bool(gf.get("two_step_modal")): out["problems"].append("form steps don't match the reference")
    out["ok"] = not out["problems"]
    return out


# ---------------------------------------------------------------- 2. visual
def token_checks(gen_tokens, ref_tokens):
    out = []
    for k in ("head_weight", "container_px", "radius_px"):
        r, g = ref_tokens.get(k), gen_tokens.get(k)
        if r and g and abs(g - r) / r > TOL: out.append(f"{k} {g} is outside ±15% of the reference ({r})")
    rp, gp = ref_tokens.get("section_pad_px") or [], gen_tokens.get("section_pad_px") or []
    if rp and gp and abs(max(gp) - max(rp)) / max(rp) > TOL: out.append(f"section padding {max(gp)}px vs {max(rp)}px in the reference")
    if ref_tokens.get("mode") and gen_tokens.get("mode") and ref_tokens["mode"] != gen_tokens["mode"]: out.append("light/dark mode differs from the reference")
    return out


def rubric_verdict(scores):
    vals = [float(scores.get(k, 0)) for k in RUBRIC]
    mean = round(sum(vals) / len(vals), 2) if vals else 0
    low = [k for k in RUBRIC if float(scores.get(k, 0)) < 7]
    return {"mean": mean, "low": low, "ok": mean >= 8 and not low}


def visual(gen_html, ref_tokens, shots=None, vision=None):
    """shots: {"desktop": (gen_png, ref_png), "mobile": (...)}; vision(images, prompt) -> {item: score}. Without both, the rubric is
    'not_scored' (reported, not blocking) and only the automatic token checks run."""
    gen_tokens = T.design_tokens(htmltree.parse(gen_html))
    tc = token_checks(gen_tokens, ref_tokens)
    res = {"token_problems": tc, "rubric": "not_scored"}
    if shots and vision:
        per = {}
        for view, pair in shots.items():
            try: per[view] = rubric_verdict(vision(list(pair), "Score 1-10 for: " + ", ".join(RUBRIC) + ". JSON only."))
            except Exception as e: per[view] = {"ok": False, "error": str(e)[:120]}
        res["rubric"] = per
        res["rubric_ok"] = all(v.get("ok") for v in per.values())
    res["ok"] = not tc and res.get("rubric_ok", True)
    return res


# ---------------------------------------------------------------- 4. originality
def _words(t): return re.findall(r"[a-z0-9']+", (t or "").lower())


def shingles(t, n):
    w = _words(t)
    return {" ".join(w[i:i + n]) for i in range(max(0, len(w) - n + 1))}


def _headings(html):
    root = htmltree.parse(html)
    return " | ".join(n.get_text() for n in root.iter() if n.tag in ("h1", "h2"))


def _visible(html):
    root = htmltree.parse(html)
    return next((n for n in root.iter() if n.tag == "body"), root).get_text()


def ahash(png_bytes, size=8):
    """Perceptual average hash (64-bit) of an image; None when Pillow can't read it."""
    try:
        from PIL import Image
        im = Image.open(io.BytesIO(png_bytes)).convert("L").resize((size, size))
        px = list(im.getdata()); avg = sum(px) / len(px)
        return sum(1 << i for i, p in enumerate(px) if p >= avg)
    except Exception:
        return None


def hamming(a, b): return bin(a ^ b).count("1")


def originality(gen_html, refs, gen_images=(), phash_min=10):
    """refs: [{"text": [section texts], "names": [advertiser, brand, product, mechanism, domain...], "image_hashes": [int]}]."""
    probs = []
    text, heads = _visible(gen_html), _headings(gen_html)
    g8, g5 = shingles(text, 8), shingles(heads, 5)
    low = " ".join(_words(text))
    for r in refs or []:
        rt = " ".join(r.get("text") or [])
        hit = g8 & shingles(rt, 8)
        if hit: probs.append(f"copies an 8-word run from a reference: '{sorted(hit)[0]}'")
        hit5 = g5 & shingles(rt, 5)
        if hit5: probs.append(f"a heading copies a 5-word run from a reference: '{sorted(hit5)[0]}'")
        for nm in r.get("names") or []:
            n = " ".join(_words(nm.split("://")[-1].removeprefix("www.")))
            if len(n) >= 3 and re.search(rf"\b{re.escape(n)}\b", low): probs.append(f"names a competitor ({nm})")
        for gh in gen_images or ():
            if gh is None: continue
            for rh in r.get("image_hashes") or []:
                if rh is not None and hamming(gh, rh) <= phash_min: probs.append("reuses a reference image"); break
    return {"ok": not probs, "problems": sorted(set(probs))}


# ---------------------------------------------------------------- 5. distinctness
def _cos(a, b):
    ka = set(a) | set(b)
    dot = sum(a.get(k, 0) * b.get(k, 0) for k in ka)
    na, nb = math.sqrt(sum(v * v for v in a.values())), math.sqrt(sum(v * v for v in b.values()))
    return dot / (na * nb) if na and nb else 0.0


def _bag(text):
    out = {}
    for w in _words(text):
        if len(w) > 3: out[w] = out.get(w, 0) + 1
    return out


def fingerprint(bp, html):
    idt = bp["tokens"]["identity"]
    return {"variants": list(bp.get("variant_vector") or []), "identity": [idt["palette"]["accent"], idt["palette"]["bg"], idt["head_font"], idt["body_font"],
                                                                         bp.get("emphasis"), bp.get("microcopy_style")],
            "copy": _bag(_visible(html)), "ref_id": bp.get("ref_id")}


def similarity(a, b):
    va, vb = a["variants"], b["variants"]
    n = max(len(va), len(vb)) or 1
    v = sum(1 for x, y in zip(va, vb) if x == y) / n
    i = sum(1 for x, y in zip(a["identity"], b["identity"]) if x == y) / max(1, len(a["identity"]))
    if "copy" not in a or "copy" not in b:   # P9 #18: another workspace's build is compared on structure only (no words cross workspaces)
        return round((0.35 * v + 0.30 * i) / 0.65, 3)
    c = _cos(a["copy"], b["copy"])
    return round(0.35 * v + 0.30 * i + 0.35 * c, 3)


def distinctness(fp, others):
    worst = max((similarity(fp, o) for o in others or []), default=0.0)
    return {"ok": worst < DISTINCT_MAX, "max_similarity": worst, "compared": len(others or [])}


# ---------------------------------------------------------------- 6. truth
def truth(pages, allowed_numbers, event_iso=None, deadline_iso=None, has_verified_proof=False):
    probs = []
    for role, html in pages.items():
        for n in page_numbers(html):
            if n not in allowed_numbers: probs.append(f"{role}: the figure {n} isn't backed by your profile, proof or event")
        for t in re.findall(r'data-deadline="([^"]+)"', html):
            if t not in {x for x in (event_iso, deadline_iso) if x}: probs.append(f"{role}: countdown target {t} isn't your real event or deadline")
        if "data-evergreen" in html: probs.append(f"{role}: evergreen countdown timers aren't allowed")
        if not has_verified_proof and "data-proof=" in html: probs.append(f"{role}: proof shown without verified proof items")
        m = SCARCITY.search(_visible(html))
        if m: probs.append(f"{role}: fake scarcity ('{m.group(0)}')")
    return {"ok": not probs, "problems": sorted(set(probs))}


def run(out, bp, primary_td, refs=(), others=(), gen_images=(), shots=None, vision=None, guarantee_ok=False):
    """out: generate.build() result. Returns the gate record stored as site.json.gate."""
    roles = {p["role"]: p for p in primary_td.get("pages") or []}
    bpr = {p["role"]: p for p in bp["pages"]}
    st = structure(out["pages"]["register"], roles.get("register") or {}, bpr["register"], "register")
    vis = visual(out["pages"]["register"], primary_td.get("design_tokens") or {}, shots, vision)
    org = {"ok": True, "problems": []}
    for role, html in out["pages"].items():
        o = originality(html, refs, gen_images)
        org["problems"] += [f"{role}: {p}" for p in o["problems"]]
    org["ok"] = not org["problems"]
    fp = fingerprint(bp, out["pages"]["register"])
    dis = distinctness(fp, [o for o in others or [] if o.get("ref_id") == bp.get("ref_id") or o.get("niche") == bp.get("niche")] or others)
    tr = truth(out["pages"], out["numbers"], (out.get("event") or {}).get("iso"), None, has_verified_proof=any(
        s.get("requires_proof") and not s.get("omitted") for p in bp["pages"] for s in p["sections"]))
    if not guarantee_ok:
        for role, html in out["pages"].items():
            m = GUARANTEE.search(_visible(html))
            if m: tr["problems"].append(f"{role}: guarantee wording without a configured guarantee ('{m.group(0)}')"); tr["ok"] = False
    blocking = [("structure", st), ("originality", org), ("distinctness", dis), ("truth", tr)]
    if vis.get("rubric") != "not_scored": blocking.append(("visual", vis))
    ok = all(x["ok"] for _, x in blocking)
    return {"ok": ok, "structure": st, "visual": vis, "originality": org, "distinctness": dis, "truth": tr, "fingerprint": {k: v for k, v in fp.items() if k != "copy"},
            "failed": [n for n, x in blocking if not x["ok"]]}


def why_card(evidence, owner=False):
    """The member-facing 'Why this layout' card."""
    days = [e.get("days_active") for e in evidence or [] if e.get("days_active")]
    rng = f"{min(days)}–{max(days)} days" if len(days) > 1 else (f"{days[0]} days" if days else "a long time")
    base = f"Modelled on the structure of {len(evidence or [])} funnel{'s' if len(evidence or []) != 1 else ''} in your niche that have been running {rng}."
    if owner: return {"text": base, "links": [e.get("url") for e in evidence or [] if e.get("url")]}
    return {"text": f"Structure modelled on top-running funnels in your niche (running {rng}).", "links": []}
