"""Reference selection and blueprint (Appendix F5.6).
The blueprint = the primary reference's page sequence and section order + SOP additions + design tokens, where
*structure* tokens come from the reference and *identity* tokens (palette, fonts, logo, photos) come from the member.
A distinctness seed H(tenant, niche, primary ref, brand) picks section variants, the emphasis treatment and the
microcopy style inside what the reference allows, so two members modelled on the same reference still differ."""
import colorsys, hashlib, re
from .. import funnel_design as FD

VARIANTS = 3                     # every section type ships >= 3 production variants (sections/)
PROOF_TYPES = {"proof_dashboard", "proof_wall", "testimonial"}
STRUCTURE_KEYS = ("mode", "accent_treatment", "button", "head_weight", "tracking_em", "label_style", "container_px", "section_pad_px", "radius_px",
                  "imagery", "motion")
EMPHASIS = {  # reference treatment -> treatments of the same family the seed may pick from
    "chrome-gradient-text": ["chrome-gradient-text", "accent-gradient-text", "chrome-underline"],
    "gradient-text": ["accent-gradient-text", "duotone-gradient-text", "chrome-gradient-text"],
    "highlight-marker": ["highlight-marker", "underline-sweep", "pill-highlight"],
    "solid-accent": ["solid-accent", "underline-sweep", "highlight-marker"],
}
MICROCOPY = ["reassure", "specific", "plain"]
SANS = ["intertight", "manrope", "outfit", "spacegrotesk", "inter", "plexsans"]
SERIF = ["fraunces", "playfair", "lora"]
QUALITY_MIN = 0.35
CONFIRM_SOP = [  # thank-you page per the webinar SOP (F5.7): progress framing, countdown, steps, optional video, survey, disclaimer
    {"type": "progress"}, {"type": "countdown"}, {"type": "steps", "steps": 3}, {"type": "video", "optional": True, "hidden_until_supplied": True},
    {"type": "survey", "questions": 2}, {"type": "disclaimer"}]


def seed_for(tenant_id, niche, ref_id, brand):
    return int(hashlib.sha256("|".join(str(x or "").strip().lower() for x in (tenant_id, niche, ref_id, brand)).encode()).hexdigest()[:12], 16)


def _bits(seed, shift, n): return (seed >> shift) % n


def infer_type(td):
    reg = next((p for p in td.get("pages") or [] if p.get("role") == "register"), None) or ((td.get("pages") or [{}])[0])
    types = [s["type"] for s in reg.get("sections") or []]
    els = {e for s in reg.get("sections") or [] for e in s.get("elements") or []}
    if "countdown" in els or "eyebrow_date" in els: return "webinar"
    if "video" in types or "video" in els: return "vsl"
    if len((reg.get("form") or {}).get("fields") or []) >= 6: return "application"
    return "lead_magnet"


def select(candidates, ftype="", quality_min=QUALITY_MIN):
    """candidates: [{"teardown": td, "score": ranking score}] best first -> (primary, [<=2 secondaries])."""
    ok = [c for c in candidates if (c.get("score") or 0) >= quality_min] or list(candidates)
    match = [c for c in ok if not ftype or infer_type(c["teardown"]) == ftype] or ok
    if not match: return None, []
    primary = match[0]
    rest = [c for c in ok if c is not primary][:2]
    return primary, rest


def _dark_palette(accent, seed):
    r, g, b = (int(accent[i:i + 2], 16) / 255 for i in (1, 3, 5))
    h, l, s = colorsys.rgb_to_hls(r, g, b)
    hx = lambda hh, ll, ss: "#" + "".join(f"{round(c * 255):02x}" for c in colorsys.hls_to_rgb(hh, ll, ss))
    bg = hx(h, 0.045 + 0.01 * _bits(seed, 20, 3), min(s, 0.25))
    surface = hx(h, 0.10, min(s, 0.2)); line = hx(h, 0.18, min(s, 0.15))
    acc_light = hx(h, 0.68, max(0.55, s))            # accents must read on near-black
    return {"bg": bg, "surface": surface, "text": "#f5f5f6", "muted": "#a6a6ad", "line": line, "accent": acc_light, "accent_deep": accent}


