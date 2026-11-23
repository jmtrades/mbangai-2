"""RESUME_f630ce8f 1b / LB-13 (F-29 + N19): nothing a member can reach names a provider, an env key, the AI budget, the template fallback,
METHOD_LAB or the model. Covers the creative-job messages (Ads ops card), the kit README, chat notes, coach note, deliverables API and
the member JSON safety net (whitelabel)."""
import io
import re
import zipfile
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

ROOT = Path(__file__).resolve().parent.parent
BANNED = re.compile(r"Higgsfield|HIGGSFIELD_|AI budget|TEMPLATE FALLBACK|template fallback|METHOD_LAB|xAI|Grok")


def test_creative_job_messages_are_member_safe():
    from operator_ai import creative_jobs
    for k, v in {**creative_jobs.FRIENDLY, **creative_jobs.INHOUSE_WHY}.items():
        assert not BANNED.search(v), (k, v)
    src = (ROOT / "operator_ai" / "creative_jobs.py").read_text(encoding="utf-8")
    for m in re.finditer(r'(?:stage=f?|"stage": f?)"([^"]*)"', src):
        assert not BANNED.search(m.group(1)), m.group(1)
    assert "Made in-house, not on Higgsfield" not in src


def test_chat_kit_and_coach_notes_are_member_safe():
    from operator_ai.agents import coach
    assert not BANNED.search(coach.BUDGET_NOTE)
    for rel in ("operator_ai/mbang.py", "operator_ai/build_kit.py", "operator_ai/workers.py"):
        src = (ROOT / rel).read_text(encoding="utf-8")
        assert "labelled template fallback" not in src and "TEMPLATE FALLBACK" not in src and "(needs AI budget)" not in src, rel
    html = (ROOT / "operator_ai" / "static" / "index.html").read_text(encoding="utf-8")
    assert "xAI credits are used up" not in html


def test_member_json_safety_net_rewrites_internal_wording():
    from operator_ai import whitelabel as wl
    for raw in ["Rules-only (needs AI budget).", "AI budget is 0, so no new AI call was made.", "No AI budget is approved, so",
                "**TEMPLATE FALLBACK:** AI writing was off", "the labelled template fallback", "Grok Bot", "xAI credits are used up",
                "An admin needs to add the Higgsfield API key (HIGGSFIELD_API_KEY)"]:
        out = wl.text(raw)
        assert not BANNED.search(out), (raw, out)


@pytest.fixture(scope="module")
def member():
    from operator_ai.app import app
    from operator_ai import auth, buyer, db
    boot = TestClient(app); boot.__enter__()   # startup creates the tables
    with db.use(db.DB): auth.create_user("owner-lb13", "owner", "Owner", pw="owner-lb13-pw-1", demo=False)
    owner = TestClient(app); owner.__enter__()
    assert owner.post("/api/auth/login", json={"username": "owner-lb13", "password": "owner-lb13-pw-1"}).status_code == 200
    code = owner.post("/api/buyers/community", json={"max_uses": 5, "days": 7}).json()["code"]
    buyer._RL.clear(); mem = TestClient(app); mem.__enter__()
    r = mem.post("/api/signup", json={"invite": code, "business": "Northside Fitness Coaching", "display": "lb13", "username": "lb13-member",
                                      "password": "lb13-member-pw-1", "accept_terms": True})
    assert r.status_code == 200, r.text
    return mem


def test_member_api_crawl_finds_no_internal_wording(member, monkeypatch):
    from operator_ai import cost_confirm, paused_builds
    monkeypatch.setattr(cost_confirm, "require", lambda *a, **k: 0.0)
    monkeypatch.setattr(paused_builds, "billed_build", lambda action, user, answers, thread_id=None, extra=None, job_id=None:
                        paused_builds._build_fn(action)(user, answers, thread_id=thread_id, **(extra or {})))
    v = member.post("/api/mbang/vslfunnel/build", json={"offer": "12-week strength coaching", "price": "900", "who": "busy parents over 40",
                                                        "result": "get strong without a gym", "brand": "Northside Fitness Coaching"})
    assert v.status_code == 200, v.text[:300]
    assert not BANNED.search(v.text), BANNED.search(v.text).group(0)
    seen = [v.text]
    slug = v.json()["slug"]
    assert member.get(f"/api/mbang/sites/{slug}/kit.zip").status_code == 404   # NEW candidate: was a 500 on a VSL-funnel slug
    kz = member.get(f"/api/mbang/vslfunnel/{slug}/download.zip")
    assert kz.status_code == 200, kz.text[:200]
    z = zipfile.ZipFile(io.BytesIO(kz.content))
    txt = [n for n in z.namelist() if n.lower().endswith((".md", ".txt", ".html"))]
    assert txt, z.namelist()
    seen += [z.read(n).decode("utf-8", "replace") for n in txt]
    lst = member.get("/api/mbang/deliverables"); assert lst.status_code == 200; seen.append(lst.text)
    items = lst.json() if isinstance(lst.json(), list) else (lst.json().get("items") or lst.json().get("deliverables") or [])
    for d in items[:20]:
        r = member.get(f"/api/mbang/deliverables/{d['id']}")
        if r.status_code == 200: seen.append(r.text)
    for path in ("/api/mbang/agent/threads", "/api/credits", "/api/billing/summary"):
        r = member.get(path)
        if r.status_code == 200: seen.append(r.text)
    for s in seen:
        m = BANNED.search(s)
        assert not m, (m.group(0), s[max(0, m.start() - 120):m.end() + 120])


def test_hooks_build_card_shows_no_source_label():
    """LB-13 acceptance: the hooks build card (a method_lab deliverable) is titled by what it is, never the raw skill id."""
    from operator_ai import mbang
    assert mbang._skill_title("method_lab", {"hooks": {"count": 3}}) == "Hooks"
    for sk in ("method_lab", "operator_draft", "brain_draft", "weekly_report"):
        t = mbang._skill_title(sk, {})
        assert "_" not in t and not BANNED.search(t) and t.upper() != "METHOD_LAB", (sk, t)
