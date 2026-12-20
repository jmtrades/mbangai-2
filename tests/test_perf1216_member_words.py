"""Perfection round (16 Dec 2026), section 0 rule: member-facing output never names a model maker or model (Claude, GPT, Grok,
Anthropic, OpenAI, xAI), the CRM vendor (GoHighLevel, HighLevel, GHL), Haynes, a lesson or module by number, "SOP", "cited" or
"programme library". Owner and staff pages may.

This is the automated scan the rule asks for:
  * every GET route a member workspace can call (generated from the app's own routers, so a new route is scanned the day it is added);
  * every asset type that is built without a model call: funnel pages (all pages of both funnel kinds, for five DEMO businesses),
    slide decks, creative sets and the fallback ad copy;
  * the text a member can read in the web app's views that are not behind the owner check.
Found on the first run and fixed in this change: /api/studio ("... SOP" in two rule lines), /api/ops/retention/onboarding-sequence
("SOP onboarding 9-10") and /api/tenant/setup ("a cited source").
CONTROLLED: TestClient, no network, no AI. All data is fictional and marked DEMO."""
import json
import re
from pathlib import Path

import pytest

from tests.test_L07_member_surface_clean import member, _gets, _fill  # noqa: F401  (the member-workspace fixture and the route list)

# Case matters for the short ones: "sop" inside a key such as sop_timing is not a word a member reads, "SOP" is.
ATTRIBUTION = re.compile(r"saved course notes|programme['’]s (?:training|material|own sales rules)|every programme tool", re.I)
BANNED = re.compile(
    rf"(?i:{ATTRIBUTION.pattern}|Lessons:|the course['’]s|course passage|programme['’]s method|LOCKED NAMES FROM THE OFFER|Earlier in this chat the owner said|/api/mbang/deliverables/|your your CRM|Activation: commit|\bcitations?\b)|"
    r"\bClaude\b|\bChatGPT\b|\bGPT(?:-?\d[\w.]*)?\b|\bGrok\b|\bAnthropic\b|\bOpenAI\b|\bxAI\b"
    r"|\bGoHighLevel\b|\bHighLevel\b|\bGHL\b|\bHaynes\b|\bSOPs?\b"
    r"|\b[Cc]ited\b|\b[Pp]rogramme library\b|\b(?:[Ll]esson|[Mm]odule)\s+#?\d+\b")
ROOT = Path(__file__).resolve().parents[1]

DEMO = [
    {"username": "demo-fitness", "business_name": "DEMO Iron Path Coaching", "niche": "online fitness coaching", "avatar": "busy dads over 35",
     "audience": "busy dads over 35", "offer": "12-week strength reset", "tone": "blunt and direct"},
    {"username": "demo-property", "business_name": "DEMO Keystone Property Mentoring", "niche": "real estate investing mentor",
     "avatar": "first-time landlords", "audience": "first-time landlords", "offer": "first rental deal programme", "tone": "calm and premium"},
    {"username": "demo-agency", "business_name": "DEMO Northbeam B2B", "niche": "B2B lead generation agency", "avatar": "SaaS founders at 20 staff",
     "audience": "SaaS founders at 20 staff", "offer": "outbound pipeline retainer", "tone": "expert, no-nonsense"},
    {"username": "demo-wellness", "business_name": "DEMO Rooted Calm Studio", "niche": "yoga and wellness for new mums", "avatar": "new mums",
     "audience": "new mums", "offer": "8-week online classes", "tone": "warm and gentle"},
    {"username": "demo-finance", "business_name": "DEMO Ledgerwise", "niche": "bookkeeping for trades", "avatar": "plumbers and electricians",
     "audience": "plumbers and electricians", "offer": "monthly books done for you", "tone": "friendly and playful"},
]


def hits(text):
    return [text[max(0, m.start() - 50):m.end() + 30].replace("\n", " ") for m in BANNED.finditer(text or "")]


# ------------------------------------------------------------------ the scan itself is honest
@pytest.mark.parametrize("bad", ["Built with Claude", "GPT-4 wrote this", "ask ChatGPT", "Grok said", "by Anthropic", "OpenAI model", "xAI credits",
                                 "your GoHighLevel account", "open HighLevel", "sync to GHL", "the Haynes method", "see the SOP", "two SOPs",
                                 "as cited above", "the programme library", "Lesson 4 covers it", "module 12",
                                 "saved course notes", "the programme's training", "your programme’s material",
                                 "the programme's own sales rules", "every programme tool"])
