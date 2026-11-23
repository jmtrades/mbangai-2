"""CLAUDE_NEXT_da246b4c F-29 + N19: the member-reachable JS that ships (web/dist) carries no provider or people names and no internal labels.
Owner-only views (Console, Ops*, Owner*, Evals) are excluded. Build first: cd web && npm run build. Also guards the API wording."""
import re
from pathlib import Path
import pytest

ROOT = Path(__file__).resolve().parent.parent
DIST = ROOT / "web" / "dist" / "assets"
OWNER_ONLY = re.compile(r"^(?:Console|Scorecard|Ops[A-Z]\w*|Owner[A-Z]\w*|Evals|SupportQueue|Members|Students|KbImport|Knowledge|Audit)[-.]")
PROVIDERS = re.compile(r"\b(?:Higgsfield|HIGGSFIELD_API_KEY|ElevenLabs|Kajabi|Wistia|xAI|Grok)\b")
LABELS = re.compile(r"METHOD_LAB|TEMPLATE FALLBACK|template fallback|\(light\)|AI budget|browser_minute(?!\s*:)")   # RESUME_f630ce8f 1b: spec regex restored   # a key in a label map is fine; shown text is not


def _chunks():
    if not DIST.exists(): pytest.skip("web/dist not built (run: cd web && npm run build) - required in the pre-push check")
    return [p for p in DIST.glob("*.js") if not OWNER_ONLY.match(p.name)]


def test_member_bundles_have_no_provider_names():
    bad = {}
    for p in _chunks():
        s = p.read_text(encoding="utf-8", errors="replace")
        hits = sorted(set(m.group(0) for m in PROVIDERS.finditer(s)))
        if hits: bad[p.name] = hits
    assert not bad, bad


def test_member_bundles_have_no_internal_labels():
    bad = {}
    for p in _chunks():
        s = p.read_text(encoding="utf-8", errors="replace")
        hits = sorted(set(m.group(0) for m in LABELS.finditer(s)))
        if hits: bad[p.name] = hits
    assert not bad, bad


def test_member_api_wording_has_no_internal_labels():
    from operator_ai import webinar_system, build_kit, buyer
    assert webinar_system.LIGHT["label"] == "Webinar plan"
    for mod in (build_kit, buyer):
        src = Path(mod.__file__).read_text(encoding="utf-8")
        assert "TEMPLATE FALLBACK: AI writing" not in src and "until an AI budget is switched on" not in src


# CLAUDE_JUNIOR_ITEMS_d108d5db rule 6 / JI-01: provider and model names are allowed ONLY on the public legal pages that must name
# processors by law. Every other legal page and the member-reachable API responses stay clean.
LEGAL_ALLOWED = frozenset({"/privacy", "/subprocessors"})
OTHER_PUBLIC = ("/terms", "/refunds", "/acceptable-use", "/cookies", "/ai-disclaimer", "/support", "/data-deletion")
MEMBER_GETS = ("/api/leads/suggested", "/api/me/name", "/api/operator/jobs", "/api/operator/report", "/api/leads")


def test_only_the_legal_allow_list_names_providers():
    from fastapi.testclient import TestClient
    from operator_ai import app as A
    c = TestClient(A.app)
    for p in OTHER_PUBLIC:
        hits = sorted(set(m.group(0) for m in PROVIDERS.finditer(c.get(p).text)))
        assert not hits, (p, hits)


def test_member_api_responses_have_no_provider_names_or_rule_ids():
    from tests.test_v2 import client
    c = client("setter")
    for p in MEMBER_GETS:
        r = c.get(p)
        if r.status_code in (403, 404): continue
        hits = sorted(set(m.group(0) for m in PROVIDERS.finditer(r.text))) + re.findall(r"\b(?:ap|ads|crm|acct|sms|email|vsl|funnel|outreach)\.[jg]\.\w+", r.text)
        assert not hits, (p, hits)
