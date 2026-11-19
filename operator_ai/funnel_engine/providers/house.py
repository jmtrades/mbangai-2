"""Route D: the house reference library. Structure only: section order, CTA count, form shape and style tokens.
No copy, images or brand marks are stored, so nothing here can be reproduced as someone else's page.
R-001 is MBang's own webinar funnel (Appendix F3), the reference the engine is tested against.
P9 #18: R-002..R-008 add one structural reference per funnel kind (VSL page, application/call booking, challenge, lead magnet,
low-ticket, local service, B2B), each with niche tags, so members without the Ad Library token or pasted links don't all get one shape."""
from ..records import AdRecord

LIBRARY = {
    "R-001": {
        "id": "R-001", "kind": "webinar", "niches": ["coaching", "consulting", "agency", "course", "info product", "trading", "business"],
        "advertiser": "House reference (webinar funnel)",
        "registration": {
            "sequence": ["hero", "learn", "host", "proof_dashboard", "proof_wall", "challenge_close", "final_cta", "disclaimer"],
            "hero_parts": ["authority", "countdown"],
            "cta_total": 4,
            "form": {"type": "two_step_modal", "fields": ["first", "last", "email", "phone_cc"]},
            "style": {"mode": "dark", "font": "Inter", "weight": 800, "emphasis": "chrome_gradient"},
            "tokens": {"mode": "dark", "accent_treatment": "chrome-gradient-text", "button": "platinum-gradient", "head_font": "Inter", "head_weight": 800,
                       "tracking_em": -0.025, "label_style": "11px/0.22em/upper", "container_px": 1100, "section_pad_px": [80, 112], "radius_px": 16,
                       "imagery": ["proof_screenshot", "real_photo"], "motion": "reveal+reduced-motion"},
        },
        "thank_you": {"sequence": ["progress", "countdown", "steps", "disclaimer"], "steps": 3},
        "days_active": 180, "ads": 12, "active": True,
    },    "R-002": {"id": "R-002", "kind": "vsl", "niches": ["coaching", "course", "info product", "consulting", "trading", "health", "wellness"], "advertiser": "House reference (VSL page)", "registration": {"sequence": ["hero", "video", "who_for", "mechanism", "offer", "faq", "final_cta", "disclaimer"], "hero_parts": [], "hero_elements": ["h1", "sub_specifics", "video", "cta", "microcopy"], "cta_total": 3, "form": {"type": "inline", "fields": ["first", "email"]}, "style": {"mode": "light", "font": "Fraunces", "weight": 700, "emphasis": "underline"}, "tokens": {"mode": "light", "accent_treatment": "hand-underline", "button": "solid-accent", "head_font": "Fraunces", "head_weight": 700, "tracking_em": -0.02, "label_style": "11px/0.18em/upper", "container_px": 980, "section_pad_px": [72, 96], "radius_px": 10, "imagery": ["real_photo"], "motion": "reveal+reduced-motion"}}, "thank_you": {"sequence": ["steps", "video", "disclaimer"], "steps": 3}, "days_active": 160, "ads": 9, "active": True},
    "R-003": {"id": "R-003", "kind": "application", "niches": ["consulting", "agency", "b2b", "high ticket", "mentoring", "done for you"], "advertiser": "House reference (application funnel)", "registration": {"sequence": ["hero", "who_for", "mechanism", "authority", "faq", "final_cta", "disclaimer"], "hero_parts": [], "hero_elements": ["h1", "sub_specifics", "cta"], "cta_total": 2, "form": {"type": "multi_step", "fields": ["first", "last", "email", "phone_cc", "business", "revenue_band", "goal"]}, "style": {"mode": "dark", "font": "Manrope", "weight": 700, "emphasis": "solid_block"}, "tokens": {"mode": "dark", "accent_treatment": "solid-highlight", "button": "outline-accent", "head_font": "Manrope", "head_weight": 700, "tracking_em": -0.02, "label_style": "11px/0.18em/upper", "container_px": 1040, "section_pad_px": [64, 96], "radius_px": 6, "imagery": ["real_photo"], "motion": "reveal+reduced-motion"}}, "thank_you": {"sequence": ["progress", "steps", "disclaimer"], "steps": 3}, "days_active": 200, "ads": 10, "active": True},
    "R-004": {"id": "R-004", "kind": "challenge", "niches": ["fitness", "weight loss", "nutrition", "health", "wellness", "language", "education", "creative", "personal development", "yoga"], "advertiser": "House reference (5-day challenge)", "registration": {"sequence": ["hero", "learn", "mechanism", "who_for", "faq", "final_cta", "disclaimer"], "hero_parts": [], "hero_elements": ["eyebrow_date", "h1", "sub_specifics", "countdown", "cta"], "cta_total": 3, "form": {"type": "two_step_modal", "fields": ["first", "email", "phone_cc"]}, "style": {"mode": "light", "font": "Poppins", "weight": 800, "emphasis": "marker"}, "tokens": {"mode": "light", "accent_treatment": "marker-highlight", "button": "pill-accent", "head_font": "Poppins", "head_weight": 800, "tracking_em": -0.02, "label_style": "12px/0.12em/upper", "container_px": 1000, "section_pad_px": [64, 88], "radius_px": 24, "imagery": ["real_photo", "illustration"], "motion": "reveal+reduced-motion"}}, "thank_you": {"sequence": ["countdown", "steps", "progress", "disclaimer"], "steps": 3}, "days_active": 150, "ads": 14, "active": True},
    "R-005": {"id": "R-005", "kind": "lead_magnet", "niches": ["course", "info product", "creator", "ecommerce", "education", "real estate", "finance"], "advertiser": "House reference (lead magnet)", "registration": {"sequence": ["hero", "learn", "authority", "final_cta", "disclaimer"], "hero_parts": [], "hero_elements": ["h1", "sub_specifics", "mockup", "cta"], "cta_total": 2, "form": {"type": "inline", "fields": ["first", "email"]}, "style": {"mode": "light", "font": "DM Sans", "weight": 700, "emphasis": "colour_word"}, "tokens": {"mode": "light", "accent_treatment": "accent-word", "button": "solid-accent", "head_font": "DM Sans", "head_weight": 700, "tracking_em": -0.02, "label_style": "11px/0.18em/upper", "container_px": 960, "section_pad_px": [56, 80], "radius_px": 12, "imagery": ["mockup"], "motion": "reveal+reduced-motion"}}, "thank_you": {"sequence": ["steps", "content", "disclaimer"], "steps": 3}, "days_active": 190, "ads": 8, "active": True},
    "R-006": {"id": "R-006", "kind": "low_ticket", "niches": ["course", "info product", "creator", "fitness", "productivity", "templates"], "advertiser": "House reference (low-ticket offer page)", "registration": {"sequence": ["hero", "offer", "learn", "who_for", "guarantee", "faq", "final_cta", "disclaimer"], "hero_parts": [], "hero_elements": ["h1", "sub_specifics", "price_block", "cta"], "cta_total": 3, "form": {"type": "checkout_link", "fields": ["email"]}, "style": {"mode": "light", "font": "Inter", "weight": 800, "emphasis": "none"}, "tokens": {"mode": "light", "accent_treatment": "plain", "button": "solid-dark", "head_font": "Inter", "head_weight": 800, "tracking_em": -0.03, "label_style": "11px/0.14em/upper", "container_px": 1040, "section_pad_px": [56, 88], "radius_px": 8, "imagery": ["mockup", "real_photo"], "motion": "reveal+reduced-motion"}}, "thank_you": {"sequence": ["steps", "disclaimer"], "steps": 3}, "days_active": 170, "ads": 11, "active": True},
    "R-007": {"id": "R-007", "kind": "local_service", "niches": ["local", "physio", "physiotherapy", "dental", "dentist", "clinic", "plumbing", "roofing", "salon", "trades", "home services", "chiropractor"], "advertiser": "House reference (local service booking)", "registration": {"sequence": ["hero", "mechanism", "who_for", "authority", "faq", "final_cta", "disclaimer"], "hero_parts": [], "hero_elements": ["h1", "sub_specifics", "phone_line", "cta"], "cta_total": 3, "form": {"type": "multi_step", "fields": ["first", "last", "email", "phone_cc", "postcode", "service", "preferred_time"]}, "style": {"mode": "light", "font": "Source Sans 3", "weight": 700, "emphasis": "none"}, "tokens": {"mode": "light", "accent_treatment": "plain", "button": "solid-accent", "head_font": "Source Sans 3", "head_weight": 700, "tracking_em": -0.01, "label_style": "12px/0.08em/upper", "container_px": 1080, "section_pad_px": [56, 80], "radius_px": 8, "imagery": ["real_photo"], "motion": "reveal+reduced-motion"}}, "thank_you": {"sequence": ["steps", "disclaimer"], "steps": 3}, "days_active": 210, "ads": 9, "active": True},
    "R-008": {"id": "R-008", "kind": "b2b", "niches": ["saas", "software", "b2b", "it services", "recruitment", "finance", "accounting", "bookkeeping"], "advertiser": "House reference (B2B webinar)", "registration": {"sequence": ["hero", "learn", "authority", "who_for", "host", "faq", "final_cta", "disclaimer"], "hero_parts": [], "hero_elements": ["eyebrow_date", "h1", "sub_specifics", "countdown", "cta"], "cta_total": 3, "form": {"type": "inline", "fields": ["first", "last", "email", "company", "role"]}, "style": {"mode": "light", "font": "IBM Plex Sans", "weight": 600, "emphasis": "none"}, "tokens": {"mode": "light", "accent_treatment": "plain", "button": "solid-dark", "head_font": "IBM Plex Sans", "head_weight": 600, "tracking_em": -0.01, "label_style": "11px/0.1em/upper", "container_px": 1120, "section_pad_px": [64, 96], "radius_px": 4, "imagery": ["real_photo", "diagram"], "motion": "reveal+reduced-motion"}}, "thank_you": {"sequence": ["countdown", "steps", "disclaimer"], "steps": 3}, "days_active": 175, "ads": 12, "active": True},
}