def test_the_scan_catches_each_banned_word(bad):
    assert hits(bad), bad


@pytest.mark.parametrize("fine", ["sop_timing", "the lesson I learned", "a module of the course", "explicit", "excited to start", "MBang AI",
                                  "their CRM", "the method", "highlevel_location_id", "claude_key", "gpt", "soprano", "lessons 1"])
def test_the_scan_leaves_ordinary_words_and_keys_alone(fine):
    assert not hits(fine), fine


# ------------------------------------------------------------------ every member GET route
def test_no_member_get_route_returns_a_banned_word(member):
    c = member["c"]; bad = []; n = 0
    for p in _gets(member["app"]):
        url = _fill(p, member["tid"])
        try: r = c.get(url, follow_redirects=False)
        except Exception: continue
        n += 1
        for h in hits(r.text): bad.append((p, r.status_code, h))
    assert n > 120, n
    assert not bad, "\n".join(map(str, bad[:60]))


def test_the_three_routes_found_on_the_first_run_stay_clean(member):
    c = member["c"]
    for url in ("/api/studio", "/api/ops/retention/onboarding-sequence", "/api/tenant/setup"):
        r = c.get(url)
        assert r.status_code == 200, (url, r.status_code)
        assert not hits(r.text), (url, hits(r.text))


def test_retention_check_labels_and_rule_lines_carry_no_banned_word():
    from operator_ai import retention, studio, voice_style
    for pillar, rows in retention.EVIDENCE.items():
        for key, row in rows.items():
            assert not hits(" | ".join(str(x) for x in row if isinstance(x, str))), (pillar, key, row)
    assert not hits(json.dumps(retention.onboarding_sequence()))
    rules = [r for v in studio.DOMAINS.values() for r in v["rules"]]
    assert len(rules) >= 8 and not hits(" | ".join(rules)), hits(" | ".join(rules))
    assert not hits(json.dumps(studio.DOMAINS, default=str)) and not hits(json.dumps(studio.MEMBER_DOMAIN, default=str))
    assert not hits(" ".join(voice_style.RULES + voice_style.PROGRAMME_RULES))


# ------------------------------------------------------------------ generated assets (no model call)
@pytest.mark.parametrize("p", DEMO, ids=[d["username"] for d in DEMO])
def test_funnel_pages_carry_no_banned_word(p):
    from operator_ai import design_system as DS, funnel_design as FD, sites
    t = DS.generate(p, p["business_name"]); n = 0
    for kind, pages in sites.PAGES.items():
        c = {**sites._rules_copy(kind, "", p, None, ""), "brand": p["business_name"], "accent": t["accent"]}
        for page in pages:
            try: h = FD.apply(sites.render(kind, page, c, lambda x: f"/{x}"), t)
            except KeyError: continue          # a page this renderer does not draw (the VSL engine has its own)
            n += 1
            assert not hits(h), (kind, page, hits(h)[:5])
            title = re.search(r"<title>(.*?)</title>", h, re.S)
            assert title and not hits(title.group(1))
            for alt in re.findall(r'\balt="([^"]*)"', h): assert not hits(alt), alt
    assert n >= 4, n


def test_slide_decks_carry_no_banned_word():
    from operator_ai import deck_design as DD
    slides = [{"title": "DEMO: the weekly plan", "bullets": ["One clear promise for the week", "Three sessions, thirty minutes each", "One number to report on Friday"]},
              {"title": "Who this is for", "bullets": ["Busy owners who want a plan", "People who will act this month"]},
              {"title": "What happens next", "bullets": ["Book a short call", "Get the plan for your business"]}]
    for style in DD.STYLES:
        d = DD.build(slides, "DEMO sample deck", None, style=style, topic="DEMO coaching")
        h = DD.to_html(d, "Edit in your own words")
        assert not hits(h), (style, hits(h)[:5])
        assert not hits(json.dumps(d.get("issues") or []) + json.dumps(d.get("fixed") or []))


