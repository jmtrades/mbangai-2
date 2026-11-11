"""Route D: the house reference library. Structure only: section order, CTA count, form shape and style tokens.
No copy, images or brand marks are stored, so nothing here can be reproduced as someone else's page.
R-001 is MBang's own webinar funnel (Appendix F3), the reference the engine is tested against."""
from ..records import AdRecord

LIBRARY = {
    "R-001": {
        "id": "R-001", "kind": "webinar", "niches": ["coaching", "consulting", "agency", "course", "info product", "trading", "business"],
        "advertiser": "House reference (webinar funnel)",
        "registration": {
            "sequence": ["hero", "learn", "host", "proof_dashboard", "proof_wall", "challenge_close", "final_cta", "disclaimer"],
            "hero_parts": ["authority", "countdown"],
            "cta_total": 4,
            "form": {"type": "two_step_modal", "fields": ["first_name", "email", "phone", "consent"]},
            "style": {"mode": "dark", "font": "Inter", "weight": 800, "emphasis": "chrome_gradient"},
        },
        "thank_you": {"sequence": ["steps", "countdown", "progress"], "steps": 3},
        "days_active": 180, "ads": 12, "active": True,
    },
}


def available(): return (True, "")


def get(rid): return LIBRARY.get(rid)


def matches(niche):
    n = (niche or "").lower()
    return [r for r in LIBRARY.values() if any(k in n for k in r["niches"])] or list(LIBRARY.values())


def search(keywords, countries=("GB",), since_days=365):
    import time
    now = time.time()
    out = []
    for r in matches(" ".join(keywords or [])):
        out.append(AdRecord(provider="house", library_id=r["id"], advertiser=r["advertiser"], link_url=f"house://{r['id']}", active=r["active"],
                            started=now - r["days_active"] * 86400, creatives_count=r["ads"]))
    return out