def available(): return (True, "")


def get(rid): return LIBRARY.get(rid)


FTYPE = {"webinar": "webinar", "challenge": "webinar", "b2b": "webinar", "vsl": "vsl", "low_ticket": "lead_magnet", "application": "application",
         "local_service": "application", "lead_magnet": "lead_magnet"}


def matches(niche, ftype=""):
    n = (niche or "").lower()
    hit = [r for r in LIBRARY.values() if any(k in n for k in r["niches"])] or list(LIBRARY.values())
    if ftype and not any(FTYPE.get(r["kind"]) == ftype for r in hit):   # e.g. a dental webinar: keep the niche match and add webinar shapes
        hit += [r for r in LIBRARY.values() if FTYPE.get(r["kind"]) == ftype and r not in hit]
    return hit


def search(keywords, countries=("GB",), since_days=365, ftype=""):
    import time
    now = time.time()
    out = []
    for r in matches(" ".join(keywords or []), ftype):
        out.append(AdRecord(provider="house", library_id=r["id"], advertiser=r["advertiser"], link_url=f"house://{r['id']}", active=r["active"],
                            body=" ".join(r["niches"]) + " " + r["kind"].replace("_", " ") + (" free training" if FTYPE.get(r["kind"]) == "webinar" else ""),
                            started=now - r["days_active"] * 86400, creatives_count=r["ads"]))
    return out