@pytest.mark.parametrize("p", DEMO, ids=[d["username"] for d in DEMO])
def test_creative_sets_and_fallback_ad_copy_carry_no_banned_word(p):
    from operator_ai import creative_sets as CS, inhouse_ad as I
    copy = I.default_copy(p["offer"], p["niche"])
    assert not hits(json.dumps(copy, default=str)), hits(json.dumps(copy, default=str))[:5]
    st = CS.build(None, copy, title=p["offer"], request="make 5 ad creatives, a carousel and a thumbnail", topic=p["niche"])
    text = json.dumps(st, default=str)
    assert len(st["ads"]) >= 3 and not hits(text), hits(text)[:5]


# ------------------------------------------------------------------ the web app's member views
OWNER_ONLY_VIEWS = {"Console.tsx", "Coach.tsx", "Owner.tsx", "OwnerCentre.tsx", "Admin.tsx"}   # shown behind the owner / coach check


def _visible_strings(src):
    """String literals and JSX text a visitor can read; comments and import lines are not."""
    src = re.sub(r"/\*.*?\*/", " ", src, flags=re.S)
    src = "\n".join(l for l in src.splitlines() if not l.lstrip().startswith(("//", "import ", "* ")))
    src = re.sub(r"(?<![:\"'])//[^\n]*", " ", src)
    return src


def test_member_web_views_name_no_vendor_or_model():
    views = ROOT / "web" / "src" / "views"
    if not views.exists(): pytest.skip("web source not in this checkout")
    vendor = re.compile(r"\bClaude\b|\bChatGPT\b|\bGrok\b|\bAnthropic\b|\bOpenAI\b|\bxAI\b|\bGoHighLevel\b|\bHighLevel\b|\bGHL\b|\bHaynes\b")
    bad = []
    for f in sorted(views.rglob("*.tsx")):
        if f.name in OWNER_ONLY_VIEWS: continue
        t = _visible_strings(f.read_text(encoding="utf-8"))
        for m in vendor.finditer(t): bad.append((f.name, t[max(0, m.start() - 50):m.end() + 30].replace("\n", " ")))
    assert not bad, bad


def test_the_growth_lab_hint_does_not_say_sop():
    f = ROOT / "web" / "src" / "views" / "Beyond.tsx"
    if not f.exists(): pytest.skip("web source not in this checkout")
    assert "webinar SOP" not in f.read_text(encoding="utf-8")


@pytest.mark.parametrize("leak", [
    "Lessons: objection handling", "the course’s setter guidance", "course passage", "programme's method",
    "LOCKED NAMES FROM THE OFFER", "Earlier in this chat the owner said", "/api/mbang/deliverables/29",
    "your your CRM", "Activation: commit launch-v", "Verify citations",
])
def test_enterprise_leak_variants_are_detected(leak):
    assert hits(leak)


def test_enterprise_progress_and_identity_text():
    from operator_ai import runtime, agent, voice_style, mbang
    for line in ("Retrieve the course's setter guidance", "Retrieve the course passage behind each rule",
                 "Score each criterion with exact fixes + citations", "Verify citations and compute the score"):
        for clean in (runtime.member_step, agent._member_step_text):
            assert clean(line) and not hits(clean(line))
    assert not hits(voice_style.PROGRAMME_DISCLOSURE + mbang.BYLINE)
    assert "AI assistant" in voice_style.PROGRAMME_DISCLOSURE and "not a person" in voice_style.PROGRAMME_DISCLOSURE


@pytest.mark.parametrize("name", ["Reviewer", "AdsOps", "Crm", "Workspace", "Deck", "WebinarOps", "Sales", "Accountability"])
def test_member_tool_guidance_hides_training_and_prompt_details(name):
    text = _visible_strings((ROOT / "web" / "src" / "views" / f"{name}.tsx").read_text(encoding="utf-8"))
    assert not hits(text)
    # Scan both alternatives of the voice switch, including the buyer workspace.
    assert not re.search(r"\b(?:course|lessons?|programme['’]s training)\b", text, re.I)