def identity_tokens(intake, structure, seed):
    """Member identity: palette from their brand or site (funnel_design keeps the WCAG checks), their fonts if given,
    else a pairing with similar metrics to the reference (same class and weight)."""
    prof = {"niche": intake.get("niche"), "offer": intake.get("offer"), "business_name": intake.get("brand"), "tone": intake.get("tone")}
    d = FD.design_for(prof, brand=intake.get("brand") or "", website_kit=intake.get("website_kit"), named_colour=intake.get("brand_colour"))
    if structure.get("mode") == "dark":
        pal = _dark_palette(d["accent"], seed)
    else:
        pal = {"bg": d["paper"], "surface": d["soft"], "text": d["ink"], "muted": d["muted"], "line": d["line"], "accent": d["accent"], "accent_deep": d["accent"]}
    fonts = intake.get("fonts") or {}
    ref_font = (structure.get("head_font") or "").lower().replace(" ", "")
    serif_ref = ref_font in SERIF or ref_font in ("georgia", "playfairdisplay", "times")
    pool = [f for f in (SERIF if serif_ref else SANS) if f != ref_font] or SANS
    head = fonts.get("head") or pool[_bits(seed, 24, len(pool))]
    body = fonts.get("body") or ("inter" if head != "inter" else "manrope")
    return {"palette": pal, "palette_source": d["source"], "head_font": head, "body_font": body, "fonts_source": "member" if fonts.get("head") else "matched",
            "logo": intake.get("logo") or "", "photos": list(intake.get("photos") or []), "brand": intake.get("brand") or ""}


def _page(pg, seed, salt, has_proof):
    out = []
    for i, s in enumerate(pg.get("sections") or []):
        t = s["type"]
        sec = {"type": t, "variant": _bits(seed, (salt * 7 + i * 3) % 40, VARIANTS), "framework": s.get("copy_framework") or "content",
               "elements": list(s.get("elements") or []), "word_target": int(s.get("word_count") or 0), "layout": s.get("layout"), "bg": s.get("bg"),
               "cta": (s.get("cta") or {}).get("count_in_section", 0), "source": "reference"}
        if s.get("parts"): sec["parts"] = list(s["parts"])
        if t in PROOF_TYPES:
            sec["requires_proof"] = True
            if not has_proof: sec["omitted"] = "no_verified_proof"
        out.append(sec)
    return out