def test_member_voice_deck_brief_and_powerpoint_have_only_speaker_references(monkeypatch):
    import io
    from pptx import Presentation
    from operator_ai import tenancy, voice_deck
    from operator_ai.verifier import member_exports
    monkeypatch.setattr(tenancy, "is_client", lambda: True)
    source = {"title": "Workshop", "segments_missing": [], "slides": [
        {"segment": "Close", "title": "Reserve a place", "bullets": [{"text": "Pick a time", "cite": "note L2"}],
         "library": {"file": "internal-material", "title": "Lesson 39", "quote": "private example"}}
    ], "canva_brief": "internal-material"}
    buyer = {"role": "owner"}
    d = member_exports.outline(source, buyer)
    brief = voice_deck.canva_brief(d, "Workshop")
    presentation = Presentation(io.BytesIO(voice_deck.to_pptx(d)))
    notes = presentation.slides[1].notes_slide.notes_text_frame.text
    combined = json.dumps(d) + brief + notes + presentation.slides[0].placeholders[1].text
    assert not hits(combined)
    assert "internal-material" not in combined and "private example" not in combined and "DEMO" not in combined
    assert "note L2" in notes and "Pick a time" in notes and "note L2" in brief
    monkeypatch.setattr(tenancy, "is_client", lambda: False)
    assert member_exports.outline(source, {"role": "student"}) == d
    assert member_exports.outline(source, buyer)["slides"][0]["library"]["file"] == "internal-material"


def test_workspace_run_filters_source_fields_and_export_rows_without_changing_saved_steps(monkeypatch):
    from operator_ai import tenancy
    from operator_ai.verifier import member_exports as exports
    monkeypatch.setattr(tenancy, "is_client", lambda: False)
    staff = {"role": "owner"}
    member = {"role": "student"}
    kb = {"key_points": ["Check attendance first.", "SOP: Lesson 81"], "passages": [
        {"ref": "S1", "title": "Lesson 81", "lines": "16–22", "quote": "internal-material"}]}
    plan = {"tool": "kb_search", "why": "ground the answer in the course", "query": "internal-material"}
    run = {"plan": [plan], "answer": "Check attendance first [S1].\nCourse: 1 matching passages.",
           "steps": [dict(plan, n=1, status="ok", output=kb, input={"query": "internal-material"}),
                     {"tool": "write_sheet", "output": {"file_id": 10}, "status": "ok"}]}
    visible = exports.workspace_run(run, member)
    assert not hits(json.dumps(visible)) and "internal-material" not in json.dumps(visible)
    assert visible["answer"] == "Check attendance first." and visible["steps"][1]["output"]["file_id"] == 10
    assert exports.sheet_rows(kb, member) == [{"Recommendation": "Check attendance first."}]
    assert exports.workspace_run(run, staff)["steps"][0]["output"] == kb
    assert exports.sheet_rows(kb, staff)[0]["quote"] == "internal-material"


def test_member_coach_pause_does_not_expose_source_material(monkeypatch):
    import operator_ai.app as api
    monkeypatch.setattr(api.llm, "budget_zero", lambda: True)
    state = api._coach_ai_state()
    assert state["on"] is False and "paused" in state["message"].lower()
    assert "ask a question" in state["message"] and not hits(state["message"])


def test_member_page_guidance_does_not_describe_internal_training():
    # Keep the owner source panels and legal pages out of this member copy check.
    views = ROOT / "web" / "src" / "views"
    assert not ATTRIBUTION.search((views.parent / "lib" / "docs.ts").read_text(encoding="utf-8"))
    for page in ("Home", "Calls", "Capabilities", "Coaching", "Workers", "Computer", "Onboarding", "Start"):
        assert not ATTRIBUTION.search((views / (page + ".tsx")).read_text(encoding="utf-8")), page


def test_shared_worker_instructions_stay_internal_for_workspace_owners(member, monkeypatch):
    from operator_ai import workers
    result = member["c"].get("/api/workers")
    assert result.status_code == 200
    shared = [r for r in result.json() if r["locked"]]
    assert shared and all(r["instructions"] == "Shared worker (locked)." for r in shared)
    # Reproduce both legacy shared rows and member-authored instructions.
    skill = shared[0]["skill"]
    rows = [{"skill": skill, "shared": 1, "instructions": "internal", "corpora": None, "input": None},
            {"skill": skill, "shared": 0, "instructions": "Keep my headline", "corpora": None, "input": None}]
    monkeypatch.setattr(workers.db, "q", lambda *a, **kw: rows)
    user = {"role": "owner", "username": "demo-member"}
    for tenant, demo, expected in [(True, False, "Shared worker (locked)."), (False, True, "Shared worker (locked)."),
                                   (False, False, "internal")]:
        monkeypatch.setattr(workers.db, "is_tenant_db", lambda value=tenant: value)
        monkeypatch.setattr(workers.db, "is_demo_db", lambda value=demo: value)
        assert [r["instructions"] for r in workers.list_workers(user)] == [expected, "Keep my headline"]