def build(primary, secondaries=(), intake=None, tenant_id="", proof_items=()):
    """primary/secondaries: teardown dicts. Returns the blueprint the generator renders."""
    intake = intake or {}
    td = primary
    seed = seed_for(tenant_id, intake.get("niche"), td.get("ref_id"), intake.get("brand"))
    verified = [p for p in proof_items or [] if p.get("verified")]
    structure = {k: (td.get("design_tokens") or {}).get(k) for k in STRUCTURE_KEYS}
    structure["head_font"] = (td.get("design_tokens") or {}).get("head_font")
    allowed = EMPHASIS.get(structure.get("accent_treatment") or "solid-accent", EMPHASIS["solid-accent"])
    emphasis = allowed[_bits(seed, 8, len(allowed))]
    micro = MICROCOPY[_bits(seed, 12, len(MICROCOPY))]
    pages, additions, todos = [], [], []
    roles = {p.get("role"): p for p in td.get("pages") or []}
    reg = roles.get("register") or (td.get("pages") or [{}])[0]
    rsecs = _page(reg, seed, 1, bool(verified))
    # Mechanics the primary lacks, taken from secondaries (F3 "gaps we should beat": a VSL slot on registration).
    if not any(s["type"] == "video" for s in rsecs):
        for sec in secondaries or []:
            sreg = next((p for p in sec.get("pages") or [] if p.get("role") == "register"), None)
            if sreg and any(s["type"] == "video" for s in sreg.get("sections") or []):
                rsecs.insert(1, {"type": "video", "variant": _bits(seed, 30, VARIANTS), "framework": "video_embed", "elements": ["video"], "word_target": 20,
                                 "cta": 0, "source": f"secondary:{sec.get('ref_id')}", "optional": True, "hidden_until_supplied": True})
                additions.append("video_from_secondary"); break
    if not rsecs or rsecs[-1]["type"] != "disclaimer":
        rsecs.append({"type": "disclaimer", "variant": 0, "framework": "compliance_footer", "elements": [], "word_target": 40, "cta": 0, "source": "sop"})
        additions.append("disclaimer")
    pages.append({"role": "register", "sections": rsecs, "cta_total": reg.get("cta_total", 0), "form": reg.get("form") or {},
                  "urgency": reg.get("urgency") or {}})
    conf = roles.get("confirm") or roles.get("thank_you")
    csecs = _page(conf, seed, 2, bool(verified)) if conf else []
    have = {s["type"] for s in csecs}
    for i, sop in enumerate(CONFIRM_SOP):
        if sop["type"] not in have:
            s = {"variant": _bits(seed, 34 + i, VARIANTS), "framework": sop["type"], "elements": [], "word_target": 30, "cta": 0, "source": "sop", **sop}
            if sop["type"] == "disclaimer" or not csecs: csecs.append(s)
            else:
                at = next((j for j, x in enumerate(csecs) if x["type"] == "disclaimer"), len(csecs))
                csecs.insert(at, s)
            additions.append(f"confirm:{sop['type']}")
    pages.append({"role": "confirm", "sections": csecs})
    if not verified: todos.append("Add 3 real results to unlock the proof wall.")
    if not intake.get("photos"): todos.append("Upload real photos of you (no stock people are used).")
    if not intake.get("confirmation_video"): todos.append("Record a 60-second confirmation video for the thank-you page (optional).")
    return {"ref_id": td.get("ref_id"), "secondary_ids": [s.get("ref_id") for s in secondaries or []], "seed": seed, "funnel_type": infer_type(td),
            "pages": pages, "tokens": {"structure": structure, "identity": identity_tokens(intake, structure, seed)},
            "emphasis": emphasis, "microcopy_style": micro, "sop_additions": additions, "todos": todos,
            "variant_vector": [s["variant"] for p in pages for s in p["sections"]], "headline_formulas": td.get("headline_formulas") or []}


def from_house(rid="R-001"):
    """A teardown-shaped dict from the house library entry (used when no captured teardown exists yet)."""
    from .providers import house
    r = house.get(rid)
    reg = r["registration"]
    secs = []
    for i, t in enumerate(reg["sequence"]):
        s = {"type": t, "order": i + 1, "copy_framework": "", "elements": [], "word_count": 0, "cta": {"count_in_section": 0}}
        if t == "hero": s["parts"] = list(reg["hero_parts"]); s["elements"] = list(reg.get("hero_elements") or ["eyebrow_date", "h1", "emph_phrase", "sub_specifics", "third_party_screenshot", "countdown", "cta", "microcopy"])
        if t == "video": s["elements"] = ["video"]
        secs.append(s)
    for s in secs:   # P9 #18: references differ in which sections carry a button
        if s["type"] in ("hero", "learn", "challenge_close", "final_cta", "offer"): s["cta"]["count_in_section"] = 1
    conf = [{"type": t, "order": i + 1, "elements": [], "word_count": 0} for i, t in enumerate(r["thank_you"]["sequence"])]
    return {"ref_id": rid, "source_url": f"house://{rid}", "evidence": {"days_active": r["days_active"], "ads": r["ads"]},
            "pages": [{"role": "register", "sections": secs, "cta_total": reg["cta_total"], "form": {"fields": list(reg["form"]["fields"]), "two_step_modal": True},   # the generator always renders the modal form; form.type in the reference is shape metadata
                       "urgency": {"countdown_to_real_event": True, "replay_policy": "no guaranteed replay"}},
                      {"role": "confirm", "sections": conf}],
            "design_tokens": dict(reg["tokens"]), "headline_formulas": ["[specific outcome+number] in [timeframe] using [named system] behind [proof figure]"]}
